# Metem

**Discord-first raid-night autopilot bot for 8-person FFXIV statics.**

Metem is a Discord bot for small static raid groups (8 players only). It is built to beat Raid-Helper by being FFXIV-native, requiring zero officer work on raid night, and including voice-channel attendance scanning as its primary differentiator.

> **Status:** Phases 1–3 implemented (Core MVP, reconciliation, voice attendance scan, FFLogs linking). Phase 4 is manual-only by design. See [Running the bot](#running-the-bot) below.

---

## What Metem is

- A **Discord bot** (slash commands only, no prefix fallback)
- Built specifically for **8-person FFXIV statics** — not guilds, not public multi-server bots
- **Discord-first**: all interaction happens in Discord channels via slash commands and interactive buttons
- **Zero officer work on raid night**: voice-channel attendance scanning reads who's in the raid VC automatically; no manual headcount needed

---

## Core features (by phase)

| Phase | Features |
|-------|----------|
| **Phase 1 — Core (MVP)** | Static config (`/config`), roster management (`/roster`), alt linking (`/alt`), recurring raid series (`/series`), event occurrences (`/event`), RSVPs with interactive buttons, manual attendance override (`/attend`), post-raid summary (`/summary`), reminder loop (24h / 1h / 15m) |
| **Phase 1.5 — Manual Overlay** | Officer manually marks attendance for any event, "checked in late" tracking, RSVP-to-attendance reconciliation report |
| **Phase 2 — Voice Attendance** | Read-only `voice_states` scan during raid window; bot does **not** join VC; AFK in raid VC counts as present (no dwell threshold); fallback to manual override if voice data missing |
| **Phase 3 — FFLogs Integration** | Officer pastes public FFLogs report URL after raid; bot links report to event; post-raid summary includes FFLogs data |
| **Phase 4 — Roster Entry (manual-only)** | Manual roster entry via `/roster` only. No Lodestone/Tomestone/XIVAPI integrations. |

---

## Constraints & non-goals

### Constraints
- **Game**: FFXIV only (not cross-game)
- **Audience**: 8-person statics only
- **Interface**: Discord slash commands only; no web dashboard
- **Language**: Python (`discord.py`)
- **Timezone**: UTC storage; Discord `<t:timestamp>` renders local time per viewer (no DST drift)
- **Voice**: Bot reads `voice_states`, does **not** join voice channel
- **FFLogs**: Officer pastes report URL after raid; no auto-discovery; public reports only
- **Alts**: Separate Discord accounts; cross-account `/alt` linking

### Non-goals
- No loot / DKP tracking (redundant due to personalized loot in Evercold)
- No web dashboard
- No auto-discovery of FFLogs reports
- No Lodestone/Tomestone/XIVAPI character lookup (Phase 4 is manual-only indefinitely)
- No multi-guild support
- No prefix commands

---

## Decisions (all locked)

| Decision | Resolution |
|----------|------------|
| Player identity | One player per person across multiple Discord accounts |
| Timezone | UTC storage; Discord `<t:timestamp>` renders local time |
| Officer permissions | `officer_role_id` (snowflake) stored in `statics` via `/config` |
| FFLogs access | Public reports only; no bot authentication |
| Voice AFK policy | AFK in raid VC counts as present (no dwell threshold) |
| RSVP button event_id | Encoded directly in persistent button custom ID |
| Phase 4 roster lookup | Manual-only indefinitely |
| Command interface | Slash commands only |
| Manual attendance override | Required before voice scanning (Phase 1.5 first) |
| Reminder cadence | 24h / 1h / 15m before each event |

---

## Data model (design only)

- **`statics`** — server-level config: `guild_id`, `raid_channel_id`, `officer_channel_id`, `raid_vc_channel_id`, `officer_role_id`, `reminder_offsets`, `voice_scan_enabled`
- **`raid_series`** — recurring template: name, day_of_week, start_time, role_capacity, active
- **`raid_events`** — individual occurrence: series link, scheduled_at, status, fflogs_report_id, last_voice_scan_at
- **`players`** — one row per person (not per Discord account): main_name, main_job, main_role, ilvl, created_at
- **`discord_accounts`** — links a Discord account to a player: discord_id, player_id, is_main_account
- **`alt_links`** — cross-account alt mapping: main_player_id → alt_player_id
- **`rsvps`** — per-event response: event_id, player_id, discord_id, status, note, responded_at
- **`attendance`** — actual presence: event_id, player_id, discord_id, present, source, checked_in_at/out
- **`fflogs_reports`** — cached report data: report_id, event_id, boss, pulls, kills, wipes, best_attempt_pct, fetched_at

---

## Command reference

### Officer-only commands (`/config`, `/roster`, `/series`, `/event`, `/attend`, `/summary`)

| Command | Params | Description |
|---------|--------|-------------|
| `/config` | raid_channel, officer_channel, raid_vc, officer_role, voice_scan | Set static-level channels, officer role, voice scan toggle |
| `/roster add` | user, job, role | Add raider to roster (manual entry only) |
| `/roster view` | — | List full roster |
| `/roster remove` | user | Remove raider |
| `/roster job` | user, job | Update job |
| `/roster role` | user, role | Update role |
| `/alt link` | main, alt | Link cross-account alt |
| `/alt view` | user | List a player's alts |
| `/series create` | name, day_of_week, start_time, end_time | Create recurring series |
| `/series list` | — | List active series |
| `/series generate` | — | Generate 4 weeks of events from all active series |
| `/event create` | series_id, scheduled_at | Create single occurrence |
| `/attend` | user, status (present/absent/late), event_id, note | Manual attendance override |
| `/summary` | event_id | Post attendance summary to officer channel |

### FFLogs commands (officer) (`/fflogs`)

| Command | Params | Description |
|---------|--------|-------------|
| `/fflogs link` | url, event_id | Attach an FFLogs report URL to an event (stats auto-fetch when API credentials are configured) |
| `/fflogs unlink` | event_id | Remove the linked report from an event |

### Member commands (`/rsvp`, `/event list`)

| Command | Params | Description |
|---------|--------|-------------|
| `/rsvp` | event_id, status (yes/maybe/no/late), note | RSVP to an event (posts buttons in raid channel) |
| `/event list` | — | List upcoming events with RSVP tallies |

---

## Running the bot

Requires Python 3.11+ and a Discord bot token.

```powershell
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env   # then paste your BOT_TOKEN
python main.py
```

- The SQLite database is created automatically at `metem.db` on first run (override with the `METEM_DB` env var).
- Slash commands sync on startup; in a new guild you may need to invite/re-sync for them to appear immediately.
- The reminder loop sweeps every 5 minutes (instead of the planning doc's 15-minute loop) so the 15-minute-before reminder fires on time; each reminder offset is recorded per event so nothing is sent twice.
- Voice scanning is opt-in: enable it with `/config voice_scan:True` and set `raid_vc`. The bot reads `voice_states` (not a privileged intent) and never joins the channel.
- FFLogs stats fetching needs free API credentials (`FFLOGS_CLIENT_ID` / `FFLOGS_CLIENT_SECRET`, in `.env` or as real environment variables); linking reports works without them.

## Bootstrap (first-time setup)

1. Create a Discord application and bot at the Discord Developer Portal
2. Invite the bot to your static's guild
3. Obtain the bot token
4. Run `/config` to set `raid_channel`, `officer_channel`, `raid_vc`, and `officer_role`
   - `officer_role` is required before any officer-only command can run (bootstrap chicken-and-egg)

---

## Risks & mitigations

| Risk | Severity | Mitigation |
|------|----------|------------|
| FFLogs free tier rate limit unpublished | Medium | Cache aggressively; fetch only on demand when officer pastes URL |
| Voice attendance with alts on separate accounts | High | Manual `/attend` override covers gaps; voice scan is additive, not sole source |
| No auto-discovery of FFLogs reports | Low | Officer pastes URL after each raid — simple, reliable |
| Single static only | Low | By design; no multi-guild support planned |
| Bootstrap chicken-and-egg (`officer_role_id` must exist before any officer command) | Medium | First-time setup documented; officer runs `/config` after initial bot invite |

---

## Repository contents

| File | Purpose |
|------|---------|
| `PLANNING.md` | Full design & planning document (constraints, phases, data model, commands, decisions, risks) |
| `README.md` | This file |
| `main.py` | Bot entry point; connects the DB, loads all cogs, syncs slash commands, re-registers RSVP button views on startup |
| `db.py` | SQLite connection, schema init, and shared query helpers |
| `schema.sql` | Full data model (all phases' tables) |
| `utils.py` | Time parsing/formatting helpers (UTC storage, `<t:>` epochs, recurring-occurrence math) |
| `perms.py` | Officer permission gate (stored `officer_role_id` or Manage Guild) |
| `cogs/config.py` | `/config` — static-level channel/role setup |
| `cogs/roster.py` | `/roster` — add/view/remove/job/role |
| `cogs/alt.py` | `/alt` — cross-account alt linking |
| `cogs/series.py` | `/series` — recurring raid series + 4-week event generation |
| `cogs/event.py` | `/event` — single occurrences + upcoming list with RSVP tallies |
| `cogs/rsvp.py` | `/rsvp` + persistent RSVP button view (yes/maybe/no/late) |
| `cogs/attend.py` | `/attend` — manual attendance override (officer) |
| `cogs/summary.py` | `/summary` — post-raid summary with FFLogs link and RSVP↔attendance reconciliation |
| `cogs/voice.py` | Voice attendance scan — read-only `voice_states` sweep of the raid VC (bot never joins) |
| `cogs/fflogs.py` | `/fflogs` — link/unlink FFLogs reports + optional stats fetch |
| `cogs/reminders.py` | Reminder loop — 24h / 1h / 15m before each event in the raid channel |
| `requirements.txt` | Python dependencies |
| `.env.example` | Template for `BOT_TOKEN` and optional FFLogs API credentials |

---

## License

MIT — see [LICENSE](LICENSE). Copyright (c) 2026 redivonaut.

---

*Phases 1–3 are implemented and smoke-tested. Phase 4 is manual-only by design, so the roadmap is feature-complete.*