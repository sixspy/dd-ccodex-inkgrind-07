"""色浆桶号绑错基墨致错源。"""

from __future__ import annotations

from typing import Any


class BarrelSourceError(RuntimeError):
    pass


def assert_barrel_base_ink_matches(expected_base: str, bound_base: str, barrel_no: str) -> None:
    if expected_base != bound_base:
        raise BarrelSourceError(f"桶 {barrel_no} 绑定基墨 {bound_base} 与配方源 {expected_base} 不一致")


def binding_record(barrel_no: str, base_ink_code: str, lot_id: int) -> dict[str, Any]:
    return {"barrel_no": barrel_no, "base_ink_code": base_ink_code, "lot_id": lot_id}