"""批结档后禁手改色相点。"""

from __future__ import annotations

from typing import Any


class ArchivedHueError(RuntimeError):
    pass


def assert_hue_editable_when_open(lot: dict[str, Any]) -> None:
    if lot.get("batch_archived"):
        raise ArchivedHueError("批已结档，禁止手改色相点")


def archive_snapshot(lot: dict[str, Any]) -> dict[str, Any]:
    return {
        "lot_code": lot.get("lot_code"),
        "hue_l": lot.get("hue_l"),
        "hue_a": lot.get("hue_a"),
        "hue_b": lot.get("hue_b"),
        "archived_at": lot.get("updated_at"),
    }