"""
cogs/giveaway.py — ระบบจัดกิจกรรม / แจกของรางวัลแบบเรียบง่าย ใช้งานได้จริง
- /giveaway_create: สร้างกิจกรรม กำหนดชื่อของรางวัล ระยะเวลา และจำนวนผู้โชคดี
- ปุ่มกดลงชื่อแบบ Persistent View (รีสตาร์ทบอทก็ยังกดได้ เก็บข้อมูลใน SQLite)
- สุ่มผู้โชคดีและประกาศผลอัตโนมัติเมื่อครบเวลา
- /giveaway_end, /giveaway_reroll, /giveaway_list: จัดการกิจกรรมสำหรับแอดมิน
"""

from __future__ import annotations

import logging
import random
from collections.abc import Sequence
from datetime import datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

import discord
from discord import app_commands
from discord.ext import commands, tasks

from core.checks import admin_or_owner_slash

if TYPE_CHECKING:
    from main import ServerBot

log = logging.getLogger("bot.giveaway")


def pick_winners(
    entries: Sequence[int],
    winner_count: int,
    *,
    rng: random.Random | None = None,
) -> list[int]:
    """สุ่มผู้โชคดีโดยไม่ซ้ำรายชื่อ รองรับการฉีด RNG สำหรับ Unit Test"""
    if winner_count <= 0 or not entries:
        return []
    unique_entries = list(dict.fromkeys(int(uid) for uid in entries))
    chooser = rng if rng is not None else random
    k = min(int(winner_count), len(unique_entries))
    return chooser.sample(unique_entries, k=k)


def _build_giveaway_embed(
    bot: "ServerBot",
    *,
    giveaway_id: int,
    prize: str,
    description: str,
    host_id: int,
    winner_count: int,
    end_at_utc: datetime,
    participant_count: int,
    ended: bool = False,
    winners: list[int] | None = None,
) -> discord.Embed:
    end_ts = int(end_at_utc.timestamp())
    footer_label = bot.data.get_msg("giveaway", "footer_label", "Giveaway")

    lines: list[str] = []
    if description.strip():
        lines.append(description.strip())
        lines.append("")

    if ended:
        winner_text = ", ".join(f"<@{uid}>" for uid in winners) if winners else "ไม่มีผู้เข้าร่วม"
        lines.append(f"**ผู้โชคดี:** {winner_text}")
        lines.append(f"**สิ้นสุดเมื่อ:** <t:{end_ts}:F>")
    else:
        lines.append(f"**ปิดรับลงชื่อ:** <t:{end_ts}:R> (<t:{end_ts}:f>)")

    lines.append(f"**จำนวนรางวัล:** {winner_count} รางวัล")
    lines.append(f"**ผู้เข้าร่วม:** {participant_count} คน")
    lines.append(f"**ผู้จัดกิจกรรม:** <@{host_id}>")

    title_prefix = "🏁 จบกิจกรรมแล้ว" if ended else "🎁 กิจกรรมแจกของรางวัล"
    return bot.theme.make_embed(
        title=f"{title_prefix} — {prize}",
        description="\n".join(lines),
        kind="primary" if ended else "accent",
        footer_extra=f"{footer_label} #{giveaway_id}",
        include_divider=True,
        use_default_thumbnail=True,
    )


