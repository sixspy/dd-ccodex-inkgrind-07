"""SQLite 启动、表结构与种子装载。"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Generator, Iterable

_CONN_LOCK = threading.Lock()
_SCHEMA_VERSION = 5

DEFAULT_DB = os.environ.get(
    "INKGRIND_DB",
    str(Path(__file__).resolve().parents[1] / "data" / "inkgrind.sqlite3"),
)


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def password_digest(plain: str) -> str:
    salt = "inkgrind-mixer-salt-v1"
    return hashlib.sha256(f"{salt}:{plain}".encode()).hexdigest()


DDL_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE IF NOT EXISTS schema_meta (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE,
        password_hash TEXT NOT NULL,
        display_name TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'operator',
        created_at TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS sessions (
        token TEXT PRIMARY KEY,
        user_id INTEGER NOT NULL,
        expires_at TEXT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS ink_lots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lot_code TEXT NOT NULL UNIQUE,
        hue_name TEXT NOT NULL,
        board_column TEXT NOT NULL,
        kettle_no INTEGER,
        trial_batch INTEGER NOT NULL DEFAULT 0,
        sale_color_code TEXT,
        formula_locked INTEGER NOT NULL DEFAULT 0,
        lock_effective_at TEXT,
        fineness_pass INTEGER NOT NULL DEFAULT 0,
        fineness_hegman REAL,
        viscosity_pass INTEGER NOT NULL DEFAULT 0,
        swatch_compared INTEGER NOT NULL DEFAULT 0,
        batch_archived INTEGER NOT NULL DEFAULT 0,
        hue_l REAL,
        hue_a REAL,
        hue_b REAL,
        release_stamped INTEGER NOT NULL DEFAULT 0,
        grind_timer_started INTEGER NOT NULL DEFAULT 0,
        notes TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS kettle_units (
        kettle_no INTEGER PRIMARY KEY,
        label TEXT NOT NULL,
        aligned INTEGER NOT NULL DEFAULT 0,
        occupied_lot_id INTEGER,
        channel_a_open INTEGER NOT NULL DEFAULT 1,
        channel_b_open INTEGER NOT NULL DEFAULT 1,
        solvent_valve_ok INTEGER NOT NULL DEFAULT 1,
        last_wash_hue TEXT,
        wash_complete INTEGER NOT NULL DEFAULT 1
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS feed_registrations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kettle_no INTEGER NOT NULL,
        lot_id INTEGER NOT NULL,
        channel TEXT NOT NULL,
        wet_weight_g REAL NOT NULL,
        solvent_reduction_g REAL NOT NULL,
        recorded_at TEXT NOT NULL,
        same_pen_aligned INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY (lot_id) REFERENCES ink_lots(id)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS kettle_feed_claims (
        kettle_no INTEGER PRIMARY KEY,
        lot_id INTEGER NOT NULL,
        winner_feed_id INTEGER,
        contest_token TEXT NOT NULL,
        route_winner TEXT,
        status TEXT NOT NULL DEFAULT 'active',
        created_at TEXT NOT NULL,
        won_at TEXT NOT NULL,
        closed_at TEXT,
        FOREIGN KEY (lot_id) REFERENCES ink_lots(id),
        FOREIGN KEY (winner_feed_id) REFERENCES feed_registrations(id)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS feed_shadow_placeholders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kettle_no INTEGER NOT NULL,
        lot_id INTEGER NOT NULL,
        channel TEXT NOT NULL,
        route TEXT,
        wet_weight_g REAL NOT NULL,
        solvent_reduction_g REAL NOT NULL,
        same_pen_aligned INTEGER NOT NULL DEFAULT 0,
        contest_token TEXT,
        status TEXT NOT NULL DEFAULT 'shadow',
        promoted_feed_id INTEGER,
        created_at TEXT NOT NULL,
        FOREIGN KEY (lot_id) REFERENCES ink_lots(id)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS swatch_board (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lot_id INTEGER NOT NULL UNIQUE,
        target_l REAL NOT NULL,
        target_a REAL NOT NULL,
        target_b REAL NOT NULL,
        measured_l REAL,
        measured_a REAL,
        measured_b REAL,
        delta_e REAL,
        compared_at TEXT,
        approved INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY (lot_id) REFERENCES ink_lots(id)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS viscosity_readings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lot_id INTEGER NOT NULL,
        reading_cp REAL NOT NULL,
        instrument_online INTEGER NOT NULL DEFAULT 1,
        eye_substitute_flag INTEGER NOT NULL DEFAULT 0,
        operator_note TEXT,
        taken_at TEXT NOT NULL,
        FOREIGN KEY (lot_id) REFERENCES ink_lots(id)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS dispatch_slots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lot_id INTEGER NOT NULL UNIQUE,
        schedulable INTEGER NOT NULL DEFAULT 0,
        marked_retail INTEGER NOT NULL DEFAULT 0,
        priority INTEGER NOT NULL DEFAULT 50,
        window_start TEXT,
        window_end TEXT,
        FOREIGN KEY (lot_id) REFERENCES ink_lots(id)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS wash_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kettle_no INTEGER NOT NULL,
        target_hue TEXT NOT NULL,
        started_at TEXT NOT NULL,
        completed_at TEXT,
        passed INTEGER NOT NULL DEFAULT 0
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS slurry_bindings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        barrel_no TEXT NOT NULL,
        base_ink_code TEXT NOT NULL,
        lot_id INTEGER NOT NULL,
        bound_at TEXT NOT NULL,
        FOREIGN KEY (lot_id) REFERENCES ink_lots(id)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS tint_corrections (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lot_id INTEGER NOT NULL,
        mode TEXT NOT NULL,
        reason TEXT NOT NULL,
        created_at TEXT NOT NULL,
        FOREIGN KEY (lot_id) REFERENCES ink_lots(id)
    );
    """,
    """
    CREATE TABLE IF NOT EXISTS board_audit (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        lot_id INTEGER NOT NULL,
        from_column TEXT,
        to_column TEXT,
        actor TEXT NOT NULL,
        detail TEXT,
        created_at TEXT NOT NULL
    );
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_lots_column ON ink_lots(board_column);
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_feed_kettle ON feed_registrations(kettle_no);
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_shadow_feed_kettle ON feed_shadow_placeholders(kettle_no);
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_shadow_feed_lot ON feed_shadow_placeholders(lot_id);
    """,
    """
    CREATE INDEX IF NOT EXISTS idx_claim_status ON kettle_feed_claims(status);
    """,
)


