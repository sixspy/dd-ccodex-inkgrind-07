"""粘度计未通禁用目测顶替。"""

from __future__ import annotations

from typing import Any


class ViscometerEyeBanError(RuntimeError):
    pass


def assert_no_eye_substitute_when_offline(instrument_online: bool, eye_substitute: bool) -> None:
    if not instrument_online and eye_substitute:
        raise ViscometerEyeBanError("粘度计离线，禁止用目测读数顶替")


def normalize_reading(reading_cp: float, instrument_online: bool) -> dict[str, Any]:
    return {
        "reading_cp": reading_cp,
        "instrument_online": instrument_online,
        "trusted": instrument_online,
    }