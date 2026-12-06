"""分散釜投料与占用。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.auth_session import require_user
from backend.cut_stubs.dual_feed_race import DualFeedRaceError, assert_single_channel_feed
from backend.cut_stubs.dual_grind_kettle_claim import KettleClaimError, assert_kettle_not_double_claimed
from backend.cut_stubs.feed_solvent_same_pen import SamePenAlignError, assert_wet_and_solvent_same_pen
from backend.cut_stubs.kettle_align_feed import KettleAlignError, assert_kettle_aligned_for_feed
from backend.cut_stubs.solvent_valve_grind_timer import SolventValveTimerError, assert_valve_before_grind_timer
from backend.sqlite_boot import Database, fetch_all, fetch_one, get_database

router = APIRouter(tags=["kettles"])


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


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
    return {"kettle": kettle_dict(row), "recent_feeds": feeds}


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
    try:
        assert_kettle_aligned_for_feed(kettle)
        assert_single_channel_feed(kettle, body.channel)
        assert_wet_and_solvent_same_pen(
            body.wet_weight_g, body.solvent_reduction_g, body.same_pen_aligned
        )
        assert_kettle_not_double_claimed(kettle, body.lot_id)
    except (KettleAlignError, DualFeedRaceError, SamePenAlignError, KettleClaimError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    ch = body.channel.upper()
    ch_field = "channel_a_open" if ch == "A" else "channel_b_open"
    now = _now()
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
    db.conn.execute(
        f"UPDATE kettle_units SET {ch_field}=0, occupied_lot_id=? WHERE kettle_no=?",
        (body.lot_id, kettle_no),
    )
    db.conn.execute(
        "UPDATE ink_lots SET kettle_no=?, updated_at=? WHERE id=?",
        (kettle_no, now, body.lot_id),
    )
    db.conn.commit()
    return {"status": "recorded", "kettle": kettle_dict(fetch_one(db.conn, "SELECT * FROM kettle_units WHERE kettle_no=?", (kettle_no,)))}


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
    db.conn.commit()
    return {"kettle": kettle_dict(fetch_one(db.conn, "SELECT * FROM kettle_units WHERE kettle_no=?", (kettle_no,)))}