def connect(db_path: str | None = None) -> sqlite3.Connection:
    path = db_path or DEFAULT_DB
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    return conn


def init_database(conn: sqlite3.Connection) -> None:
    with _CONN_LOCK:
        for stmt in DDL_STATEMENTS:
            conn.executescript(stmt)
        conn.execute(
            "INSERT OR REPLACE INTO schema_meta(key,value) VALUES(?,?)",
            ("version", str(_SCHEMA_VERSION)),
        )
        conn.commit()


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {k: row[k] for k in row.keys()}


def fetch_all(conn: sqlite3.Connection, sql: str, params: Iterable[Any] = ()) -> list[dict[str, Any]]:
    cur = conn.execute(sql, tuple(params))
    return [row_to_dict(r) for r in cur.fetchall() if r is not None]  # type: ignore[misc]


def fetch_one(conn: sqlite3.Connection, sql: str, params: Iterable[Any] = ()) -> dict[str, Any] | None:
    cur = conn.execute(sql, tuple(params))
    return row_to_dict(cur.fetchone())


def execute(conn: sqlite3.Connection, sql: str, params: Iterable[Any] = ()) -> int:
    cur = conn.execute(sql, tuple(params))
    conn.commit()
    return cur.lastrowid or 0


def load_seed_json(conn: sqlite3.Connection, fixtures_dir: Path | None = None) -> None:
    root = fixtures_dir or Path(__file__).resolve().parents[1] / "fixtures"
    seed_file = root / "seed_board.json"
    if not seed_file.exists():
        return
    payload = json.loads(seed_file.read_text(encoding="utf-8"))
    now = _utc_now()
    for user in payload.get("users", []):
        conn.execute(
            """
            INSERT OR IGNORE INTO users(username,password_hash,display_name,role,created_at)
            VALUES(?,?,?,?,?)
            """,
            (
                user["username"],
                password_digest(user["password"]),
                user.get("display_name", user["username"]),
                user.get("role", "operator"),
                now,
            ),
        )
    for kettle in payload.get("kettles", []):
        conn.execute(
            """
            INSERT OR IGNORE INTO kettle_units(
                kettle_no,label,aligned,occupied_lot_id,channel_a_open,channel_b_open,
                solvent_valve_ok,last_wash_hue,wash_complete
            ) VALUES(?,?,?,?,?,?,?,?,?)
            """,
            (
                kettle["kettle_no"],
                kettle["label"],
                1 if kettle.get("aligned", True) else 0,
                kettle.get("occupied_lot_id"),
                1 if kettle.get("channel_a_open", True) else 0,
                1 if kettle.get("channel_b_open", True) else 0,
                1 if kettle.get("solvent_valve_ok", True) else 0,
                kettle.get("last_wash_hue"),
                1 if kettle.get("wash_complete", True) else 0,
            ),
        )
    for lot in payload.get("lots", []):
        conn.execute(
            """
            INSERT OR IGNORE INTO ink_lots(
                lot_code,hue_name,board_column,kettle_no,trial_batch,sale_color_code,
                formula_locked,fineness_pass,fineness_hegman,viscosity_pass,swatch_compared,
                batch_archived,hue_l,hue_a,hue_b,release_stamped,grind_timer_started,
                notes,created_at,updated_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                lot["lot_code"],
                lot["hue_name"],
                lot["board_column"],
                lot.get("kettle_no"),
                1 if lot.get("trial_batch") else 0,
                lot.get("sale_color_code"),
                1 if lot.get("formula_locked") else 0,
                1 if lot.get("fineness_pass") else 0,
                lot.get("fineness_hegman"),
                1 if lot.get("viscosity_pass") else 0,
                1 if lot.get("swatch_compared") else 0,
                1 if lot.get("batch_archived") else 0,
                lot.get("hue_l"),
                lot.get("hue_a"),
                lot.get("hue_b"),
                1 if lot.get("release_stamped") else 0,
                1 if lot.get("grind_timer_started") else 0,
                lot.get("notes", ""),
                now,
                now,
            ),
        )
        lot_row = fetch_one(conn, "SELECT id FROM ink_lots WHERE lot_code=?", (lot["lot_code"],))
        if lot_row and lot.get("swatch"):
            sw = lot["swatch"]
            conn.execute(
                """
                INSERT OR IGNORE INTO swatch_board(
                    lot_id,target_l,target_a,target_b,measured_l,measured_a,measured_b,
                    delta_e,compared_at,approved
                ) VALUES(?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    lot_row["id"],
                    sw["target_l"],
                    sw["target_a"],
                    sw["target_b"],
                    sw.get("measured_l"),
                    sw.get("measured_a"),
                    sw.get("measured_b"),
                    sw.get("delta_e"),
                    sw.get("compared_at"),
                    1 if sw.get("approved") else 0,
                ),
            )
        if lot_row:
            conn.execute(
                """
                INSERT OR IGNORE INTO dispatch_slots(lot_id,schedulable,marked_retail,priority)
                VALUES(?,?,?,?)
                """,
                (
                    lot_row["id"],
                    1 if lot.get("schedulable") else 0,
                    1 if lot.get("marked_retail") else 0,
                    lot.get("priority", 50),
                ),
            )
    conn.commit()


