"""分散釜投料与占用。"""

from __future__ import annotations

import secrets
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.auth_session import require_user
from backend.cut_stubs.dual_feed_race import (
    DualFeedContestError,
    DualFeedRaceError,
    assert_kettle_feed_claim_open,
    assert_single_channel_feed,
)
from backend.cut_stubs.dual_grind_kettle_claim import KettleClaimError, assert_kettle_not_double_claimed
from backend.cut_stubs.feed_solvent_same_pen import SamePenAlignError, assert_wet_and_solvent_same_pen
from backend.cut_stubs.kettle_align_feed import KettleAlignError, assert_kettle_aligned_for_feed
from backend.cut_stubs.solvent_valve_grind_timer import SolventValveTimerError, assert_valve_before_grind_timer
from backend.sqlite_boot import Database, fetch_all, fetch_one, get_database

router = APIRouter(tags=["kettles"])


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# 釜号级进程内仲裁锁：与 kettle_feed_claims 主键（数据库级认领）配合，
# 保证同进程并发的甲乙两路在同一釜上串行过闸；锁按釜号细分，不互相阻塞。
_FEED_LOCKS_GUARD = threading.Lock()
_FEED_LOCKS: dict[int, threading.Lock] = {}


def _feed_lock_for(kettle_no: int) -> threading.Lock:
    with _FEED_LOCKS_GUARD:
        lock = _FEED_LOCKS.get(kettle_no)
        if lock is None:
            lock = threading.Lock()
            _FEED_LOCKS[kettle_no] = lock
        return lock


def _record_shadow_placeholder(
    db: Database,
    *,
    kettle_no: int,
    lot_id: int,
    channel: str,
    wet_weight_g: float,
    solvent_reduction_g: float,
    same_pen_aligned: bool,
    contest_token: str | None,
    route: str | None = None,
) -> int:
    """乙口径留痕：争用败者只进影子占位簿，绝不写 feed_registrations 正式表。"""
    cur = db.conn.execute(
        """
        INSERT INTO feed_shadow_placeholders(
            kettle_no,lot_id,channel,route,wet_weight_g,solvent_reduction_g,
            same_pen_aligned,status,contest_token,created_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?)
        """,
        (
            kettle_no,
            lot_id,
            channel.upper(),
            route,
            wet_weight_g,
            solvent_reduction_g,
            1 if same_pen_aligned else 0,
            "shadow",
            contest_token,
            _now(),
        ),
    )
    db.conn.commit()
    return int(cur.lastrowid or 0)


def _close_active_claim(db: Database, kettle_no: int) -> None:
    """投料回合结束（通道释放/清洗完成）后关闭釜级认领，允许下一回合登记。"""
    db.conn.execute(
        "UPDATE kettle_feed_claims SET status='closed', closed_at=? "
        "WHERE kettle_no=? AND status='active'",
        (_now(), kettle_no),
    )
    db.conn.commit()


def kettle_dict(row: dict[str, Any] | None) -> dict[str, Any]:
    if not row:
        return {}
    return {
        "kettle_no": row["kettle_no"],
        "label": row["label"],
        "aligned": bool(row["aligned"]),
        "occupied_lot_id": row["occupied_lot_id"],
        "channel_a_open": bool(row["channel_a_open"]),
        "channel_b_open": bool(row["channel_b_open"]),
        "solvent_valve_ok": bool(row["solvent_valve_ok"]),
        "last_wash_hue": row["last_wash_hue"],
        "wash_complete": bool(row["wash_complete"]),
    }


