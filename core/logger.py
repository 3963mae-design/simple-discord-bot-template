"""
core/logger.py — จัดรูปแบบ Console Log ให้อ่านง่าย สะอาด ไม่รก
รองรับการบันทึกไฟล์ Log แบบหมุนเวียน (RotatingFileHandler) เมื่อกำหนด LOG_FILE
"""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

_LOG_LEVELS: dict[str, int] = {
    "DEBUG": logging.DEBUG,
    "INFO": logging.INFO,
    "WARNING": logging.WARNING,
    "WARN": logging.WARNING,
    "ERROR": logging.ERROR,
    "CRITICAL": logging.CRITICAL,
}


class CleanFormatter(logging.Formatter):
    FORMAT = "[%(asctime)s] [%(levelname)-7s] [%(name)s] %(message)s"
    DATEFMT = "%Y-%m-%d %H:%M:%S"

    def __init__(self) -> None:
        super().__init__(fmt=self.FORMAT, datefmt=self.DATEFMT)


def resolve_log_level(level_name: str = "INFO") -> int:
    """แปลงชื่อระดับ log เป็นค่าคงที่ของ logging อย่างปลอดภัย"""
    if not level_name:
        return logging.INFO
    return _LOG_LEVELS.get(level_name.strip().upper(), logging.INFO)


def setup_logging(
    level_name: str = "INFO",
    log_file: str | Path | None = None,
    *,
    max_bytes: int = 2 * 1024 * 1024,
    backup_count: int = 3,
) -> logging.Logger:
    level = resolve_log_level(level_name)

    root = logging.getLogger()
    root.setLevel(level)

    for handler in list(root.handlers):
        root.removeHandler(handler)
        try:
            handler.close()
        except Exception:
            pass

    formatter = CleanFormatter()

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(level)
    console.setFormatter(formatter)
    root.addHandler(console)

    if log_file:
        path = Path(log_file).expanduser()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                path,
                maxBytes=max_bytes,
                backupCount=backup_count,
                encoding="utf-8",
            )
            file_handler.setLevel(level)
            file_handler.setFormatter(formatter)
            root.addHandler(file_handler)
        except OSError as exc:
            console.stream.write(
                f"[WARNING] เปิดไฟล์ log '{path}' ไม่สำเร็จ ({exc}) — ใช้ console log ต่อ\n"
            )

    if level > logging.DEBUG:
        logging.getLogger("discord.http").setLevel(logging.WARNING)
        logging.getLogger("discord.gateway").setLevel(logging.INFO)
        logging.getLogger("discord.client").setLevel(logging.INFO)

    return logging.getLogger("bot")
