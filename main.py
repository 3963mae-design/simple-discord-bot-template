"""
main.py — จุดเริ่มต้นหลักของ Simple Discord Bot Template
- โหลดค่า config และตั้งค่า Intents ที่จำเป็น
- เชื่อมต่อ SQLite (core/db.py), โหลดข้อความ/ธีมจาก data/ (core/data_loader.py)
- โหลด Cogs อัตโนมัติจาก cogs/ (ข้ามไฟล์ขึ้นต้นด้วย _)
- ลงทะเบียน Persistent Views ทั้งหมดตอนเปิดบอท
- มี Global Error Handler และ Graceful Shutdown
"""

from __future__ import annotations

import asyncio
import logging
import signal
import sys
import time
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

from config import BASE_DIR, DATA_DIR, DB_PATH, BotConfig
from core.data_loader import DataLoader
from core.db import Database
from core.logger import setup_logging
from core.theme import ThemeManager
from core.webhook_sender import WebhookSender


def discover_cog_extensions(base_dir: Path = BASE_DIR) -> list[str]:
    """ค้นหาไฟล์ Cog ทั้งหมดใน cogs/ (ข้ามไฟล์ขึ้นต้นด้วย _)"""
    folder = base_dir / "cogs"
    if not folder.is_dir():
        return []
    return [
        f"cogs.{file_path.stem}"
        for file_path in sorted(folder.glob("*.py"))
        if not file_path.name.startswith("_")
    ]


class ServerBot(commands.Bot):
    """คลาสหลักของบอท รวม config, db, data_loader, theme และ webhooks ไว้ในที่เดียว"""

    def __init__(self, config: BotConfig) -> None:
        intents = discord.Intents.default()
        intents.guilds = True
        intents.members = True
        intents.message_content = True

        super().__init__(
            command_prefix=config.command_prefix,
            intents=intents,
            help_command=None,
        )
        self.config = config
        self.db = Database(DB_PATH)
        self.data = DataLoader(DATA_DIR)
        self.theme = ThemeManager(self.data)
        self.webhooks = WebhookSender(self)
        self.started_monotonic = time.monotonic()
        self.log = logging.getLogger("bot.main")

    async def setup_hook(self) -> None:
        # 1. เชื่อมต่อ SQLite (bot_data.db)
        self.db.connect()
        self.log.info("เชื่อมต่อฐานข้อมูล %s เรียบร้อย (WAL mode)", DB_PATH.name)

        # 2. โหลดไฟล์ตั้งค่าใน data/
        ok_files, errors = self.data.reload_all()
        self.log.info("โหลดไฟล์ใน data/ ผ่าน %d ไฟล์", len(ok_files))
        for fname, err in errors.items():
            self.log.warning("ไฟล์ data/%s มีปัญหา: %s", fname, err)

        # 3. โหลด Cogs อัตโนมัติจาก cogs/
        for ext in discover_cog_extensions(BASE_DIR):
            try:
                await self.load_extension(ext)
                self.log.info("โหลด Cog: %s", ext)
            except Exception as exc:
                self.log.exception("โหลด Cog %s ไม่สำเร็จ: %s", ext, exc)

        # 4. ลงทะเบียน Persistent Views ทั้งหมด
        self._register_persistent_views()

        # 5. ลงทะเบียน Global Slash Error Handler
        self.tree.on_error = self.on_app_command_error

        # 6. ซิงก์ Slash Command เข้า Guild ทันทีถ้าตั้ง GUILD_ID ไว้
        if self.config.guild_id:
            try:
                guild_obj = discord.Object(id=self.config.guild_id)
                self.tree.copy_global_to(guild=guild_obj)
                synced = await self.tree.sync(guild=guild_obj)
                self.log.info("ซิงก์ Slash Commands เข้า Guild %s แล้ว (%d คำสั่ง)", self.config.guild_id, len(synced))
            except discord.HTTPException as exc:
                self.log.warning("ซิงก์ Slash Commands อัตโนมัติไม่ผ่าน (ลองใช้ !sync ทีหลัง): %s", exc)
        else:
            self.log.warning("ยังไม่ตั้ง GUILD_ID ใน .env — หลังเปิดบอทให้พิมพ์ !sync ในเซิร์ฟเวอร์เพื่อให้ Slash Command ขึ้นทันที")

    def _register_persistent_views(self) -> None:
        from cogs.announce import AnnounceAckView
        from cogs.giveaway import GiveawayJoinView
        from cogs.ticket import TicketCloseView, TicketOpenView

        self.add_view(AnnounceAckView(self))
        self.add_view(TicketOpenView(self))
        self.add_view(TicketCloseView(self))
        self.add_view(GiveawayJoinView(self))
        self.log.info("ลงทะเบียน Persistent Views ครบแล้ว")

    async def on_ready(self) -> None:
        assert self.user is not None
        self.log.info("บอทออนไลน์แล้ว: %s (ID: %s) | อยู่ %d เซิร์ฟเวอร์", self.user, self.user.id, len(self.guilds))
        if not self.config.owner_id:
            self.log.warning("ยังไม่ตั้ง OWNER_ID ใน .env (ระบบจะใช้เจ้าของแอป Discord แทน)")

    async def on_command_error(self, ctx: commands.Context, error: commands.CommandError) -> None:
        if isinstance(error, commands.CommandNotFound):
            return
        if isinstance(error, commands.NotOwner):
            msg = "คำสั่งนี้ใช้ได้เฉพาะเจ้าของบอทครับ"
        elif isinstance(error, commands.MissingRequiredArgument):
            msg = f"ใส่ค่าไม่ครบครับ ขาด `{error.param.name}`"
        elif isinstance(error, commands.CheckFailure):
            msg = "คุณไม่มีสิทธิ์ใช้คำสั่งนี้ครับ"
        else:
            orig = getattr(error, "original", error)
            self.log.exception("Prefix command error (%s): %s", ctx.command, orig)
            msg = f"คำสั่งมีปัญหา ⚠️ `{type(orig).__name__}: {orig}`"

        try:
            await ctx.reply(msg, mention_author=False)
        except discord.HTTPException:
            pass

    async def on_app_command_error(
        self,
        interaction: discord.Interaction,
        error: app_commands.AppCommandError,
    ) -> None:
        if isinstance(error, app_commands.CheckFailure):
            msg = str(error) or "คุณไม่มีสิทธิ์ใช้คำสั่งนี้ครับ"
        elif isinstance(error, app_commands.CommandOnCooldown):
            msg = f"ใจเย็นครับ รออีก {error.retry_after:.0f} วิค่อยกดใหม่นะ"
        else:
            orig = getattr(error, "original", error)
            self.log.exception("Slash command error (%s): %s", interaction.command, orig)
            msg = f"เกิดข้อผิดพลาด ⚠️ `{type(orig).__name__}: {orig}`"

        try:
            if interaction.response.is_done():
                await interaction.followup.send(msg, ephemeral=True)
            else:
                await interaction.response.send_message(msg, ephemeral=True)
        except discord.HTTPException:
            pass

    async def close(self) -> None:
        self.log.info("กำลังปิดบอทอย่างปลอดภัย...")
        try:
            await super().close()
        finally:
            self.db.close()
            self.log.info("ปิดฐานข้อมูลเรียบร้อย")


