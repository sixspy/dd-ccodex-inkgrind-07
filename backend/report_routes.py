"""报表与指标路由。"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from backend.auth_session import require_user
from backend.ink_metrics import summarize_board
from backend.sqlite_boot import get_database, Database

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/summary")
def report_summary(
    user: dict[str, Any] = Depends(require_user),
    db: Database = Depends(get_database),
) -> dict[str, Any]:
    return summarize_board(db)