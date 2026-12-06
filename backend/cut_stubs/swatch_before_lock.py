"""色样未比对禁写配方锁定。"""

from __future__ import annotations

from typing import Any


class SwatchLockGateError(RuntimeError):
    pass


def assert_swatch_before_formula_lock(lot: dict[str, Any], swatch: dict[str, Any] | None) -> None:
    if lot.get("formula_locked"):
        return
    if not swatch or not swatch.get("approved") and not swatch.get("compared_at"):
        raise SwatchLockGateError("色样尚未比对通过，禁止写入配方锁定")
    if swatch.get("delta_e") is not None and swatch["delta_e"] > 1.2:
        raise SwatchLockGateError("色样 ΔE 超差，禁止锁定配方")


def swatch_delta_e(measured: tuple[float, float, float], target: tuple[float, float, float]) -> float:
    ml, ma, mb = measured
    tl, ta, tb = target
    return ((ml - tl) ** 2 + (ma - ta) ** 2 + (mb - tb) ** 2) ** 0.5