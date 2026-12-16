PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, csrf TEXT NOT NULL, created_at TEXT NOT NULL,
 spotify_tokens BLOB, spotify_name TEXT, spotify_consent TEXT, spotify_consent_at TEXT, spotify_generation INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS oauth_states (
 state_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 verifier TEXT NOT NULL, expires_at REAL NOT NULL, requested_scope TEXT NOT NULL DEFAULT 'user-read-currently-playing', requested_generation INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS workouts (
 id INTEGER PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 name TEXT NOT NULL, started_at TEXT NOT NULL, ended_at TEXT
);
CREATE TABLE IF NOT EXISTS tracks (
 id INTEGER PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 spotify_id TEXT, spotify_expires_at REAL, title TEXT NOT NULL, artist TEXT NOT NULL, duration_ms INTEGER NOT NULL DEFAULT 180000,
 bpm REAL, bpm_source TEXT NOT NULL CHECK(bpm_source IN ('unknown','user','estimated')), bpm_reference TEXT,
 pr_fit TEXT NOT NULL DEFAULT 'unrated' CHECK(pr_fit IN ('unrated','works','too-slow')),
 pr_anchor INTEGER NOT NULL DEFAULT 0, pr_rejected INTEGER NOT NULL DEFAULT 0, pr_cue_seconds INTEGER,
 genre TEXT NOT NULL DEFAULT '', favorite INTEGER NOT NULL DEFAULT 0, avoided INTEGER NOT NULL DEFAULT 0,
 explicit INTEGER NOT NULL DEFAULT 0,
 UNIQUE(user_id, spotify_id),
 CHECK((bpm IS NULL AND bpm_source='unknown') OR (bpm BETWEEN 30 AND 300 AND bpm_source!='unknown'))
);
CREATE TABLE IF NOT EXISTS workout_sets (
 id INTEGER PRIMARY KEY, workout_id INTEGER NOT NULL REFERENCES workouts(id) ON DELETE CASCADE,
 exercise TEXT NOT NULL, reps INTEGER NOT NULL CHECK(reps>0), weight_kg REAL NOT NULL CHECK(weight_kg>=0),
 phase TEXT NOT NULL, logged_at TEXT NOT NULL,
 track_id INTEGER REFERENCES tracks(id) ON DELETE SET NULL, association TEXT,
 captured_at TEXT, is_pr INTEGER NOT NULL DEFAULT 0, pr_attempt INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS playlists (
 id INTEGER PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 name TEXT NOT NULL, phase TEXT NOT NULL, created_at TEXT NOT NULL, criteria TEXT NOT NULL,
 warnings TEXT NOT NULL, spotify_id TEXT, export_status TEXT NOT NULL DEFAULT 'local'
);
CREATE TABLE IF NOT EXISTS playlist_items (
 playlist_id INTEGER NOT NULL REFERENCES playlists(id) ON DELETE CASCADE,
 track_id INTEGER NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
 position INTEGER NOT NULL, reason TEXT NOT NULL, PRIMARY KEY(playlist_id,position)
);
CREATE INDEX IF NOT EXISTS workout_owner ON workouts(user_id);
CREATE INDEX IF NOT EXISTS set_workout ON workout_sets(workout_id);
CREATE INDEX IF NOT EXISTS track_owner ON tracks(user_id);
PRAGMA user_version = 5;
