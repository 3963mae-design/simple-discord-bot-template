"""
cogs/admin.py — คำสั่งควบคุมระบบพื้นฐานสำหรับเจ้าของบอท
- Prefix: !ping, !status, !sync, !reload_data
- Slash fallback: /bot_status, /bot_reload_data, /bot_sync
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from config import get_ram_usage_mb
from core.checks import owner_only_prefix, owner_only_slash

if TYPE_CHECKING:
    from main import ServerBot

log = logging.getLogger("bot.admin")


def _format_uptime(seconds: float) -> str:
    total = max(0, int(seconds))
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days} วัน")
    if hours:
        parts.append(f"{hours} ชม.")
    if minutes:
        parts.append(f"{minutes} นาที")
    parts.append(f"{secs} วิ")
    return " ".join(parts)


class AdminCog(commands.Cog, name="AdminCog"):
    """คำสั่งจัดการระบบสำหรับเจ้าของบอท"""

    def __init__(self, bot: "ServerBot") -> None:
        self.bot = bot

    async def _do_reload_data(self) -> str:
        ok_files, errors = self.bot.data.reload_all()

        panel_notes: list[str] = []
        ticket_cog = self.bot.get_cog("TicketCog")
        if ticket_cog is not None and hasattr(ticket_cog, "refresh_after_reload"):
            try:
                if await ticket_cog.refresh_after_reload():
                    panel_notes.append("อัปเดตปุ่ม Ticket แล้ว")
            except Exception as exc:
                log.warning("รีเฟรชปุ่ม Ticket ไม่สำเร็จ: %s", exc)
                panel_notes.append(f"⚠️ อัปเดตปุ่ม Ticket ไม่ผ่าน: {exc}")

        panel_note = ("\n" + " • ".join(panel_notes)) if panel_notes else ""

        if not errors:
            return f"รีโหลดข้อมูลเสร็จแล้วครับ ({len(ok_files)} ไฟล์ ผ่านหมด){panel_note}"

        err_lines = [f"- `{name}`: {msg}" for name, msg in errors.items()]
        return (
            f"รีโหลดผ่าน {len(ok_files)} ไฟล์ แต่มีไฟล์ผิดพลาด {len(errors)} ไฟล์ ⚠️\n"
            + "\n".join(err_lines)
            + "\nบอทยังใช้ค่าเดิมก่อนพังอยู่ แก้ไฟล์แล้วพิมพ์ `!reload_data` ใหม่ครับ"
            + panel_note
        )

    def _build_status_embed(self) -> discord.Embed:
        uptime_sec = time.monotonic() - self.bot.started_monotonic
        ram_mb = get_ram_usage_mb()
        ping_ms = round(self.bot.latency * 1000) if self.bot.latency == self.bot.latency else 0

        loaded_exts = sorted(self.bot.extensions.keys())
        ext_text = ", ".join(f"`{e.removeprefix('cogs.')}`" for e in loaded_exts) or "ไม่มี"

        issues: list[str] = []
        if not self.bot.config.guild_id:
            issues.append("ยังไม่ตั้งค่า GUILD_ID ใน .env")
        if not self.bot.config.owner_id:
            issues.append("ยังไม่ตั้งค่า OWNER_ID ใน .env")
        for fname, err in self.bot.data.errors.items():
            issues.append(f"{fname}: {err}")

        embed = self.bot.theme.make_embed(
            title="สถานะบอท",
            description=f"ออนไลน์ปกติ • ปิง `{ping_ms}ms`",
            kind="primary" if not issues else "alert",
            footer_extra="System Status",
            include_divider=True,
        )
        embed.add_field(name="Uptime", value=_format_uptime(uptime_sec), inline=True)
        embed.add_field(name="RAM", value=f"{ram_mb:.1f} MB", inline=True)
        embed.add_field(name="Cogs ที่โหลด", value=f"{len(loaded_exts)} ตัว", inline=True)
        embed.add_field(name="รายการ Cogs", value=ext_text[:1024], inline=False)
        embed.add_field(
            name="ฐานข้อมูล (bot_data.db)",
            value="พร้อมใช้งาน" if self.bot.db.conn is not None else "ยังไม่เชื่อมต่อ ⚠️",
            inline=True,
        )
        if issues:
            embed.add_field(
                name="จุดที่ควรตรวจสอบ ⚠️",
                value="\n".join(f"- {item}" for item in issues)[:1024],
                inline=False,
            )
        else:
            embed.add_field(name="การตั้งค่า", value="ปกติ พร้อมใช้งาน", inline=False)
        return embed

    async def _do_sync(self, guild: discord.Guild | None, scope: str = "guild") -> str:
        scope_clean = scope.strip().lower()
        try:
            if scope_clean == "global":
                synced = await self.bot.tree.sync()
                return f"ซิงก์ Slash Command แบบ Global แล้ว ({len(synced)} คำสั่ง) อาจใช้เวลารอขึ้นสักครู่ครับ"

            target_guild: discord.abc.Snowflake | None = None
            if guild is not None:
                target_guild = guild
            elif self.bot.config.guild_id:
                target_guild = discord.Object(id=self.bot.config.guild_id)

            if target_guild is None:
                synced = await self.bot.tree.sync()
                return f"ไม่พบ Guild ID จึงซิงก์แบบ Global ให้แทน ({len(synced)} คำสั่ง) ครับ"

            if scope_clean == "clear":
                self.bot.tree.clear_commands(guild=target_guild)
                await self.bot.tree.sync(guild=target_guild)
                return "ล้าง Slash Command เฉพาะเซิร์ฟเวอร์นี้แล้วครับ"

            self.bot.tree.copy_global_to(guild=target_guild)
            synced = await self.bot.tree.sync(guild=target_guild)
            return f"ซิงก์ Slash Command เข้าเซิร์ฟเวอร์นี้แล้ว ({len(synced)} คำสั่ง) พร้อมใช้งานทันทีครับ"
        except discord.HTTPException as exc:
            log.exception("Sync failed")
            return f"ซิงก์ไม่ผ่าน ⚠️ `{type(exc).__name__}: {exc}`"

    # ---------- Prefix Commands ----------
    @commands.command(name="ping")
    async def cmd_ping(self, ctx: commands.Context) -> None:
        ping_ms = round(self.bot.latency * 1000) if self.bot.latency == self.bot.latency else 0
        await ctx.reply(f"Pong! ปิง `{ping_ms}ms`", mention_author=False)

    @commands.command(name="status")
    @owner_only_prefix()
    async def cmd_status(self, ctx: commands.Context) -> None:
        await ctx.reply(embed=self._build_status_embed(), mention_author=False)

    @commands.command(name="sync")
    @owner_only_prefix()
    async def cmd_sync(self, ctx: commands.Context, scope: str = "guild") -> None:
        msg = await self._do_sync(ctx.guild, scope)
        await ctx.reply(msg, mention_author=False)

    @commands.command(name="reload_data")
    @owner_only_prefix()
    async def cmd_reload_data(self, ctx: commands.Context) -> None:
        msg = await self._do_reload_data()
        await ctx.reply(msg, mention_author=False)

    # ---------- Slash Fallbacks ----------
    @app_commands.command(name="bot_status", description="เช็กสถานะบอท Uptime / RAM / Cogs (เฉพาะเจ้าของ)")
    @owner_only_slash()
    async def slash_status(self, interaction: discord.Interaction) -> None:
        await interaction.response.send_message(embed=self._build_status_embed(), ephemeral=True)

    @app_commands.command(name="bot_reload_data", description="รีโหลดไฟล์ตั้งค่าใน data/ แบบไม่ต้องรีสตาร์ท (เฉพาะเจ้าของ)")
    @owner_only_slash()
    async def slash_reload_data(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True)
        msg = await self._do_reload_data()
        await interaction.followup.send(msg, ephemeral=True)

    @app_commands.command(name="bot_sync", description="ซิงก์ Slash Commands (เฉพาะเจ้าของ)")
    @app_commands.describe(scope="เลือก guild (ขึ้นทันที) หรือ global")
    @app_commands.choices(
        scope=[
            app_commands.Choice(name="เฉพาะเซิร์ฟเวอร์นี้ (ไว)", value="guild"),
            app_commands.Choice(name="Global ทั้งหมด", value="global"),
        ]
    )
    @owner_only_slash()
    async def slash_sync(
        self,
        interaction: discord.Interaction,
        scope: str = "guild",
    ) -> None:
        await interaction.response.defer(ephemeral=True)
        msg = await self._do_sync(interaction.guild, scope)
        await interaction.followup.send(msg, ephemeral=True)


async def setup(bot: "ServerBot") -> None:
    await bot.add_cog(AdminCog(bot))
