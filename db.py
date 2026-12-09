"""Shared SQLite helpers. All timestamps are UTC "YYYY-MM-DD HH:MM" strings,
which compare correctly as plain text."""

import os

import aiosqlite

_HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("METEM_DB") or os.path.join(_HERE, "metem.db")
SCHEMA_PATH = os.path.join(_HERE, "schema.sql")


async def connect() -> aiosqlite.Connection:
    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row
    await db.execute("PRAGMA foreign_keys = ON")
    return db


async def init_schema(db: aiosqlite.Connection) -> None:
    with open(SCHEMA_PATH, encoding="utf-8") as fh:
        await db.executescript(fh.read())
    await db.commit()


async def get_static(db: aiosqlite.Connection, guild_id: int):
    cur = await db.execute("SELECT * FROM statics WHERE guild_id = ?", (guild_id,))
    return await cur.fetchone()


async def upsert_static(db: aiosqlite.Connection, guild_id: int, **fields) -> None:
    """Update only the provided (non-None) fields on the guild's statics row."""
    sets = {k: v for k, v in fields.items() if v is not None}
    if not sets:
        return
    cols = ", ".join(f"{k} = ?" for k in sets)
    vals = list(sets.values())
    await db.execute(
        f"INSERT INTO statics (guild_id) VALUES (?) "
        f"ON CONFLICT(guild_id) DO UPDATE SET {cols}",
        [guild_id, *vals],
    )
    await db.commit()


async def player_for_discord(db: aiosqlite.Connection, discord_id: int, guild_id: int):
    cur = await db.execute(
        "SELECT p.*, da.discord_id, da.is_main_account "
        "FROM discord_accounts da JOIN players p ON p.player_id = da.player_id "
        "WHERE da.discord_id = ? AND da.guild_id = ?",
        (discord_id, guild_id),
    )
    return await cur.fetchone()


async def upcoming_events(db: aiosqlite.Connection, guild_id: int, now: str,
                          within_hours: int | None = None):
    sql = ("SELECT * FROM raid_events "
           "WHERE guild_id = ? AND status = 'upcoming' AND scheduled_at >= ?")
    params: list = [guild_id, now]
    if within_hours is not None:
        from datetime import datetime, timedelta, timezone
        cutoff = (datetime.strptime(now, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
                  + timedelta(hours=within_hours)).strftime("%Y-%m-%d %H:%M")
        sql += " AND scheduled_at <= ?"
        params.append(cutoff)
    sql += " ORDER BY scheduled_at"
    cur = await db.execute(sql, params)
    return await cur.fetchall()


async def rsvp_tallies(db: aiosqlite.Connection, event_ids: list[int]) -> dict:
    """{event_id: {"yes": n, "maybe": n, "no": n, "late": n}}"""
    out = {eid: {"yes": 0, "maybe": 0, "no": 0, "late": 0} for eid in event_ids}
    if not event_ids:
        return out
    marks = ",".join("?" * len(event_ids))
    cur = await db.execute(
        f"SELECT event_id, status, COUNT(*) AS c FROM rsvps "
        f"WHERE event_id IN ({marks}) GROUP BY event_id, status",
        event_ids,
    )
    for row in await cur.fetchall():
        if row["event_id"] in out and row["status"] in out[row["event_id"]]:
            out[row["event_id"]][row["status"]] = row["c"]
    return out