def ensure_bootstrap(conn: sqlite3.Connection) -> None:
    init_database(conn)
    existing = fetch_one(conn, "SELECT id FROM users WHERE username=?", ("mixer01",))
    if existing is None:
        now = _utc_now()
        conn.execute(
            """
            INSERT INTO users(username,password_hash,display_name,role,created_at)
            VALUES(?,?,?,?,?)
            """,
            ("mixer01", password_digest("mixer01"), "研磨员一号", "operator", now),
        )
        conn.commit()
    load_seed_json(conn)
    kettle_count = fetch_one(conn, "SELECT COUNT(*) AS c FROM kettle_units", ())
    if kettle_count and kettle_count["c"] == 0:
        for no, label in ((1, "分散釜甲"), (2, "分散釜乙"), (3, "试磨釜丙")):
            conn.execute(
                """
                INSERT INTO kettle_units(
                    kettle_no,label,aligned,occupied_lot_id,channel_a_open,channel_b_open,
                    solvent_valve_ok,last_wash_hue,wash_complete
                ) VALUES(?,?,1,NULL,1,1,1,'基墨黑',1)
                """,
                (no, label),
            )
        conn.commit()


class Database:
    """应用级数据库句柄。"""

    def __init__(self, path: str | None = None) -> None:
        self.path = path or DEFAULT_DB
        self._conn = connect(self.path)
        ensure_bootstrap(self._conn)

    @property
    def conn(self) -> sqlite3.Connection:
        return self._conn

    @contextmanager
    def transaction(self) -> Generator[sqlite3.Connection, None, None]:
        try:
            yield self._conn
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

    def close(self) -> None:
        self._conn.close()


_shared_db: Database | None = None


def get_database() -> Database:
    global _shared_db
    if _shared_db is None:
        _shared_db = Database()
    return _shared_db


BOARD_COLUMNS: tuple[str, ...] = (
    "研磨中",
    "待色样比对",
    "已锁定配方",
    "可调度",
)