class GiveawayJoinView(discord.ui.View):
    """Persistent View ปุ่มกดเข้าร่วมกิจกรรม"""

    def __init__(
        self,
        bot: "ServerBot",
        count: int = 0,
        *,
        ended: bool = False,
    ) -> None:
        super().__init__(timeout=None)
        self.bot = bot
        if ended:
            ended_label = bot.data.get_msg("giveaway", "ended_button", "จบกิจกรรมแล้ว")
            self.join_button.label = f"{ended_label[:65]} ({count})"
            self.join_button.style = discord.ButtonStyle.secondary
            self.join_button.disabled = True
        else:
            join_label = bot.data.get_msg("giveaway", "join_button", "เข้าร่วมกิจกรรม")
            self.join_button.label = f"{join_label[:65]} ({count})"

    @discord.ui.button(
        label="เข้าร่วมกิจกรรม (0)",
        style=discord.ButtonStyle.success,
        emoji="🎉",
        custom_id="tpl:giveaway:join",
    )
    async def join_button(
        self,
        interaction: discord.Interaction,
        button: discord.ui.Button,
    ) -> None:
        if interaction.message is None:
            await interaction.response.send_message("ไม่พบข้อความกิจกรรมนี้ครับ", ephemeral=True)
            return

        gw = self.bot.db.get_giveaway_by_message(interaction.message.id)
        if gw is None:
            await interaction.response.send_message("ไม่พบข้อมูลกิจกรรมนี้ในระบบครับ", ephemeral=True)
            return

        end_at_utc = datetime.fromisoformat(gw["end_at"])
        if gw["ended"] or datetime.now(timezone.utc) >= end_at_utc:
            await interaction.response.send_message("กิจกรรมนี้จบลงแล้วครับ", ephemeral=True)
            return

        joined, total = self.bot.db.toggle_giveaway_entry(int(gw["id"]), interaction.user.id)

        embed = _build_giveaway_embed(
            self.bot,
            giveaway_id=int(gw["id"]),
            prize=str(gw["prize"]),
            description=str(gw["description"] or ""),
            host_id=int(gw["host_id"]),
            winner_count=int(gw["winner_count"]),
            end_at_utc=end_at_utc,
            participant_count=total,
            ended=False,
        )
        updated_view = GiveawayJoinView(self.bot, count=total, ended=False)
        try:
            await interaction.message.edit(embed=embed, view=updated_view)
        except discord.HTTPException:
            pass

        reply_text = (
            self.bot.data.get_msg("giveaway", "joined_reply", "ลงชื่อเข้าร่วมกิจกรรมเรียบร้อยแล้วครับ ขอให้โชคดี!")
            if joined
            else self.bot.data.get_msg("giveaway", "left_reply", "ยกเลิกการลงชื่อออกจากกิจกรรมแล้วครับ")
        )
        await interaction.response.send_message(reply_text, ephemeral=True)


