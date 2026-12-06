"""分散釜未对中禁记投料湿重。"""

from __future__ import annotations

from typing import Any


class KettleAlignError(RuntimeError):
    pass


def assert_kettle_aligned_for_feed(kettle: dict[str, Any]) -> None:
    if not kettle.get("aligned"):
        raise KettleAlignError(f"分散釜 {kettle.get('kettle_no')} 未对中，禁止登记投料湿重")


def alignment_checklist(kettle: dict[str, Any]) -> list[dict[str, str]]:
    return [
        {"item": "釜体水平", "ok": "yes" if kettle.get("aligned") else "no"},
        {"item": "搅拌桨间隙", "ok": "yes" if kettle.get("aligned") else "pending"},
        {"item": "溶剂阀反馈", "ok": "yes" if kettle.get("solvent_valve_ok") else "no"},
    ]