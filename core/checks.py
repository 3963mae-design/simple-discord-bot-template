"""
core/checks.py — ตัวช่วยเช็กสิทธิ์เจ้าของบอท/แอดมิน และฟังก์ชันจัดข้อความที่ใช้ร่วมกันทุก Cog
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

if TYPE_CHECKING:
    from main import ServerBot


async def is_bot_owner(bot: "ServerBot", user: discord.abc.User) -> bool:
    """ตรวจว่าเป็นเจ้าของบอทจาก OWNER_ID ใน config หรือเจ้าของแอปบน Discord"""
    if bot.config.owner_id and user.id == bot.config.owner_id:
        return True
    if bot.owner_id and user.id == bot.owner_id:
        return True
    if bot.owner_ids and user.id in bot.owner_ids:
        return True
    try:
        return await bot.is_owner(user)
    except Exception:
        return False


async def is_admin_or_owner(bot: "ServerBot", user: discord.abc.User) -> bool:
    """ตรวจว่าเป็นเจ้าของบอทหรือแอดมินเซิร์ฟเวอร์ (Manage Guild / Administrator)"""
    if await is_bot_owner(bot, user):
        return True
    if isinstance(user, discord.Member):
        perms = user.guild_permissions
        return perms.administrator or perms.manage_guild
    return False


def owner_only_prefix():
    """Decorator สำหรับคำสั่ง Prefix เฉพาะเจ้าของบอท"""
    async def predicate(ctx: commands.Context) -> bool:
        bot: ServerBot = ctx.bot  # type: ignore[assignment]
        if await is_bot_owner(bot, ctx.author):
            return True
        raise commands.NotOwner("คำสั่งนี้ใช้ได้เฉพาะเจ้าของบอทครับ")

    return commands.check(predicate)


def owner_only_slash():
    """Decorator สำหรับ Slash Command เฉพาะเจ้าของบอท"""
    async def predicate(interaction: discord.Interaction) -> bool:
        bot: ServerBot = interaction.client  # type: ignore[assignment]
        if await is_bot_owner(bot, interaction.user):
            return True
        raise app_commands.CheckFailure("คำสั่งนี้ใช้ได้เฉพาะเจ้าของบอทครับ")

    return app_commands.check(predicate)


def admin_or_owner_slash():
    """Decorator สำหรับ Slash Command เฉพาะเจ้าของบอทหรือแอดมิน"""
    async def predicate(interaction: discord.Interaction) -> bool:
        bot: ServerBot = interaction.client  # type: ignore[assignment]
        if await is_admin_or_owner(bot, interaction.user):
            return True
        raise app_commands.CheckFailure("คำสั่งนี้ใช้ได้เฉพาะแอดมินหรือเจ้าของบอทครับ")

    return app_commands.check(predicate)


def truncate_text(text: str, limit: int = 1000) -> str:
    """ตัดข้อความยาวเกินกำหนดให้ไม่ล้นขีดจำกัด Embed ของ Discord"""
    if not text:
        return "(ไม่มีข้อความ)"
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 15)].rstrip() + "\n...(ตัดทอน)"