async def _start_with_signals(bot: ServerBot, token: str, log: logging.Logger) -> None:
    loop = asyncio.get_running_loop()

    def _signal_handler(sig_name: str) -> None:
        log.info("ได้รับสัญญาณ %s — กำลังปิดบอท...", sig_name)
        if not bot.is_closed():
            asyncio.create_task(bot.close())

    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, _signal_handler, sig.name)
        except (NotImplementedError, RuntimeError):
            pass

    try:
        async with bot:
            await bot.start(token)
    finally:
        if not bot.is_closed():
            await bot.close()


async def _run_bot() -> int:
    config = BotConfig.from_env()
    log = setup_logging(config.log_level)

    if config.dotenv_loaded:
        log.info("โหลดค่าตั้งต้นจากไฟล์ .env แล้ว")

    if not config.token or config.token == "your_bot_token_here":
        log.error("ไม่พบ DISCORD_TOKEN — กรุณาตั้งค่าในไฟล์ .env หรือ Environment Variables ก่อนรัน")
        return 1

    try:
        bot = ServerBot(config)
        await _start_with_signals(bot, config.token, log)
        return 0
    except discord.PrivilegedIntentsRequired:
        log.error(
            "เปิดบอทไม่ได้: ยังไม่ได้เปิด Privileged Intents ที่จำเป็น!\n"
            "  -> ไปที่ Discord Developer Portal > เลือกแอปบอท > เมนู Bot\n"
            "  -> เปิด 'SERVER MEMBERS INTENT' และ 'MESSAGE CONTENT INTENT' แล้วกด Save Changes"
        )
        return 1
    except discord.LoginFailure:
        log.error("DISCORD_TOKEN ไม่ถูกต้องหรือหมดอายุครับ กรุณาตรวจสอบโทเค็นใน Developer Portal")
        return 1
    except asyncio.CancelledError:
        return 0


def main() -> None:
    try:
        exit_code = asyncio.run(_run_bot())
    except KeyboardInterrupt:
        exit_code = 0
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
