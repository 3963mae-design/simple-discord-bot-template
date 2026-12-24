"""Unit tests สำหรับ config.py, core/logger.py และ core/data_loader.py"""

from __future__ import annotations

import logging
from pathlib import Path

from config import BotConfig, get_timezone, load_dotenv_stdlib, parse_color_hex
from core.data_loader import DataLoader
from core.logger import resolve_log_level, setup_logging


def test_load_dotenv_stdlib(tmp_path: Path, monkeypatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# comment\n"
        "export TEST_BOT_KEY='hello world'\n"
        "TEST_BOT_NUM=42 # inline comment\n"
        'TEST_BOT_EXISTING="should_not_override"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("TEST_BOT_EXISTING", "keep_me")
    monkeypatch.delenv("TEST_BOT_KEY", raising=False)
    monkeypatch.delenv("TEST_BOT_NUM", raising=False)

    assert load_dotenv_stdlib(env_file) is True
    assert BotConfig.from_env().log_level in {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
    import os

    assert os.environ["TEST_BOT_KEY"] == "hello world"
    assert os.environ["TEST_BOT_NUM"] == "42"
    assert os.environ["TEST_BOT_EXISTING"] == "keep_me"


def test_parse_color_hex_and_timezone() -> None:
    from datetime import datetime

    assert parse_color_hex("#E6A93C") == 0xE6A93C
    assert parse_color_hex("0x2B2D31") == 0x2B2D31
    assert parse_color_hex("invalid", default=0x123456) == 0x123456
    offset = get_timezone("Asia/Bangkok").utcoffset(datetime(2026, 12, 25, 12, 0))
    assert offset is not None
    assert offset.total_seconds() == 7 * 3600


def test_logger_resolve_and_file_handler(tmp_path: Path) -> None:
    assert resolve_log_level("debug") == logging.DEBUG
    assert resolve_log_level("warn") == logging.WARNING
    assert resolve_log_level("BASICCONFIG") == logging.INFO

    log_path = tmp_path / "logs" / "bot.log"
    logger = setup_logging("INFO", log_file=log_path)
    logger.info("hello log file")
    for h in list(logging.getLogger().handlers):
        h.flush()
    assert log_path.is_file()
    assert "hello log file" in log_path.read_text(encoding="utf-8")


def test_data_loader_handles_invalid_json_gracefully(tmp_path: Path) -> None:
    (tmp_path / "server_ids.json").write_text('{"channels": {"ticket": 123}}', encoding="utf-8")
    (tmp_path / "theme_config.json").write_text('{"footer_text": "DemoBot"}', encoding="utf-8")
    (tmp_path / "messages_config.json").write_text(
        '{"ticket": {"room_description": "Hi {mention}"}}',
        encoding="utf-8",
    )

    loader = DataLoader(tmp_path)
    ok_files, errors = loader.reload_all()
    assert len(ok_files) == 3
    assert errors == {}
    assert loader.get_channel_id("ticket") == 123
    assert loader.get_msg("ticket", "room_description", mention="@user") == "Hi @user"

    # ทำ JSON พัง — ต้องยังใช้ค่าเดิมได้
    (tmp_path / "theme_config.json").write_text("{broken json", encoding="utf-8")
    ok_files, errors = loader.reload_all()
    assert "theme_config.json" in errors
    assert loader.theme_config["footer_text"] == "DemoBot"
