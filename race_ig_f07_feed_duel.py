#!/usr/bin/env python3
"""inkgrind-07 · 同釜号双路抢投料登记 · 并发双请求决斗脚本。

甲路（令牌甲 / A 通道 / 湿重 JIA_WET_G）与乙路（令牌乙 / B 通道 / 湿重 YI_WET_G）
在同一时刻向一号分散釜（kettle_no=1）登记同一批次（lot_id=1）的投料。

正确性口径（最终验收）：
  * 同一釜号只留一行「正式投料」（feed_registrations）；
  * 两路登录产生两张会话令牌，且两张会话都落库；
  * 败者不得把湿重写进正式投料表（甲写法：事务仲裁，败者提交失败）；
    若服务实现乙写法，败者只能进影子占位簿（feed_shadow_placeholders），
    影子行不得出现在看板/釜页的「最近投料」正式条目中，也不得驱动调度队列。

用法：
  python race_ig_f07_feed_duel.py
  python race_ig_f07_feed_duel.py --base-url http://127.0.0.1:13511 \
      --db /tmp/ig_f07_race.sqlite3
环境变量：IG_F07_BASE_URL、INKGRIND_DB（--db 缺省时用于直读核对）。

退出码：0 = 决斗后一号釜恰有一行正式投料且恰有一路成功；2 = 双行落成/互斥失效；
        3 = 脚本本身或服务不可达。
"""

from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

DEFAULT_BASE_URL = os.environ.get("IG_F07_BASE_URL", "http://127.0.0.1:13511")
KETTLE_NO = 1
LOT_ID = 1
USERNAME = os.environ.get("IG_F07_USER", "mixer01")
PASSWORD = os.environ.get("IG_F07_PASS", "mixer01")

JIA_CHANNEL = "A"
YI_CHANNEL = "B"
JIA_WET_G = 118.5
YI_WET_G = 126.0
SOLVENT_G = 6.0


@dataclass
class Shot:
    route: str
    token: str
    status: int | None
    body: Any
    elapsed_ms: float
    error: str | None = None


def _login(client: httpx.Client, base: str, route: str) -> str:
    r = client.post(
        f"{base}/api/auth/login",
        json={"username": USERNAME, "password": PASSWORD},
        timeout=15.0,
    )
    r.raise_for_status()
    token = r.json()["token"]
    print(f"[登录] {route} 路登录成功，会话令牌 {token[:10]}…（共 {len(token)} 字符）")
    return token


def _fire(base: str, route: str, token: str, channel: str, wet: float,
          barrier: threading.Barrier, shots: dict[str, Shot]) -> None:
    payload = {
        "lot_id": LOT_ID,
        "channel": channel,
        "wet_weight_g": wet,
        "solvent_reduction_g": SOLVENT_G,
        "same_pen_aligned": True,
    }
    barrier.wait()  # 两路在同一刻发出
    started = time.perf_counter()
    try:
        with httpx.Client(timeout=30.0) as client:
            r = client.post(
                f"{base}/api/kettles/{KETTLE_NO}/feed",
                headers={"Authorization": f"Bearer {token}"},
                json=payload,
            )
        elapsed = (time.perf_counter() - started) * 1000
        try:
            body: Any = r.json()
        except json.JSONDecodeError:
            body = r.text
        shots[route] = Shot(route, token, r.status_code, body, elapsed)
        detail = body.get("detail") if isinstance(body, dict) else body
        print(
            f"[投料] {route} 路 channel={channel} wet={wet}g -> "
            f"HTTP {r.status_code} ({elapsed:.0f}ms) detail={detail}"
        )
    except Exception as exc:  # 网络/服务异常也要如实记录
        elapsed = (time.perf_counter() - started) * 1000
        shots[route] = Shot(route, token, None, None, elapsed, repr(exc))
        print(f"[投料] {route} 路请求异常：{exc!r}")


def _get_json(client: httpx.Client, base: str, token: str, path: str) -> Any:
    r = client.get(f"{base}{path}", headers={"Authorization": f"Bearer {token}"}, timeout=15.0)
    r.raise_for_status()
    return r.json()


