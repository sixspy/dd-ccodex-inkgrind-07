"""溶剂阀反馈断禁开研磨计时。"""

from __future__ import annotations

from typing import Any


class SolventValveTimerError(RuntimeError):
    pass


def assert_valve_before_grind_timer(kettle: dict[str, Any]) -> None:
    if not kettle.get("solvent_valve_ok"):
        raise SolventValveTimerError("溶剂阀反馈中断，禁止开启研磨计时")


def timer_eligible(lot: dict[str, Any], kettle: dict[str, Any]) -> bool:
    return bool(kettle.get("solvent_valve_ok")) and lot.get("board_column") == "研磨中"