# Metem — Design & Planning Document

**Purpose:** Discord-first raid-night autopilot bot for 8-person FFXIV statics.
**Status:** Planning only — no code written.
**Audience:** Single static (8 players), officer-led, Discord-native.

---

## 1. Constraints & Non-Goals

| Constraint | Detail |
|------------|--------|
| Game | FFXIV only (not cross-game) |
| Audience | 8-person statics only (not guilds, not public servers) |
| Interface | Discord slash commands only — no web dashboard |
| Language | Python (`discord.py`) — implementation decision, not part of this doc |
| Timezone | UTC storage; Discord `<t:timestamp>` renders local time per viewer (no DST drift) |
| Loot / DKP | None — personalized loot in Evercold makes it redundant |
| FFLogs | Officer pastes report URL after raid — no auto-discovery |
| Alts | Separate Discord accounts — cross-account `/alt` linking |
| Voice | Bot reads `voice_states`, does NOT join voice channel |

---

## 2. Phase Roadmap

### Phase 1 — Core (MVP)
- Static configuration (`/config`)
- Roster management (`/roster add/view/remove/job/role`)
- Alt linking (`/alt link/view`)
- Recurring raid series (`/series create/list/generate`)
- Event occurrences (`/event create/list`)
- RSVPs with interactive buttons (`/rsvp yes/maybe/no/late`)
- Manual attendance override (`/attend present/absent/late`) — officer only
- Post-raid summary (`/summary`)
- Reminder loop: 24h / 1h / 15m before each event

### Phase 1.5 — Manual Overlay (before voice)
- Officer can manually mark attendance for any event
- "Checked in late" tracking
- RSVP-to-attendance reconciliation report

### Phase 2 — Voice Attendance
- Read `voice_states` during raid window to auto-mark presence
- No bot joining VC (read-only)
- AFK in raid VC counts as present (no dwell threshold)
- Voice scan trigger: raid start + periodic re-scan
- Fallback to manual override if voice data missing

### Phase 3 — FFLogs Integration
- Officer pastes report URL → bot parses report ID
- Fetch pulls / kills / wipes / best attempt %
- Link report to event occurrence
- Post-raid summary includes FFLogs data

### Phase 4 — Roster Entry (manual-only, retired API integrations)
Roster entry is manual-only. Lodestone/Tomestone/XIVAPI integrations are not implemented; no automatic character data lookup occurs. All job, role, and ilvl fields are populated via `/roster` commands by the officer.

---

## 3. Data Model (Design Only)

### `statics` — server-level config
- `guild_id` (PK)
- `raid_channel_id`
- `officer_channel_id`
- `raid_vc_channel_id`
- `officer_role_id` (snowflake — permission gate for admin commands)
- `reminder_offsets` (default 24h, 1h, 15m)
- `voice_scan_enabled`
- Timezone is UTC-only; Discord `<t:timestamp>` renders local time per viewer. No per-static timezone stored.

### `raid_series` — recurring template
- `id` (PK)
- `guild_id`
- `name`
- `day_of_week` (0=Mon … 6=Sun)
- `start_time` (HH:MM)
- `end_time` (optional)
- `role_capacity` (JSON: tank/healer/melee/ranged counts)
- `active`

### `raid_events` — individual occurrence
- `id` (PK)
- `series_id` (FK)
- `guild_id`
- `scheduled_at` (ISO timestamp)
- `status` (upcoming/active/completed/cancelled)
- `fflogs_report_id` (optional)
- `last_voice_scan_at` (timestamp)

### `players` — one row per person (not per Discord account)
- `player_id` (PK)
- `main_name` (display name)
- `main_job` (PLD, WHM, etc.)
- `main_role` (tank/healer/melee/ranged)
- `ilvl` (optional, manually entered)
- `created_at`
- No Lodestone ID stored — manual entry only (retired Lodestone lookup).

### `discord_accounts` — links a Discord account to a player
- `discord_id` (PK)
- `player_id` (FK → players)
- `is_main_account` (boolean)
- `added_at`

### `alt_links` — cross-account alt mapping
- `id` (PK)
- `main_player_id` (FK → players)
- `alt_player_id` (FK → players, UNIQUE)

### `rsvps` — per-event response
- `id` (PK)
- `event_id` (FK)
- `player_id` (FK → players)
- `discord_id` (FK → discord_accounts — for mention/DM targeting)
- `status` (yes/maybe/no/late)
- `note` (optional)
- `responded_at`
- UNIQUE(`event_id`, `player_id`)

### `attendance` — actual presence
- `id` (PK)
- `event_id` (FK)
- `player_id` (FK → players)
- `discord_id` (FK → discord_accounts — for mention/DM targeting)
- `present` (boolean)
- `source` (voice_scan / manual_override / rsvp_only)
- `checked_in_at` / `checked_out_at`
- UNIQUE(`event_id`, `player_id`)

### `fflogs_reports` — cached report data
- `report_id` (PK)
- `event_id` (FK)
- `boss`, `pulls`, `kills`, `wipes`, `best_attempt_pct`
- `fetched_at`

