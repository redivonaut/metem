"""/rsvp — RSVPs with persistent interactive buttons.

Buttons use custom IDs like `rsvp_yes:{event_id}` and survive redeploys
(re-registered on startup). Each press updates the shared tally message
in the raid channel and confirms ephemerally."""

import discord
from discord import app_commands
from discord.ext import commands

import db as dbmod
import utils

STATUSES = {
    "yes": ("Yes", discord.ButtonStyle.success, "✅"),
    "maybe": ("Maybe", discord.ButtonStyle.secondary, "❓"),
    "no": ("No", discord.ButtonStyle.danger, "❌"),
    "late": ("Late", discord.ButtonStyle.primary, "⏰"),
}


class RsvpView(discord.ui.View):
    """Persistent view: one instance per event, registered at startup."""

    def __init__(self, db, event_id: int):
        super().__init__(timeout=None)
        self.db = db
        self.event_id = event_id
        for status, (label, style, _emoji) in STATUSES.items():
            button = discord.ui.Button(
                label=label, style=style, custom_id=f"rsvp_{status}:{event_id}",
            )
            button.callback = self._make_callback(status)
            self.add_item(button)

    def _make_callback(self, status):
        async def callback(interaction: discord.Interaction, _button: discord.ui.Button):
            await handle_rsvp(self.db, interaction, self.event_id, status)
        return callback


async def handle_rsvp(db, interaction: discord.Interaction, event_id: int,
                      status: str, note: str | None = None):
    """Shared button/slash handler: record RSVP, update shared message."""
    player = await dbmod.player_for_discord(db, interaction.user.id, interaction.guild_id)
    if player is None:
        await interaction.response.send_message(
            "You are not on the roster — ask an officer to add you with `/roster add`.",
            ephemeral=True,
        )
        return
    cur = await db.execute(
        "SELECT * FROM raid_events WHERE id = ? AND guild_id = ?",
        (event_id, interaction.guild_id),
    )
    event = await cur.fetchone()
    if event is None:
        await interaction.response.send_message("That event no longer exists.", ephemeral=True)
        return
    await db.execute(
        "INSERT INTO rsvps (event_id, player_id, discord_id, status, note, responded_at) "
        "VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(event_id, player_id) DO UPDATE SET "
        "status = excluded.status, discord_id = excluded.discord_id, "
        "note = COALESCE(excluded.note, rsvps.note), "
        "responded_at = excluded.responded_at",
        (event_id, player["player_id"], interaction.user.id, status, note,
         utils.now_utc_str()),
    )
    await db.commit()

    # Update the shared tally message if we have one.
    message = None
    if event["rsvp_message_id"]:
        channel = interaction.client.get_channel(event["rsvp_channel_id"])
        if channel is not None:
            try:
                message = await channel.fetch_message(event["rsvp_message_id"])
            except discord.HTTPException:
                message = None
    if message is not None:
        try:
            await message.edit(embed=await build_rsvp_embed(db, event))
        except discord.HTTPException:
            pass

    label, _style, emoji = STATUSES[status]
    await interaction.response.send_message(
        f"{emoji} RSVP recorded: **{label}** for event #{event_id}.", ephemeral=True
    )


async def build_rsvp_embed(db, event) -> discord.Embed:
    dt = utils.parse_event_dt(event["scheduled_at"])
    epoch = utils.to_epoch(dt)
    cur = await db.execute("SELECT name FROM raid_series WHERE id = ?", (event["series_id"],))
    row = await cur.fetchone()
    title = row["name"] if row else "Raid"
    tallies = await dbmod.rsvp_tallies(db, [event["id"]])
    t = tallies[event["id"]]
    return discord.Embed(
        title=f"{title} — <t:{epoch}:F> (<t:{epoch}:R>)",
        description=(
            f"✅ **Yes:** {t['yes']}\n"
            f"❓ **Maybe:** {t['maybe']}\n"
            f"❌ **No:** {t['no']}\n"
            f"⏰ **Late:** {t['late']}\n\n"
            "Use the buttons below to RSVP. Pressing a button replaces "
            "your previous answer any time."
        ),
        color=discord.Color.dark_teal(),
    )


async def ensure_rsvp_message(client, db, event, channel: discord.TextChannel) -> None:
    """Post the shared RSVP message (once) and store its ID on the event."""
    if event["rsvp_message_id"]:
        return
    embed = await build_rsvp_embed(db, event)
    message = await channel.send(
        content="@here **RSVP time!**" if not event["rsvp_message_id"] else None,
        embed=embed, view=RsvpView(db, event["id"]),
    )
    client.add_view(RsvpView(db, event["id"]))
    await db.execute(
        "UPDATE raid_events SET rsvp_channel_id = ?, rsvp_message_id = ? WHERE id = ?",
        (channel.id, message.id, event["id"]),
    )
    await db.commit()


class RsvpCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="rsvp", description="RSVP for an event (defaults to the next one)")
    @app_commands.guild_only()
    @app_commands.describe(
        event_id="Event ID (defaults to the next upcoming event)",
        status="Your answer",
        note="Optional note shown in the post-raid summary",
    )
    @app_commands.choices(status=[
        app_commands.Choice(name=STATUSES[v][0], value=v)
        for v in ("yes", "maybe", "no", "late")
    ])
    async def rsvp(self, interaction: discord.Interaction, status: str,
                   event_id: int | None = None, note: str | None = None):
        db_ = self.bot.db
        if event_id is not None:
            cur = await db_.execute(
                "SELECT id FROM raid_events WHERE id = ? AND guild_id = ?",
                (event_id, interaction.guild_id),
            )
            if await cur.fetchone() is None:
                await interaction.response.send_message(
                    f"No event #{event_id} in this server.", ephemeral=True
                )
                return
        else:
            events = await dbmod.upcoming_events(db_, interaction.guild_id,
                                                 utils.now_utc_str())
            if not events:
                await interaction.response.send_message(
                    "No upcoming events to RSVP for.", ephemeral=True
                )
                return
            event_id = events[0]["id"]

        player = await dbmod.player_for_discord(db_, interaction.user.id, interaction.guild_id)
        if player is None:
            await interaction.response.send_message(
                "You are not on the roster — ask an officer to add you with `/roster add`.",
                ephemeral=True,
            )
            return

        self.bot.add_view(RsvpView(db_, event_id))
        # Post the shared message now if we have a raid channel and no message yet.
        static = await dbmod.get_static(db_, interaction.guild_id)
        if static is not None and static["raid_channel_id"]:
            channel = self.bot.get_channel(static["raid_channel_id"])
            cur = await db_.execute("SELECT * FROM raid_events WHERE id = ?", (event_id,))
            event = await cur.fetchone()
            if isinstance(channel, discord.TextChannel) and event is not None \
                    and not event["rsvp_message_id"]:
                await ensure_rsvp_message(self.bot, db_, event, channel)

        await handle_rsvp(db_, interaction, event_id, status, note)


async def setup(bot: commands.Bot):
    await bot.add_cog(RsvpCog(bot))