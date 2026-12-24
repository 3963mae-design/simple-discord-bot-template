"""
core/data_loader.py — โหลดและรีโหลดไฟล์ตั้งค่าใน data/ อย่างปลอดภัย
หากผู้ใช้แก้ JSON ผิดรูปแบบ บอทจะไม่ดับและยังคงใช้ค่าที่ถูกต้องล่าสุดต่อไป
"""

from __future__ import annotations

import copy
import json
import logging
from pathlib import Path
from typing import Any

log = logging.getLogger("bot.data")


DEFAULT_SERVER_IDS: dict[str, Any] = {
    "guild_id": None,
    "categories": {
        "ticket": None,
    },
    "channels": {
        "announcements": None,
        "ticket": None,
        "giveaway": None,
        "admin_log": None,
    },
    "roles": {
        "notify_announce": None,
        "notify_event": None,
    },
    "panels": {
        "ticket_message_id": None,
    },
}

DEFAULT_THEME_CONFIG: dict[str, Any] = {
    "primary_hex": "#2B2D31",
    "accent_hex": "#E6A93C",
    "alert_hex": "#A62639",
    "divider": "────────────────",
    "footer_text": "MyServer",
    "thumbnail_url": "",
}

DEFAULT_MESSAGES_CONFIG: dict[str, Any] = {
    "announce": {
        "webhook_name": "Server Notice",
        "footer_label": "Notice",
        "default_ack_label": "รับทราบ / สนใจ",
        "ack_added_reply": "ลงชื่อรับทราบเรียบร้อยครับ",
        "ack_removed_reply": "ยกเลิกการลงชื่อแล้วครับ",
        "confirm_button": "ยืนยันส่งประกาศ",
        "cancel_button": "ยกเลิก",
    },
    "ticket": {
        "panel_title": "ติดต่อแอดมิน",
        "panel_description": "มีปัญหา สอบถาม หรือแจ้งเรื่องต่างๆ กดปุ่มด้านล่างเพื่อเปิดห้องส่วนตัวได้เลยครับ\nห้องที่เปิดจะเห็นเฉพาะคุณกับแอดมินเท่านั้น",
        "open_button": "เปิดห้องคุยกับแอดมิน",
        "close_button": "ปิด Ticket",
        "room_title": "ห้องคุยกับแอดมิน",
        "room_description": "สวัสดีครับ {mention} พิมพ์เรื่องที่ต้องการสอบถามทิ้งไว้ได้เลย เดี๋ยวแอดมินเข้ามาดูแลให้ครับ\nคุยเสร็จแล้วกดปุ่ม **ปิด Ticket** ด้านล่างนะ",
        "footer_label": "Ticket",
        "log_footer_label": "Ticket Log",
    },
    "giveaway": {
        "join_button": "เข้าร่วมกิจกรรม",
        "ended_button": "จบกิจกรรมแล้ว",
        "footer_label": "Giveaway",
        "joined_reply": "ลงชื่อเข้าร่วมกิจกรรมเรียบร้อยแล้วครับ ขอให้โชคดี!",
        "left_reply": "ยกเลิกการลงชื่อออกจากกิจกรรมแล้วครับ",
        "winner_announce": "🎉 ขอแสดงความยินดีกับผู้โชคดีรางวัล **{prize}**: {winners}",
        "no_participants": "ไม่มีผู้เข้าร่วมกิจกรรม **{prize}** จึงไม่สามารถสุ่มผู้โชคดีได้ครับ",
    },
}


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """ผสาน dict ซ้อนกัน โดยคงค่า default ไว้หาก key ใดถูกข้ามไป"""
    result = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


