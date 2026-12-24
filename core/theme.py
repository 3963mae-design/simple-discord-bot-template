"""
core/theme.py — ตัวช่วยคุมโทน Embed ทั้งบอทจาก data/theme_config.json
ใช้ Palette กลาง 3 สี (primary, accent, alert), เส้นคั่น และ Footer มาตรฐานเดียวกันทุก Cog
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal

from config import parse_color_hex

if TYPE_CHECKING:
    import discord

    from core.data_loader import DataLoader

ThemeKind = Literal["primary", "accent", "alert"]

DEFAULT_COLORS: dict[str, int] = {
    "primary": 0x2B2D31,
    "accent": 0xE6A93C,
    "alert": 0xA62639,
}


class ThemeManager:
    """อ่านค่าสี เส้นคั่น Footer และ Thumbnail จาก DataLoader.theme_config แบบอัปเดตทันทีเมื่อ !reload_data"""

    def __init__(self, data_loader: "DataLoader") -> None:
        self._data = data_loader

    @property
    def raw(self) -> dict[str, Any]:
        return self._data.theme_config

    def color(self, kind: ThemeKind = "primary") -> int:
        key = f"{kind}_hex"
        default_val = DEFAULT_COLORS.get(kind, DEFAULT_COLORS["primary"])
        return parse_color_hex(self.raw.get(key), default=default_val)

    @property
    def primary(self) -> int:
        return self.color("primary")

    @property
    def accent(self) -> int:
        return self.color("accent")

    @property
    def alert(self) -> int:
        return self.color("alert")

    @property
    def divider(self) -> str:
        val = str(self.raw.get("divider") or "────────────────").strip()
        return val or "────────────────"

    @property
    def base_footer(self) -> str:
        val = str(self.raw.get("footer_text") or "MyServer").strip()
        return val or "MyServer"

    @property
    def thumbnail_url(self) -> str:
        url = str(self.raw.get("thumbnail_url") or "").strip()
        if url.startswith(("http://", "https://")):
            return url
        return ""

    def footer(self, extra: str | None = None) -> str:
        base = self.base_footer
        if extra and extra.strip():
            extra_clean = extra.strip()
            if extra_clean == base or extra_clean.startswith(f"{base} •"):
                return extra_clean
            return f"{base} • {extra_clean}"
        return base

    def make_embed(
        self,
        *,
        title: str | None = None,
        description: str | None = None,
        kind: ThemeKind = "primary",
        footer_extra: str | None = None,
        include_divider: bool = False,
        use_default_thumbnail: bool = False,
        timestamp: datetime | None = None,
    ) -> "discord.Embed":
        """สร้าง discord.Embed ที่คุมโทนสี เส้นคั่น และ Footer ตาม theme_config.json"""
        import discord

        desc_text = description
        if include_divider and desc_text:
            desc_text = f"{self.divider}\n{desc_text}"

        embed = discord.Embed(
            title=title,
            description=desc_text,
            color=self.color(kind),
            timestamp=timestamp,
        )
        embed.set_footer(text=self.footer(footer_extra))

        if use_default_thumbnail and self.thumbnail_url:
            embed.set_thumbnail(url=self.thumbnail_url)
        return embed
