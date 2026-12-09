"""/summary — post a raid summary to the officer channel.

Defaults to the most recent completed/past event: RSVP names by status
plus manually recorded attendance."""

import discord
from discord import app_commands
from discord.ext import commands

import db as dbmod
import perms
import utils

ORDER = [("yes", "✅ Yes"), ("maybe", "❓ Maybe"), ("late", "⏰ Late"), ("no", "❌ No")]


class SummaryCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="summary",
                          description="Post an event summary to the officer channel (officer)")
    @app_commands.guild_only()
    @app_commands.describe(event_id="Event ID (defaults to the most recent past event)")
    async def summary(self, interaction: discord.Interaction, event_id: int | None = None):
        db_ = self.bot.db
        if not await perms.is_officer(db_, interaction.user):
            await interaction.response.send_message(perms.DENIED, ephemeral=True)
            return

        event = await self._resolve_event(db_, interaction, event_id)
        if event is None:
            return

        embed = await build_summary_embed(db_, interaction.guild_id, event)
        await interaction.response.send_message("Summary posted.", ephemeral=True)

        static = await dbmod.get_static(db_, interaction.guild_id)
        channel = None
        if static is not None and static["officer_channel_id"]:
            channel = self.bot.get_channel(static["officer_channel_id"])
        if channel is None:
            channel = interaction.channel
        try:
            await channel.send(embed=embed)
        except discord.HTTPException:
            await interaction.followup.send("Could not post the summary.", ephemeral=True)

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
        now = utils.now_utc_str()
        cur = await db_.execute(
            "SELECT * FROM raid_events WHERE guild_id = ? AND scheduled_at < ? "
            "AND status != 'cancelled' ORDER BY scheduled_at DESC LIMIT 1",
            (interaction.guild_id, now),
        )
        event = await cur.fetchone()
        if event is not None:
            return event
        await interaction.response.send_message(
            "No past events to summarize yet.", ephemeral=True
        )
        return None


async def build_summary_embed(db, guild_id: int, event) -> discord.Embed:
    dt = utils.parse_event_dt(event["scheduled_at"])
    epoch = utils.to_epoch(dt)
    cur = await db.execute("SELECT name FROM raid_series WHERE id = ?", (event["series_id"],))
    row = await cur.fetchone()
    title = row["name"] if row else "Raid"
    embed = discord.Embed(
        title=f"Summary — {title} — <t:{epoch}:F>",
        color=discord.Color.dark_teal(),
    )

    # RSVP names grouped by status.
    cur = await db.execute(
        "SELECT r.status, p.main_name, r.note FROM rsvps r "
        "JOIN players p ON p.player_id = r.player_id "
        "WHERE r.event_id = ? ORDER BY r.responded_at",
        (event["id"],),
    )
    groups = {status: [] for status, _ in ORDER}
    async for row in cur:
        name = row["main_name"]
        if row["note"]:
            name += f" ({row['note']})"
        if row["status"] in groups:
            groups[row["status"]].append(name)
    rsvp_lines = [f"**{label}:** " + (", ".join(names) if names else "—")
                  for status, label in ORDER for names in [groups[status]]]
    embed.add_field(name="RSVPs", value="\n".join(rsvp_lines), inline=False)

    # Manual attendance.
    cur = await db.execute(
        "SELECT a.present, p.main_name FROM attendance a "
        "JOIN players p ON p.player_id = a.player_id WHERE a.event_id = ?",
        (event["id"],),
    )
    present, absent = [], []
    async for row in cur:
        (present if row["present"] else absent).append(row["main_name"])
    att_lines = [
        f"**Present ({len(present)}):** " + (", ".join(present) if present else "—"),
        f"**Absent ({len(absent)}):** " + (", ".join(absent) if absent else "—"),
    ]
    embed.add_field(name="Attendance (manual)", value="\n".join(att_lines), inline=False)
    return embed


async def setup(bot: commands.Bot):
    await bot.add_cog(SummaryCog(bot))