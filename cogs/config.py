"""/config — view or set static-level configuration (officer-only)."""

import discord
from discord import app_commands
from discord.ext import commands

import db
import perms


class ConfigCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="config", description="View or update static configuration")
    @app_commands.guild_only()
    @app_commands.describe(
        raid_channel="Channel for raid posts, RSVP buttons and reminders",
        officer_channel="Channel for officer reports (attendance, summaries)",
        raid_vc="Raid voice channel that voice-attendance scans read",
        officer_role="Role allowed to run officer commands (checked by role ID)",
        voice_scan="Enable automatic voice-channel attendance scans",
    )
    async def config(
        self,
        interaction: discord.Interaction,
        raid_channel: discord.TextChannel | None = None,
        officer_channel: discord.TextChannel | None = None,
        raid_vc: discord.VoiceChannel | None = None,
        officer_role: discord.Role | None = None,
        voice_scan: bool | None = None,
    ):
        db_ = self.bot.db
        if not await perms.is_officer(db_, interaction.user):
            await interaction.response.send_message(perms.DENIED, ephemeral=True)
            return

        if all(v is None for v in (raid_channel, officer_channel, raid_vc,
                                   officer_role, voice_scan)):
            static = await db.get_static(db_, interaction.guild_id)
            if static is None:
                await interaction.response.send_message(
                    "Not configured yet. Use /config with the channel and role options.",
                    ephemeral=True,
                )
                return
            await interaction.response.send_message(self._describe(static), ephemeral=True)
            return

        await db.upsert_static(
            db_,
            interaction.guild_id,
            raid_channel_id=raid_channel.id if raid_channel else None,
            officer_channel_id=officer_channel.id if officer_channel else None,
            raid_vc_channel_id=raid_vc.id if raid_vc else None,
            officer_role_id=officer_role.id if officer_role else None,
            voice_scan_enabled=(1 if voice_scan else 0) if voice_scan is not None else None,
        )
        static = await db.get_static(db_, interaction.guild_id)
        await interaction.response.send_message(
            "Configuration updated.\n" + self._describe(static), ephemeral=True
        )

    @staticmethod
    def _describe(static) -> str:
        def ch(id_):
            return f"<#{id_}>" if id_ else "not set"

        role = f"<@&{static['officer_role_id']}>" if static["officer_role_id"] else "not set"
        return (
            f"**Raid channel:** {ch(static['raid_channel_id'])}\n"
            f"**Officer channel:** {ch(static['officer_channel_id'])}\n"
            f"**Raid VC:** {ch(static['raid_vc_channel_id'])}\n"
            f"**Officer role:** {role}\n"
            f"**Voice scan:** {'on' if static['voice_scan_enabled'] else 'off'}\n"
            f"**Reminder offsets (min):** {static['reminder_offsets']}"
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(ConfigCog(bot))