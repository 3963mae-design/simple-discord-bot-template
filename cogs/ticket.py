"""
cogs/ticket.py — ระบบ Ticket ติดต่อแอดมินแบบห้องส่วนตัว
- Persistent View ปุ่มเปิด Ticket และปุ่มปิด Ticket (รีสตาร์ทบอทก็ยังกดได้)
- สร้างห้องส่วนตัวเห็นเฉพาะผู้เปิด แอดมิน และบอท
- ก่อนปิดจะสรุปข้อความล่าสุด (สูงสุด 50 ข้อความ) ส่งเข้าห้อง admin_log
"""

from __future__ import annotations

import io
import logging
import re
from datetime import datetime
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from config import get_timezone
from core.checks import admin_or_owner_slash, is_admin_or_owner, truncate_text

if TYPE_CHECKING:
    from main import ServerBot

log = logging.getLogger("bot.ticket")

_SLUG_RE = re.compile(r"[^a-z0-9-]+")


def ticket_channel_name(name: str, user_id: int) -> str:
    """สร้างชื่อห้อง Ticket ที่ปลอดภัยตามกฎชื่อ Channel ของ Discord"""
    base = _SLUG_RE.sub("-", name.lower()).strip("-")
    if not base:
        base = str(user_id)[-6:]
    return f"ticket-{base[:18]}"


def _ticket_channel_name(member: discord.Member) -> str:
    return ticket_channel_name(member.name, member.id)


def format_transcript_line(
    timestamp_str: str,
    author_name: str,
    content: str,
    attachment_urls: list[str] | None = None,
    embed_title: str | None = None,
) -> str:
    """จัดรูปแบบข้อความ 1 บรรทัดสำหรับสรุป Ticket Log"""
    text = (content or "").strip()
    if attachment_urls:
        att_text = ", ".join(attachment_urls)
        text = f"{text} [ไฟล์แนบ: {att_text}]".strip()
    if not text and embed_title is not None:
        text = f"[Embed: {embed_title or 'ไม่มีหัวข้อ'}]"
    return f"[{timestamp_str}] {author_name}: {text or '(ว่าง)'}"


