"""错调色须整批冲销或影子隔离择一。"""

from __future__ import annotations

from typing import Any, Literal

CorrectionMode = Literal["full_writeoff", "shadow_isolate"]


class TintCorrectionError(RuntimeError):
    pass


def assert_correction_mode_chosen(mode: str | None) -> CorrectionMode:
    if mode not in ("full_writeoff", "shadow_isolate"):
        raise TintCorrectionError("错调色须选择整批冲销或影子隔离之一")
    return mode  # type: ignore[return-value]


def ledger_entry(lot: dict[str, Any], mode: CorrectionMode, reason: str) -> dict[str, Any]:
    return {"lot_code": lot.get("lot_code"), "mode": mode, "reason": reason}