---

## 4. Command Specifications

All commands are slash commands. `message_content` intent is NOT required.

### Officer-only commands (`/config`, `/roster`, `/series`, `/event`, `/attend`, `/summary`)
### Permission model
Officer-only commands are gated by `officer_role_id` stored in `statics` via `/config`. Role-name checks are NOT used — role renames won't break permissions.

| Command | Params | Description |
|---------|--------|-------------|
| `/config` | raid_channel, officer_channel, raid_vc, officer_role_id | Set static-level channels and officer role | Timezone is UTC-only; Discord `<t:timestamp>` renders local time per viewer. |
| `/roster add` | user, job, role | Add raider to roster (manual entry only; no Lodestone lookup) |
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
| `/event list` | — | List upcoming events with RSVP tallies |
| `/attend` | user, status (present/absent/late), event_id, note | Manual override |
| `/summary` | event_id | Post attendance summary to officer channel |

### Member commands (`/rsvp`)
| Command | Params | Description |
|---------|--------|-------------|
| `/rsvp` | event_id, status (yes/maybe/no/late), note | RSVP to an event (posts buttons in raid channel) |

---

## 5. Integration Points

### Discord
- **Intents:** `guilds`, `guild_members`, `guild_messages` (slash commands). `message_content` NOT needed.
- **Phase 2 addition:** `voice_states` (read-only, bot does not join VC).
- **Buttons:** RSVP responses use persistent `discord.ui.View` with custom IDs carrying `event_id` (e.g., `rsvp_yes:{event_id}`), stable across redeploys. Views are re-registered on startup for all upcoming events.
- **Reminders:** Background loop every 15 minutes; checks events at 24h / 1h / 15m offsets; posts to raid channel with `@here`.

### FFLogs v2 API
- Officer pastes public report URL; no bot authentication needed
- Report linked to event occurrence for post-raid summary

### Tomestone.gg API
- Retired: Sanctum auth on ALL endpoints; not used (Phase 4 manual-only).

### XIVAPI
- Retired: no automatic character lookup; manual entry only.

---

## 6. Decisions (locked)

| Decision | Resolution |
|----------|------------|
| Player identity model | One player per person across multiple Discord accounts — `players` table, RSVPs/attendance keyed by `player_id` |
| Timezone policy | UTC storage; Discord `<t:timestamp>` renders local time per viewer (no DST drift) |
| Officer permissions | Store `officer_role_id` (snowflake) in `statics` via `/config` |
| FFLogs access | Public reports only — officer pastes public URL; no authentication needed |
| Voice AFK policy | AFK in raid VC counts as present (voice-states only, no dwell threshold) |
| RSVP button event_id | Encoded directly in persistent button custom ID |
| Phase 4 roster lookup | Manual-only roster entry indefinitely (skip Lodestone/Tomestone/XIVAPI) |
| Command interface | Slash commands only (no prefix fallback) |
| Manual attendance override | Required before voice scanning (Phase 1.5 first) |
| Reminder cadence | 24h / 1h / 15m before each event |

### Open questions

None — all decisions resolved.

---

## 7. Risks & Mitigations

| Risk | Severity | Mitigation |
|------|----------|------------|
| FFLogs free tier rate limit unpublished | Medium | Cache aggressively; fetch only on demand when officer pastes URL |
| Voice attendance with alts on separate accounts | High | Manual `/attend` override covers gaps; voice scan is additive, not sole source |
| No auto-discovery of FFLogs reports | Low | Officer pastes URL after each raid — simple, reliable |
| Single static only | Low | By design; no multi-guild support planned |
| Bootstrap chicken-and-egg (`officer_role_id` must exist before any officer command) | Medium | First-time setup documented; officer can run `/config` after initial bot invite |

---

### Next steps (implementation order)
1. **Bootstrap:** Set up Discord application, invite bot to server, obtain token. Then run `/config` to set `officer_role_id` — required before any officer command can run.
2. **Schema:** Deploy `schema.sql` (`statics`, `players`, `discord_accounts`, `raid_series`, `raid_events`, `alt_links`, `rsvps`, `attendance`, `fflogs_reports`).
3. **Phase 1:** Slash commands — `/config`, `/roster`, `/series`, `/event`. Officer-only gates via `officer_role_id`.
4. **RSVP buttons:** Persistent views with `event_id`-encoded custom IDs; public tally + ephemeral confirmation.
5. **Reminder loop:** 24h / 1h / 15m offsets, `@here` in raid channel.
6. **Phase 1.5:** `/attend` manual override + late tracking + reconciliation report.
7. **Phase 2:** `voice_states` read-only scan; AFK counts as present; fallback to manual.
8. **Phase 3:** FFLogs public report URL paste → link to event → post-raid summary.
9. **Phase 4:** Manual-only roster entry via `/roster` — no API integrations.

---

*This document is a planning artifact. No code was written or executed in producing it.*