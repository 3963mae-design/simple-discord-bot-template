"""Unit tests สำหรับ SQLite Database layer (core/db.py)"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

from core.db import Database, normalize_utc_iso


def test_normalize_utc_iso_handles_offsets_and_z() -> None:
    dt_bkk = "2026-12-25T20:00:00+07:00"
    dt_utc_z = "2026-12-25T13:00:00Z"
    assert normalize_utc_iso(dt_bkk) == "2026-12-25T13:00:00+00:00"
    assert normalize_utc_iso(dt_utc_z) == "2026-12-25T13:00:00+00:00"


def test_ticket_lifecycle_and_atomic_close(tmp_path: Path) -> None:
    with Database(tmp_path / "test.db") as db:
        db.create_ticket(channel_id=101, guild_id=1, user_id=42)
        opened = db.get_open_ticket_by_user(1, 42)
        assert opened is not None
        assert opened["channel_id"] == 101
        assert opened["status"] == "open"

        assert db.close_ticket(101, closed_by=99) is True
        # ปิดซ้ำต้องคืนค่า False (กัน race condition)
        assert db.close_ticket(101, closed_by=99) is False
        assert db.get_open_ticket_by_user(1, 42) is None

        closed = db.get_ticket(101)
        assert closed is not None
        assert closed["status"] == "closed"
        assert closed["closed_by"] == 99


def test_ack_message_toggle(tmp_path: Path) -> None:
    with Database(tmp_path / "test.db") as db:
        db.register_ack_message(5001, guild_id=1, channel_id=10, label="รับทราบ")
        assert db.toggle_ack_click(5001, user_id=7) == (True, 1)
        assert db.toggle_ack_click(5001, user_id=8) == (True, 2)
        assert db.toggle_ack_click(5001, user_id=7) == (False, 1)


def test_scheduled_announce_timezone_and_sql_safety(tmp_path: Path) -> None:
    now = datetime(2026, 12, 25, 12, 0, tzinfo=timezone.utc)
    past_bkk = "2026-12-25T18:30:00+07:00"  # 11:30 UTC (ครบกำหนดแล้ว)
    future_bkk = "2026-12-25T20:30:00+07:00"  # 13:30 UTC (ยังไม่ถึง)
    malicious_title = "'; DROP TABLE scheduled_announces; --"

    with Database(tmp_path / "test.db") as db:
        id_due = db.add_scheduled_announce(
            guild_id=1,
            channel_id=10,
            author_id=2,
            title=malicious_title,
            content="ทดสอบ SQL injection",
            image_url=None,
            mention_text=None,
            ack_enabled=False,
            ack_label="รับทราบ",
            send_at_iso=past_bkk,
        )
        id_future = db.add_scheduled_announce(
            guild_id=1,
            channel_id=10,
            author_id=2,
            title="Future",
            content="ยังไม่ถึงเวลา",
            image_url=None,
            mention_text=None,
            ack_enabled=False,
            ack_label="รับทราบ",
            send_at_iso=future_bkk,
        )

        due = db.get_due_scheduled_announces(now.isoformat())
        assert [row["id"] for row in due] == [id_due]
        assert due[0]["title"] == malicious_title

        assert db.mark_scheduled_announce_sent(id_due) is True
        assert db.mark_scheduled_announce_sent(id_due) is False
        assert db.cancel_scheduled_announce(id_future, guild_id=1) is True
        assert db.list_pending_scheduled_announces(guild_id=1) == []


def test_giveaway_entries_and_atomic_end(tmp_path: Path) -> None:
    end_at = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
    with Database(tmp_path / "test.db") as db:
        gw_id = db.create_giveaway(
            guild_id=1,
            channel_id=20,
            host_id=99,
            prize="Discord Nitro",
            description="สุ่มแจก",
            winner_count=2,
            end_at_iso=end_at,
        )
        db.set_giveaway_message_id(gw_id, 999001)
        assert db.get_giveaway_by_message(999001)["id"] == gw_id

        assert db.toggle_giveaway_entry(gw_id, 101) == (True, 1)
        assert db.toggle_giveaway_entry(gw_id, 102) == (True, 2)
        assert db.toggle_giveaway_entry(gw_id, 101) == (False, 1)
        assert db.get_giveaway_entry_count(gw_id) == 1
        assert db.get_giveaway_entries(gw_id) == [102]

        assert len(db.get_due_giveaways(datetime.now(timezone.utc).isoformat())) == 1
        assert db.mark_giveaway_ended(gw_id) is True
        assert db.mark_giveaway_ended(gw_id) is False
        assert db.get_due_giveaways(datetime.now(timezone.utc).isoformat()) == []
