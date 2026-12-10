"""Phase 3 — FFLogs report linking (officer-run).

Officers paste an FFLogs report URL; the bot parses the report code,
attaches it to an event and (optionally) fetches pulls/kills/wipes/
best-attempt stats from the FFLogs v2 GraphQL API.

Stats fetching uses the OAuth client-credentials flow, so it needs
FFLOGS_CLIENT_ID / FFLOGS_CLIENT_SECRET in the environment (register an
app at https://fflogs.com/about#apis). Without credentials the link is
still stored and shown in summaries — only the stats stay empty."""

import logging
import os
import re

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

import perms
import utils

log = logging.getLogger("metem.fflogs")

TOKEN_URL = "https://www.fflogs.com/oauth/token"
API_URL = "https://www.fflogs.com/api/v2/client"

_URL_RE = re.compile(r"fflogs\.com/reports/([A-Za-z0-9]+)")
_BARE_RE = re.compile(r"^[A-Za-z0-9]{4,}$")

REPORT_QUERY = """
query ReportSummary($code: String!) {
  reportData {
    report(code: $code) {
      title
      killFights: fights(rule: Kills) { id name }
      wipeFights: fights(rule: Wipes) { id name bossPercentage }
    }
  }
}
"""


def parse_report_id(text: str) -> str | None:
    """Extract an FFLogs report code from a URL or a bare code."""
    m = _URL_RE.search(text)
    if m:
        return m.group(1)
    t = text.strip()
    if _BARE_RE.match(t):
        return t
    return None


def summarize_report(title: str | None, kill_fights, wipe_fights) -> dict:
    """Reduce a raw FFLogs report payload to summary stats.

    best_attempt_pct is the highest boss HP% reached on a wipe (100 when
    the report contains a kill); pulls counts kill+wipe encounters."""
    kills = list(kill_fights or [])
    wipes = list(wipe_fights or [])
    pcts = [f["bossPercentage"] for f in wipes
            if f.get("bossPercentage") is not None]
    best = max(pcts) if pcts else (100.0 if kills else None)
    if wipes:
        boss = wipes[-1].get("name") or title
    elif kills:
        boss = kills[-1].get("name") or title
    else:
        boss = title
    return {
        "boss": boss,
        "pulls": len(kills) + len(wipes),
        "kills": len(kills),
        "wipes": len(wipes),
        "best_attempt_pct": best,
    }


async def fetch_report_stats(session: aiohttp.ClientSession, code: str) -> dict | None:
    """Fetch + summarize a report. Returns None when credentials are unset.

    Raises RuntimeError when credentials are set but the request fails."""
    client_id = os.environ.get("FFLOGS_CLIENT_ID")
    client_secret = os.environ.get("FFLOGS_CLIENT_SECRET")
    if not client_id or not client_secret:
        return None
    async with session.post(
        TOKEN_URL,
        auth=aiohttp.BasicAuth(client_id, client_secret),
        data={"grant_type": "client_credentials"},
    ) as resp:
        resp.raise_for_status()
        token = (await resp.json())["access_token"]
    async with session.post(
        API_URL,
        json={"query": REPORT_QUERY, "variables": {"code": code}},
        headers={"Authorization": f"Bearer {token}"},
    ) as resp:
        payload = await resp.json()
    if payload.get("errors"):
        raise RuntimeError("; ".join(e.get("message", "?") for e in payload["errors"]))
    report = payload["data"]["reportData"]["report"]
    if report is None:
        raise RuntimeError("report not found (is the code correct?)")
    return summarize_report(report.get("title"),
                            report.get("killFights"),
                            report.get("wipeFights"))


class FFLogsCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot
        cog = self
        fflogs = app_commands.Group(name="fflogs",
                                    description="Link FFLogs reports to events (officer)")

        @fflogs.command(name="link",
                        description="Attach an FFLogs report URL to an event")
        @app_commands.describe(
            url="FFLogs report URL (or bare report code)",
            event_id="Event ID (defaults to the most recent past event)",
        )
        @app_commands.guild_only()
        async def link(interaction: discord.Interaction, url: str,
                       event_id: int | None = None):
            db_ = cog.bot.db
            if not await perms.is_officer(db_, interaction.user):
                await interaction.response.send_message(perms.DENIED, ephemeral=True)
                return
            code = parse_report_id(url)
            if code is None:
                await interaction.response.send_message(
                    "That doesn't look like an FFLogs report URL "
                    "(expected fflogs.com/reports/…).", ephemeral=True,
                )
                return
            event = await cog._resolve_event(db_, interaction, event_id)
            if event is None:
                return
            await interaction.response.defer(ephemeral=True)

            stats, note = None, ""
            try:
                async with aiohttp.ClientSession() as session:
                    stats = await fetch_report_stats(session, code)
            except Exception as exc:
                note = f"Stats fetch failed: {exc}"
            if stats is None and not note:
                note = ("Linked, but stats need FFLOGS_CLIENT_ID/"
                        "FFLOGS_CLIENT_SECRET to be configured.")

            now = utils.now_utc_str()
            await db_.execute(
                "UPDATE raid_events SET fflogs_report_id = ? WHERE id = ?",
                (code, event["id"]),
            )
            await db_.execute(
                "INSERT INTO fflogs_reports "
                "(report_id, event_id, boss, pulls, kills, wipes, "
                " best_attempt_pct, fetched_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(report_id) DO UPDATE SET "
                "event_id = excluded.event_id, boss = excluded.boss, "
                "pulls = excluded.pulls, kills = excluded.kills, "
                "wipes = excluded.wipes, best_attempt_pct = excluded.best_attempt_pct, "
                "fetched_at = excluded.fetched_at",
                (code, event["id"],
                 stats["boss"] if stats else None,
                 stats["pulls"] if stats else None,
                 stats["kills"] if stats else None,
                 stats["wipes"] if stats else None,
                 stats["best_attempt_pct"] if stats else None,
                 now),
            )
            await db_.commit()

            lines = [f"Linked <https://www.fflogs.com/reports/{code}> "
                     f"to event #{event['id']}."]
            if stats is not None:
                lines.append(
                    f"**{stats['boss']}** — {stats['pulls']} pulls, "
                    f"{stats['kills']} kills, {stats['wipes']} wipes"
                    + (f", best attempt {stats['best_attempt_pct']:.1f}%"
                       if stats["best_attempt_pct"] is not None else "")
                )
            if note:
                lines.append(note)
            await interaction.followup.send("\n".join(lines), ephemeral=True)

        @fflogs.command(name="unlink",
                        description="Remove the FFLogs report from an event")
        @app_commands.describe(event_id="Event ID (defaults to the most recent past event)")
        @app_commands.guild_only()
        async def unlink(interaction: discord.Interaction,
                         event_id: int | None = None):
            db_ = cog.bot.db
            if not await perms.is_officer(db_, interaction.user):
                await interaction.response.send_message(perms.DENIED, ephemeral=True)
                return
            event = await cog._resolve_event(db_, interaction, event_id)
            if event is None:
                return
            if not event["fflogs_report_id"]:
                await interaction.response.send_message(
                    f"Event #{event['id']} has no report linked.", ephemeral=True,
                )
                return
            await db_.execute(
                "UPDATE raid_events SET fflogs_report_id = NULL WHERE id = ?",
                (event["id"],),
            )
            await db_.execute(
                "DELETE FROM fflogs_reports WHERE report_id = ? AND event_id = ?",
                (event["fflogs_report_id"], event["id"]),
            )
            await db_.commit()
            await interaction.response.send_message(
                f"Unlinked the report from event #{event['id']}.", ephemeral=True,
            )

        self.fflogs = fflogs

    async def _resolve_event(self, db_, interaction, event_id):
        if event_id is not None:
            cur = await db_.execute(
                "SELECT * FROM raid_events WHERE id = ? AND guild_id = ?",
                (event_id, interaction.guild_id),
            )
            event = await cur.fetchone()
            if event is None:
                await interaction.response.send_message(
                    f"No event #{event_id} in this server.", ephemeral=True,
                )
                return None
            return event
        # Most recent past event (that's what a report belongs to).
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
            "No past events to link a report to yet.", ephemeral=True,
        )
        return None


async def setup(bot: commands.Bot):
    await bot.add_cog(FFLogsCog(bot))