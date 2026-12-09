-- Metem schema (SQLite). All timestamps are UTC strings "YYYY-MM-DD HH:MM"
-- unless noted; Discord <t:epoch> renders them per viewer.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS statics (
    guild_id            INTEGER PRIMARY KEY,
    raid_channel_id     INTEGER,
    officer_channel_id  INTEGER,
    raid_vc_channel_id  INTEGER,
    officer_role_id     INTEGER,
    reminder_offsets    TEXT NOT NULL DEFAULT '[1440,60,15]',  -- minutes before start
    voice_scan_enabled  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS players (
    player_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id    INTEGER NOT NULL,
    main_name   TEXT NOT NULL,
    main_job    TEXT,
    main_role   TEXT,
    ilvl        INTEGER,
    created_at  TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M','now'))
);

CREATE TABLE IF NOT EXISTS discord_accounts (
    discord_id       INTEGER PRIMARY KEY,
    guild_id         INTEGER NOT NULL,
    player_id        INTEGER NOT NULL REFERENCES players(player_id) ON DELETE CASCADE,
    is_main_account  INTEGER NOT NULL DEFAULT 1,
    added_at         TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M','now'))
);

CREATE TABLE IF NOT EXISTS alt_links (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id        INTEGER NOT NULL,
    main_player_id  INTEGER NOT NULL REFERENCES players(player_id) ON DELETE CASCADE,
    alt_player_id   INTEGER NOT NULL UNIQUE REFERENCES players(player_id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS raid_series (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    guild_id      INTEGER NOT NULL,
    name          TEXT NOT NULL,
    day_of_week   INTEGER NOT NULL,              -- 0=Mon .. 6=Sun
    start_time    TEXT NOT NULL,                 -- "HH:MM" UTC
    end_time      TEXT,                          -- "HH:MM" UTC, optional
    role_capacity TEXT,                          -- JSON {tank,healer,melee,ranged}
    active        INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS raid_events (
    id                 INTEGER PRIMARY KEY AUTOINCREMENT,
    series_id          INTEGER REFERENCES raid_series(id),
    guild_id           INTEGER NOT NULL,
    scheduled_at       TEXT NOT NULL,            -- "YYYY-MM-DD HH:MM" UTC
    status             TEXT NOT NULL DEFAULT 'upcoming',  -- upcoming/active/completed/cancelled
    fflogs_report_id   TEXT,
    last_voice_scan_at TEXT,
    rsvp_channel_id    INTEGER,
    rsvp_message_id    INTEGER,
    reminders_sent     TEXT NOT NULL DEFAULT '[]'          -- JSON list of offsets sent
);

CREATE TABLE IF NOT EXISTS rsvps (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id     INTEGER NOT NULL REFERENCES raid_events(id) ON DELETE CASCADE,
    player_id    INTEGER NOT NULL REFERENCES players(player_id) ON DELETE CASCADE,
    discord_id   INTEGER,
    status       TEXT NOT NULL,                  -- yes/maybe/no/late
    note         TEXT,
    responded_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M','now')),
    UNIQUE(event_id, player_id)
);

CREATE TABLE IF NOT EXISTS attendance (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id       INTEGER NOT NULL REFERENCES raid_events(id) ON DELETE CASCADE,
    player_id      INTEGER NOT NULL REFERENCES players(player_id) ON DELETE CASCADE,
    discord_id     INTEGER,
    present        INTEGER NOT NULL,
    source         TEXT NOT NULL,                -- voice_scan/manual_override/rsvp_only
    checked_in_at  TEXT,
    checked_out_at TEXT,
    note           TEXT,
    UNIQUE(event_id, player_id)
);

CREATE TABLE IF NOT EXISTS fflogs_reports (
    report_id         TEXT PRIMARY KEY,
    event_id          INTEGER REFERENCES raid_events(id),
    boss              TEXT,
    pulls             INTEGER,
    kills             INTEGER,
    wipes             INTEGER,
    best_attempt_pct  REAL,
    fetched_at        TEXT
);

CREATE INDEX IF NOT EXISTS idx_events_guild_time ON raid_events(guild_id, scheduled_at);
CREATE INDEX IF NOT EXISTS idx_rsvps_event ON rsvps(event_id);
CREATE INDEX IF NOT EXISTS idx_attendance_event ON attendance(event_id);
CREATE INDEX IF NOT EXISTS idx_accounts_player ON discord_accounts(player_id);