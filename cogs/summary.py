"""/summary — post a raid summary to the officer channel.

Defaults to the most recent completed/past event: RSVP names by status,
recorded attendance (manual or voice-scan), the linked FFLogs report and
an RSVP↔attendance reconciliation report (Phase 1.5)."""

from datetime import timedelta

import discord
from discord import app_commands
from discord.ext import commands

import db as dbmod
import perms
import utils

ORDER = [("yes", "✅ Yes"), ("maybe", "❓ Maybe"), ("late", "⏰ Late"), ("no", "❌ No")]

LATE_CHECKIN_MINUTES = 15  # checked in this long after start counts as late


def reconcile(rsvps, attendance_rows, scheduled_at: str) -> list[str]:
    """Pure RSVP↔attendance comparison (no DB/Discord access).

    rsvps: list of (name, status). attendance_rows: list of dicts with
    name/present/checked_in_at. Returns human-readable mismatch lines,
    or a single all-clear line when everything agrees."""
    yes = {n for n, s in rsvps if s in ("yes", "late")}
    no = {n for n, s in rsvps if s == "no"}
    all_rsvp = {n for n, _ in rsvps}
    present = {r["name"] for r in attendance_rows if r["present"]}

    lines: list[str] = []
    missed = sorted(yes - present)
    if missed:
        lines.append("Said yes but absent: " + ", ".join(missed))
    contradicted = sorted(no & present)
    if contradicted:
        lines.append("Said no but attended: " + ", ".join(contradicted))
    ghosts = sorted(present - all_rsvp)
    if ghosts:
        lines.append("Attended without RSVP: " + ", ".join(ghosts))

    try:
        deadline = utils.parse_event_dt(scheduled_at) + timedelta(
            minutes=LATE_CHECKIN_MINUTES)
    except ValueError:
        deadline = None
    if deadline is not None:
        late = []
        for r in attendance_rows:
            if r["present"] and r.get("checked_in_at"):
                try:
                    checked_in = utils.parse_event_dt(r["checked_in_at"])
                except ValueError:
                    continue
                if checked_in > deadline:
                    late.append(f"{r['name']} ({r['checked_in_at'][11:16]})")
        if late:
            lines.append("Checked in late: " + ", ".join(late))

    return lines or ["All RSVPs match attendance."]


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

    # Attendance (manual overrides and/or voice scans).
    cur = await db.execute(
        "SELECT a.present, a.source, a.checked_in_at, p.main_name AS name "
        "FROM attendance a JOIN players p ON p.player_id = a.player_id "
        "WHERE a.event_id = ? ORDER BY p.main_name",
        (event["id"],),
    )
    att_rows = []
    present, absent = [], []
    async for row in cur:
        att_rows.append(dict(row))
        label = row["name"]
        if row["source"] == "voice_scan":
            label += " 🎙"
        (present if row["present"] else absent).append(label)
    att_lines = [
        f"**Present ({len(present)}):** " + (", ".join(present) if present else "—"),
        f"**Absent ({len(absent)}):** " + (", ".join(absent) if absent else "—"),
    ]
    embed.add_field(name="Attendance", value="\n".join(att_lines), inline=False)

    # Linked FFLogs report (if any).
    if event["fflogs_report_id"]:
        code = event["fflogs_report_id"]
        lines = [f"<https://www.fflogs.com/reports/{code}>"]
        cur = await db.execute(
            "SELECT * FROM fflogs_reports WHERE report_id = ?", (code,))
        rep = await cur.fetchone()
        if rep is not None:
            parts = []
            if rep["boss"]:
                parts.append(rep["boss"])
            if rep["pulls"] is not None:
                parts.append(f"{rep['pulls']} pulls")
            if rep["kills"] is not None:
                parts.append(f"{rep['kills']} kills")
            if rep["wipes"] is not None:
                parts.append(f"{rep['wipes']} wipes")
            if rep["best_attempt_pct"] is not None:
                parts.append(f"best {rep['best_attempt_pct']:.1f}%")
            if parts:
                lines.append(" · ".join(parts))
        embed.add_field(name="FFLogs", value="\n".join(lines), inline=False)

    # Phase 1.5 — RSVP ↔ attendance reconciliation.
    cur = await db.execute(
        "SELECT r.status, p.main_name AS name FROM rsvps r "
        "JOIN players p ON p.player_id = r.player_id WHERE r.event_id = ?",
        (event["id"],),
    )
    rsvps = [(row["name"], row["status"]) async for row in cur]
    lines = reconcile(rsvps, att_rows, event["scheduled_at"])
    embed.add_field(name="Reconciliation",
                    value="\n".join(f"• {line}" for line in lines),
                    inline=False)
    return embed


async def setup(bot: commands.Bot):
    await bot.add_cog(SummaryCog(bot))