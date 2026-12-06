"""ig_f07 · 甲写法红测：同釜号双路抢投料登记的事务化仲裁。

编号 inkgrind-07，主链路「同釜号双路抢投料登记」。

甲口径（本文件锁定的正确性口径，不得与乙口径混用）：
  甲、乙两路同时往一号釜登记投料，双路登记合成同一笔投料回合，
  归进同一数据库事务仲裁；胜者落且只落一行「正式投料」，
  败者提交失败（HTTP 409），``feed_registrations`` 正式表对败者零改。

修复前的现状（已用 race_ig_f07_feed_duel.py 复现）：
  登记只按 ``channel_a_open / channel_b_open`` 各自判空，
  甲走 A 路、乙走 B 路时两个通道都开着，check-then-act 无釜号级互斥，
  于是第二笔湿重也被分散釜服务记成已入账 —— 本文件必须 pytest 见红。
"""

from __future__ import annotations

import threading
from typing import Any

from backend.sqlite_boot import fetch_all, fetch_one, get_database

KETTLE_NO = 1
LOT_ID = 1
JIA_WET_G = 118.5
YI_WET_G = 126.0
SOLVENT_REDUCTION_G = 6.0


def _safe_json(response: Any) -> Any:
    try:
        return response.json()
    except Exception:  # noqa: BLE001
        return {"text": response.text}


def _login_token(client: Any) -> str:
    response = client.post(
        "/api/auth/login",
        json={"username": "mixer01", "password": "mixer01"},
    )
    assert response.status_code == 200, response.text
    return response.json()["token"]


def _fire_duel(client: Any, token_jia: str, token_yi: str) -> dict[str, dict[str, Any]]:
    """两枚令牌、两个线程、一道 Barrier：把两笔投料压到同一刻发出。"""
    outcomes: dict[str, dict[str, Any]] = {}
    barrier = threading.Barrier(2, timeout=15)

    def fire(route: str, token: str, channel: str, wet_weight_g: float) -> None:
        headers = {"Authorization": f"Bearer {token}"}
        barrier.wait()  # 两路同时越过屏障，最大化争用窗口
        try:
            response = client.post(
                f"/api/kettles/{KETTLE_NO}/feed",
                headers=headers,
                json={
                    "lot_id": LOT_ID,
                    "channel": channel,
                    "wet_weight_g": wet_weight_g,
                    "solvent_reduction_g": SOLVENT_REDUCTION_G,
                    "same_pen_aligned": True,
                },
            )
            outcomes[route] = {"status": response.status_code, "json": _safe_json(response)}
        except Exception as exc:  # noqa: BLE001  线程内异常也要落进结果再断言
            outcomes[route] = {"status": -1, "json": {"error": repr(exc)}}

    thread_jia = threading.Thread(target=fire, args=("jia", token_jia, "A", JIA_WET_G), name="ig-f07-jia")
    thread_yi = threading.Thread(target=fire, args=("yi", token_yi, "B", YI_WET_G), name="ig-f07-yi")
    thread_jia.start()
    thread_yi.start()
    thread_jia.join(timeout=30)
    thread_yi.join(timeout=30)
    assert not thread_jia.is_alive() and not thread_yi.is_alive(), "决斗线程超时未结束"
    assert set(outcomes) == {"jia", "yi"}, f"两路都必须返回结果：{outcomes}"
    return outcomes


def test_jia_concurrent_duel_one_official_row_and_loser_commit_fails(client: Any) -> None:
    """甲口径核心：并发双路 → 一行正式投料、一路 200、一路 409、败者湿重不入正式账。"""
    token_jia = _login_token(client)
    token_yi = _login_token(client)

    # 鉴权会话服务：两张令牌各自有效（互斥必须挂在釜号/事务上，不能挂在令牌上）
    me_jia = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_jia}"})
    me_yi = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_yi}"})
    assert me_jia.status_code == 200, me_jia.text
    assert me_yi.status_code == 200, me_yi.text

    outcomes = _fire_duel(client, token_jia, token_yi)
    statuses = {route: outcome["status"] for route, outcome in outcomes.items()}
    winners = [route for route, status in statuses.items() if status == 200]
    rejected = [route for route, status in statuses.items() if status >= 400]

    assert len(winners) == 1, (
        f"甲写法要求恰好一路提交成功，实际状态 {statuses}；"
        f"若两路都 200，说明釜号级互斥缺失，第二笔湿重被记成已入账"
    )
    assert len(rejected) == 1, f"败者必须提交失败（409/4xx），实际状态 {statuses}"
    loser_route = rejected[0]
    loser_wet = JIA_WET_G if loser_route == "jia" else YI_WET_G
    winner_route = winners[0]

    winner_body = outcomes[winner_route]["json"]
    assert winner_body.get("status") == "recorded", winner_body

    db = get_database()
    official_rows = fetch_all(
        db.conn,
        "SELECT * FROM feed_registrations WHERE kettle_no=? ORDER BY id",
        (KETTLE_NO,),
    )
    assert len(official_rows) == 1, (
        f"一号釜正式投料必须只留一行，实际 {len(official_rows)} 行："
        f"{[(r['id'], r['channel'], r['wet_weight_g']) for r in official_rows]}"
    )
    assert official_rows[0]["wet_weight_g"] in (JIA_WET_G, YI_WET_G)
    assert official_rows[0]["wet_weight_g"] != loser_wet, (
        f"败者（{loser_route}，{loser_wet}g）的湿重不得进入正式投料表；"
        f"正式行却是 {official_rows[0]['wet_weight_g']}g"
    )

    kettle = fetch_one(db.conn, "SELECT * FROM kettle_units WHERE kettle_no=?", (KETTLE_NO,))
    assert kettle is not None
    assert kettle["occupied_lot_id"] == LOT_ID

    # 登录页两张会话都必须写进 sessions 表（两枚令牌都在，且互不覆盖）
    session_tokens = {row["token"] for row in fetch_all(db.conn, "SELECT token FROM sessions")}
    assert token_jia in session_tokens and token_yi in session_tokens, (
        "甲、乙两张登录会话都应落库"
    )


