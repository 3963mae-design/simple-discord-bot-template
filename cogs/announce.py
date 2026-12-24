"""
cogs/announce.py — ระบบประกาศแทนแอดมิน
- /announce: สร้าง Embed ประกาศพร้อมหน้าพรีวิวยืนยัน + ปุ่มนับยอด + เลือก Webhook Persona
- /say: ส่งข้อความหรือ Reply ข้อความในห้องแทนแอดมิน
- /schedule_announce, /schedule_list, /schedule_cancel: ตั้งเวลาประกาศล่วงหน้าลง SQLite
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands, tasks

from config import get_timezone
from core.checks import admin_or_owner_slash

if TYPE_CHECKING:
    from main import ServerBot

log = logging.getLogger("bot.announce")

MENTION_CHOICES = [
    app_commands.Choice(name="ไม่แท็กใคร", value="none"),
    app_commands.Choice(name="@everyone", value="everyone"),
    app_commands.Choice(name="@here", value="here"),
    app_commands.Choice(name="🔔 ยศแจ้งเตือนประกาศ", value="role:notify_announce"),
    app_commands.Choice(name="🎉 ยศแจ้งเตือนกิจกรรม", value="role:notify_event"),
]

PERSONA_CHOICES = [
    app_commands.Choice(name="Server Notice (Webhook)", value="webhook"),
    app_commands.Choice(name="บอทปกติ", value="bot"),
]


def validate_http_url(url: str | None) -> str | None:
    """ตรวจสอบว่า URL เป็น http/https ที่ใช้งานได้ คืนค่า None หากว่างหรือรูปแบบไม่ถูกต้อง"""
    if not url:
        return None
    cleaned = url.strip()
    if cleaned.startswith(("http://", "https://")) and " " not in cleaned:
        return cleaned
    return None


def parse_schedule_datetime(
    raw: str,
    tz_name: str = "Asia/Bangkok",
    *,
    now_utc: datetime | None = None,
) -> tuple[datetime, str]:
    """แปลงเวลา 'YYYY-MM-DD HH:MM' ตามโซนเวลาที่กำหนดเป็น (dt_utc, display_local)

    Raises:
        ValueError: เมื่อรูปแบบเวลาผิดหรือเวลาที่ตั้งผ่านไปแล้ว
    """
    tz = get_timezone(tz_name)
    dt_local = datetime.strptime(raw.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=tz)
    dt_utc = dt_local.astimezone(timezone.utc)
    ref_now = now_utc if now_utc is not None else datetime.now(timezone.utc)
    if dt_utc <= ref_now:
        raise ValueError("เวลาที่ตั้งผ่านไปแล้วครับ ตั้งเป็นอนาคตนะ")
    return dt_utc, dt_local.strftime("%Y-%m-%d %H:%M")


def _resolve_mention_text(bot: "ServerBot", guild: discord.Guild, mention_value: str) -> str:
    if mention_value == "everyone":
        return "@everyone"
    if mention_value == "here":
        return "@here"
    if mention_value.startswith("role:"):
        role_key = mention_value.split(":", 1)[1]
        role_id = bot.data.get_role_id(role_key)
        if role_id:
            role = guild.get_role(role_id)
            if role is not None:
                return role.mention
    return ""


def _build_announce_embed(
    bot: "ServerBot",
    title: str,
    body: str,
    image_url: str | None = None,
) -> discord.Embed:
    formatted_body = body.replace("\\n", "\n").strip()
    footer_label = bot.data.get_msg("announce", "footer_label", "Notice")
    embed = bot.theme.make_embed(
        title=title.strip() or None,
        description=formatted_body,
        kind="accent",
        footer_extra=footer_label,
        include_divider=True,
        use_default_thumbnail=True,
    )
    if image_url:
        url = image_url.strip()
        if url.startswith(("http://", "https://")):
            embed.set_image(url=url)
    return embed


class AnnounceAckView(discord.ui.View):
    """Persistent View สำหรับปุ่มนับยอดใต้ประกาศ"""

    def __init__(self, bot: "ServerBot", label: str | None = None, count: int = 0) -> None:
        super().__init__(timeout=None)
        self.bot = bot
        resolved_label = label or bot.data.get_msg("announce", "default_ack_label", "รับทราบ / สนใจ")
        self.ack_button.label = f"{resolved_label[:70]} ({count})"

    @discord.ui.button(
        label="รับทราบ / สนใจ (0)",
        style=discord.ButtonStyle.primary,
        custom_id="tpl:announce:ack",
    )
    async def ack_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if interaction.message is None:
            await interaction.response.send_message("ไม่พบข้อความประกาศนี้ครับ", ephemeral=True)
            return

        msg_id = interaction.message.id
        meta = self.bot.db.get_ack_message(msg_id)
        default_label = self.bot.data.get_msg("announce", "default_ack_label", "รับทราบ / สนใจ")
        base_label = meta["label"] if meta else default_label
        if meta is None and interaction.guild is not None:
            self.bot.db.register_ack_message(msg_id, interaction.guild.id, interaction.channel_id or 0, base_label)

        added, total = self.bot.db.toggle_ack_click(msg_id, interaction.user.id)
        updated_view = AnnounceAckView(self.bot, label=base_label, count=total)
        try:
            await interaction.message.edit(view=updated_view)
        except discord.HTTPException:
            pass

        reply_text = (
            self.bot.data.get_msg("announce", "ack_added_reply", "ลงชื่อรับทราบเรียบร้อยครับ")
            if added
            else self.bot.data.get_msg("announce", "ack_removed_reply", "ยกเลิกการลงชื่อแล้วครับ")
        )
        await interaction.response.send_message(reply_text, ephemeral=True)


class AnnouncePreviewView(discord.ui.View):
    """หน้าพรีวิวพร้อมปุ่มยืนยันส่งจริงหรือยกเลิก (timeout 5 นาที)"""

    def __init__(
        self,
        bot: "ServerBot",
        author_id: int,
        target_channel: discord.TextChannel,
        title: str,
        body: str,
        image_url: str | None,
        mention_text: str,
        ack_enabled: bool,
        ack_label: str,
        use_webhook: bool = True,
        schedule_at_utc: datetime | None = None,
        schedule_display: str | None = None,
    ) -> None:
        super().__init__(timeout=300)
        self.bot = bot
        self.author_id = author_id
        self.target_channel = target_channel
        self.title = title
        self.body = body
        self.image_url = image_url
        self.mention_text = mention_text
        self.ack_enabled = ack_enabled
        self.ack_label = ack_label
        self.use_webhook = use_webhook
        self.schedule_at_utc = schedule_at_utc
        self.schedule_display = schedule_display

        self.confirm_btn.label = bot.data.get_msg("announce", "confirm_button", "ยืนยันส่งประกาศ")[:80]
        self.cancel_btn.label = bot.data.get_msg("announce", "cancel_button", "ยกเลิก")[:80]

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.author_id:
            await interaction.response.send_message("ปุ่มนี้เฉพาะคนเปิดคำสั่งกดได้ครับ", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="ยืนยันส่งประกาศ", style=discord.ButtonStyle.success)
    async def confirm_btn(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        self.stop()

        if self.schedule_at_utc is not None:
            sched_id = self.bot.db.add_scheduled_announce(
                guild_id=self.target_channel.guild.id,
                channel_id=self.target_channel.id,
                author_id=interaction.user.id,
                title=self.title,
                content=self.body,
                image_url=self.image_url,
                mention_text=self.mention_text or None,
                ack_enabled=self.ack_enabled,
                ack_label=self.ack_label,
                send_at_iso=self.schedule_at_utc.isoformat(),
                use_webhook=self.use_webhook,
            )
            await interaction.response.edit_message(
                content=(
                    f"ตั้งเวลาส่งประกาศ `#{sched_id}` เรียบร้อยครับ\n"
                    f"ห้อง: {self.target_channel.mention} • เวลา: `{self.schedule_display}`"
                ),
                embed=None,
                view=None,
            )
            return

        embed = _build_announce_embed(self.bot, self.title, self.body, self.image_url)
        view: discord.ui.View | None = (
            AnnounceAckView(self.bot, label=self.ack_label, count=0) if self.ack_enabled else None
        )
        allowed = discord.AllowedMentions(everyone=True, roles=True, users=True)
        webhook_name = self.bot.data.get_msg("announce", "webhook_name", "Server Notice")

        try:
            sent_msg = await self.bot.webhooks.send(
                self.target_channel,
                username=webhook_name if self.use_webhook else None,
                content=self.mention_text or None,
                embed=embed,
                view=view,
                allowed_mentions=allowed,
            )
            if self.ack_enabled:
                self.bot.db.register_ack_message(
                    sent_msg.id,
                    self.target_channel.guild.id,
                    self.target_channel.id,
                    self.ack_label,
                )
            await interaction.response.edit_message(
                content=f"ส่งประกาศไปที่ {self.target_channel.mention} เสร็จแล้วครับ",
                embed=None,
                view=None,
            )
        except discord.Forbidden:
            await interaction.response.edit_message(
                content=f"ส่งข้อความลง {self.target_channel.mention} ไม่ได้ บอทสิทธิ์ไม่พอครับ ⚠️",
                embed=None,
                view=None,
            )
        except discord.HTTPException as exc:
            await interaction.response.edit_message(
                content=f"ส่งประกาศไม่ผ่าน ⚠️ `{exc}`",
                embed=None,
                view=None,
            )

    @discord.ui.button(label="ยกเลิก", style=discord.ButtonStyle.secondary)
    async def cancel_btn(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        self.stop()
        await interaction.response.edit_message(content="ยกเลิกการส่งประกาศแล้วครับ", embed=None, view=None)


class AnnounceModal(discord.ui.Modal, title="เขียนข้อความประกาศ"):
    """Modal ให้แอดมินพิมพ์หัวข้อและเนื้อหาประกาศหลายบรรทัด"""

    announce_title = discord.ui.TextInput(
        label="หัวข้อประกาศ",
        placeholder="ใส่หัวข้อสั้นๆ ชัดเจน",
        required=True,
        max_length=200,
    )
    announce_body = discord.ui.TextInput(
        label="เนื้อหาประกาศ (ขึ้นบรรทัดใหม่ได้เลย)",
        style=discord.TextStyle.paragraph,
        placeholder="พิมพ์เนื้อหาประกาศตรงนี้ครับ...",
        required=True,
        max_length=3500,
    )

    def __init__(
        self,
        bot: "ServerBot",
        target_channel: discord.TextChannel,
        mention_text: str,
        image_url: str | None,
        ack_enabled: bool,
        ack_label: str,
        use_webhook: bool = True,
        schedule_at_utc: datetime | None = None,
        schedule_display: str | None = None,
    ) -> None:
        super().__init__()
        self.bot = bot
        self.target_channel = target_channel
        self.mention_text = mention_text
        self.image_url = image_url
        self.ack_enabled = ack_enabled
        self.ack_label = ack_label
        self.use_webhook = use_webhook
        self.schedule_at_utc = schedule_at_utc
        self.schedule_display = schedule_display

    async def on_submit(self, interaction: discord.Interaction) -> None:
        title_val = str(self.announce_title.value).strip()
        body_val = str(self.announce_body.value).strip()
        embed = _build_announce_embed(self.bot, title_val, body_val, self.image_url)
        webhook_name = self.bot.data.get_msg("announce", "webhook_name", "Server Notice")

        header_lines = [
            "**พรีวิวประกาศก่อนส่งจริง**",
            f"ห้องปลายทาง: {self.target_channel.mention}",
            f"ผู้ส่ง: {f'{webhook_name} (Webhook)' if self.use_webhook else 'บอทปกติ'}",
            f"แท็ก: {self.mention_text if self.mention_text else 'ไม่แท็ก'}",
            f"ปุ่มนับยอด: {'เปิด (' + self.ack_label + ')' if self.ack_enabled else 'ปิด'}",
        ]
        if self.schedule_display:
            header_lines.append(f"ตั้งเวลาส่ง: `{self.schedule_display}` (Asia/Bangkok)")

        view = AnnouncePreviewView(
            bot=self.bot,
            author_id=interaction.user.id,
            target_channel=self.target_channel,
            title=title_val,
            body=body_val,
            image_url=self.image_url,
            mention_text=self.mention_text,
            ack_enabled=self.ack_enabled,
            ack_label=self.ack_label,
            use_webhook=self.use_webhook,
            schedule_at_utc=self.schedule_at_utc,
            schedule_display=self.schedule_display,
        )
        await interaction.response.send_message(
            content="\n".join(header_lines),
            embed=embed,
            view=view,
            ephemeral=True,
        )


class AnnounceCog(commands.Cog, name="AnnounceCog"):
    """คำสั่งประกาศ /announce, /say และตั้งเวลาประกาศล่วงหน้า"""

    def __init__(self, bot: "ServerBot") -> None:
        self.bot = bot
        self.scheduler_loop.start()

    def cog_unload(self) -> None:
        self.scheduler_loop.cancel()

    @tasks.loop(seconds=30)
    async def scheduler_loop(self) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        due_items = self.bot.db.get_due_scheduled_announces(now_iso)
        webhook_name = self.bot.data.get_msg("announce", "webhook_name", "Server Notice")
        default_ack = self.bot.data.get_msg("announce", "default_ack_label", "รับทราบ / สนใจ")

        for item in due_items:
            sched_id = int(item["id"])
            try:
                guild = self.bot.get_guild(int(item["guild_id"]))
                if guild is None:
                    continue
                channel = guild.get_channel(int(item["channel_id"]))
                if not isinstance(channel, discord.TextChannel):
                    self.bot.db.mark_scheduled_announce_sent(sched_id)
                    continue

                if not self.bot.db.mark_scheduled_announce_sent(sched_id):
                    continue

                embed = _build_announce_embed(self.bot, item["title"], item["content"], item.get("image_url"))
                ack_enabled = bool(item["ack_enabled"])
                ack_label = item.get("ack_label") or default_ack
                use_webhook = bool(item.get("use_webhook", 1))
                view = AnnounceAckView(self.bot, label=ack_label, count=0) if ack_enabled else None

                sent_msg = await self.bot.webhooks.send(
                    channel,
                    username=webhook_name if use_webhook else None,
                    content=item.get("mention_text") or None,
                    embed=embed,
                    view=view,
                    allowed_mentions=discord.AllowedMentions(everyone=True, roles=True, users=True),
                )
                if ack_enabled:
                    self.bot.db.register_ack_message(sent_msg.id, guild.id, channel.id, ack_label)
                log.info("ส่งประกาศตั้งเวลา #%s ลง #%s แล้ว", sched_id, channel.name)
            except (discord.Forbidden, discord.HTTPException) as exc:
                log.error("ส่งประกาศตั้งเวลา #%s ไม่ผ่าน: %s", sched_id, exc)
            except Exception as exc:
                log.exception("เกิดข้อผิดพลาดระหว่างส่งประกาศตั้งเวลา #%s: %s", sched_id, exc)

    @scheduler_loop.before_loop
    async def _before_scheduler(self) -> None:
        await self.bot.wait_until_ready()

    @app_commands.command(name="announce", description="สร้าง Embed ประกาศพร้อมหน้าพรีวิวก่อนส่งจริง")
    @app_commands.describe(
        channel="ห้องปลายทาง (ไม่เลือกจะใช้ห้อง announcements)",
        mention="เลือกแท็กคนในห้อง",
        persona="เลือกชื่อผู้ส่ง (Webhook หรือบอทปกติ)",
        ack_button="ใส่ปุ่มนับยอดใต้ประกาศไหม",
        ack_label="ข้อความบนปุ่มนับยอด",
        image_url="ลิงก์รูปภาพประกอบ (ถ้ามี)",
    )
    @app_commands.choices(mention=MENTION_CHOICES, persona=PERSONA_CHOICES)
    @admin_or_owner_slash()
    async def slash_announce(
        self,
        interaction: discord.Interaction,
        channel: discord.TextChannel | None = None,
        mention: str = "none",
        persona: str = "webhook",
        ack_button: bool = False,
        ack_label: str | None = None,
        image_url: str | None = None,
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("ใช้คำสั่งนี้ในเซิร์ฟเวอร์เท่านั้นครับ", ephemeral=True)
            return

        target = channel
        if target is None:
            ann_id = self.bot.data.get_channel_id("announcements")
            found = interaction.guild.get_channel(ann_id) if ann_id else None
            target = found if isinstance(found, discord.TextChannel) else None
        if target is None and isinstance(interaction.channel, discord.TextChannel):
            target = interaction.channel
        if target is None:
            await interaction.response.send_message("ไม่พบห้องปลายทางครับ กรุณาเลือกห้องในคำสั่ง", ephemeral=True)
            return

        default_ack = self.bot.data.get_msg("announce", "default_ack_label", "รับทราบ / สนใจ")
        resolved_ack = (ack_label.strip()[:60] if ack_label else "") or default_ack
        mention_text = _resolve_mention_text(self.bot, interaction.guild, mention)

        modal = AnnounceModal(
            bot=self.bot,
            target_channel=target,
            mention_text=mention_text,
            image_url=image_url,
            ack_enabled=ack_button,
            ack_label=resolved_ack,
            use_webhook=(persona == "webhook"),
        )
        await interaction.response.send_modal(modal)

    @app_commands.command(name="say", description="ส่งข้อความหรือ Reply แทนแอดมินผ่านบอท")
    @app_commands.describe(
        message="ข้อความที่จะส่ง (ใส่ \\n เพื่อขึ้นบรรทัดใหม่ได้)",
        channel="ห้องปลายทาง (ไม่เลือกจะส่งห้องปัจจุบัน)",
        reply_to_id="ID ข้อความที่อยากให้บอท Reply (ถ้ามี)",
    )
    @admin_or_owner_slash()
    async def slash_say(
        self,
        interaction: discord.Interaction,
        message: str,
        channel: discord.TextChannel | None = None,
        reply_to_id: str | None = None,
    ) -> None:
        target = channel or (interaction.channel if isinstance(interaction.channel, discord.TextChannel) else None)
        if target is None:
            await interaction.response.send_message("ส่งข้อความในห้องนี้ไม่ได้ครับ", ephemeral=True)
            return

        content = message.replace("\\n", "\n")
        reference = None
        if reply_to_id:
            cleaned = reply_to_id.strip()
            if not cleaned.isdigit():
                await interaction.response.send_message("`reply_to_id` ต้องเป็นตัวเลข ID ข้อความนะครับ", ephemeral=True)
                return
            try:
                ref_msg = await target.fetch_message(int(cleaned))
                reference = ref_msg.to_reference(fail_if_not_exists=False)
            except discord.HTTPException:
                await interaction.response.send_message("หาข้อความที่จะ Reply ไม่เจอครับ เช็ก ID กับห้องอีกทีนะ", ephemeral=True)
                return

        try:
            await target.send(content=content, reference=reference)
            await interaction.response.send_message(f"ส่งข้อความลง {target.mention} แล้วครับ", ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message("บอทไม่มีสิทธิ์ส่งข้อความในห้องนั้นครับ ⚠️", ephemeral=True)
        except discord.HTTPException as exc:
            await interaction.response.send_message(f"ส่งข้อความไม่ผ่าน ⚠️ `{exc}`", ephemeral=True)

    @app_commands.command(name="schedule_announce", description="ตั้งเวลาส่งประกาศล่วงหน้า (เก็บใน DB รีสตาร์ทไม่หาย)")
    @app_commands.describe(
        send_at="วันเวลาส่ง (รูปแบบ YYYY-MM-DD HH:MM เวลาไทย เช่น 2026-12-25 20:00)",
        channel="ห้องปลายทาง (ไม่เลือกจะใช้ announcements)",
        mention="เลือกแท็กคนในห้อง",
        persona="เลือกชื่อผู้ส่ง (Webhook หรือบอทปกติ)",
        ack_button="ใส่ปุ่มนับยอดไหม",
        ack_label="ข้อความบนปุ่มนับยอด",
        image_url="ลิงก์รูปภาพประกอบ (ถ้ามี)",
    )
    @app_commands.choices(mention=MENTION_CHOICES, persona=PERSONA_CHOICES)
    @admin_or_owner_slash()
    async def slash_schedule_announce(
        self,
        interaction: discord.Interaction,
        send_at: str,
        channel: discord.TextChannel | None = None,
        mention: str = "none",
        persona: str = "webhook",
        ack_button: bool = False,
        ack_label: str | None = None,
        image_url: str | None = None,
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("ใช้คำสั่งนี้ในเซิร์ฟเวอร์เท่านั้นครับ", ephemeral=True)
            return

        if image_url and validate_http_url(image_url) is None:
            await interaction.response.send_message(
                "ลิงก์รูปภาพ `image_url` ต้องขึ้นต้นด้วย `http://` หรือ `https://` และไม่มีช่องว่างครับ",
                ephemeral=True,
            )
            return

        try:
            dt_utc, schedule_display = parse_schedule_datetime(send_at, self.bot.config.timezone)
        except ValueError as exc:
            err_msg = str(exc)
            if "ผ่านไปแล้ว" in err_msg:
                await interaction.response.send_message(err_msg, ephemeral=True)
            else:
                await interaction.response.send_message(
                    "รูปแบบเวลาผิดครับ ใช้ `YYYY-MM-DD HH:MM` เช่น `2026-12-25 20:00`",
                    ephemeral=True,
                )
            return

        target = channel
        if target is None:
            ann_id = self.bot.data.get_channel_id("announcements")
            found = interaction.guild.get_channel(ann_id) if ann_id else None
            target = found if isinstance(found, discord.TextChannel) else None
        if target is None and isinstance(interaction.channel, discord.TextChannel):
            target = interaction.channel
        if target is None:
            await interaction.response.send_message("ไม่พบห้องปลายทางครับ", ephemeral=True)
            return

        default_ack = self.bot.data.get_msg("announce", "default_ack_label", "รับทราบ / สนใจ")
        resolved_ack = (ack_label.strip()[:60] if ack_label else "") or default_ack
        mention_text = _resolve_mention_text(self.bot, interaction.guild, mention)

        modal = AnnounceModal(
            bot=self.bot,
            target_channel=target,
            mention_text=mention_text,
            image_url=validate_http_url(image_url),
            ack_enabled=ack_button,
            ack_label=resolved_ack,
            use_webhook=(persona == "webhook"),
            schedule_at_utc=dt_utc,
            schedule_display=schedule_display,
        )
        await interaction.response.send_modal(modal)

    @app_commands.command(name="schedule_list", description="ดูคิวประกาศที่ตั้งเวลาไว้")
    @admin_or_owner_slash()
    async def slash_schedule_list(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("ใช้คำสั่งนี้ในเซิร์ฟเวอร์เท่านั้นครับ", ephemeral=True)
            return
        rows = self.bot.db.list_pending_scheduled_announces(interaction.guild.id)
        if not rows:
            await interaction.response.send_message("ยังไม่มีประกาศที่ตั้งเวลาไว้ครับ", ephemeral=True)
            return

        bkk_tz = get_timezone(self.bot.config.timezone)
        lines: list[str] = []
        for r in rows[:15]:
            dt_utc = datetime.fromisoformat(r["send_at"])
            dt_str = dt_utc.astimezone(bkk_tz).strftime("%Y-%m-%d %H:%M")
            lines.append(f"• `#{r['id']}` | `{dt_str}` | <#{r['channel_id']}> | {r['title']}")

        embed = self.bot.theme.make_embed(
            title="คิวประกาศที่รอส่ง (เวลาไทย)",
            description="\n".join(lines),
            kind="primary",
            footer_extra="Schedule",
            include_divider=True,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @app_commands.command(name="schedule_cancel", description="ยกเลิกประกาศที่ตั้งเวลาไว้ตามเลขคิว")
    @app_commands.describe(schedule_id="เลขคิวจาก /schedule_list")
    @admin_or_owner_slash()
    async def slash_schedule_cancel(self, interaction: discord.Interaction, schedule_id: int) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("ใช้คำสั่งนี้ในเซิร์ฟเวอร์เท่านั้นครับ", ephemeral=True)
            return
        ok = self.bot.db.cancel_scheduled_announce(schedule_id, interaction.guild.id)
        if ok:
            await interaction.response.send_message(f"ยกเลิกคิวประกาศ `#{schedule_id}` แล้วครับ", ephemeral=True)
        else:
            await interaction.response.send_message(f"ไม่พบคิว `#{schedule_id}` ที่รอส่งครับ", ephemeral=True)


async def setup(bot: "ServerBot") -> None:
    await bot.add_cog(AnnounceCog(bot))
