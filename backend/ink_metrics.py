"""研磨台指标聚合（供看板侧栏与报表页）。"""

from __future__ import annotations

from typing import Any

from backend.sqlite_boot import BOARD_COLUMNS, Database, fetch_all, fetch_one


def column_counts(db: Database) -> list[dict[str, Any]]:
    rows = fetch_all(
        db.conn,
        "SELECT board_column AS name, COUNT(*) AS count FROM ink_lots GROUP BY board_column",
    )
    known = {r["name"]: r["count"] for r in rows}
    return [{"name": c, "count": known.get(c, 0)} for c in BOARD_COLUMNS]


def kettle_utilization(db: Database) -> list[dict[str, Any]]:
    kettles = fetch_all(db.conn, "SELECT * FROM kettle_units ORDER BY kettle_no")
    result = []
    for k in kettles:
        feeds = fetch_one(
            db.conn,
            "SELECT COUNT(*) AS c FROM feed_registrations WHERE kettle_no=?",
            (k["kettle_no"],),
        )
        result.append(
            {
                "kettle_no": k["kettle_no"],
                "label": k["label"],
                "occupied": k["occupied_lot_id"] is not None,
                "feed_count": feeds["c"] if feeds else 0,
                "wash_ready": bool(k["wash_complete"]),
            }
        )
    return result


def quality_snapshot(db: Database) -> dict[str, Any]:
    fineness_pending = fetch_one(
        db.conn,
        "SELECT COUNT(*) AS c FROM ink_lots WHERE fineness_pass=0 AND board_column='研磨中'",
    )
    swatch_pending = fetch_one(
        db.conn,
        "SELECT COUNT(*) AS c FROM ink_lots WHERE board_column='待色样比对'",
    )
    dispatch_ready = fetch_one(
        db.conn,
        "SELECT COUNT(*) AS c FROM ink_lots WHERE board_column='可调度'",
    )
    return {
        "fineness_pending": fineness_pending["c"] if fineness_pending else 0,
        "swatch_pending": swatch_pending["c"] if swatch_pending else 0,
        "dispatch_ready": dispatch_ready["c"] if dispatch_ready else 0,
    }


def lot_timeline(db: Database, lot_id: int) -> list[dict[str, Any]]:
    return fetch_all(
        db.conn,
        "SELECT * FROM board_audit WHERE lot_id=? ORDER BY created_at",
        (lot_id,),
    )


def summarize_board(db: Database) -> dict[str, Any]:
    return {
        "columns": column_counts(db),
        "kettles": kettle_utilization(db),
        "quality": quality_snapshot(db),
    }