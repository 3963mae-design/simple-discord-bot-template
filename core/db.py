"""
core/db.py — SQLite helper โหมด WAL สำหรับจัดเก็บข้อมูล Ticket, ประกาศตั้งเวลา และ Giveaway
ใช้ parameterized SQL ทุกคำสั่งเพื่อความปลอดภัยจาก SQL injection
พร้อม threading.RLock() และ atomic transition ป้องกัน race condition
"""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def normalize_utc_iso(value: str | datetime) -> str:
    """แปลงเวลาเป็นรูปแบบ ISO-8601 UTC เพื่อเปรียบเทียบใน SQLite ได้แม่นยำ"""
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat()


class Database:
    """จัดการ SQLite (bot_data.db) แบบเบา กิน RAM น้อย ปลอดภัยด้วย WAL + busy_timeout + RLock"""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.conn: sqlite3.Connection | None = None
        self._lock = threading.RLock()

    def __enter__(self) -> "Database":
        self.connect()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def connect(self) -> None:
        with self._lock:
            if self.conn is not None:
                return
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(
                str(self.db_path),
                timeout=10.0,
                check_same_thread=False,
            )
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA synchronous=NORMAL;")
            conn.execute("PRAGMA busy_timeout=5000;")
            conn.execute("PRAGMA foreign_keys=ON;")
            self.conn = conn
            self._init_schema()

    def close(self) -> None:
        with self._lock:
            if self.conn is not None:
                try:
                    self.conn.commit()
                    self.conn.close()
                finally:
                    self.conn = None

    def _require_conn(self) -> sqlite3.Connection:
        if self.conn is None:
            self.connect()
        assert self.conn is not None
        return self.conn

    def _init_schema(self) -> None:
        with self._lock:
            conn = self._require_conn()
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS tickets (
                    channel_id INTEGER PRIMARY KEY,
                    guild_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'open',
                    opened_at TEXT NOT NULL,
                    closed_at TEXT,
                    closed_by INTEGER
                );

                CREATE INDEX IF NOT EXISTS idx_tickets_user_status
                    ON tickets (guild_id, user_id, status);

                CREATE TABLE IF NOT EXISTS ack_messages (
                    message_id INTEGER PRIMARY KEY,
                    guild_id INTEGER NOT NULL,
                    channel_id INTEGER NOT NULL,
                    label TEXT NOT NULL DEFAULT 'รับทราบ / สนใจ',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS ack_clicks (
                    message_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    clicked_at TEXT NOT NULL,
                    PRIMARY KEY (message_id, user_id),
                    FOREIGN KEY (message_id) REFERENCES ack_messages(message_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS scheduled_announces (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    channel_id INTEGER NOT NULL,
                    author_id INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    image_url TEXT,
                    mention_text TEXT,
                    ack_enabled INTEGER NOT NULL DEFAULT 0,
                    ack_label TEXT NOT NULL DEFAULT 'รับทราบ / สนใจ',
                    use_webhook INTEGER NOT NULL DEFAULT 1,
                    send_at TEXT NOT NULL,
                    sent INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_sched_pending
                    ON scheduled_announces (sent, send_at);

                CREATE TABLE IF NOT EXISTS giveaways (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    guild_id INTEGER NOT NULL,
                    channel_id INTEGER NOT NULL,
                    message_id INTEGER UNIQUE,
                    host_id INTEGER NOT NULL,
                    prize TEXT NOT NULL,
                    description TEXT NOT NULL DEFAULT '',
                    winner_count INTEGER NOT NULL DEFAULT 1,
                    end_at TEXT NOT NULL,
                    ended INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_giveaways_active
                    ON giveaways (ended, end_at);

                CREATE TABLE IF NOT EXISTS giveaway_entries (
                    giveaway_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    joined_at TEXT NOT NULL,
                    PRIMARY KEY (giveaway_id, user_id),
                    FOREIGN KEY (giveaway_id) REFERENCES giveaways(id) ON DELETE CASCADE
                );
                """
            )
            conn.commit()

    # ---------- Tickets ----------
    def create_ticket(self, channel_id: int, guild_id: int, user_id: int) -> None:
        with self._lock:
            conn = self._require_conn()
            with conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO tickets (channel_id, guild_id, user_id, status, opened_at)
                    VALUES (?, ?, ?, 'open', ?)
                    """,
                    (channel_id, guild_id, user_id, _utc_now_iso()),
                )

    def get_open_ticket_by_user(self, guild_id: int, user_id: int) -> dict[str, Any] | None:
        with self._lock:
            conn = self._require_conn()
            row = conn.execute(
                """
                SELECT * FROM tickets
                WHERE guild_id = ? AND user_id = ? AND status = 'open'
                ORDER BY opened_at DESC LIMIT 1
                """,
                (guild_id, user_id),
            ).fetchone()
            return dict(row) if row else None

    def get_ticket(self, channel_id: int) -> dict[str, Any] | None:
        with self._lock:
            conn = self._require_conn()
            row = conn.execute(
                "SELECT * FROM tickets WHERE channel_id = ?",
                (channel_id,),
            ).fetchone()
            return dict(row) if row else None

    def close_ticket(self, channel_id: int, closed_by: int | None = None) -> bool:
        """ปิด Ticket แบบ atomic คืนค่า True หากเปลี่ยนสถานะจาก open เป็น closed"""
        with self._lock:
            conn = self._require_conn()
            with conn:
                cur = conn.execute(
                    """
                    UPDATE tickets
                    SET status = 'closed', closed_at = ?, closed_by = ?
                    WHERE channel_id = ? AND status = 'open'
                    """,
                    (_utc_now_iso(), closed_by, channel_id),
                )
            return cur.rowcount > 0

    # ---------- Announce Ack Buttons ----------
    def register_ack_message(
        self,
        message_id: int,
        guild_id: int,
        channel_id: int,
        label: str,
    ) -> None:
        with self._lock:
            conn = self._require_conn()
            with conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO ack_messages (message_id, guild_id, channel_id, label, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (message_id, guild_id, channel_id, label, _utc_now_iso()),
                )

    def get_ack_message(self, message_id: int) -> dict[str, Any] | None:
        with self._lock:
            conn = self._require_conn()
            row = conn.execute(
                "SELECT * FROM ack_messages WHERE message_id = ?",
                (message_id,),
            ).fetchone()
            return dict(row) if row else None

    def toggle_ack_click(self, message_id: int, user_id: int) -> tuple[bool, int]:
        """สลับสถานะการกดรับทราบ คืนค่า (added: bool, total_count: int)"""
        with self._lock:
            conn = self._require_conn()
            with conn:
                exists = conn.execute(
                    "SELECT 1 FROM ack_clicks WHERE message_id = ? AND user_id = ?",
                    (message_id, user_id),
                ).fetchone()
                if exists:
                    conn.execute(
                        "DELETE FROM ack_clicks WHERE message_id = ? AND user_id = ?",
                        (message_id, user_id),
                    )
                    added = False
                else:
                    conn.execute(
                        "INSERT INTO ack_clicks (message_id, user_id, clicked_at) VALUES (?, ?, ?)",
                        (message_id, user_id, _utc_now_iso()),
                    )
                    added = True

                count_row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM ack_clicks WHERE message_id = ?",
                    (message_id,),
                ).fetchone()
            total = int(count_row["cnt"]) if count_row else 0
            return added, total

    # ---------- Scheduled Announces ----------
    def add_scheduled_announce(
        self,
        guild_id: int,
        channel_id: int,
        author_id: int,
        title: str,
        content: str,
        image_url: str | None,
        mention_text: str | None,
        ack_enabled: bool,
        ack_label: str,
        send_at_iso: str,
        use_webhook: bool = True,
    ) -> int:
        normalized_send_at = normalize_utc_iso(send_at_iso)
        with self._lock:
            conn = self._require_conn()
            with conn:
                cur = conn.execute(
                    """
                    INSERT INTO scheduled_announces (
                        guild_id, channel_id, author_id, title, content, image_url,
                        mention_text, ack_enabled, ack_label, use_webhook, send_at, sent, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        guild_id,
                        channel_id,
                        author_id,
                        title,
                        content,
                        image_url,
                        mention_text,
                        1 if ack_enabled else 0,
                        ack_label,
                        1 if use_webhook else 0,
                        normalized_send_at,
                        _utc_now_iso(),
                    ),
                )
            assert cur.lastrowid is not None
            return int(cur.lastrowid)

    def get_due_scheduled_announces(self, now_iso: str) -> list[dict[str, Any]]:
        normalized_now = normalize_utc_iso(now_iso)
        with self._lock:
            conn = self._require_conn()
            rows = conn.execute(
                """
                SELECT * FROM scheduled_announces
                WHERE sent = 0 AND send_at <= ?
                ORDER BY send_at ASC
                """,
                (normalized_now,),
            ).fetchall()
            return [dict(r) for r in rows]

    def list_pending_scheduled_announces(self, guild_id: int) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._require_conn()
            rows = conn.execute(
                """
                SELECT * FROM scheduled_announces
                WHERE guild_id = ? AND sent = 0
                ORDER BY send_at ASC
                """,
                (guild_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def mark_scheduled_announce_sent(self, sched_id: int) -> bool:
        """ทำเครื่องหมายว่าส่งประกาศตั้งเวลาแล้วแบบ atomic คืนค่า True หากอัปเดตสำเร็จ"""
        with self._lock:
            conn = self._require_conn()
            with conn:
                cur = conn.execute(
                    "UPDATE scheduled_announces SET sent = 1 WHERE id = ? AND sent = 0",
                    (sched_id,),
                )
            return cur.rowcount > 0

    def cancel_scheduled_announce(self, sched_id: int, guild_id: int) -> bool:
        with self._lock:
            conn = self._require_conn()
            with conn:
                cur = conn.execute(
                    "DELETE FROM scheduled_announces WHERE id = ? AND guild_id = ? AND sent = 0",
                    (sched_id, guild_id),
                )
            return cur.rowcount > 0

    # ---------- Giveaways ----------
    def create_giveaway(
        self,
        guild_id: int,
        channel_id: int,
        host_id: int,
        prize: str,
        description: str,
        winner_count: int,
        end_at_iso: str,
    ) -> int:
        normalized_end_at = normalize_utc_iso(end_at_iso)
        with self._lock:
            conn = self._require_conn()
            with conn:
                cur = conn.execute(
                    """
                    INSERT INTO giveaways (
                        guild_id, channel_id, host_id, prize, description, winner_count, end_at, ended, created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """,
                    (
                        guild_id,
                        channel_id,
                        host_id,
                        prize,
                        description,
                        max(1, int(winner_count)),
                        normalized_end_at,
                        _utc_now_iso(),
                    ),
                )
            assert cur.lastrowid is not None
            return int(cur.lastrowid)

    def set_giveaway_message_id(self, giveaway_id: int, message_id: int) -> None:
        with self._lock:
            conn = self._require_conn()
            with conn:
                conn.execute(
                    "UPDATE giveaways SET message_id = ? WHERE id = ?",
                    (message_id, giveaway_id),
                )

    def get_giveaway(self, giveaway_id: int) -> dict[str, Any] | None:
        with self._lock:
            conn = self._require_conn()
            row = conn.execute("SELECT * FROM giveaways WHERE id = ?", (giveaway_id,)).fetchone()
            return dict(row) if row else None

    def get_giveaway_by_message(self, message_id: int) -> dict[str, Any] | None:
        with self._lock:
            conn = self._require_conn()
            row = conn.execute("SELECT * FROM giveaways WHERE message_id = ?", (message_id,)).fetchone()
            return dict(row) if row else None

    def get_due_giveaways(self, now_iso: str) -> list[dict[str, Any]]:
        normalized_now = normalize_utc_iso(now_iso)
        with self._lock:
            conn = self._require_conn()
            rows = conn.execute(
                """
                SELECT * FROM giveaways
                WHERE ended = 0 AND end_at <= ?
                ORDER BY end_at ASC
                """,
                (normalized_now,),
            ).fetchall()
            return [dict(r) for r in rows]

    def list_active_giveaways(self, guild_id: int) -> list[dict[str, Any]]:
        with self._lock:
            conn = self._require_conn()
            rows = conn.execute(
                """
                SELECT * FROM giveaways
                WHERE guild_id = ? AND ended = 0
                ORDER BY end_at ASC
                """,
                (guild_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def mark_giveaway_ended(self, giveaway_id: int) -> bool:
        """ปิดกิจกรรมแบบ atomic คืนค่า True หากเป็นผู้ปิดคนแรก (ป้องกันสุ่มผู้โชคดีซ้ำ)"""
        with self._lock:
            conn = self._require_conn()
            with conn:
                cur = conn.execute(
                    "UPDATE giveaways SET ended = 1 WHERE id = ? AND ended = 0",
                    (giveaway_id,),
                )
            return cur.rowcount > 0

    def toggle_giveaway_entry(self, giveaway_id: int, user_id: int) -> tuple[bool, int]:
        """สลับสถานะเข้าร่วมกิจกรรม คืนค่า (joined: bool, total_count: int)"""
        with self._lock:
            conn = self._require_conn()
            with conn:
                exists = conn.execute(
                    "SELECT 1 FROM giveaway_entries WHERE giveaway_id = ? AND user_id = ?",
                    (giveaway_id, user_id),
                ).fetchone()
                if exists:
                    conn.execute(
                        "DELETE FROM giveaway_entries WHERE giveaway_id = ? AND user_id = ?",
                        (giveaway_id, user_id),
                    )
                    joined = False
                else:
                    conn.execute(
                        "INSERT INTO giveaway_entries (giveaway_id, user_id, joined_at) VALUES (?, ?, ?)",
                        (giveaway_id, user_id, _utc_now_iso()),
                    )
                    joined = True

                count_row = conn.execute(
                    "SELECT COUNT(*) AS cnt FROM giveaway_entries WHERE giveaway_id = ?",
                    (giveaway_id,),
                ).fetchone()
            total = int(count_row["cnt"]) if count_row else 0
            return joined, total

    def get_giveaway_entries(self, giveaway_id: int) -> list[int]:
        with self._lock:
            conn = self._require_conn()
            rows = conn.execute(
                "SELECT user_id FROM giveaway_entries WHERE giveaway_id = ?",
                (giveaway_id,),
            ).fetchall()
            return [int(r["user_id"]) for r in rows]

    def get_giveaway_entry_count(self, giveaway_id: int) -> int:
        with self._lock:
            conn = self._require_conn()
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM giveaway_entries WHERE giveaway_id = ?",
                (giveaway_id,),
            ).fetchone()
            return int(row["cnt"]) if row else 0
