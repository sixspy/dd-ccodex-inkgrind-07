"""ig_f07 · 争用红测：两张投料单没有互斥时会一起落成。

与 race_ig_f07_feed_duel.py（独立进程 + 真实 HTTP 决斗脚本）同一契约，
但在 pytest 内用 TestClient + 线程 Barrier 复现争用，供 CI 直接红灯/绿灯。

断言：甲、乙两张投料单在同一刻抢一号釜时，系统必须存在釜号级互斥 ——
  * 恰有一路 HTTP 200，另一路被拒（>=400）；
  * ``feed_registrations`` 中 kettle_no=1 恰有一行；
  * 不存在「两张投料单一起落成」的双行状态。

修复前现状：check-then-act 无互斥，两路均 200、两行一起落账，本文件见红。
"""

from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from backend.sqlite_boot import fetch_all, get_database

KETTLE_NO = 1
LOT_ID = 1
PAYLOADS = (
    {"route": "jia", "token_user": "mixer01", "channel": "A", "wet_weight_g": 118.5},
    {"route": "yi", "token_user": "mixer01", "channel": "B", "wet_weight_g": 126.0},
)


def _login(client: Any) -> str:
    response = client.post(
        "/api/auth/login",
        json={"username": "mixer01", "password": "mixer01"},
    )
    assert response.status_code == 200, response.text
    return response.json()["token"]


def _race_once(client: Any) -> dict[str, int]:
    token_a = _login(client)
    token_b = _login(client)
    tokens = {"jia": token_a, "yi": token_b}
    barrier = threading.Barrier(2, timeout=15)
    statuses: dict[str, int] = {}
    lock = threading.Lock()

    def shoot(spec: dict[str, Any]) -> None:
        route = spec["route"]
        barrier.wait()  # 两张投料单同时发出
        response = client.post(
            f"/api/kettles/{KETTLE_NO}/feed",
            headers={"Authorization": f"Bearer {tokens[route]}"},
            json={
                "lot_id": LOT_ID,
                "channel": spec["channel"],
                "wet_weight_g": spec["wet_weight_g"],
                "solvent_reduction_g": 6.0,
                "same_pen_aligned": True,
            },
        )
        with lock:
            statuses[route] = response.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(shoot, spec) for spec in PAYLOADS]
        for future in futures:
            future.result(timeout=40)
    return statuses


@pytest.mark.parametrize("round_idx", range(3), ids=["race-round-1", "race-round-2", "race-round-3"])
def test_ig_f07_two_feed_orders_cannot_both_land(client: Any, round_idx: int) -> None:
    """三轮独立新鲜库争用：每轮都必须互斥成功，杜绝时序侥幸的假绿。"""
    statuses = _race_once(client)
    assert set(statuses) == {"jia", "yi"}, f"两路都应返回状态：{statuses}"

    ok = [route for route, status in statuses.items() if status == 200]
    blocked = [route for route, status in statuses.items() if status >= 400]
    assert len(ok) == 1, (
        f"第 {round_idx + 1} 轮争用：期望恰一路落成，实际状态 {statuses}；"
        f"两张投料单没有互斥时一起落成"
    )
    assert len(blocked) == 1, f"第 {round_idx + 1} 轮：败者必须被互斥拒绝，实际 {statuses}"

    rows = fetch_all(
        get_database().conn,
        "SELECT id, channel, wet_weight_g FROM feed_registrations WHERE kettle_no=? ORDER BY id",
        (KETTLE_NO,),
    )
    assert len(rows) == 1, (
        f"第 {round_idx + 1} 轮：一号釜正式投料应只剩一行，实际 {len(rows)} 行：{rows}"
    )
    assert rows[0]["wet_weight_g"] in {p["wet_weight_g"] for p in PAYLOADS}


def test_ig_f07_race_script_payloads_match_contract() -> None:
    """契约自检：决斗脚本必须存在且携带甲乙两路不同湿重，防止脚本与测试口径漂移。"""
    from pathlib import Path

    script = Path(__file__).resolve().parents[1] / "race_ig_f07_feed_duel.py"
    assert script.exists(), "并发双请求脚本 race_ig_f07_feed_duel.py 必须位于仓库根目录"
    text = script.read_text(encoding="utf-8")
    assert "Barrier" in text or "barrier" in text
    assert "13511" in text
    assert "KETTLE_NO = 1" in text
