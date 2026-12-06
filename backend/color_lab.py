"""色样比对与配方锁定。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from backend.auth_session import require_user
from backend.cut_stubs.slurry_barrel_source import BarrelSourceError, assert_barrel_base_ink_matches
from backend.cut_stubs.swatch_before_lock import SwatchLockGateError, assert_swatch_before_formula_lock, swatch_delta_e
from backend.cut_stubs.wrong_tint_reversal import TintCorrectionError, assert_correction_mode_chosen
from backend.sqlite_boot import Database, fetch_one, get_database

router = APIRouter(tags=["lab"])


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class SwatchBody(BaseModel):
    lot_id: int
    target_l: float
    target_a: float
    target_b: float
    measured_l: float
    measured_a: float
    measured_b: float


@router.post("/api/lab/swatch")
def compare_swatch(
    body: SwatchBody,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    lot = fetch_one(db.conn, "SELECT * FROM ink_lots WHERE id=?", (body.lot_id,))
    if not lot:
        raise HTTPException(status_code=404, detail="批次不存在")
    delta = swatch_delta_e(
        (body.measured_l, body.measured_a, body.measured_b),
        (body.target_l, body.target_a, body.target_b),
    )
    approved = delta <= 1.2
    now = _now()
    existing = fetch_one(db.conn, "SELECT id FROM swatch_board WHERE lot_id=?", (body.lot_id,))
    if existing:
        db.conn.execute(
            """
            UPDATE swatch_board SET target_l=?,target_a=?,target_b=?,measured_l=?,measured_a=?,
            measured_b=?,delta_e=?,compared_at=?,approved=? WHERE lot_id=?
            """,
            (
                body.target_l,
                body.target_a,
                body.target_b,
                body.measured_l,
                body.measured_a,
                body.measured_b,
                delta,
                now,
                1 if approved else 0,
                body.lot_id,
            ),
        )
    else:
        db.conn.execute(
            """
            INSERT INTO swatch_board(
                lot_id,target_l,target_a,target_b,measured_l,measured_a,measured_b,
                delta_e,compared_at,approved
            ) VALUES(?,?,?,?,?,?,?,?,?,?)
            """,
            (
                body.lot_id,
                body.target_l,
                body.target_a,
                body.target_b,
                body.measured_l,
                body.measured_a,
                body.measured_b,
                delta,
                now,
                1 if approved else 0,
            ),
        )
    db.conn.execute(
        """
        UPDATE ink_lots SET swatch_compared=?, hue_l=?, hue_a=?, hue_b=?, updated_at=? WHERE id=?
        """,
        (1 if approved else 0, body.measured_l, body.measured_a, body.measured_b, now, body.lot_id),
    )
    # 比对通过可自动推进到待色样比对列若仍在研磨中
    if approved and lot["board_column"] == "研磨中":
        db.conn.execute(
            "UPDATE ink_lots SET board_column=? WHERE id=?",
            ("待色样比对", body.lot_id),
        )
    db.conn.commit()
    sw = fetch_one(db.conn, "SELECT * FROM swatch_board WHERE lot_id=?", (body.lot_id,))
    return {"swatch": sw, "approved": approved, "delta_e": delta}


class LockFormulaBody(BaseModel):
    lot_id: int
    effective_immediately: bool = True


@router.post("/api/lab/lock-formula")
def lock_formula(
    body: LockFormulaBody,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    lot = fetch_one(db.conn, "SELECT * FROM ink_lots WHERE id=?", (body.lot_id,))
    sw = fetch_one(db.conn, "SELECT * FROM swatch_board WHERE lot_id=?", (body.lot_id,))
    if not lot:
        raise HTTPException(status_code=404, detail="批次不存在")
    try:
        assert_swatch_before_formula_lock(lot, sw)
    except SwatchLockGateError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    now = _now()
    effective = now if body.effective_immediately else None
    db.conn.execute(
        """
        UPDATE ink_lots SET formula_locked=1, lock_effective_at=?, board_column=?, updated_at=? WHERE id=?
        """,
        (effective, "已锁定配方", now, body.lot_id),
    )
    db.conn.commit()
    return fetch_one(db.conn, "SELECT * FROM ink_lots WHERE id=?", (body.lot_id,))


class BarrelBindBody(BaseModel):
    lot_id: int
    barrel_no: str
    base_ink_code: str
    expected_base_ink_code: str


@router.post("/api/lab/bind-barrel")
def bind_barrel(
    body: BarrelBindBody,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    try:
        assert_barrel_base_ink_matches(body.expected_base_ink_code, body.base_ink_code, body.barrel_no)
    except BarrelSourceError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.conn.execute(
        """
        INSERT INTO slurry_bindings(barrel_no,base_ink_code,lot_id,bound_at)
        VALUES(?,?,?,?)
        """,
        (body.barrel_no, body.base_ink_code, body.lot_id, _now()),
    )
    db.conn.commit()
    return {"status": "bound"}


class TintCorrectionBody(BaseModel):
    lot_id: int
    mode: str
    reason: str = Field(min_length=4, max_length=200)


@router.post("/api/lab/tint-correction")
def tint_correction(
    body: TintCorrectionBody,
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    lot = fetch_one(db.conn, "SELECT * FROM ink_lots WHERE id=?", (body.lot_id,))
    if not lot:
        raise HTTPException(status_code=404, detail="批次不存在")
    try:
        mode = assert_correction_mode_chosen(body.mode)
    except TintCorrectionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    db.conn.execute(
        """
        INSERT INTO tint_corrections(lot_id,mode,reason,created_at) VALUES(?,?,?,?)
        """,
        (body.lot_id, mode, body.reason, _now()),
    )
    if mode == "shadow_isolate":
        db.conn.execute(
            "UPDATE ink_lots SET board_column=?, updated_at=? WHERE id=?",
            ("研磨中", _now(), body.lot_id),
        )
    else:
        db.conn.execute(
            "UPDATE ink_lots SET batch_archived=1, board_column=?, updated_at=? WHERE id=?",
            ("研磨中", _now(), body.lot_id),
        )
    db.conn.commit()
    return {"mode": mode, "lot_id": body.lot_id}


@router.get("/api/lab/palette")
def palette_reference(
    user: dict[str, Any] = Depends(require_user),
) -> dict[str, Any]:
    """常用色相参照，供实验室页展示。"""
    refs = [
        {"name": "琥珀金", "l": 72.0, "a": 8.0, "b": 48.0},
        {"name": "紫罗兰", "l": 38.0, "a": 32.0, "b": -28.0},
        {"name": "墨黑", "l": 18.0, "a": 0.5, "b": -1.0},
        {"name": "品红", "l": 48.0, "a": 58.0, "b": 12.0},
    ]
    return {"references": refs}