class DataLoader:
    """จัดการอ่าน/รีโหลดไฟล์ข้อมูลทั้งหมดในโฟลเดอร์ data/"""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = Path(data_dir)
        self.server_ids: dict[str, Any] = copy.deepcopy(DEFAULT_SERVER_IDS)
        self.theme_config: dict[str, Any] = copy.deepcopy(DEFAULT_THEME_CONFIG)
        self.messages_config: dict[str, Any] = copy.deepcopy(DEFAULT_MESSAGES_CONFIG)
        self.errors: dict[str, str] = {}

    def reload_all(self) -> tuple[list[str], dict[str, str]]:
        """โหลดทุกไฟล์ใหม่ คืนค่า (รายชื่อไฟล์ที่โหลดผ่าน, dict ของไฟล์ที่มีปัญหา)"""
        ok_files: list[str] = []
        new_errors: dict[str, str] = {}

        json_specs: list[tuple[str, str, dict[str, Any]]] = [
            ("server_ids.json", "server_ids", DEFAULT_SERVER_IDS),
            ("theme_config.json", "theme_config", DEFAULT_THEME_CONFIG),
            ("messages_config.json", "messages_config", DEFAULT_MESSAGES_CONFIG),
        ]

        for filename, attr_name, defaults in json_specs:
            path = self.data_dir / filename
            data, err = self._load_json_dict(path, defaults)
            if err:
                new_errors[filename] = err
                log.warning("โหลด %s ไม่ผ่าน: %s (ใช้ค่าเดิมต่อ)", filename, err)
            else:
                setattr(self, attr_name, data)
                ok_files.append(filename)

        for section in ("categories", "channels", "roles", "panels"):
            if not isinstance(self.server_ids.get(section), dict):
                self.server_ids[section] = {}

        self.errors = new_errors
        return ok_files, dict(new_errors)

    def _load_json_dict(
        self,
        path: Path,
        defaults: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str | None]:
        if not path.is_file():
            return None, f"ไม่พบไฟล์ {path.name}"
        try:
            raw = path.read_text(encoding="utf-8-sig")
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            return None, f"JSON ผิดรูปแบบ (บรรทัด {exc.lineno} คอลัมน์ {exc.colno}: {exc.msg})"
        except OSError as exc:
            return None, f"อ่านไฟล์ไม่ได้: {exc}"

        if not isinstance(parsed, dict):
            return None, "โครงสร้าง JSON ต้องเป็น object ({...})"

        return _deep_merge(defaults, parsed), None

    def save_server_ids(self, data: dict[str, Any] | None = None) -> None:
        """บันทึก data/server_ids.json แบบ atomic UTF-8"""
        if data is not None:
            self.server_ids = data
        self.data_dir.mkdir(parents=True, exist_ok=True)
        target = self.data_dir / "server_ids.json"
        tmp = self.data_dir / "server_ids.json.tmp"
        payload = json.dumps(self.server_ids, indent=2, ensure_ascii=False) + "\n"
        tmp.write_text(payload, encoding="utf-8")
        tmp.replace(target)
        self.errors.pop("server_ids.json", None)

    # ---------- Message Helpers ----------
    def get_msg(self, section: str, key: str, default: str = "", **kwargs: Any) -> str:
        """ดึงข้อความจาก data/messages_config.json พร้อมแทนค่าตัวแปร {var} อย่างปลอดภัย"""
        sec = self.messages_config.get(section)
        raw = sec.get(key) if isinstance(sec, dict) else None
        text = str(raw) if raw is not None and str(raw).strip() else default
        for k, v in kwargs.items():
            text = text.replace(f"{{{k}}}", str(v))
        return text

    # ---------- ID Helpers ----------
    def get_category_id(self, key: str) -> int | None:
        val = self.server_ids.get("categories", {}).get(key)
        return int(val) if isinstance(val, int) and val > 0 else None

    def get_channel_id(self, key: str) -> int | None:
        val = self.server_ids.get("channels", {}).get(key)
        return int(val) if isinstance(val, int) and val > 0 else None

    def set_channel_id(self, key: str, channel_id: int) -> None:
        self.server_ids.setdefault("channels", {})[key] = int(channel_id)
        self.save_server_ids()

    def get_role_id(self, key: str) -> int | None:
        val = self.server_ids.get("roles", {}).get(key)
        return int(val) if isinstance(val, int) and val > 0 else None

    def get_panel_id(self, key: str) -> int | None:
        val = self.server_ids.get("panels", {}).get(key)
        return int(val) if isinstance(val, int) and val > 0 else None

    def set_panel_id(self, key: str, message_id: int) -> None:
        self.server_ids.setdefault("panels", {})[key] = int(message_id)
        self.save_server_ids()
