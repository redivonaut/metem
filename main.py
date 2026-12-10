"""Metem — Discord-first raid-night autopilot for 8-person FFXIV statics.

Entry point. Reads BOT_TOKEN from the environment or a local .env file.
"""

import os

import discord
from discord.ext import commands

import db

COGS = [
    "cogs.config",
    "cogs.roster",
    "cogs.alt",
    "cogs.series",
    "cogs.event",
    "cogs.rsvp",
    "cogs.attend",
    "cogs.summary",
    "cogs.reminders",
    "cogs.voice",
    "cogs.fflogs",
]


class MetemBot(commands.Bot):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True  # message_content is NOT needed
        # Phase 2: read-only voice-channel attendance scan (the bot never
        # joins a voice channel). Not a privileged intent.
        intents.voice_states = True
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)

    async def setup_hook(self):
        self.db = await db.connect()
        await db.init_schema(self.db)
        for ext in COGS:
            await self.load_extension(ext)
        await self.tree.sync()

    async def on_ready(self):
        # Re-register persistent RSVP button views for all upcoming events so
        # buttons keep working across redeploys.
        from cogs.rsvp import RsvpView

        cur = await self.db.execute(
            "SELECT id FROM raid_events WHERE status = 'upcoming' AND scheduled_at >= ?",
            (_now_str(),),
        )
        for event in await cur.fetchall():
            self.add_view(RsvpView(self.db, event["id"]))
        print(f"Metem ready as {self.user} (guilds: {len(self.guilds)})")


def _now_str() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")


def load_token() -> str:
    env_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")
    if os.path.exists(env_path):
        # Load every KEY=*** from .env into the environment (real
        # environment variables win) so FFLOGS_* etc. work too.
        with open(env_path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key = key.strip()
                if key and key not in os.environ:
                    os.environ[key] = value.strip().strip("\"'")
    token = os.environ.get("BOT_TOKEN")
    if token and token != "your-discord-bot-token-here":
        return token
    raise SystemExit("Set BOT_TOKEN in the environment or in a .env file (see .env.example).")


if __name__ == "__main__":
    MetemBot().run(load_token())