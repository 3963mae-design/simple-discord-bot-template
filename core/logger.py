"""
core/logger.py — จัดรูปแบบ Console Log ให้อ่านง่าย สะอาด ไม่รก
"""

from __future__ import annotations

import logging
import sys


class CleanFormatter(logging.Formatter):
    FORMAT = "[%(asctime)s] [%(levelname)-7s] [%(name)s] %(message)s"
    DATEFMT = "%Y-%m-%d %H:%M:%S"

    def __init__(self) -> None:
        super().__init__(fmt=self.FORMAT, datefmt=self.DATEFMT)


def setup_logging(level_name: str = "INFO") -> logging.Logger:
    level = getattr(logging, level_name.upper(), logging.INFO)

    root = logging.getLogger()
    root.setLevel(level)

    for handler in list(root.handlers):
        root.removeHandler(handler)

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(level)
    console.setFormatter(CleanFormatter())
    root.addHandler(console)

    if level > logging.DEBUG:
        logging.getLogger("discord.http").setLevel(logging.WARNING)
        logging.getLogger("discord.gateway").setLevel(logging.INFO)
        logging.getLogger("discord.client").setLevel(logging.INFO)

    return logging.getLogger("bot")
