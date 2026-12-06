"""粘度台读数。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.auth_session import require_user
from backend.cut_stubs.viscometer_ban_eye import ViscometerEyeBanError, assert_no_eye_substitute_when_offline
from backend.sqlite_boot import Database, fetch_all, fetch_one, get_database

router = APIRouter(prefix="/api/viscosity", tags=["viscosity"])


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class ViscosityBody(BaseModel):
    lot_id: int
    reading_cp: float = Field(gt=0)
    instrument_online: bool = True
    eye_substitute_flag: bool = False
    operator_note: str = ""


@router.post("/reading")
def add_reading(
    body: ViscosityBody,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    lot = fetch_one(db.conn, "SELECT * FROM ink_lots WHERE id=?", (body.lot_id,))
    if not lot:
        raise HTTPException(status_code=404, detail="批次不存在")
    try:
        assert_no_eye_substitute_when_offline(body.instrument_online, body.eye_substitute_flag)
    except ViscometerEyeBanError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    now = _now()
    db.conn.execute(
        """
        INSERT INTO viscosity_readings(
            lot_id,reading_cp,instrument_online,eye_substitute_flag,operator_note,taken_at
        ) VALUES(?,?,?,?,?,?)
        """,
        (
            body.lot_id,
            body.reading_cp,
            1 if body.instrument_online else 0,
            1 if body.eye_substitute_flag else 0,
            body.operator_note,
            now,
        ),
    )
    band_ok = 18.0 <= body.reading_cp <= 42.0 and body.instrument_online and not body.eye_substitute_flag
    if band_ok:
        db.conn.execute(
            "UPDATE ink_lots SET viscosity_pass=1, updated_at=? WHERE id=?",
            (now, body.lot_id),
        )
    db.conn.commit()
    return {
        "reading_cp": body.reading_cp,
        "viscosity_pass": band_ok,
        "history": fetch_all(
            db.conn,
            "SELECT * FROM viscosity_readings WHERE lot_id=? ORDER BY id DESC LIMIT 5",
            (body.lot_id,),
        ),
    }


@router.get("/lot/{lot_id}")
def lot_viscosity(
    lot_id: int,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    return {
        "readings": fetch_all(
            db.conn,
            "SELECT * FROM viscosity_readings WHERE lot_id=? ORDER BY id",
            (lot_id,),
        )
    }


class InstrumentBody(BaseModel):
    online: bool


@router.post("/instrument-status")
def instrument_status(
    body: InstrumentBody,
    user: dict[str, Any] = Depends(require_user),
) -> dict[str, Any]:
    return {"instrument_online": body.online, "eye_allowed": body.online}