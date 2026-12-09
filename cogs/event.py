"""/event — individual event occurrences (officer-only for create)."""

import discord
from discord import app_commands
from discord.ext import commands

import db as dbmod
import perms
import utils


class EventCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    event = app_commands.Group(name="event", description="Raid event occurrences")

    @event.command(name="create", description="Create a single event occurrence (officer)")
    @app_commands.guild_only()
    @app_commands.describe(
        series_id="Series this event belongs to (see /series list)",
        scheduled_at="Start as YYYY-MM-DD HH:MM in UTC",
    )
    async def create(self, interaction: discord.Interaction, series_id: int,
                     scheduled_at: str):
        db_ = self.bot.db
        if not await perms.is_officer(db_, interaction.user):
            await interaction.response.send_message(perms.DENIED, ephemeral=True)
            return
        dt = utils.parse_utc_datetime(scheduled_at)
        if dt is None:
            await interaction.response.send_message(
                "Invalid date — use `YYYY-MM-DD HH:MM` in UTC, e.g. `2026-12-15 20:00`.",
                ephemeral=True,
            )
            return
        cur = await db_.execute(
            "SELECT * FROM raid_series WHERE id = ? AND guild_id = ?",
            (series_id, interaction.guild_id),
        )
        series = await cur.fetchone()
        if series is None:
            await interaction.response.send_message(
                f"No series #{series_id} in this server. See `/series list`.", ephemeral=True
            )
            return
        key = utils.fmt_utc(dt)
        cur = await db_.execute(
            "SELECT id FROM raid_events WHERE guild_id = ? AND scheduled_at = ?",
            (interaction.guild_id, key),
        )
        if await cur.fetchone():
            await interaction.response.send_message(
                f"There is already an event at {key} UTC.", ephemeral=True
            )
            return
        cur = await db_.execute(
            "INSERT INTO raid_events (series_id, guild_id, scheduled_at) VALUES (?, ?, ?)",
            (series_id, interaction.guild_id, key),
        )
        await db_.commit()
        epoch = utils.to_epoch(dt)
        await interaction.response.send_message(
            f"Created event **#{cur.lastrowid}** ({series['name']}) for "
            f"<t:{epoch}:F> (<t:{epoch}:R>).",
            ephemeral=True,
        )

    @event.command(name="list", description="List upcoming events with RSVP tallies")
    @app_commands.guild_only()
    async def list_(self, interaction: discord.Interaction):
        db_ = self.bot.db
        events = await dbmod.upcoming_events(db_, interaction.guild_id, utils.now_utc_str())
        if not events:
            await interaction.response.send_message(
                "No upcoming events. Use `/series generate` or `/event create`.",
                ephemeral=True,
            )
            return
        tallies = await dbmod.rsvp_tallies(db_, [e["id"] for e in events])
        cur = await db_.execute(
            "SELECT id, name FROM raid_series WHERE guild_id = ?", (interaction.guild_id,)
        )
        names = {row["id"]: row["name"] for row in await cur.fetchall()}
        lines = []
        for e in events:
            dt = utils.parse_event_dt(e["scheduled_at"])
            epoch = utils.to_epoch(dt)
            t = tallies[e["id"]]
            lines.append(
                f"**#{e['id']}** {names.get(e['series_id'], 'One-off')} — <t:{epoch}:F> "
                f"(<t:{epoch}:R>) — ✅ {t['yes']} / ❓ {t['maybe']} / ❌ {t['no']} / ⏰ {t['late']}"
            )
        embed = discord.Embed(title="Upcoming events", description="\n".join(lines),
                              color=discord.Color.dark_teal())
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: commands.Bot):
    await bot.add_cog(EventCog(bot))