@router.get("/api/kettles")
def list_kettles(
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    rows = fetch_all(db.conn, "SELECT * FROM kettle_units ORDER BY kettle_no")
    return {"kettles": [kettle_dict(r) for r in rows]}


@router.get("/api/kettles/{kettle_no}")
def get_kettle(
    kettle_no: int,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    row = fetch_one(db.conn, "SELECT * FROM kettle_units WHERE kettle_no=?", (kettle_no,))
    if not row:
        raise HTTPException(status_code=404, detail="釜不存在")
    feeds = fetch_all(
        db.conn,
        "SELECT * FROM feed_registrations WHERE kettle_no=? ORDER BY id DESC LIMIT 10",
        (kettle_no,),
    )
    # 乙口径投影：影子占位单独成键，绝不能混进 recent_feeds 正式登记条。
    shadow_feeds = fetch_all(
        db.conn,
        "SELECT * FROM feed_shadow_placeholders WHERE kettle_no=? ORDER BY id DESC LIMIT 20",
        (kettle_no,),
    )
    claim = fetch_one(
        db.conn,
        "SELECT * FROM kettle_feed_claims WHERE kettle_no=?",
        (kettle_no,),
    )
    return {
        "kettle": kettle_dict(row),
        "recent_feeds": feeds,
        "shadow_placeholders": shadow_feeds,
        "active_claim": claim if claim and claim.get("status") == "active" else None,
    }


class FeedBody(BaseModel):
    lot_id: int
    channel: str = Field(pattern="^[ABab]$")
    wet_weight_g: float = Field(gt=0)
    solvent_reduction_g: float = Field(ge=0)
    same_pen_aligned: bool = True


@router.post("/api/kettles/{kettle_no}/feed")
def register_feed(
    kettle_no: int,
    body: FeedBody,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    kettle = fetch_one(db.conn, "SELECT * FROM kettle_units WHERE kettle_no=?", (kettle_no,))
    if not kettle:
        raise HTTPException(status_code=404, detail="釜不存在")
    lot = fetch_one(db.conn, "SELECT * FROM ink_lots WHERE id=?", (body.lot_id,))
    if not lot:
        raise HTTPException(status_code=404, detail="批次不存在")
    # 与争用状态无关的静态闸门先过（未对中 / 湿重溶剂不同笔）。
    try:
        assert_kettle_aligned_for_feed(kettle)
        assert_wet_and_solvent_same_pen(
            body.wet_weight_g, body.solvent_reduction_g, body.same_pen_aligned
        )
    except (KettleAlignError, SamePenAlignError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    ch = body.channel.upper()
    ch_field = "channel_a_open" if ch == "A" else "channel_b_open"
    now = _now()

    # 釜号级仲裁：同一釜的双路抢登记在进程内串行，数据库认领表为主口径。
    # 互斥键是 kettle_no（+ 事务/主键约束），与调用方是哪张令牌无关，
    # 因此甲乙两枚会话令牌同时写也只会有一路成为正式投料。
    with _feed_lock_for(kettle_no):
        # 锁内重读，确保看到胜方已提交的认领与通道状态。
        kettle = fetch_one(db.conn, "SELECT * FROM kettle_units WHERE kettle_no=?", (kettle_no,))
        claim = fetch_one(
            db.conn,
            "SELECT * FROM kettle_feed_claims WHERE kettle_no=?",
            (kettle_no,),
        )

        # 釜号级互斥（甲写法）：已有 active 认领 → 本笔是争用败者，
        # 正式表零改；按乙写法只留影子占位，并以 409 明确提交失败。
        try:
            assert_kettle_feed_claim_open(claim)
        except DualFeedContestError as exc:
            shadow_id = _record_shadow_placeholder(
                db,
                kettle_no=kettle_no,
                lot_id=body.lot_id,
                channel=ch,
                wet_weight_g=body.wet_weight_g,
                solvent_reduction_g=body.solvent_reduction_g,
                same_pen_aligned=body.same_pen_aligned,
                contest_token=claim["contest_token"] if claim else None,
                route=ch,
            )
            raise HTTPException(
                status_code=409,
                detail=(
                    f"{exc}；{ch} 路 {body.wet_weight_g}g 提交失败，"
                    f"仅登记为影子占位 #{shadow_id}（非正式投料，不得展示为正式条/排产）"
                ),
            ) from exc

        # 通道级（R07）与单釜单批次占用（R13）闸门，针对锁内最新状态。
        try:
            assert_single_channel_feed(kettle, body.channel)
            assert_kettle_not_double_claimed(kettle, body.lot_id)
        except (DualFeedRaceError, KettleClaimError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        contest_token = secrets.token_hex(12)
        try:
            # 甲写法：正式投料行 + 通道/釜占用 + 批次绑釜 + 釜级认领
            # 合成一笔，归进同一个数据库事务，要么全部提交要么全部回滚。
            db.conn.execute(
                """
                INSERT INTO feed_registrations(
                    kettle_no,lot_id,channel,wet_weight_g,solvent_reduction_g,recorded_at,same_pen_aligned
                ) VALUES(?,?,?,?,?,?,?)
                """,
                (
                    kettle_no,
                    body.lot_id,
                    ch,
                    body.wet_weight_g,
                    body.solvent_reduction_g,
                    now,
                    1 if body.same_pen_aligned else 0,
                ),
            )
            feed_id = int(db.conn.execute("SELECT last_insert_rowid() AS id").fetchone()["id"])
            db.conn.execute(
                f"UPDATE kettle_units SET {ch_field}=0, occupied_lot_id=? WHERE kettle_no=?",
                (body.lot_id, kettle_no),
            )
            db.conn.execute(
                "UPDATE ink_lots SET kettle_no=?, updated_at=? WHERE id=?",
                (kettle_no, now, body.lot_id),
            )
            # kettle_feed_claims.kettle_no 为主键：同一釜的认领行跨回合复用，
            # 清洗/释放后旧行 status='closed'，这里用 UPSERT 原子地重新激活；
            # 跨进程/跨连接抢同一釜时，第二个并发事务的认领写入会冲突，
            # 整笔事务回滚（败者提交失败）并转影子占位。
            db.conn.execute(
                """
                INSERT INTO kettle_feed_claims(
                    kettle_no,lot_id,winner_feed_id,contest_token,route_winner,
                    status,created_at,won_at,closed_at
                ) VALUES(?,?,?,?,?,'active',?,?,NULL)
                ON CONFLICT(kettle_no) DO UPDATE SET
                    lot_id=excluded.lot_id,
                    winner_feed_id=excluded.winner_feed_id,
                    contest_token=excluded.contest_token,
                    route_winner=excluded.route_winner,
                    status='active',
                    created_at=excluded.created_at,
                    won_at=excluded.won_at,
                    closed_at=NULL
                """,
                (kettle_no, body.lot_id, feed_id, contest_token, ch, now, now),
            )
            db.conn.commit()
        except sqlite3.IntegrityError as exc:
            db.conn.rollback()
            shadow_id = _record_shadow_placeholder(
                db,
                kettle_no=kettle_no,
                lot_id=body.lot_id,
                channel=ch,
                wet_weight_g=body.wet_weight_g,
                solvent_reduction_g=body.solvent_reduction_g,
                same_pen_aligned=body.same_pen_aligned,
                contest_token=None,
                route=ch,
            )
            raise HTTPException(
                status_code=409,
                detail=(
                    f"釜 {kettle_no} 投料认领被并发事务抢占（{exc}），本笔正式提交已回滚；"
                    f"仅登记为影子占位 #{shadow_id}"
                ),
            ) from exc
        except Exception:
            db.conn.rollback()
            raise

    saved_kettle = fetch_one(db.conn, "SELECT * FROM kettle_units WHERE kettle_no=?", (kettle_no,))
    return {
        "status": "recorded",
        "feed_id": feed_id,
        "contest_token": contest_token,
        "arbitration": "jia_single_official_row",
        "kettle": kettle_dict(saved_kettle),
    }


class AlignBody(BaseModel):
    aligned: bool


@router.post("/api/kettles/{kettle_no}/align")
def set_alignment(
    kettle_no: int,
    body: AlignBody,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    db.conn.execute(
        "UPDATE kettle_units SET aligned=? WHERE kettle_no=?",
        (1 if body.aligned else 0, kettle_no),
    )
    db.conn.commit()
    row = fetch_one(db.conn, "SELECT * FROM kettle_units WHERE kettle_no=?", (kettle_no,))
    return {"kettle": kettle_dict(row)}


class ValveBody(BaseModel):
    ok: bool


@router.post("/api/kettles/{kettle_no}/valve")
def set_valve(
    kettle_no: int,
    body: ValveBody,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    db.conn.execute(
        "UPDATE kettle_units SET solvent_valve_ok=? WHERE kettle_no=?",
        (1 if body.ok else 0, kettle_no),
    )
    db.conn.commit()
    return {"kettle": kettle_dict(fetch_one(db.conn, "SELECT * FROM kettle_units WHERE kettle_no=?", (kettle_no,)))}


@router.post("/api/kettles/{kettle_no}/grind-timer")
def start_grind_timer(
    kettle_no: int,
    lot_id: int,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    kettle = fetch_one(db.conn, "SELECT * FROM kettle_units WHERE kettle_no=?", (kettle_no,))
    lot = fetch_one(db.conn, "SELECT * FROM ink_lots WHERE id=?", (lot_id,))
    if not kettle or not lot:
        raise HTTPException(status_code=404, detail="釜或批次不存在")
    try:
        assert_valve_before_grind_timer(kettle)
    except SolventValveTimerError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.conn.execute(
        "UPDATE ink_lots SET grind_timer_started=1, updated_at=? WHERE id=?",
        (_now(), lot_id),
    )
    db.conn.commit()
    return {"lot_id": lot_id, "grind_timer_started": True}


@router.post("/api/kettles/{kettle_no}/release-channel")
def release_channel(
    kettle_no: int,
    channel: str,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    ch = channel.upper()
    field = "channel_a_open" if ch == "A" else "channel_b_open"
    db.conn.execute(f"UPDATE kettle_units SET {field}=1 WHERE kettle_no=?", (kettle_no,))
    # 通道释放意味着本投料回合结束：关闭釜级认领，下一回合可重新抢登记。
    _close_active_claim(db, kettle_no)
    return {"kettle": kettle_dict(fetch_one(db.conn, "SELECT * FROM kettle_units WHERE kettle_no=?", (kettle_no,)))}