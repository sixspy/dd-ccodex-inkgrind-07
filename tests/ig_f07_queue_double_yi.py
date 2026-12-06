"""ig_f07 · 乙口径红测：影子占位隔离 + 研磨看板投料条 + 调度队列。

编号 inkgrind-07，主链路「同釜号双路抢投料登记」。

乙口径（本文件锁定的正确性口径，不得与甲口径混用）：
  败者登记只进「影子占位簿」，胜者原子升正后才有正式投料一行；
  影子占位永远不能直接当正式投料展示或排产。

本文件分三层各自断言，防止「单点救齐三红」的假绿：
  1. 分散釜服务的登记条（GET /api/kettles/1）只显示一行正式投料；
  2. 研磨看板服务的批次「最近投料」（/api/board、/api/lots/{id}）
     不得出现甲、乙并列两行，影子行只能出现在独立的 shadow 投影里；
  3. 调度队列服务按批次/调度槽一票一项，双行（甚至直接塞入的重复正式行）
     都不得把同一批次带成两条队列项。
  另核对色样实验室不会被投料误开（批次仍在研磨中、无色样记录）。

修复前现状：两路 200、feed_registrations 两行，看板最近投料并列两行，
本文件必须 pytest 见红。
"""

from __future__ import annotations

import threading
from typing import Any

from backend.sqlite_boot import fetch_all, fetch_one, get_database

