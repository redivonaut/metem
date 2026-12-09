"""Phase 2 — read-only voice attendance scanning.

Every LOOP_MINUTES, for each guild with voice scan enabled, events whose
raid window is currently live (scheduled within the last RAID_WINDOW_HOURS
hours) are scanned: linked raiders sitting in the configured raid voice
channel are marked present with source='voice_scan'. The bot never joins
a voice channel and never overwrites a manual /attend override."""

import logging
from datetime import datetime, timedelta, timezone

import discord
from discord.ext import commands, tasks

import db as dbmod
import utils

log = logging.getLogger("metem.voice")

LOOP_MINUTES = 5
RAID_WINDOW_HOURS = 6  # an event counts as "live" this long after its start


async def record_voice_presence(db, guild_id: int, event_id: int,
                                participants, now_str: str) -> list[str]:
    """Mark linked participants (Discord user ids) present for an event.

    Returns the names of players newly marked. Existing manual_override
    rows are left untouched; rows already marked by a previous scan keep
    their original checked_in_at."""
    marked: list[str] = []
    for discord_id in participants:
        player = await dbmod.player_for_discord(db, discord_id, guild_id)
        if player is None:
            continue
        cur = await db.execute(
            "SELECT source FROM attendance WHERE event_id = ? AND player_id = ?",
            (event_id, player["player_id"]),
        )
        row = await cur.fetchone()
        if row is not None and row["source"] == "manual_override":
            continue
        await db.execute(
            "INSERT INTO attendance "
            "(event_id, player_id, discord_id, present, source, checked_in_at) "
            "VALUES (?, ?, ?, 1, 'voice_scan', ?) "
            "ON CONFLICT(event_id, player_id) DO UPDATE SET "
            "present = 1, source = 'voice_scan', discord_id = excluded.discord_id "
            "WHERE attendance.source != 'manual_override'",
            (event_id, player["player_id"], discord_id, now_str),
        )
        marked.append(player["main_name"])
    await db.commit()
    return marked


class VoiceScanCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.scan_loop.start()

    async def cog_unload(self):
        self.scan_loop.cancel()

    @tasks.loop(minutes=LOOP_MINUTES)
    async def scan_loop(self):
        now_dt = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        now_str = utils.fmt_utc(now_dt)
        cutoff = utils.fmt_utc(now_dt - timedelta(hours=RAID_WINDOW_HOURS))

        for guild in self.bot.guilds:
            try:
                await self._scan_guild(guild, now_str, cutoff)
            except Exception:  # one bad guild must not kill the loop
                log.exception("voice scan failed for guild %s", guild.id)

    @scan_loop.before_loop
    async def _before(self):
        await self.bot.wait_until_ready()

    async def _scan_guild(self, guild: discord.Guild, now_str: str, cutoff: str):
        static = await dbmod.get_static(self.bot.db, guild.id)
        if static is None or not static["voice_scan_enabled"]:
            return
        vc_id = static["raid_vc_channel_id"]
        if vc_id is None:
            return  # nothing to scan; fall back to manual /attend

        cur = await self.bot.db.execute(
            "SELECT * FROM raid_events WHERE guild_id = ? "
            "AND scheduled_at <= ? AND scheduled_at >= ? "
            "AND status IN ('upcoming', 'active') "
            "ORDER BY scheduled_at DESC",
            (guild.id, now_str, cutoff),
        )
        events = await cur.fetchall()
        if not events:
            return

        # Everyone linked to a roster in the raid VC right now (AFK included:
        # being connected is the check; the bot never moves anyone).
        participants = {
            vs.user.id
            for vs in guild.voice_states.values()
            if vs.user is not None and not vs.user.bot and vs.channel_id == vc_id
        }

        for event in events:
            marked = await record_voice_presence(
                self.bot.db, guild.id, event["id"], participants, now_str
            )
            await self.bot.db.execute(
                "UPDATE raid_events SET last_voice_scan_at = ? WHERE id = ?",
                (now_str, event["id"]),
            )
            if marked:
                log.info("guild %s event %s: voice scan marked %s",
                         guild.id, event["id"], ", ".join(marked))
        await self.bot.db.commit()


async def setup(bot: commands.Bot):
    await bot.add_cog(VoiceScanCog(bot))