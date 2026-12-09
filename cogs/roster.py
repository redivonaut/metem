"""/roster — roster management (officer-only). Manual entry only: no
Lodestone/Tomestone/XIVAPI lookups."""

import discord
from discord import app_commands
from discord.ext import commands

import db as dbmod
import perms

FFXIV_JOBS = [
    "PLD", "WAR", "DRK", "GNB",
    "WHM", "SCH", "AST", "SGE",
    "MNK", "DRG", "NIN", "VPR", "SAM",
    "BRD", "MCH", "DNC", "RPR",
    "BLU", "SMN",
]
ROLES = ["tank", "healer", "melee", "ranged"]
ROLE_ORDER = {"tank": 0, "healer": 1, "melee": 2, "ranged": 3}


class RosterCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    roster = app_commands.Group(name="roster", description="Manage the static roster (officer)")

    @roster.command(name="add", description="Add a raider to the roster")
    @app_commands.guild_only()
    @app_commands.describe(user="Discord member to add", job="Main job", role="Primary role")
    @app_commands.choices(job=[app_commands.Choice(name=j, value=j) for j in FFXIV_JOBS],
                          role=[app_commands.Choice(name=r, value=r) for r in ROLES])
    async def add(self, interaction: discord.Interaction, user: discord.Member,
                  job: str, role: str):
        db_ = self.bot.db
        if not await perms.is_officer(db_, interaction.user):
            await interaction.response.send_message(perms.DENIED, ephemeral=True)
            return
        cur = await db_.execute(
            "SELECT 1 FROM discord_accounts WHERE discord_id = ?", (user.id,)
        )
        if await cur.fetchone():
            await interaction.response.send_message(
                f"{user.mention} is already on the roster. "
                "Use /roster job or /roster role to update, /alt link to link alts.",
                ephemeral=True,
            )
            return
        cur = await db_.execute(
            "INSERT INTO players (guild_id, main_name, main_job, main_role) VALUES (?, ?, ?, ?)",
            (interaction.guild_id, user.display_name, job, role),
        )
        player_id = cur.lastrowid
        await db_.execute(
            "INSERT INTO discord_accounts (discord_id, guild_id, player_id, is_main_account) "
            "VALUES (?, ?, ?, 1)",
            (user.id, interaction.guild_id, player_id),
        )
        await db_.commit()
        await interaction.response.send_message(
            f"Added {user.mention} as **{user.display_name}** ({job} / {role}).",
            ephemeral=True,
        )

    @roster.command(name="view", description="List the full roster")
    @app_commands.guild_only()
    async def view(self, interaction: discord.Interaction):
        db_ = self.bot.db
        if not await perms.is_officer(db_, interaction.user):
            await interaction.response.send_message(perms.DENIED, ephemeral=True)
            return
        cur = await db_.execute(
            "SELECT p.*, da.discord_id FROM players p "
            "JOIN discord_accounts da ON da.player_id = p.player_id "
            "WHERE p.guild_id = ? ORDER BY p.player_id",
            (interaction.guild_id,),
        )
        players = [dict(r) for r in await cur.fetchall()]
        cur = await db_.execute(
            "SELECT * FROM alt_links WHERE guild_id = ?", (interaction.guild_id,)
        )
        alt_links = [dict(r) for r in await cur.fetchall()]
        alts_of = {}
        for link in alt_links:
            alts_of.setdefault(link["main_player_id"], []).append(link["alt_player_id"])

        if not players:
            await interaction.response.send_message(
                "Roster is empty. Use `/roster add` to add raiders.", ephemeral=True
            )
            return
        players.sort(key=lambda p: (ROLE_ORDER.get(p["main_role"], 9), p["main_name"]))
        lines = []
        for p in players:
            alts = []
            for alt_id in alts_of.get(p["player_id"], []):
                cur = await db_.execute("SELECT main_name FROM players WHERE player_id = ?",
                                        (alt_id,))
                row = await cur.fetchone()
                if row:
                    alts.append(row["main_name"])
            alt_txt = f" (alts: {', '.join(alts)})" if alts else ""
            job = p["main_job"] or "?"
            role = p["main_role"] or "?"
            ilvl = f" i{p['ilvl']}" if p["ilvl"] else ""
            lines.append(f"**{p['main_name']}** — {job} / {role}{ilvl}{alt_txt}")
        embed = discord.Embed(
            title=f"Roster ({len(players)})",
            description="\n".join(lines),
            color=discord.Color.dark_teal(),
        )
        await interaction.response.send_message(embed=embed, ephemeral=True)

    @roster.command(name="remove", description="Remove a raider from the roster")
    @app_commands.guild_only()
    @app_commands.describe(user="Raider to remove")
    async def remove(self, interaction: discord.Interaction, user: discord.Member):
        db_ = self.bot.db
        if not await perms.is_officer(db_, interaction.user):
            await interaction.response.send_message(perms.DENIED, ephemeral=True)
            return
        player = await _resolve_player(db_, user.id, interaction.guild_id)
        if player is None:
            await interaction.response.send_message(
                f"{user.mention} is not on the roster.", ephemeral=True
            )
            return
        await db_.execute("DELETE FROM players WHERE player_id = ?", (player["player_id"],))
        await db_.commit()
        await interaction.response.send_message(
            f"Removed **{player['main_name']}** from the roster.", ephemeral=True
        )

    @roster.command(name="job", description="Update a raider's main job")
    @app_commands.guild_only()
    @app_commands.describe(user="Raider", job="New main job")
    @app_commands.choices(job=[app_commands.Choice(name=j, value=j) for j in FFXIV_JOBS])
    async def job(self, interaction: discord.Interaction, user: discord.Member, job: str):
        await self._update_role_field(interaction, user, "main_job", job, "job")

    @roster.command(name="role", description="Update a raider's primary role")
    @app_commands.guild_only()
    @app_commands.describe(user="Raider", role="New primary role")
    @app_commands.choices(role=[app_commands.Choice(name=r, value=r) for r in ROLES])
    async def role(self, interaction: discord.Interaction, user: discord.Member, role: str):
        await self._update_role_field(interaction, user, "main_role", role, "role")

    async def _update_role_field(self, interaction, user, column, value, label):
        db_ = self.bot.db
        if not await perms.is_officer(db_, interaction.user):
            await interaction.response.send_message(perms.DENIED, ephemeral=True)
            return
        player = await _resolve_player(db_, user.id, interaction.guild_id)
        if player is None:
            await interaction.response.send_message(
                f"{user.mention} is not on the roster.", ephemeral=True
            )
            return
        await db_.execute(f"UPDATE players SET {column} = ? WHERE player_id = ?",
                          (value, player["player_id"]))
        await db_.commit()
        await interaction.response.send_message(
            f"Updated **{player['main_name']}** {label} to {value}.", ephemeral=True
        )


async def _resolve_player(db_, discord_id: int, guild_id: int):
    return await dbmod.player_for_discord(db_, discord_id, guild_id)


async def setup(bot: commands.Bot):
    await bot.add_cog(RosterCog(bot))