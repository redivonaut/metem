"""Officer permission gate.

Officer-only commands require either:
  * the role stored as `officer_role_id` in `statics`, or
  * the Manage Guild permission (guild owner / admins).

The Manage Guild fallback resolves the bootstrap chicken-and-egg problem:
before `officer_role_id` is configured, the guild owner can run /config.
Role names are never checked — only the stored role ID.
"""

import aiosqlite

import db

DENIED = "You need the officer role (or Manage Server) to use this command."


async def is_officer(database: aiosqlite.Connection, user) -> bool:
    guild = getattr(user, "guild", None)
    if guild is None:
        return False
    guild_perms = getattr(user, "guild_permissions", None)
    if guild_perms is not None and guild_perms.manage_guild:
        return True
    static = await db.get_static(database, guild.id)
    if static is None or static["officer_role_id"] is None:
        return False
    return any(role.id == static["officer_role_id"] for role in getattr(user, "roles", []))