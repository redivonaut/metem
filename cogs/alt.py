"""/alt — cross-account alt linking. Alts are separate Discord accounts;
each account is added to the roster first, then linked with /alt link."""

import discord
from discord import app_commands
from discord.ext import commands

import db as dbmod
import perms


class AltCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    alt = app_commands.Group(name="alt", description="Cross-account alt linking (officer)")

    @alt.command(name="link", description="Link an alt account to its main player")
    @app_commands.guild_only()
    @app_commands.describe(main="Main account", alt="Alt account (must already be on the roster)")
    async def link(self, interaction: discord.Interaction,
                   main: discord.Member, alt: discord.Member):
        db_ = self.bot.db
        if not await perms.is_officer(db_, interaction.user):
            await interaction.response.send_message(perms.DENIED, ephemeral=True)
            return
        if main.id == alt.id:
            await interaction.response.send_message(
                "Those are the same account.", ephemeral=True
            )
            return
        main_player = await dbmod.player_for_discord(db_, main.id, interaction.guild_id)
        alt_player = await dbmod.player_for_discord(db_, alt.id, interaction.guild_id)
        if main_player is None or alt_player is None:
            missing = []
            if main_player is None:
                missing.append(main.mention)
            if alt_player is None:
                missing.append(alt.mention)
            await interaction.response.send_message(
                f"Not on the roster yet, add first with `/roster add`: {', '.join(missing)}",
                ephemeral=True,
            )
            return
        if main_player["player_id"] == alt_player["player_id"]:
            await interaction.response.send_message(
                "Both accounts already belong to the same player.", ephemeral=True
            )
            return
        cur = await db_.execute(
            "SELECT 1 FROM alt_links WHERE alt_player_id = ?", (alt_player["player_id"],)
        )
        if await cur.fetchone():
            await interaction.response.send_message(
                f"{alt_player['main_name']} is already linked to another main. "
                "Unlink is not supported yet — ask an admin to fix the database.",
                ephemeral=True,
            )
            return
        await db_.execute(
            "INSERT INTO alt_links (guild_id, main_player_id, alt_player_id) VALUES (?, ?, ?)",
            (interaction.guild_id, main_player["player_id"], alt_player["player_id"]),
        )
        await db_.commit()
        await interaction.response.send_message(
            f"Linked **{alt_player['main_name']}** ({alt.mention}) → "
            f"**{main_player['main_name']}** ({main.mention}).",
            ephemeral=True,
        )

    @alt.command(name="view", description="Show a player's linked alts")
    @app_commands.guild_only()
    @app_commands.describe(user="Raider to look up")
    async def view(self, interaction: discord.Interaction, user: discord.Member):
        db_ = self.bot.db
        if not await perms.is_officer(db_, interaction.user):
            await interaction.response.send_message(perms.DENIED, ephemeral=True)
            return
        player = await dbmod.player_for_discord(db_, user.id, interaction.guild_id)
        if player is None:
            await interaction.response.send_message(
                f"{user.mention} is not on the roster.", ephemeral=True
            )
            return
        lines = []
        cur = await db_.execute(
            "SELECT p.main_name FROM alt_links l JOIN players p ON p.player_id = l.alt_player_id "
            "WHERE l.main_player_id = ?",
            (player["player_id"],),
        )
        for row in await cur.fetchall():
            lines.append(f"Alt: **{row['main_name']}**")
        cur = await db_.execute(
            "SELECT p.main_name FROM alt_links l JOIN players p ON p.player_id = l.main_player_id "
            "WHERE l.alt_player_id = ?",
            (player["player_id"],),
        )
        for row in await cur.fetchall():
            lines.append(f"Alt of: **{row['main_name']}**")
        await interaction.response.send_message(
            f"**{player['main_name']}**: " + ("; ".join(lines) if lines else "no linked alts"),
            ephemeral=True,
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(AltCog(bot))