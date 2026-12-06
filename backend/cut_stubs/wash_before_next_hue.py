"""清洗未完成禁开下一色相。"""

from __future__ import annotations

from typing import Any


class WashGateError(RuntimeError):
    pass


def assert_wash_before_hue_switch(kettle: dict[str, Any], next_hue: str) -> None:
    if not kettle.get("wash_complete"):
        raise WashGateError("清洗未完成，禁止切换下一色相")
    last = kettle.get("last_wash_hue")
    if last and last != next_hue and not kettle.get("wash_complete"):
        raise WashGateError(f"上一色相 {last} 清洗未完成")


def wash_complete_payload(kettle_no: int, hue: str) -> dict[str, Any]:
    return {"kettle_no": kettle_no, "target_hue": hue, "wash_complete": True}