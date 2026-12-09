"""/series — recurring raid templates (officer-only).

All times are UTC. Discord <t:...> renders events in each viewer's local
timezone, so no per-static timezone is stored."""

import discord
from datetime import datetime, timezone

from discord import app_commands
from discord.ext import commands

import perms
import utils

GENERATE_WEEKS = 4


class SeriesCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    series = app_commands.Group(name="series", description="Recurring raid series (officer)")

    @series.command(name="create", description="Create a recurring weekly series")
    @app_commands.guild_only()
    @app_commands.describe(
        name="Series name",
        day_of_week="Weekly raid day (UTC)",
        start_time="Start time, HH:MM in UTC",
        end_time="Optional end time, HH:MM in UTC",
    )
    @app_commands.choices(day_of_week=[
        app_commands.Choice(name=n, value=v) for n, v in utils.WEEKDAY_CHOICES
    ])
    async def create(self, interaction: discord.Interaction, name: str,
                     day_of_week: int, start_time: str, end_time: str | None = None):
        db_ = self.bot.db
        if not await perms.is_officer(db_, interaction.user):
            await interaction.response.send_message(perms.DENIED, ephemeral=True)
            return
        if utils.parse_hhmm(start_time) is None:
            await interaction.response.send_message(
                "Invalid start time — use HH:MM in 24h UTC format, e.g. `20:00`.",
                ephemeral=True,
            )
            return
        if end_time is not None and utils.parse_hhmm(end_time) is None:
            await interaction.response.send_message(
                "Invalid end time — use HH:MM in 24h UTC format.", ephemeral=True
            )
            return
        cur = await db_.execute(
            "INSERT INTO raid_series (guild_id, name, day_of_week, start_time, end_time) "
            "VALUES (?, ?, ?, ?, ?)",
            (interaction.guild_id, name, day_of_week, start_time, end_time),
        )
        await db_.commit()
        day_name = dict((v, n) for n, v in utils.WEEKDAY_CHOICES)[day_of_week]
        await interaction.response.send_message(
            f"Created series **#{cur.lastrowid} {name}** — {day_name} {start_time} UTC"
            + (f"–{end_time}" if end_time else "")
            + ". Use `/series generate` to create the next 4 weeks of events.",
            ephemeral=True,
        )

    @series.command(name="list", description="List active series")
    @app_commands.guild_only()
    async def list_(self, interaction: discord.Interaction):
        db_ = self.bot.db
        if not await perms.is_officer(db_, interaction.user):
            await interaction.response.send_message(perms.DENIED, ephemeral=True)
            return
        cur = await db_.execute(
            "SELECT * FROM raid_series WHERE guild_id = ? AND active = 1 ORDER BY id",
            (interaction.guild_id,),
        )
        rows = [dict(r) for r in await cur.fetchall()]
        if not rows:
            await interaction.response.send_message(
                "No active series. Use `/series create`.", ephemeral=True
            )
            return
        lines = [
            f"**#{r['id']} {r['name']}** — "
            f"{dict((v, n) for n, v in utils.WEEKDAY_CHOICES)[r['day_of_week']]} "
            f"{r['start_time']} UTC" + (f"–{r['end_time']}" if r["end_time"] else "")
            for r in rows
        ]
        embed = discord.Embed(title="Active series", description="\n".join(lines),
                              color=discord.Color.dark_teal())
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @series.command(name="generate",
                    description=f"Generate {GENERATE_WEEKS} weeks of events from all active series")
    @app_commands.guild_only()
    async def generate(self, interaction: discord.Interaction):
        db_ = self.bot.db
        if not await perms.is_officer(db_, interaction.user):
            await interaction.response.send_message(perms.DENIED, ephemeral=True)
            return
        now = datetime.now(timezone.utc)
        cur = await db_.execute(
            "SELECT * FROM raid_series WHERE guild_id = ? AND active = 1 ORDER BY id",
            (interaction.guild_id,),
        )
        series_rows = [dict(r) for r in await cur.fetchall()]
        if not series_rows:
            await interaction.response.send_message(
                "No active series to generate from.", ephemeral=True
            )
            return
        created = 0
        for s in series_rows:
            cur = await db_.execute(
                "SELECT scheduled_at FROM raid_events WHERE series_id = ?", (s["id"],)
            )
            taken = {row["scheduled_at"] for row in await cur.fetchall()}
            for dt in utils.next_occurrences(s["day_of_week"], s["start_time"],
                                             GENERATE_WEEKS, now):
                key = utils.fmt_utc(dt)
                if key in taken:
                    continue
                await db_.execute(
                    "INSERT INTO raid_events (series_id, guild_id, scheduled_at) "
                    "VALUES (?, ?, ?)",
                    (s["id"], interaction.guild_id, key),
                )
                taken.add(key)
                created += 1
        await db_.commit()
        await interaction.response.send_message(
            f"Generated **{created}** new event(s) across **{len(series_rows)}** series "
            f"(next {GENERATE_WEEKS} weeks).",
            ephemeral=True,
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(SeriesCog(bot))