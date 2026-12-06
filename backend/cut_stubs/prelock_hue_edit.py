"""锁定未生效前色相栏禁手改。"""

from __future__ import annotations

from typing import Any


class PrelockHueError(RuntimeError):
    pass


def assert_hue_locked_when_formula_pending(lot: dict[str, Any], editing: bool) -> None:
    if not editing:
        return
    if lot.get("formula_locked") and not lot.get("lock_effective_at"):
        raise PrelockHueError("配方锁定未生效，禁止改色相栏")


def lock_effective(lot: dict[str, Any], effective_at: str) -> dict[str, Any]:
    merged = dict(lot)
    merged["lock_effective_at"] = effective_at
    return merged