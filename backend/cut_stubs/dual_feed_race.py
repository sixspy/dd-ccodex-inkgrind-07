"""同釜号双路抢投料登记。"""

from __future__ import annotations

from typing import Any


class DualFeedRaceError(RuntimeError):
    pass


def assert_single_channel_feed(kettle: dict[str, Any], channel: str) -> None:
    key = "channel_a_open" if channel.upper() == "A" else "channel_b_open"
    if not kettle.get(key):
        raise DualFeedRaceError(f"釜 {kettle.get('kettle_no')} 的 {channel} 路已被占用，禁止重复登记")


def release_channel(kettle: dict[str, Any], channel: str) -> dict[str, Any]:
    updated = dict(kettle)
    if channel.upper() == "A":
        updated["channel_a_open"] = 1
    else:
        updated["channel_b_open"] = 1
    return updated