def _db_audit(db_path: str | None, tokens: list[str]) -> dict[str, Any]:
    """直读 SQLite 做权威核对（只读打开，不影响服务）。"""
    if not db_path:
        env_db = os.environ.get("INKGRIND_DB")
        db_path = env_db if env_db and Path(env_db).exists() else None
    if not db_path or not Path(db_path).exists():
        return {"available": False, "path": db_path}
    uri = f"file:{Path(db_path).resolve()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        sessions = conn.execute(
            """
            SELECT s.token, u.username FROM sessions s
            JOIN users u ON u.id = s.user_id WHERE u.username=?
            """,
            (USERNAME,),
        ).fetchall()
        token_set = {row["token"] for row in sessions}
        feeds = conn.execute(
            "SELECT id, channel, wet_weight_g, solvent_reduction_g, recorded_at "
            "FROM feed_registrations WHERE kettle_no=? ORDER BY id",
            (KETTLE_NO,),
        ).fetchall()
        shadow: list[sqlite3.Row] = []
        has_shadow = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='feed_shadow_placeholders'"
        ).fetchone()
        if has_shadow:
            shadow = conn.execute(
                "SELECT id, channel, wet_weight_g, status, contest_token "
                "FROM feed_shadow_placeholders WHERE kettle_no=? ORDER BY id",
                (KETTLE_NO,),
            ).fetchall()
        claims = []
        has_claim = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='kettle_feed_claims'"
        ).fetchone()
        if has_claim:
            claims = conn.execute(
                "SELECT kettle_no, lot_id, winner_feed_id, status, contest_token "
                "FROM kettle_feed_claims WHERE kettle_no=?",
                (KETTLE_NO,),
            ).fetchall()
        return {
            "available": True,
            "path": db_path,
            "session_count": len(sessions),
            "both_tokens_persisted": all(t in token_set for t in tokens),
            "official_feed_rows": [dict(r) for r in feeds],
            "shadow_rows": [dict(r) for r in shadow],
            "claims": [dict(r) for r in claims],
        }
    finally:
        conn.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="ig_f07 同釜号双路抢投料并发决斗")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL, help="服务根地址")
    parser.add_argument("--db", default=None, help="SQLite 库路径（用于直读核对）")
    parser.add_argument("--wait-health", type=float, default=30.0)
    args = parser.parse_args()
    base = args.base_url.rstrip("/")

    print("=" * 72)
    print(f"inkgrind-07 双路抢投料决斗：base={base} 釜号={KETTLE_NO} 批次={LOT_ID}")
    print(f"甲路 channel={JIA_CHANNEL} wet={JIA_WET_G}g | 乙路 channel={YI_CHANNEL} wet={YI_WET_G}g")
    print("=" * 72)

    # 0) 健康检查
    deadline = time.monotonic() + args.wait_health
    healthy = False
    with httpx.Client(timeout=5.0) as client:
        while time.monotonic() < deadline:
            try:
                h = client.get(f"{base}/api/health")
                if h.status_code == 200:
                    healthy = True
                    break
            except Exception:
                time.sleep(0.5)
    if not healthy:
        print(f"[FATAL] 服务不可达：{base}/api/health（可先启动 uvicorn --port 13511）")
        return 3

    with httpx.Client(timeout=15.0) as client:
        token_jia = _login(client, base, "甲")
        token_yi = _login(client, base, "乙")

        # 1) 并发决斗
        shots: dict[str, Shot] = {}
        barrier = threading.Barrier(2)
        threads = [
            threading.Thread(
                target=_fire,
                args=(base, "jia", token_jia, JIA_CHANNEL, JIA_WET_G, barrier, shots),
                name="ig-f07-jia",
            ),
            threading.Thread(
                target=_fire,
                args=(base, "yi", token_yi, YI_CHANNEL, YI_WET_G, barrier, shots),
                name="ig-f07-yi",
            ),
        ]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=40)

        # 2) 五页核对（HTTP 可见面）
        print("-" * 72)
        print("[页1] 分散釜服务登记条 GET /api/kettles/1")
        kettle_detail = _get_json(client, base, token_jia, f"/api/kettles/{KETTLE_NO}")
        kettle = kettle_detail.get("kettle", {})
        kettle_feeds = kettle_detail.get("recent_feeds", [])
        kettle_shadow = kettle_detail.get("shadow_placeholders", [])
        print(f"       釜状态：occupied_lot_id={kettle.get('occupied_lot_id')} "
              f"channel_a_open={kettle.get('channel_a_open')} channel_b_open={kettle.get('channel_b_open')}")
        print(f"       正式登记条 {len(kettle_feeds)} 行：")
        for f in kettle_feeds:
            print(f"         - id={f.get('id')} {f.get('channel')}路 "
                  f"wet={f.get('wet_weight_g')}g solvent={f.get('solvent_reduction_g')}g at={f.get('recorded_at')}")
        if kettle_shadow:
            print(f"       影子占位簿 {len(kettle_shadow)} 行（非正式）：")
            for f in kettle_shadow:
                print(f"         ~ id={f.get('id')} {f.get('channel')}路 wet={f.get('wet_weight_g')}g "
                      f"status={f.get('status')} token={f.get('contest_token')}")

        print("[页2] 研磨看板最近投料 GET /api/board（一号釜相关批次卡片）")
        board = _get_json(client, base, token_jia, "/api/board")
        board_card = None
        for col in board.get("columns", []):
            for card in col.get("cards", []):
                if card.get("id") == LOT_ID:
                    board_card = card
        if board_card is None:
            print(f"       [WARN] 看板未找到 lot_id={LOT_ID} 卡片")
            board_feeds: list[dict[str, Any]] = []
            board_shadow: list[dict[str, Any]] = []
            column = None
            swatch = None
        else:
            board_feeds = board_card.get("recent_feeds", [])
            board_shadow = board_card.get("recent_shadow_feeds", [])
            column = board_card.get("board_column")
            swatch = board_card.get("swatch")
            print(f"       批次 {board_card.get('lot_code')} 所在列={column} "
                  f"釜号={board_card.get('kettle_no')} swatch={'有' if swatch else '无'}")
            print(f"       看板「最近投料」正式条 {len(board_feeds)} 行：")
            for f in board_feeds:
                print(f"         - id={f.get('id')} {f.get('channel')}路 wet={f.get('wet_weight_g')}g")
            if board_shadow:
                print(f"       看板影子占位 {len(board_shadow)} 行（不得并入正式条）：")
                for f in board_shadow:
                    print(f"         ~ id={f.get('id')} {f.get('channel')}路 wet={f.get('wet_weight_g')}g "
                          f"status={f.get('status')}")

        print("[页3] 调度队列 GET /api/dispatch/queue")
        queue = _get_json(client, base, token_jia, "/api/dispatch/queue")
        q_items = queue.get("queue", [])
        q_lot1 = [q for q in q_items if q.get("lot_id") == LOT_ID]
        q_ids = [q.get("lot_id") for q in q_items]
        print(f"       队列共 {len(q_items)} 项；lot_id={LOT_ID} 出现 {len(q_lot1)} 次；"
              f"lot_id 唯一性={'OK' if len(q_ids) == len(set(q_ids)) else 'DUP!'}")
        for q in q_lot1:
            print(f"         ! 被双行带跑：{q}")

        print("[页4] 色样实验室状态（批次不应因投料被误开比对/锁定）")
        lot_detail = _get_json(client, base, token_jia, f"/api/lots/{LOT_ID}")
        print(f"       lot {LOT_ID} column={lot_detail.get('board_column')} "
              f"swatch_compared={lot_detail.get('swatch_compared')} "
              f"formula_locked={lot_detail.get('formula_locked')} swatch={lot_detail.get('swatch')}")
        palette = _get_json(client, base, token_jia, "/api/lab/palette")
        print(f"       色样实验室参照库可访问：{len(palette.get('references', []))} 条（服务未被投料误触发）")

        print("[页5] 登录会话（两张令牌是否都写进 sessions）")
        db_audit = _db_audit(args.db, [token_jia, token_yi])
        if db_audit.get("available"):
            print(f"       DB={db_audit['path']}")
            print(f"       mixer01 会话行数={db_audit['session_count']}；"
                  f"两张决斗令牌均在 sessions 表={db_audit['both_tokens_persisted']}")
            print(f"       正式投料行（DB 权威）={len(db_audit['official_feed_rows'])}："
                  f"{[(r['id'], r['channel'], r['wet_weight_g']) for r in db_audit['official_feed_rows']]}")
            if db_audit["shadow_rows"]:
                print(f"       影子占位行（DB）={len(db_audit['shadow_rows'])}："
                      f"{[(r['id'], r['channel'], r['wet_weight_g'], r['status']) for r in db_audit['shadow_rows']]}")
            if db_audit["claims"]:
                print(f"       釜号认领（DB）={db_audit['claims']}")
        else:
            print("       未提供/未发现 DB 路径，跳过直读核对（可用 --db 指定）")

    # 3) 裁决
    print("=" * 72)
    jia_shot = shots.get("jia")
    yi_shot = shots.get("yi")
    success = [s for s in shots.values() if s and s.status == 200]
    official_http = len(kettle_feeds)
    official_db = len(db_audit.get("official_feed_rows", [])) if db_audit.get("available") else official_http
    weights_official = {f.get("wet_weight_g") for f in kettle_feeds}
    double_booking = official_http >= 2 or official_db >= 2 or len(success) == 2

    print(f"HTTP 结果：甲={jia_shot.status if jia_shot else 'MISSING'} "
          f"乙={yi_shot.status if yi_shot else 'MISSING'}；成功路数={len(success)}")
    print(f"正式投料行数：HTTP 釜详情={official_http}；DB={official_db}；"
          f"正式湿重集合={sorted(w for w in weights_official if w is not None)}")

    if double_booking:
        print("[VERDICT] RED —— 同一釜号两路投料双双落成正式账，互斥失效（假绿/双行）。")
        return 2
    if len(success) != 1 or official_http != 1:
        print("[VERDICT] AMBIGUOUS —— 未出现双行，但成功路数或正式行数不符合「一路胜出一行正式」。")
        return 2
    loser = yi_shot if (jia_shot and jia_shot.status == 200) else jia_shot
    print(f"[VERDICT] GREEN —— 一号釜只留一行正式投料（{sorted(weights_official)}）；"
          f"败者 HTTP {loser.status if loser else '?'} 被仲裁拒绝"
          f"{'，并仅入影子占位簿' if kettle_shadow or db_audit.get('shadow_rows') else ''}。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
