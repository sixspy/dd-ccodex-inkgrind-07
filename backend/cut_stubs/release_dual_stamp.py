"""出料缺细度加粘度双戳。"""

from __future__ import annotations

from typing import Any


class DualStampError(RuntimeError):
    pass


def assert_dual_stamp_on_release(lot: dict[str, Any]) -> None:
    if not (lot.get("fineness_pass") and lot.get("viscosity_pass")):
        raise DualStampError("出料须同时加盖细度戳与粘度戳")
    if not lot.get("release_stamped"):
        raise DualStampError("出料双戳未落账，禁止流转")


def stamp_payload(lot_id: int) -> dict[str, Any]:
    return {"lot_id": lot_id, "fineness": True, "viscosity": True, "stamped": True}