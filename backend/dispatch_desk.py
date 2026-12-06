"""可调度栏与色号标记。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.auth_session import require_user
from backend.cut_stubs.trial_batch_retail_tag import TrialRetailError, assert_trial_not_marked_retail, dispatch_label
from backend.sqlite_boot import Database, fetch_all, fetch_one, get_database

router = APIRouter(prefix="/api/dispatch", tags=["dispatch"])


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@router.get("/queue")
def dispatch_queue(
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    rows = fetch_all(
        db.conn,
        """
        SELECT l.*, d.schedulable, d.marked_retail, d.priority, d.window_start, d.window_end
        FROM ink_lots l
        JOIN dispatch_slots d ON d.lot_id = l.id
        WHERE l.board_column='可调度' OR d.schedulable=1
        ORDER BY d.priority ASC, l.updated_at DESC
        """,
    )
    items = []
    for row in rows:
        items.append(
            {
                "lot_id": row["id"],
                "lot_code": row["lot_code"],
                "hue_name": row["hue_name"],
                "label": dispatch_label(row),
                "priority": row["priority"],
                "schedulable": bool(row["schedulable"]),
                "marked_retail": bool(row["marked_retail"]),
                "sale_color_code": row["sale_color_code"],
                "trial_batch": bool(row["trial_batch"]),
            }
        )
    return {"queue": items}


class RetailMarkBody(BaseModel):
    lot_id: int
    sale_color_code: str = Field(min_length=2, max_length=24)
    mark_retail: bool = True


@router.post("/mark-retail")
def mark_retail(
    body: RetailMarkBody,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    lot = fetch_one(db.conn, "SELECT * FROM ink_lots WHERE id=?", (body.lot_id,))
    if not lot:
        raise HTTPException(status_code=404, detail="批次不存在")
    try:
        assert_trial_not_marked_retail(lot, body.mark_retail)
    except TrialRetailError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.conn.execute(
        """
        UPDATE ink_lots SET sale_color_code=?, updated_at=? WHERE id=?
        """,
        (body.sale_color_code, _now(), body.lot_id),
    )
    db.conn.execute(
        """
        UPDATE dispatch_slots SET marked_retail=? WHERE lot_id=?
        """,
        (1 if body.mark_retail else 0, body.lot_id),
    )
    db.conn.commit()
    return {"lot_id": body.lot_id, "sale_color_code": body.sale_color_code}


class PriorityBody(BaseModel):
    lot_id: int
    priority: int = Field(ge=1, le=100)


@router.post("/priority")
def set_priority(
    body: PriorityBody,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    db.conn.execute(
        "UPDATE dispatch_slots SET priority=? WHERE lot_id=?",
        (body.priority, body.lot_id),
    )
    db.conn.commit()
    return {"lot_id": body.lot_id, "priority": body.priority}


@router.get("/windows")
def scheduling_windows(
    user: dict[str, Any] = Depends(require_user),
) -> dict[str, Any]:
    return {
        "windows": [
            {"name": "早班浇注", "start": "06:00", "end": "14:00"},
            {"name": "晚班研磨", "start": "14:00", "end": "22:00"},
        ]
    }