class TicketCloseView(discord.ui.View):
    """Persistent View ปุ่มปิด Ticket ภายในห้องส่วนตัว"""

    def __init__(self, bot: "ServerBot") -> None:
        super().__init__(timeout=None)
        self.bot = bot
        self.close_ticket_btn.label = bot.data.get_msg("ticket", "close_button", "ปิด Ticket")[:80]

    @discord.ui.button(
        label="ปิด Ticket",
        style=discord.ButtonStyle.danger,
        custom_id="tpl:ticket:close",
    )
    async def close_ticket_btn(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if interaction.guild is None or not isinstance(interaction.channel, discord.TextChannel):
            await interaction.response.send_message("ใช้ปุ่มนี้ได้เฉพาะในห้อง Ticket ครับ", ephemeral=True)
            return

        channel = interaction.channel
        ticket = self.bot.db.get_ticket(channel.id)
        if ticket is None:
            await interaction.response.send_message("ห้องนี้ไม่ได้อยู่ในระบบ Ticket ครับ", ephemeral=True)
            return
        if ticket.get("status") == "closed":
            await interaction.response.send_message("Ticket ห้องนี้กำลังปิดหรือถูกปิดไปแล้วครับ", ephemeral=True)
            return

        is_admin = await is_admin_or_owner(self.bot, interaction.user)
        if interaction.user.id != int(ticket["user_id"]) and not is_admin:
            await interaction.response.send_message("ปิดได้เฉพาะคนเปิดห้องหรือแอดมินครับ", ephemeral=True)
            return

        await interaction.response.send_message("กำลังบันทึกประวัติแล้วปิดห้องครับ...")

        bkk_tz = get_timezone(self.bot.config.timezone)
        lines: list[str] = []
        try:
            history_msgs = [m async for m in channel.history(limit=50, oldest_first=True)]
            for msg in history_msgs:
                ts = msg.created_at.astimezone(bkk_tz).strftime("%H:%M")
                att_urls = [a.url for a in msg.attachments] if msg.attachments else None
                embed_title = msg.embeds[0].title if msg.embeds else None
                lines.append(
                    format_transcript_line(
                        ts,
                        msg.author.display_name,
                        msg.content,
                        attachment_urls=att_urls,
                        embed_title=embed_title,
                    )
                )
        except (discord.Forbidden, discord.HTTPException) as exc:
            lines.append(f"(ดึงประวัติข้อความไม่สำเร็จ: {exc})")

        transcript_text = "\n".join(lines) if lines else "(ไม่มีข้อความในห้อง)"
        log_ch_id = self.bot.data.get_channel_id("admin_log")
        log_ch = interaction.guild.get_channel(log_ch_id) if log_ch_id else None
        if isinstance(log_ch, discord.TextChannel):
            opener_id = int(ticket["user_id"])
            embed = self.bot.theme.make_embed(
                title=f"ปิด Ticket: #{channel.name}",
                kind="primary",
                footer_extra=self.bot.data.get_msg("ticket", "log_footer_label", "Ticket Log"),
                timestamp=datetime.now(bkk_tz),
            )
            embed.add_field(name="คนเปิด", value=f"<@{opener_id}> (`{opener_id}`)", inline=True)
            embed.add_field(name="คนปิด", value=f"{interaction.user.mention}", inline=True)
            embed.add_field(
                name="สรุปข้อความล่าสุด",
                value=f"```\n{truncate_text(transcript_text, 950)}\n```",
                inline=False,
            )

            file_obj = None
            if len(transcript_text) > 900:
                buf = io.BytesIO(transcript_text.encode("utf-8"))
                file_obj = discord.File(buf, filename=f"{channel.name}_log.txt")

            try:
                if file_obj is not None:
                    await log_ch.send(embed=embed, file=file_obj)
                else:
                    await log_ch.send(embed=embed)
            except (discord.Forbidden, discord.HTTPException) as exc:
                log.warning("ส่งสรุป Ticket เข้า admin_log ไม่ได้: %s", exc)

        self.bot.db.close_ticket(channel.id, closed_by=interaction.user.id)
        try:
            await channel.delete(reason=f"Ticket closed by {interaction.user}")
        except (discord.Forbidden, discord.HTTPException) as exc:
            log.warning("ลบห้อง Ticket %s ไม่ได้: %s", channel.id, exc)


class TicketOpenView(discord.ui.View):
    """Persistent View ปุ่มเปิด Ticket"""

    def __init__(self, bot: "ServerBot") -> None:
        super().__init__(timeout=None)
        self.bot = bot
        self.open_ticket_btn.label = bot.data.get_msg("ticket", "open_button", "เปิดห้องคุยกับแอดมิน")[:80]

    @discord.ui.button(
        label="เปิดห้องคุยกับแอดมิน",
        style=discord.ButtonStyle.primary,
        custom_id="tpl:ticket:open",
    )
    async def open_ticket_btn(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if interaction.guild is None or not isinstance(interaction.user, discord.Member):
            await interaction.response.send_message("ใช้ปุ่มนี้ได้เฉพาะในเซิร์ฟเวอร์ครับ", ephemeral=True)
            return

        guild = interaction.guild
        member = interaction.user

        existing = self.bot.db.get_open_ticket_by_user(guild.id, member.id)
        if existing is not None:
            existing_ch = guild.get_channel(int(existing["channel_id"]))
            if existing_ch is not None:
                await interaction.response.send_message(
                    f"คุณมีห้องที่เปิดไว้อยู่แล้วครับ เข้าไปคุยที่ {existing_ch.mention} ได้เลย",
                    ephemeral=True,
                )
                return
            self.bot.db.close_ticket(int(existing["channel_id"]))

        if not guild.me.guild_permissions.manage_channels:
            await interaction.response.send_message(
                "บอทยังไม่มีสิทธิ์สร้างห้องครับ กรุณาให้แอดมินเช็กสิทธิ์ `Manage Channels` ⚠️",
                ephemeral=True,
            )
            return

        await interaction.response.defer(ephemeral=True)

        overwrites: dict[discord.Role | discord.Member, discord.PermissionOverwrite] = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            member: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                read_message_history=True,
                attach_files=True,
            ),
            guild.me: discord.PermissionOverwrite(
                view_channel=True,
                send_messages=True,
                manage_channels=True,
                read_message_history=True,
            ),
        }
        for role in guild.roles:
            if not role.is_default() and (role.permissions.administrator or role.permissions.manage_guild):
                overwrites[role] = discord.PermissionOverwrite(
                    view_channel=True,
                    send_messages=True,
                    read_message_history=True,
                )

        parent_cat = None
        cat_id = self.bot.data.get_category_id("ticket")
        if cat_id:
            cat = guild.get_channel(cat_id)
            if isinstance(cat, discord.CategoryChannel):
                parent_cat = cat
        if parent_cat is None and isinstance(interaction.channel, discord.TextChannel):
            parent_cat = interaction.channel.category

        try:
            ticket_ch = await guild.create_text_channel(
                name=_ticket_channel_name(member),
                category=parent_cat,
                overwrites=overwrites,
                reason=f"Ticket opened by {member}",
            )
        except (discord.Forbidden, discord.HTTPException) as exc:
            await interaction.followup.send(f"สร้างห้อง Ticket ไม่สำเร็จ ⚠️ `{exc}`", ephemeral=True)
            return

        self.bot.db.create_ticket(ticket_ch.id, guild.id, member.id)

        embed = self.bot.theme.make_embed(
            title=self.bot.data.get_msg("ticket", "room_title", "ห้องคุยกับแอดมิน"),
            description=self.bot.data.get_msg(
                "ticket",
                "room_description",
                "สวัสดีครับ {mention} พิมพ์เรื่องที่ต้องการสอบถามทิ้งไว้ได้เลย เดี๋ยวแอดมินเข้ามาดูแลให้ครับ\nคุยเสร็จแล้วกดปุ่ม **ปิด Ticket** ด้านล่างนะ",
                mention=member.mention,
            ),
            kind="primary",
            footer_extra=self.bot.data.get_msg("ticket", "footer_label", "Ticket"),
            include_divider=True,
        )
        close_view = TicketCloseView(self.bot)
        self.bot.add_view(close_view)
        try:
            await ticket_ch.send(content=member.mention, embed=embed, view=close_view)
        except (discord.Forbidden, discord.HTTPException) as exc:
            log.warning("ส่งข้อความต้อนรับในห้อง Ticket ไม่สำเร็จ: %s", exc)
        await interaction.followup.send(f"เปิดห้องให้แล้วครับ เข้าไปคุยที่ {ticket_ch.mention} ได้เลย", ephemeral=True)