def test_jia_sequential_second_route_on_same_kettle_is_also_rejected(client: Any, auth_headers: dict[str, str]) -> None:
    """确定性补强：即使不并发，胜方落账后另一通道再来一笔同釜登记也必须被拒。

    这一条不依赖线程调度时序，直接钉死「A/B 通道各自判空」的逻辑漏洞。
    """
    first = client.post(
        f"/api/kettles/{KETTLE_NO}/feed",
        headers=auth_headers,
        json={
            "lot_id": LOT_ID,
            "channel": "A",
            "wet_weight_g": 100.0,
            "solvent_reduction_g": 4.0,
            "same_pen_aligned": True,
        },
    )
    assert first.status_code == 200, first.text

    second = client.post(
        f"/api/kettles/{KETTLE_NO}/feed",
        headers=auth_headers,
        json={
            "lot_id": LOT_ID,
            "channel": "B",
            "wet_weight_g": 200.0,
            "solvent_reduction_g": 8.0,
            "same_pen_aligned": True,
        },
    )
    assert second.status_code >= 400, (
        f"同釜号已有一行正式投料后，第二路（B/200g）必须被互斥拒绝，"
        f"实际 HTTP {second.status_code}：{second.text}"
    )

    official_rows = fetch_all(
        get_database().conn,
        "SELECT * FROM feed_registrations WHERE kettle_no=? ORDER BY id",
        (KETTLE_NO,),
    )
    assert len(official_rows) == 1, f"串行第二路不得新增正式行，实际 {len(official_rows)}"
    assert official_rows[0]["wet_weight_g"] == 100.0


def test_jia_wash_reset_reopens_kettle_for_next_duel_round(client: Any) -> None:
    """清洗合格关闭釜级认领后，同一釜的下一决斗回合仍须一胜一行（认领行 UPSERT 复用）。

    防止修复只覆盖「首次争用」：kettle_feed_claims 以 kettle_no 为主键，
    跨回合必须把 closed 认领行原子重新激活，而不是 INSERT 撞主键导致全员 409。
    """
    token = _login_token(client)
    headers = {"Authorization": f"Bearer {token}"}

    outcomes_round1 = _fire_duel(client, _login_token(client), _login_token(client))
    assert sum(1 for outcome in outcomes_round1.values() if outcome["status"] == 200) == 1
    round1_max = fetch_one(
        get_database().conn,
        "SELECT COALESCE(MAX(id),0) AS m FROM feed_registrations WHERE kettle_no=?",
        (KETTLE_NO,),
    )["m"]

    wash = client.post(
        "/api/wash/complete",
        headers=headers,
        json={"kettle_no": KETTLE_NO, "passed": True},
    )
    assert wash.status_code == 200, wash.text
    kettle_after_wash = fetch_one(
        get_database().conn, "SELECT * FROM kettle_units WHERE kettle_no=?", (KETTLE_NO,)
    )
    assert kettle_after_wash["occupied_lot_id"] is None
    assert kettle_after_wash["channel_a_open"] == 1 and kettle_after_wash["channel_b_open"] == 1
    claim_after_wash = fetch_one(
        get_database().conn, "SELECT * FROM kettle_feed_claims WHERE kettle_no=?", (KETTLE_NO,)
    )
    assert claim_after_wash["status"] == "closed"

    outcomes_round2 = _fire_duel(client, _login_token(client), _login_token(client))
    statuses2 = {route: o["status"] for route, o in outcomes_round2.items()}
    assert sum(1 for status in statuses2.values() if status == 200) == 1, statuses2
    assert sum(1 for status in statuses2.values() if status >= 400) == 1, statuses2

    rows = fetch_all(
        get_database().conn,
        "SELECT id, wet_weight_g FROM feed_registrations WHERE kettle_no=? ORDER BY id",
        (KETTLE_NO,),
    )
    # 投料台账按回合追加：两个决斗回合各留一行正式投料；第二回合胜者是新行。
    assert len(rows) == 2, rows
    assert max(row["id"] for row in rows) > round1_max

    claim_now = fetch_one(
        get_database().conn, "SELECT * FROM kettle_feed_claims WHERE kettle_no=?", (KETTLE_NO,)
    )
    assert claim_now["status"] == "active"
    assert claim_now["winner_feed_id"] > round1_max

    shadow_count = fetch_one(
        get_database().conn,
        "SELECT COUNT(*) AS c FROM feed_shadow_placeholders WHERE kettle_no=?",
        (KETTLE_NO,),
    )
    assert shadow_count["c"] == 2, "每个决斗回合的败者各留一条影子占位"
