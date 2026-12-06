"""投料湿重与溶剂减重须同笔对齐。"""

from __future__ import annotations

from typing import Any


class SamePenAlignError(RuntimeError):
    pass


def assert_wet_and_solvent_same_pen(wet_weight_g: float, solvent_reduction_g: float, same_pen: bool) -> None:
    if wet_weight_g <= 0:
        raise SamePenAlignError("湿重须大于零")
    if solvent_reduction_g < 0:
        raise SamePenAlignError("溶剂减重不可为负")
    if not same_pen:
        raise SamePenAlignError("投料湿重与溶剂减重须同笔登记")


def feed_tuple(wet: float, solvent: float) -> dict[str, float]:
    return {"wet_weight_g": wet, "solvent_reduction_g": solvent, "net_solids_hint": wet - solvent}