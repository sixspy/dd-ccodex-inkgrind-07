"""双路抢研磨釜占用。"""

from __future__ import annotations

from typing import Any


class KettleClaimError(RuntimeError):
    pass


def assert_kettle_not_double_claimed(kettle: dict[str, Any], requesting_lot_id: int) -> None:
    occ = kettle.get("occupied_lot_id")
    if occ is not None and occ != requesting_lot_id:
        raise KettleClaimError(f"釜 {kettle.get('kettle_no')} 已被批次 {occ} 占用")


def claim_kettle(kettle: dict[str, Any], lot_id: int) -> dict[str, Any]:
    updated = dict(kettle)
    updated["occupied_lot_id"] = lot_id
    return updated