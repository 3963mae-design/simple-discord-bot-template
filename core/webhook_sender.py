"""
core/webhook_sender.py — ตัวช่วยส่งข้อความผ่าน Webhook Persona แบบ cache ใช้ซ้ำ (เบาเครื่อง)
- สร้างและจำ Webhook ประจำห้องไว้ใช้ซ้ำ ไม่สร้างใหม่ทุกครั้งที่ส่ง
- หากขาดสิทธิ์ Manage Webhooks หรือเกิด error จะ fallback กลับไปใช้ channel.send() อัตโนมัติ
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import discord

if TYPE_CHECKING:
    from main import ServerBot

log = logging.getLogger("bot.webhook")

WEBHOOK_NAME = "Server Notice"


class WebhookSender:
    """จัดการ cache และส่งข้อความผ่าน Webhook ประจำห้องพร้อม fallback อัตโนมัติ"""

    def __init__(self, bot: "ServerBot") -> None:
        self.bot = bot
        self._cache: dict[int, discord.Webhook] = {}

    def clear_cache(self, channel_id: int | None = None) -> None:
        if channel_id is None:
            self._cache.clear()
        else:
            self._cache.pop(channel_id, None)

    async def _get_or_create_webhook(self, channel: discord.TextChannel) -> discord.Webhook | None:
        me = channel.guild.me
        if not channel.permissions_for(me).manage_webhooks:
            return None

        cached = self._cache.get(channel.id)
        if cached is not None:
            return cached

        try:
            existing_list = await channel.webhooks()
        except discord.HTTPException as exc:
            log.warning("ดึงรายการ Webhook ใน #%s ไม่ได้: %s", channel.name, exc)
            return None

        bot_id = self.bot.user.id if self.bot.user else None
        for wh in existing_list:
            if wh.token and bot_id and wh.user and wh.user.id == bot_id:
                self._cache[channel.id] = wh
                return wh

        try:
            created = await channel.create_webhook(
                name=WEBHOOK_NAME,
                reason="Lightweight reusable webhook persona",
            )
            self._cache[channel.id] = created
            return created
        except discord.HTTPException as exc:
            log.warning("สร้าง Webhook ใน #%s ไม่ได้ (fallback เป็นบอทปกติ): %s", channel.name, exc)
            return None

    async def send(
        self,
        channel: discord.TextChannel,
        *,
        username: str | None = None,
        avatar_url: str | None = None,
        content: str | None = None,
        embed: discord.Embed | None = None,
        view: discord.ui.View | None = None,
        allowed_mentions: discord.AllowedMentions | None = None,
    ) -> discord.Message:
        """ส่งข้อความผ่าน Webhook Persona หากทำได้ ไม่งั้น fallback เป็น channel.send() อัตโนมัติ"""
        if username:
            resolved_avatar = avatar_url
            if not resolved_avatar:
                if self.bot.theme.thumbnail_url:
                    resolved_avatar = self.bot.theme.thumbnail_url
                elif self.bot.user is not None:
                    resolved_avatar = self.bot.user.display_avatar.url

            for attempt in range(2):
                wh = await self._get_or_create_webhook(channel)
                if wh is None:
                    break

                kwargs: dict[str, Any] = {
                    "wait": True,
                    "username": username[:80],
                }
                if resolved_avatar:
                    kwargs["avatar_url"] = resolved_avatar
                if content is not None:
                    kwargs["content"] = content
                if embed is not None:
                    kwargs["embed"] = embed
                if view is not None:
                    kwargs["view"] = view
                if allowed_mentions is not None:
                    kwargs["allowed_mentions"] = allowed_mentions

                try:
                    return await wh.send(**kwargs)
                except discord.NotFound:
                    self.clear_cache(channel.id)
                    if attempt == 0:
                        continue
                    break
                except discord.HTTPException as exc:
                    log.warning("ส่งผ่าน Webhook ใน #%s ไม่ผ่าน (fallback เป็นบอทปกติ): %s", channel.name, exc)
                    break

        send_kwargs: dict[str, Any] = {}
        if content is not None:
            send_kwargs["content"] = content
        if embed is not None:
            send_kwargs["embed"] = embed
        if view is not None:
            send_kwargs["view"] = view
        if allowed_mentions is not None:
            send_kwargs["allowed_mentions"] = allowed_mentions
        return await channel.send(**send_kwargs)
