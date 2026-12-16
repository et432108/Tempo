# SQLite schema · version 5

Executable source: `app/schema.sql`. Initialization uses `CREATE TABLE IF NOT EXISTS`; `PRAGMA user_version=5` identifies the schema. An additive v1→v2 migration preserves existing data and adds consent, expiry and OAuth-generation fields. The additive v2→v3 migration adds `tracks.bpm_reference` and `workout_sets.pr_attempt`, preserving data and tokens. The additive v3→v4 migration adds `tracks.pr_fit` (`unrated`, `works`, `too-slow`) for explicit user feedback. The additive v4→v5 migration adds `pr_anchor` and `pr_rejected` (default false) plus nullable `pr_cue_seconds`, preserving workouts, links and existing feedback. The API maps `not-for-pr` to `pr_rejected=1` and `pr_fit=unrated` so the earlier CHECK constraint remains valid. Other feedback choices clear rejection. Back up before future schema edits; no general migration framework is implemented.

```mermaid
erDiagram
 users ||--o{ oauth_states : authorizes
 users ||--o{ workouts : owns
 users ||--o{ tracks : owns
 users ||--o{ playlists : owns
 workouts ||--o{ workout_sets : contains
 tracks o|--o{ workout_sets : accompanies
 playlists ||--o{ playlist_items : contains
 tracks ||--o{ playlist_items : selected
```

| Table | Meaning |
| --- | --- |
| `users` | Random cookie identifier, CSRF token, created timestamp, encrypted Spotify token BLOB consent version/time and disconnect generation; the legacy display-name field is cleared |
| `oauth_states` | SHA-256 state hash, owner, server-only PKCE verifier, expiry, requested scope and connection generation; single-use and browser-bound |
| `workouts` | Owner, name, start/end UTC timestamps; ended sessions cannot accept sets |
| `tracks` | Owner, optional Spotify ID, title/artist/duration, BPM/source/optional external reference, genre tag, PR-feel opinion, reference/rejection flags, optional cue seconds, favorite/avoided/explicit flags and a Spotify-linked expiry timestamp |
| `workout_sets` | Workout, normalized exercise, reps, canonical kg, phase, timestamp, optional track/method/capture time, historical achieved-PR flag and separate explicit PR-attempt flag |
| `playlists` | Owner, name/phase/time, JSON criteria/warnings, optional Spotify ID, export state |
| `playlist_items` | Composite playlist/position primary key, track, selection reason |

Foreign keys are enabled on every connection. Profile deletion cascades to local content; workout deletion cascades to sets. Tracks' `(user_id, spotify_id)` is unique for non-null IDs. BPM must be null with `unknown`, or 30–300 with `user`/`estimated`. Individual track deletion is not exposed. Metadata remains live in saved mixes.

IDs use parameterized queries and ownership checks. Set writes use `BEGIN IMMEDIATE` for atomic PR comparison/insert. Same-owner track associations are enforced by the API. PR summaries/volume derive from sets; historical PR badges are not rewritten on deletion. Owner/session indexes support reads. Export states: `local → creating → filling → complete`; an uncertain create stays `creating` to prevent duplicate creation. In-process locks require the documented single-worker local server.

`app/privacy.py` deletes linked records/associations and affected local mixes on expiry or disconnect. Full disconnect additionally removes tokens, pending OAuth state and consent, and increments the connection generation. Workouts and local tracks are preserved. SQLite secure deletion is enabled.

A known export target may become `locked` via Protect. An uncertain `creating` draft can become `locked` only after an explicit checked-Spotify acknowledgement. Copying a locked draft creates a new local identity without a Spotify ID. Database compare-and-set reserves creation; run one worker for token refresh and other in-process locks.

Heavy-first criteria include selected discovery IDs and all contributing reference IDs. Expiry/disconnect removes dependent mixes, including ones with unselected expired references. Cue notes survive shorter refreshed durations but are flagged and omitted from selection reasons until corrected.
