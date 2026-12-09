"""Reminder loop — pings @here in the raid channel ahead of each event.

Offsets come from `statics.reminder_offsets` (JSON list of minutes before
start, default [1440, 60, 15]). Sent offsets are tracked per event in
`raid_events.reminders_sent` so reminders are never duplicated. The loop
runs every 5 minutes for accuracy (the plan's 15-minute loop would let
short-notice reminders fire late)."""

import json
from datetime import datetime, timezone

from discord.ext import tasks, commands

import db as dbmod
import utils

LOOP_MINUTES = 5
SCAN_HORIZON_HOURS = 30


class RemindersCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        self.reminder_loop.change_interval(minutes=LOOP_MINUTES)

    async def cog_load(self):
        self.reminder_loop.start()

    async def cog_unload(self):
        self.reminder_loop.cancel()

    @tasks.loop(minutes=LOOP_MINUTES)
    async def reminder_loop(self):
        now = datetime.now(timezone.utc)
        now_str = utils.fmt_utc(now)
        for guild in self.bot.guilds:
            try:
                await self._sweep_guild(guild, now, now_str)
            except Exception:  # keep the loop alive on per-guild errors
                print(f"reminder sweep failed for guild {guild.id}")

    async def _sweep_guild(self, guild, now, now_str):
        db_ = self.bot.db
        static = await dbmod.get_static(db_, guild.id)
        if static is None or not static["raid_channel_id"]:
            return
        try:
            offsets = json.loads(static["reminder_offsets"])
        except (json.JSONDecodeError, TypeError):
            offsets = [1440, 60, 15]
        channel = guild.get_channel(static["raid_channel_id"])
        if channel is None:
            return
        events = await dbmod.upcoming_events(db_, guild.id, now_str,
                                             within_hours=SCAN_HORIZON_HOURS)
        for event in events:
            dt = utils.parse_event_dt(event["scheduled_at"])
            minutes_until = (dt - now).total_seconds() / 60.0
            try:
                sent = set(json.loads(event["reminders_sent"]))
            except (json.JSONDecodeError, TypeError):
                sent = set()
            due = [o for o in offsets
                   if o not in sent and minutes_until <= o]
            if not due:
                continue
            epoch = utils.to_epoch(dt)
            cur = await db_.execute(
                "SELECT name FROM raid_series WHERE id = ?", (event["series_id"],)
            )
            row = await cur.fetchone()
            title = row["name"] if row else "Raid"
            await channel.send(
                f"@here **{title}** starts <t:{epoch}:F> (<t:{epoch}:R>)"
            )
            sent.update(due)
            await db_.execute(
                "UPDATE raid_events SET reminders_sent = ? WHERE id = ?",
                (json.dumps(sorted(sent)), event["id"]),
            )
            await db_.commit()

    @reminder_loop.before_loop
    async def before_reminder_loop(self):
        await self.bot.wait_until_ready()


async def setup(bot: commands.Bot):
    await bot.add_cog(RemindersCog(bot))