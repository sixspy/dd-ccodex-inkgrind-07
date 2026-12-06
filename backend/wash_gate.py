"""清洗闸与色相切换。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.auth_session import require_user
from backend.cut_stubs.wash_before_next_hue import WashGateError, assert_wash_before_hue_switch
from backend.sqlite_boot import Database, fetch_all, fetch_one, get_database

router = APIRouter(prefix="/api/wash", tags=["wash"])


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class WashStartBody(BaseModel):
    kettle_no: int
    target_hue: str = Field(min_length=2, max_length=48)


@router.post("/start")
def start_wash(
    body: WashStartBody,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    kettle = fetch_one(db.conn, "SELECT * FROM kettle_units WHERE kettle_no=?", (body.kettle_no,))
    if not kettle:
        raise HTTPException(status_code=404, detail="釜不存在")
    now = _now()
    db.conn.execute(
        """
        INSERT INTO wash_runs(kettle_no,target_hue,started_at,passed) VALUES(?,?,?,0)
        """,
        (body.kettle_no, body.target_hue, now),
    )
    db.conn.execute(
        "UPDATE kettle_units SET wash_complete=0, last_wash_hue=? WHERE kettle_no=?",
        (body.target_hue, body.kettle_no),
    )
    db.conn.commit()
    return {"kettle_no": body.kettle_no, "status": "washing"}


class WashCompleteBody(BaseModel):
    kettle_no: int
    passed: bool = True


@router.post("/complete")
def complete_wash(
    body: WashCompleteBody,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    now = _now()
    db.conn.execute(
        """
        UPDATE wash_runs SET completed_at=?, passed=? WHERE id=(
            SELECT id FROM wash_runs WHERE kettle_no=? ORDER BY id DESC LIMIT 1
        )
        """,
        (now, 1 if body.passed else 0, body.kettle_no),
    )
    db.conn.execute(
        "UPDATE kettle_units SET wash_complete=? WHERE kettle_no=?",
        (1 if body.passed else 0, body.kettle_no),
    )
    if body.passed:
        # 清洗合格 = 本釜投料回合彻底结束：关闭双路抢登记认领，
        # 释放占用批次与 A/B 通道，下一色相/下一回合可重新登记一行正式投料。
        db.conn.execute(
            "UPDATE kettle_feed_claims SET status='closed', closed_at=? "
            "WHERE kettle_no=? AND status='active'",
            (now, body.kettle_no),
        )
        db.conn.execute(
            "UPDATE kettle_units SET occupied_lot_id=NULL, channel_a_open=1, channel_b_open=1 "
            "WHERE kettle_no=?",
            (body.kettle_no,),
        )
    db.conn.commit()
    return {"kettle_no": body.kettle_no, "wash_complete": body.passed}


class HueSwitchBody(BaseModel):
    kettle_no: int
    next_hue: str


@router.post("/switch-hue")
def switch_hue(
    body: HueSwitchBody,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    kettle = fetch_one(db.conn, "SELECT * FROM kettle_units WHERE kettle_no=?", (body.kettle_no,))
    if not kettle:
        raise HTTPException(status_code=404, detail="釜不存在")
    try:
        assert_wash_before_hue_switch(kettle, body.next_hue)
    except WashGateError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.conn.execute(
        "UPDATE kettle_units SET last_wash_hue=? WHERE kettle_no=?",
        (body.next_hue, body.kettle_no),
    )
    db.conn.commit()
    return {"kettle_no": body.kettle_no, "next_hue": body.next_hue}


@router.get("/history/{kettle_no}")
def wash_history(
    kettle_no: int,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    return {
        "runs": fetch_all(
            db.conn,
            "SELECT * FROM wash_runs WHERE kettle_no=? ORDER BY id DESC LIMIT 20",
            (kettle_no,),
        )
    }