"""Unit tests สำหรับลอจิกหลักของ Giveaway, Announce และ Ticket โดยไม่ต้องต่อเน็ตกับ Discord"""

from __future__ import annotations

import random
import sys
import types
from datetime import datetime, timezone

import pytest


def _ensure_discord_stub() -> None:
    """สร้าง stub ขั้นต่ำของ discord.py กรณีรันเทสต์ในสภาพแวดล้อมที่ยังไม่ได้ติดตั้ง discord.py"""
    if "discord" in sys.modules:
        return

    discord_mod = types.ModuleType("discord")
    app_commands_mod = types.ModuleType("discord.app_commands")
    ext_mod = types.ModuleType("discord.ext")
    commands_mod = types.ModuleType("discord.ext.commands")
    tasks_mod = types.ModuleType("discord.ext.tasks")
    ui_mod = types.ModuleType("discord.ui")

    class _Dummy:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __init_subclass__(cls, **kwargs) -> None:
            pass

        def __class_getitem__(cls, item):
            return cls

    def _decorator(*args, **kwargs):
        def wrapper(obj):
            return obj

        return wrapper

    app_commands_mod.Choice = _Dummy
    app_commands_mod.Range = _Dummy
    app_commands_mod.CheckFailure = Exception
    app_commands_mod.command = _decorator
    app_commands_mod.describe = _decorator
    app_commands_mod.choices = _decorator
    app_commands_mod.check = _decorator

    commands_mod.Cog = _Dummy
    commands_mod.Context = _Dummy
    commands_mod.NotOwner = Exception
    commands_mod.check = _decorator
    commands_mod.command = _decorator

    class _Loop:
        def __init__(self, fn) -> None:
            self.fn = fn

        def before_loop(self, fn):
            return fn

        def start(self):
            return None

        def cancel(self):
            return None

    tasks_mod.loop = lambda **kwargs: (lambda fn: _Loop(fn))

    ui_mod.View = _Dummy
    ui_mod.Modal = _Dummy
    ui_mod.TextInput = _Dummy
    ui_mod.Button = _Dummy
    ui_mod.button = _decorator

    class _ButtonStyle:
        primary = 1
        secondary = 2
        success = 3
        danger = 4

    class _TextStyle:
        paragraph = 2

    discord_mod.ButtonStyle = _ButtonStyle
    discord_mod.TextStyle = _TextStyle
    discord_mod.Interaction = _Dummy
    discord_mod.Embed = _Dummy
    discord_mod.Guild = _Dummy
    discord_mod.Member = _Dummy
    discord_mod.TextChannel = _Dummy
    discord_mod.app_commands = app_commands_mod
    discord_mod.ui = ui_mod
    discord_mod.ext = ext_mod
    ext_mod.commands = commands_mod
    ext_mod.tasks = tasks_mod

    sys.modules["discord"] = discord_mod
    sys.modules["discord.app_commands"] = app_commands_mod
    sys.modules["discord.ext"] = ext_mod
    sys.modules["discord.ext.commands"] = commands_mod
    sys.modules["discord.ext.tasks"] = tasks_mod
    sys.modules["discord.ui"] = ui_mod


_ensure_discord_stub()

from cogs.announce import parse_schedule_datetime, validate_http_url  # noqa: E402
from cogs.giveaway import pick_winners  # noqa: E402
from cogs.ticket import format_transcript_line, ticket_channel_name  # noqa: E402


def test_pick_winners_deterministic_and_unique() -> None:
    entries = [10, 20, 30, 20, 40, 10]
    winners_a = pick_winners(entries, 2, rng=random.Random(123))
    winners_b = pick_winners(entries, 2, rng=random.Random(123))
    assert winners_a == winners_b
    assert len(winners_a) == 2
    assert len(set(winners_a)) == 2


def test_pick_winners_edge_cases() -> None:
    assert pick_winners([], 3) == []
    assert pick_winners([1, 2, 3], 0) == []
    assert set(pick_winners([1, 2], 5, rng=random.Random(1))) == {1, 2}


def test_parse_schedule_datetime_valid_and_errors() -> None:
    ref_now = datetime(2026, 12, 24, 10, 0, tzinfo=timezone.utc)
    dt_utc, display = parse_schedule_datetime("2026-12-25 20:30", "Asia/Bangkok", now_utc=ref_now)
    assert display == "2026-12-25 20:30"
    assert dt_utc == datetime(2026, 12, 25, 13, 30, tzinfo=timezone.utc)

    with pytest.raises(ValueError):
        parse_schedule_datetime("2026-12-24 10:00", "Asia/Bangkok", now_utc=ref_now)

    with pytest.raises(ValueError):
        parse_schedule_datetime("25/12/2026 20:30", "Asia/Bangkok", now_utc=ref_now)


def test_validate_http_url() -> None:
    assert validate_http_url("https://example.com/banner.png") == "https://example.com/banner.png"
    assert validate_http_url("http://example.com/a.jpg") == "http://example.com/a.jpg"
    assert validate_http_url("javascript:alert(1)") is None
    assert validate_http_url("https://example.com/has space.png") is None
    assert validate_http_url("") is None


def test_ticket_channel_name_and_transcript() -> None:
    assert ticket_channel_name("Mussss Dev!", 123456789) == "ticket-mussss-dev"
    assert ticket_channel_name("สมชาย", 123456789) == "ticket-456789"
    assert ticket_channel_name("a" * 40, 123456789) == f"ticket-{'a' * 18}"

    line = format_transcript_line(
        "20:15",
        "Alice",
        "แจ้งปัญหาครับ",
        attachment_urls=["https://cdn.example/1.png"],
    )
    assert line == "[20:15] Alice: แจ้งปัญหาครับ [ไฟล์แนบ: https://cdn.example/1.png]"

    embed_line = format_transcript_line("20:16", "Bot", "", embed_title="Ticket")
    assert embed_line == "[20:16] Bot: [Embed: Ticket]"