KETTLE_NO = 1
LOT_ID = 1
SCHEDULABLE_LOT_ID = 4  # 种子批次 IG-2400-Z「墨黑」，位于可调度栏且调度槽 schedulable=1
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
    outcomes: dict[str, dict[str, Any]] = {}
    barrier = threading.Barrier(2, timeout=15)

    def fire(route: str, token: str, channel: str, wet_weight_g: float) -> None:
        headers = {"Authorization": f"Bearer {token}"}
        barrier.wait()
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
        except Exception as exc:  # noqa: BLE001
            outcomes[route] = {"status": -1, "json": {"error": repr(exc)}}

    threads = [
        threading.Thread(target=fire, args=("jia", token_jia, "A", JIA_WET_G), name="ig-f07-jia"),
        threading.Thread(target=fire, args=("yi", token_yi, "B", YI_WET_G), name="ig-f07-yi"),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert all(not thread.is_alive() for thread in threads), "决斗线程超时"
    return outcomes


def _find_board_card(board: dict[str, Any], lot_id: int) -> dict[str, Any] | None:
    for column in board.get("columns", []):
        for card in column.get("cards", []):
            if card.get("id") == lot_id:
                return card
    return None


def test_yi_kanban_and_kettle_strips_show_one_official_row(client: Any) -> None:
    """乙口径投影：釜登记条 + 看板最近投料都只有一行正式条；影子行独立隔离。"""
    token_jia = _login_token(client)
    token_yi = _login_token(client)
    outcomes = _fire_duel(client, token_jia, token_yi)
    statuses = {route: o["status"] for route, o in outcomes.items()}
    assert sorted(statuses.values()) == [200, 409] or (
        sum(1 for s in statuses.values() if s == 200) == 1
        and all(s >= 400 for s in statuses.values() if s != 200)
    ), f"决斗应一胜一败，实际 {statuses}"
    loser_route = "jia" if statuses["jia"] >= 400 else "yi"
    loser_wet = JIA_WET_G if loser_route == "jia" else YI_WET_G

    # 页1：分散釜服务的登记条
    kettle_resp = client.get(f"/api/kettles/{KETTLE_NO}", headers={"Authorization": f"Bearer {token_jia}"})
    assert kettle_resp.status_code == 200, kettle_resp.text
    kettle_detail = kettle_resp.json()
    kettle_feeds = kettle_detail.get("recent_feeds", [])
    assert len(kettle_feeds) == 1, (
        f"分散釜一号釜登记条必须只有一行正式投料，实际 {len(kettle_feeds)}：{kettle_feeds}"
    )
    assert kettle_feeds[0]["wet_weight_g"] in (JIA_WET_G, YI_WET_G)
    assert kettle_feeds[0]["wet_weight_g"] != loser_wet

    # 页2：研磨看板服务的最近投料条（/api/board 卡片投影）
    board_resp = client.get("/api/board", headers={"Authorization": f"Bearer {token_jia}"})
    assert board_resp.status_code == 200, board_resp.text
    card = _find_board_card(board_resp.json(), LOT_ID)
    assert card is not None, "看板应存在 lot_id=1 的卡片（IG-2401-A）"
    board_feeds = card.get("recent_feeds", [])
    assert len(board_feeds) == 1, (
        f"研磨看板「最近投料」不得出现甲乙并列两行，实际 {len(board_feeds)} 行："
        f"{[(f.get('id'), f.get('channel'), f.get('wet_weight_g')) for f in board_feeds]}"
    )
    assert len({f["id"] for f in board_feeds}) == 1
    board_weights = {f["wet_weight_g"] for f in board_feeds}
    assert board_weights == {kettle_feeds[0]["wet_weight_g"]}

    # /api/lots/{id} 抽屉详情同一口径
    lot_resp = client.get(f"/api/lots/{LOT_ID}", headers={"Authorization": f"Bearer {token_jia}"})
    assert lot_resp.status_code == 200, lot_resp.text
    lot_feeds = lot_resp.json().get("recent_feeds", [])
    assert len(lot_feeds) == 1, f"批次抽屉最近投料应为一行，实际 {len(lot_feeds)}"

    # 乙写法影子占位：败者那笔必须进影子簿，且只能出现在独立投影键里
    kettle_shadow = kettle_detail.get("shadow_placeholders") or []
    board_shadow = card.get("recent_shadow_feeds") or []
    assert len(kettle_shadow) == 1, f"败者登记应只进影子占位簿一行，实际 {kettle_shadow}"
    assert kettle_shadow[0]["wet_weight_g"] == loser_wet
    assert str(kettle_shadow[0].get("status", "")).startswith("shadow")
    assert len(board_shadow) == 1 and board_shadow[0]["wet_weight_g"] == loser_wet
    # 两张表各自自增 id，不能直接比裸 id；用 (id, 湿重, 通道) 复合身份确认
    # 影子行从未被并入任何正式条目，且正式条目中没有败者湿重。
    official_identities = {
        (f["id"], f["wet_weight_g"], f["channel"])
        for f in kettle_feeds + board_feeds + lot_feeds
    }
    shadow_identities = {
        (f["id"], f["wet_weight_g"], f["channel"])
        for f in kettle_shadow + board_shadow
    }
    assert official_identities.isdisjoint(shadow_identities), "影子占位不得混入正式投料条目"
    official_weights = {f["wet_weight_g"] for f in kettle_feeds + board_feeds + lot_feeds}
    assert loser_wet not in official_weights

    # 页4：色样实验室不得被投料误开 —— 批次仍在研磨中、无色样比对记录
    lot_detail = lot_resp.json()
    assert lot_detail["board_column"] == "研磨中", lot_detail["board_column"]
    assert lot_detail.get("swatch") is None
    swatch_count = fetch_one(
        get_database().conn,
        "SELECT COUNT(*) AS c FROM swatch_board WHERE lot_id=?",
        (LOT_ID,),
    )
    assert swatch_count and swatch_count["c"] == 0

    # 页3：调度队列不得被双行投料带跑（lot 1 尚在研磨中，本就不该入队；且队列一票一项）
    queue_resp = client.get("/api/dispatch/queue", headers={"Authorization": f"Bearer {token_jia}"})
    assert queue_resp.status_code == 200, queue_resp.text
    queue = queue_resp.json().get("queue", [])
    lot1_items = [item for item in queue if item.get("lot_id") == LOT_ID]
    assert lot1_items == [], f"研磨中批次不得因双行投料被排产：{lot1_items}"
    lot_ids = [item["lot_id"] for item in queue]
    assert len(lot_ids) == len(set(lot_ids)), f"调度队列出现重复批次项：{lot_ids}"


def test_yi_dispatch_queue_not_multiplied_by_duplicate_feed_rows(client: Any, auth_headers: dict[str, str]) -> None:
    """队列层独立防护：即便库里被直接塞入同批次两行正式投料 + 影子行，队列仍一票一项。

    这一条不依赖投料写路径的互斥修复，专门钉死调度队列服务本身不得 JOIN
    投料表导致双行排产；并要求队列项携带正式投料计数作为可观测投影。
    """
    db = get_database()
    now = "2026-12-06T09:00:00+00:00"
    for channel, wet in (("A", 500.0), ("B", 520.0)):
        db.conn.execute(
            """
            INSERT INTO feed_registrations(
                kettle_no,lot_id,channel,wet_weight_g,solvent_reduction_g,recorded_at,same_pen_aligned
            ) VALUES(?,?,?,?,?,?,?)
            """,
            (KETTLE_NO, SCHEDULABLE_LOT_ID, channel, wet, 10.0, now, 1),
        )
    # 影子表若已由乙口径修复建立，则补一行影子；未建立时跳过（主断言不依赖它）
    has_shadow = fetch_one(
        db.conn,
        "SELECT 1 AS x FROM sqlite_master WHERE type='table' AND name='feed_shadow_placeholders'",
    )
    if has_shadow:
        db.conn.execute(
            """
            INSERT INTO feed_shadow_placeholders(
                kettle_no,lot_id,channel,route,wet_weight_g,solvent_reduction_g,same_pen_aligned,
                status,contest_token,created_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?)
            """,
            (KETTLE_NO, SCHEDULABLE_LOT_ID, "C", "yi", 530.0, 11.0, 1, "shadow", "fixture", now),
        )
    db.conn.commit()

    response = client.get("/api/dispatch/queue", headers=auth_headers)
    assert response.status_code == 200, response.text
    queue = response.json().get("queue", [])
    lot4_items = [item for item in queue if item.get("lot_id") == SCHEDULABLE_LOT_ID]
    assert len(lot4_items) == 1, f"同批次两行投料不得把队列带成两项：{lot4_items}"
    assert lot4_items[0]["lot_code"] == "IG-2400-Z"
    # 队列只把正式投料行数当作元数据投影，绝不据此复制调度项
    assert lot4_items[0].get("official_feed_count") == 2, lot4_items[0]
    assert all(item.get("lot_id") != LOT_ID for item in queue)
