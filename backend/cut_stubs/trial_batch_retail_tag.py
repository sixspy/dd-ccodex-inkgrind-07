"""试磨批次被调度标成可售色号。"""

from __future__ import annotations

from typing import Any


class TrialRetailError(RuntimeError):
    pass


def assert_trial_not_marked_retail(lot: dict[str, Any], mark_retail: bool) -> None:
    if lot.get("trial_batch") and mark_retail:
        raise TrialRetailError("试磨批次不得标成可售色号")


def dispatch_label(lot: dict[str, Any]) -> str:
    if lot.get("trial_batch"):
        return "试磨·仅内部"
    if lot.get("sale_color_code"):
        return f"可售 {lot['sale_color_code']}"
    return "未赋色号"