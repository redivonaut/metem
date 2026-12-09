"""/attend — officer attendance tracking (present/absent/late).

Records attendance with source='manual_override'. Phase 1 has no voice
channel scan; attendance defaults to the most recent past event, or the
nearest upcoming one if nothing has happened yet."""

import discord
from discord import app_commands
from discord.ext import commands

import db as dbmod
import perms
import utils

STATUSES = {"present": 1, "absent": 0, "late": 1}


class AttendCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="attend",
                          description="Mark a raider's attendance for an event (officer)")
    @app_commands.guild_only()
    @app_commands.describe(
        user="Raider to mark",
        status="Attendance outcome",
        event_id="Event ID (defaults to the most recent past event)",
        note="Optional note",
    )
    @app_commands.choices(status=[
        app_commands.Choice(name="present", value="present"),
        app_commands.Choice(name="absent", value="absent"),
        app_commands.Choice(name="late", value="late"),
    ])
    async def attend(self, interaction: discord.Interaction, user: discord.Member,
                     status: str, event_id: int | None = None, note: str | None = None):
        db_ = self.bot.db
        if not await perms.is_officer(db_, interaction.user):
            await interaction.response.send_message(perms.DENIED, ephemeral=True)
            return
        event = await self._resolve_event(db_, interaction, event_id)
        if event is None:
            return
        player = await dbmod.player_for_discord(db_, user.id, interaction.guild_id)
        if player is None:
            await interaction.response.send_message(
                f"{user.mention} is not on the roster.", ephemeral=True
            )
            return
        now = utils.now_utc_str()
        await db_.execute(
            "INSERT INTO attendance "
            "(event_id, player_id, discord_id, present, source, checked_in_at, note) "
            "VALUES (?, ?, ?, ?, 'manual_override', ?, ?) "
            "ON CONFLICT(event_id, player_id) DO UPDATE SET "
            "present = excluded.present, source = excluded.source, "
            "discord_id = excluded.discord_id, note = excluded.note",
            (event["id"], player["player_id"], user.id, STATUSES[status],
             None if status == "absent" else now, note),
        )
        await db_.commit()
        await interaction.response.send_message(
            f"Marked **{player['main_name']}** as **{status}** for event #{event['id']}.",
            ephemeral=True,
        )

    async def _resolve_event(self, db_, interaction, event_id):
        if event_id is not None:
            cur = await db_.execute(
                "SELECT * FROM raid_events WHERE id = ? AND guild_id = ?",
                (event_id, interaction.guild_id),
            )
            event = await cur.fetchone()
            if event is None:
                await interaction.response.send_message(
                    f"No event #{event_id} in this server.", ephemeral=True
                )
                return None
            return event
        # Most recent past event, else nearest upcoming.
        now = utils.now_utc_str()
        cur = await db_.execute(
            "SELECT * FROM raid_events WHERE guild_id = ? AND scheduled_at < ? "
            "AND status != 'cancelled' ORDER BY scheduled_at DESC LIMIT 1",
            (interaction.guild_id, now),
        )
        event = await cur.fetchone()
        if event is not None:
            return event
        events = await dbmod.upcoming_events(db_, interaction.guild_id, now)
        if not events:
            await interaction.response.send_message(
                "No events found — past or upcoming.", ephemeral=True
            )
            return None
        return events[0]


async def setup(bot: commands.Bot):
    await bot.add_cog(AttendCog(bot))