class GiveawayCog(commands.Cog, name="GiveawayCog"):
    """ระบบสร้างกิจกรรมแจกของรางวัล สุ่มผู้โชคดี และประกาศผลอัตโนมัติ"""

    def __init__(self, bot: "ServerBot") -> None:
        self.bot = bot
        self.giveaway_loop.start()

    def cog_unload(self) -> None:
        self.giveaway_loop.cancel()

    async def _finalize_giveaway(self, gw: dict[str, Any]) -> list[int]:
        """ปิดกิจกรรม สุ่มผู้โชคดี อัปเดต Embed และประกาศผลในห้อง"""
        gw_id = int(gw["id"])
        if not self.bot.db.mark_giveaway_ended(gw_id):
            log.info("กิจกรรม #%s ถูกปิดไปแล้วโดยงานอื่น ข้ามการสุ่มซ้ำ", gw_id)
            return []

        entries = self.bot.db.get_giveaway_entries(gw_id)
        winner_count = max(1, int(gw["winner_count"]))
        winners = pick_winners(entries, winner_count)

        guild = self.bot.get_guild(int(gw["guild_id"]))
        if guild is None:
            return winners
        channel = guild.get_channel(int(gw["channel_id"]))
        if not isinstance(channel, discord.TextChannel):
            return winners

        end_at_utc = datetime.fromisoformat(gw["end_at"])
        ended_embed = _build_giveaway_embed(
            self.bot,
            giveaway_id=gw_id,
            prize=str(gw["prize"]),
            description=str(gw["description"] or ""),
            host_id=int(gw["host_id"]),
            winner_count=winner_count,
            end_at_utc=end_at_utc,
            participant_count=len(entries),
            ended=True,
            winners=winners,
        )
        ended_view = GiveawayJoinView(self.bot, count=len(entries), ended=True)

        msg_id = gw.get("message_id")
        if msg_id:
            try:
                orig_msg = await channel.fetch_message(int(msg_id))
                await orig_msg.edit(embed=ended_embed, view=ended_view)
            except (discord.NotFound, discord.Forbidden, discord.HTTPException) as exc:
                log.warning("อัปเดตข้อความกิจกรรม #%s ไม่ได้: %s", gw_id, exc)

        if winners:
            mentions = ", ".join(f"<@{uid}>" for uid in winners)
            announce_text = self.bot.data.get_msg(
                "giveaway",
                "winner_announce",
                "🎉 ขอแสดงความยินดีกับผู้โชคดีรางวัล **{prize}**: {winners}",
                prize=gw["prize"],
                winners=mentions,
            )
        else:
            announce_text = self.bot.data.get_msg(
                "giveaway",
                "no_participants",
                "ไม่มีผู้เข้าร่วมกิจกรรม **{prize}** จึงไม่สามารถสุ่มผู้โชคดีได้ครับ",
                prize=gw["prize"],
            )

        try:
            await channel.send(content=announce_text)
        except (discord.Forbidden, discord.HTTPException) as exc:
            log.warning("ประกาศผลกิจกรรม #%s ไม่สำเร็จ: %s", gw_id, exc)

        log.info("จบกิจกรรม #%s (%s) — ผู้เข้าร่วม %d คน, ผู้โชคดี %d คน", gw_id, gw["prize"], len(entries), len(winners))
        return winners

    @tasks.loop(seconds=15)
    async def giveaway_loop(self) -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        due_list = self.bot.db.get_due_giveaways(now_iso)
        for gw in due_list:
            try:
                await self._finalize_giveaway(gw)
            except Exception as exc:
                log.exception("ปิดกิจกรรม #%s เกิดข้อผิดพลาด: %s", gw.get("id"), exc)

    @giveaway_loop.before_loop
    async def _before_giveaway_loop(self) -> None:
        await self.bot.wait_until_ready()

    @app_commands.command(name="giveaway_create", description="สร้างกิจกรรมแจกของรางวัลพร้อมปุ่มกดลงชื่อ")
    @app_commands.describe(
        prize="ชื่อของรางวัลหรือชื่อกิจกรรม",
        duration_minutes="ระยะเวลากิจกรรม (นาที) เช่น 60 = 1 ชั่วโมง",
        winners="จำนวนผู้โชคดี (ค่าเริ่มต้น 1)",
        channel="ห้องที่จะโพสต์กิจกรรม (ไม่เลือกจะใช้ห้อง giveaway หรือห้องปัจจุบัน)",
        description="รายละเอียดเพิ่มเติมหรือเงื่อนไข (ถ้ามี)",
    )
    @admin_or_owner_slash()
    async def slash_giveaway_create(
        self,
        interaction: discord.Interaction,
        prize: str,
        duration_minutes: app_commands.Range[int, 1, 43200],
        winners: app_commands.Range[int, 1, 50] = 1,
        channel: discord.TextChannel | None = None,
        description: str = "",
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("ใช้คำสั่งนี้ในเซิร์ฟเวอร์เท่านั้นครับ", ephemeral=True)
            return

        target = channel
        if target is None:
            gw_ch_id = self.bot.data.get_channel_id("giveaway")
            found = interaction.guild.get_channel(gw_ch_id) if gw_ch_id else None
            target = found if isinstance(found, discord.TextChannel) else None
        if target is None and isinstance(interaction.channel, discord.TextChannel):
            target = interaction.channel
        if target is None:
            await interaction.response.send_message("ไม่พบห้องปลายทางครับ กรุณาเลือกห้องในคำสั่ง", ephemeral=True)
            return

        end_at_utc = datetime.now(timezone.utc) + timedelta(minutes=int(duration_minutes))
        prize_clean = prize.strip()[:150]
        desc_clean = description.replace("\\n", "\n").strip()[:1000]

        gw_id = self.bot.db.create_giveaway(
            guild_id=interaction.guild.id,
            channel_id=target.id,
            host_id=interaction.user.id,
            prize=prize_clean,
            description=desc_clean,
            winner_count=int(winners),
            end_at_iso=end_at_utc.isoformat(),
        )

        embed = _build_giveaway_embed(
            self.bot,
            giveaway_id=gw_id,
            prize=prize_clean,
            description=desc_clean,
            host_id=interaction.user.id,
            winner_count=int(winners),
            end_at_utc=end_at_utc,
            participant_count=0,
            ended=False,
        )
        view = GiveawayJoinView(self.bot, count=0, ended=False)

        try:
            sent_msg = await target.send(embed=embed, view=view)
        except discord.Forbidden:
            self.bot.db.mark_giveaway_ended(gw_id)
            await interaction.response.send_message(
                f"บอทไม่มีสิทธิ์ส่งข้อความใน {target.mention} ครับ ⚠️",
                ephemeral=True,
            )
            return
        except discord.HTTPException as exc:
            self.bot.db.mark_giveaway_ended(gw_id)
            await interaction.response.send_message(f"สร้างกิจกรรมไม่ผ่าน ⚠️ `{exc}`", ephemeral=True)
            return

        self.bot.db.set_giveaway_message_id(gw_id, sent_msg.id)
        await interaction.response.send_message(
            f"สร้างกิจกรรม `#{gw_id}` (**{prize_clean}**) ลงห้อง {target.mention} เรียบร้อยครับ",
            ephemeral=True,
        )

    @app_commands.command(name="giveaway_end", description="ปิดกิจกรรมและสุ่มผู้โชคดีทันที")
    @app_commands.describe(giveaway_id="เลขรหัสกิจกรรม (ดูได้จาก Footer หรือ /giveaway_list)")
    @admin_or_owner_slash()
    async def slash_giveaway_end(self, interaction: discord.Interaction, giveaway_id: int) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("ใช้คำสั่งนี้ในเซิร์ฟเวอร์เท่านั้นครับ", ephemeral=True)
            return

        gw = self.bot.db.get_giveaway(giveaway_id)
        if gw is None or int(gw["guild_id"]) != interaction.guild.id:
            await interaction.response.send_message(f"ไม่พบกิจกรรม `#{giveaway_id}` ในเซิร์ฟเวอร์นี้ครับ", ephemeral=True)
            return
        if gw["ended"]:
            await interaction.response.send_message(f"กิจกรรม `#{giveaway_id}` จบไปแล้วครับ", ephemeral=True)
            return

        await interaction.response.defer(ephemeral=True)
        winners = await self._finalize_giveaway(gw)
        await interaction.followup.send(
            f"ปิดกิจกรรม `#{giveaway_id}` แล้วครับ (สุ่มได้ผู้โชคดี {len(winners)} คน)",
            ephemeral=True,
        )

    @app_commands.command(name="giveaway_reroll", description="สุ่มผู้โชคดีใหม่จากกิจกรรมที่จบไปแล้ว")
    @app_commands.describe(
        giveaway_id="เลขรหัสกิจกรรม",
        winners="จำนวนผู้โชคดีที่ต้องการสุ่มใหม่ (ค่าเริ่มต้น 1)",
    )
    @admin_or_owner_slash()
    async def slash_giveaway_reroll(
        self,
        interaction: discord.Interaction,
        giveaway_id: int,
        winners: app_commands.Range[int, 1, 20] = 1,
    ) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("ใช้คำสั่งนี้ในเซิร์ฟเวอร์เท่านั้นครับ", ephemeral=True)
            return

        gw = self.bot.db.get_giveaway(giveaway_id)
        if gw is None or int(gw["guild_id"]) != interaction.guild.id:
            await interaction.response.send_message(f"ไม่พบกิจกรรม `#{giveaway_id}` ในเซิร์ฟเวอร์นี้ครับ", ephemeral=True)
            return
        if not gw["ended"]:
            await interaction.response.send_message("กิจกรรมนี้ยังไม่จบครับ ใช้ `/giveaway_end` เพื่อปิดก่อนนะ", ephemeral=True)
            return

        entries = self.bot.db.get_giveaway_entries(giveaway_id)
        if not entries:
            await interaction.response.send_message("กิจกรรมนี้ไม่มีรายชื่อผู้เข้าร่วมครับ", ephemeral=True)
            return

        picked = pick_winners(entries, int(winners))
        mentions = ", ".join(f"<@{uid}>" for uid in picked)
        await interaction.response.send_message(
            f"🎲 สุ่มผู้โชคดีใหม่สำหรับกิจกรรม `#{giveaway_id}` (**{gw['prize']}**): {mentions}"
        )

    @app_commands.command(name="giveaway_list", description="ดูรายการกิจกรรมที่กำลังเปิดรับลงชื่ออยู่")
    @admin_or_owner_slash()
    async def slash_giveaway_list(self, interaction: discord.Interaction) -> None:
        if interaction.guild is None:
            await interaction.response.send_message("ใช้คำสั่งนี้ในเซิร์ฟเวอร์เท่านั้นครับ", ephemeral=True)
            return

        rows = self.bot.db.list_active_giveaways(interaction.guild.id)
        if not rows:
            await interaction.response.send_message("ยังไม่มีกิจกรรมที่กำลังเปิดอยู่ครับ", ephemeral=True)
            return

        lines: list[str] = []
        for gw in rows[:15]:
            end_ts = int(datetime.fromisoformat(gw["end_at"]).timestamp())
            count = self.bot.db.get_giveaway_entry_count(int(gw["id"]))
            lines.append(
                f"• `#{gw['id']}` | **{gw['prize']}** | <#{gw['channel_id']}> | "
                f"ผู้เข้าร่วม {count} คน | ปิด <t:{end_ts}:R>"
            )

        embed = self.bot.theme.make_embed(
            title="กิจกรรมที่กำลังเปิดรับลงชื่อ",
            description="\n".join(lines),
            kind="primary",
            footer_extra="Giveaway List",
            include_divider=True,
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: "ServerBot") -> None:
    await bot.add_cog(GiveawayCog(bot))
