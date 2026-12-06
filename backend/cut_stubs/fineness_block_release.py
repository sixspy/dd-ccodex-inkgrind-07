"""细度未达标禁放研磨出料。"""

from __future__ import annotations

from typing import Any


class FinenessGateError(RuntimeError):
    pass


def assert_fineness_before_release(lot: dict[str, Any], target_column: str) -> None:
    """离开研磨列进入后续栏前须细度合格。"""
    if target_column in ("研磨中",):
        return
    if lot.get("board_column") != "研磨中":
        return
    if not lot.get("fineness_pass"):
        heg = lot.get("fineness_hegman")
        raise FinenessGateError(
            f"批次 {lot.get('lot_code')} 细度未达标（当前 Hegman {heg}），禁止放研磨出料"
        )


def evaluate_fineness_reading(hegman: float, min_required: float = 7.0) -> dict[str, Any]:
    passed = hegman >= min_required
    return {
        "hegman": hegman,
        "min_required": min_required,
        "pass": passed,
        "message": "细度达标" if passed else "细度未达标，继续研磨",
    }