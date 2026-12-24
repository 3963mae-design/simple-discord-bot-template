"""
config.py — โหลดค่าตั้งต้นจาก Environment Variables (รองรับไฟล์ .env ด้วย stdlib)
และกำหนดพาธหลักของโปรเจกต์
"""

from __future__ import annotations

import os
import resource
import sys
from dataclasses import dataclass
from datetime import timedelta, timezone, tzinfo
from pathlib import Path

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # pragma: no cover
    ZoneInfo = None  # type: ignore[assignment]
    ZoneInfoNotFoundError = Exception  # type: ignore[assignment]


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = BASE_DIR / "bot_data.db"
ENV_PATH = BASE_DIR / ".env"


def load_dotenv_stdlib(env_path: Path = ENV_PATH) -> bool:
    """อ่านไฟล์ .env ด้วย stdlib เฉพาะตัวแปรที่ยังไม่มีใน os.environ"""
    if not env_path.is_file():
        return False

    try:
        content = env_path.read_text(encoding="utf-8-sig")
    except OSError:
        return False

    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].strip()
        if "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip()
        if not key:
            continue

        if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].strip()

        os.environ.setdefault(key, value)

    return True


def _parse_int_env(name: str, default: int = 0) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def get_timezone(tz_name: str = "Asia/Bangkok") -> tzinfo:
    """คืนค่า timezone ที่รองรับทั้งระบบที่มีและไม่มี tzdata"""
    if ZoneInfo is not None and tz_name:
        try:
            return ZoneInfo(tz_name)
        except (ZoneInfoNotFoundError, KeyError, OSError):
            pass

    if tz_name in ("Asia/Bangkok", "Asia/Ho_Chi_Minh", "ICT", "UTC+7"):
        return timezone(timedelta(hours=7), name="UTC+7")
    return timezone.utc


def parse_color_hex(hex_str: str | None, default: int = 0x5865F2) -> int:
    """แปลงโค้ดสี hex เช่น '#E6A93C' เป็น int อย่างปลอดภัย"""
    if not hex_str or not isinstance(hex_str, str):
        return default
    cleaned = hex_str.strip().lstrip("#")
    if cleaned.lower().startswith("0x"):
        cleaned = cleaned[2:]
    try:
        value = int(cleaned, 16)
        if 0 <= value <= 0xFFFFFF:
            return value
    except ValueError:
        pass
    return default


def get_ram_usage_mb() -> float:
    """อ่านการใช้ RAM ปัจจุบัน (MB) โดยไม่พึ่ง psutil"""
    status_file = Path("/proc/self/status")
    if status_file.is_file():
        try:
            for line in status_file.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.startswith("VmRSS:"):
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].isdigit():
                        return int(parts[1]) / 1024.0
        except OSError:
            pass

    try:
        usage = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        if sys.platform == "darwin":
            return usage / (1024.0 * 1024.0)
        return usage / 1024.0
    except Exception:
        return 0.0


@dataclass
class BotConfig:
    token: str = ""
    guild_id: int = 0
    owner_id: int = 0
    log_level: str = "INFO"
    log_file: str = ""
    command_prefix: str = "!"
    timezone: str = "Asia/Bangkok"
    db_path: Path = DB_PATH
    dotenv_loaded: bool = False

    @classmethod
    def from_env(cls) -> "BotConfig":
        loaded = load_dotenv_stdlib(ENV_PATH)
        raw_db_path = os.getenv("DB_PATH", "").strip()
        if raw_db_path:
            candidate = Path(raw_db_path).expanduser()
            resolved_db = candidate if candidate.is_absolute() else (BASE_DIR / candidate).resolve()
        else:
            resolved_db = DB_PATH

        return cls(
            token=os.getenv("DISCORD_TOKEN", "").strip(),
            guild_id=_parse_int_env("GUILD_ID", 0),
            owner_id=_parse_int_env("OWNER_ID", 0),
            log_level=os.getenv("LOG_LEVEL", "INFO").strip().upper() or "INFO",
            log_file=os.getenv("LOG_FILE", "").strip(),
            command_prefix=os.getenv("COMMAND_PREFIX", "!").strip() or "!",
            timezone=os.getenv("BOT_TIMEZONE", "Asia/Bangkok").strip() or "Asia/Bangkok",
            db_path=resolved_db,
            dotenv_loaded=loaded,
        )