class TicketCog(commands.Cog, name="TicketCog"):
    """จัดการระบบ Ticket ติดต่อแอดมิน"""

    def __init__(self, bot: "ServerBot") -> None:
        self.bot = bot

    def build_panel_embed(self) -> discord.Embed:
        return self.bot.theme.make_embed(
            title=self.bot.data.get_msg("ticket", "panel_title", "ติดต่อแอดมิน"),
            description=self.bot.data.get_msg(
                "ticket",
                "panel_description",
                "มีปัญหา สอบถาม หรือแจ้งเรื่องต่างๆ กดปุ่มด้านล่างเพื่อเปิดห้องส่วนตัวได้เลยครับ\nห้องที่เปิดจะเห็นเฉพาะคุณกับแอดมินเท่านั้น",
            ),
            kind="primary",
            footer_extra=self.bot.data.get_msg("ticket", "footer_label", "Ticket"),
            include_divider=True,
            use_default_thumbnail=True,
        )

    async def ensure_panel(
        self,
        guild: discord.Guild,
        channel: discord.TextChannel | None = None,
        force_new: bool = False,
    ) -> str | None:
        target = channel
        if target is None:
            ch_id = self.bot.data.get_channel_id("ticket")
            found = guild.get_channel(ch_id) if ch_id else None
            target = found if isinstance(found, discord.TextChannel) else None
        if target is None:
            return None

        if self.bot.data.get_channel_id("ticket") != target.id:
            self.bot.data.set_channel_id("ticket", target.id)

        embed = self.build_panel_embed()
        view = TicketOpenView(self.bot)
        self.bot.add_view(view)

        msg_id = self.bot.data.get_panel_id("ticket_message_id")
        if msg_id and not force_new:
            try:
                existing = await target.fetch_message(msg_id)
                await existing.edit(embed=embed, view=view)
                return f"อัปเดต Panel Ticket เดิมใน {target.mention} แล้วครับ"
            except discord.NotFound:
                pass
            except (discord.Forbidden, discord.HTTPException) as exc:
                return f"อัปเดต Panel Ticket ไม่ผ่าน: {exc}"

        try:
            sent = await target.send(embed=embed, view=view)
            self.bot.data.set_panel_id("ticket_message_id", sent.id)
            return f"ส่ง Panel Ticket ใน {target.mention} แล้วครับ"
        except (discord.Forbidden, discord.HTTPException) as exc:
            return f"ส่ง Panel Ticket ไม่ได้: {exc}"

    async def refresh_after_reload(self) -> bool:
        """อัปเดตข้อความ/ธีมของ Panel Ticket เดิมเมื่อใช้ !reload_data"""
        guild_id = self.bot.config.guild_id or self.bot.data.server_ids.get("guild_id")
        if not guild_id:
            return False
        guild = self.bot.get_guild(int(guild_id))
        if guild is None:
            return False
        ch_id = self.bot.data.get_channel_id("ticket")
        msg_id = self.bot.data.get_panel_id("ticket_message_id")
        if not ch_id or not msg_id:
            return False
        channel = guild.get_channel(ch_id)
        if not isinstance(channel, discord.TextChannel):
            return False
        try:
            msg = await channel.fetch_message(msg_id)
            await msg.edit(embed=self.build_panel_embed(), view=TicketOpenView(self.bot))
            return True
        except discord.HTTPException:
            return False

    @app_commands.command(name="ticket_panel", description="ส่งหรืออัปเดตปุ่มเปิด Ticket ในห้องที่เลือก")
    @app_commands.describe(
        channel="ห้องที่จะวางปุ่ม Ticket (ไม่เลือกจะใช้ห้อง ticket ใน server_ids.json หรือห้องปัจจุบัน)",
        force_new="True = ส่งข้อความใหม่, False = อัปเดตข้อความเดิม",
    )
    @admin_or_owner_slash()
    async def slash_ticket_panel(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel | None = None,
        force_new: bool = False,
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("ใช้คำสั่งนี้ในเซิร์ฟเวอร์เท่านั้นครับ", ephemeral=True)
            return

        target = channel
        if target is None and not self.bot.data.get_channel_id("ticket"):
            if isinstance(interaction.channel, discord.TextChannel):
                target = interaction.channel

        await interaction.response.defer(ephemeral=True)
        res = await self.ensure_panel(interaction.guild, channel=target, force_new=force_new)
        if not res:
            await interaction.followup.send(
                "ไม่พบห้องปลายทางครับ กรุณาเลือก `channel` หรือตั้งค่า `channels.ticket` ใน `data/server_ids.json`",
                ephemeral=True,
            )
            return
        await interaction.followup.send(res, ephemeral=True)


async def setup(bot: "ServerBot") -> None:
    await bot.add_cog(TicketCog(bot))
