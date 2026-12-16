# Tempo — Workout + Spotify Tracker

A functioning local web app with a **FastAPI Python backend**, SQLite storage, and responsive buildless HTML/CSS/JavaScript frontend. The dashboard uses solid black surfaces, bright accent colors, an original headphone mascot, sidebar navigation, and floating mobile navigation. There are no human photos or glass effects. All artwork is local SVG/CSS.

**All core features are free and work without credentials:** log exercises/sets/reps/weight, track PRs, attach manual tracks, enter/tap BPM, generate personalized mixes, and export CSV. There are **no paid APIs or AI services**. Optional Spotify OAuth/search/capture/export requires your own developer app. Spotify currently requires the **app owner to have Premium**, so live Spotify integration cannot be promised with no subscription. See [current API restrictions](docs/SPOTIFY_API.md).

## Run locally

Requires Python 3.11+. Open a terminal in this `tempo` directory:

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp .env.example .env
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Windows activation: `.venv\Scripts\activate`. Open **http://127.0.0.1:8000**. Use this exact IP address consistently. Free local mode requires no environment changes. Stop the server with Ctrl+C. Restarting preserves data. Keep the server on loopback and use **one worker**, the default; token refresh and export locks are in process.

First run creates `data/tempo.sqlite3` and `data/token.key`, both ignored by Git and owner-only on POSIX systems. The database path is relative to your launch directory. `.env.example` includes all supported settings, no secrets. No client secret is required.

## My PR sound: build around your own picks

1. Paste a Spotify PR playlist in **My PR sound** and choose **Use this playlist**. If needed, enable playlist reading and approve the separate Spotify permission yourself. The current endpoint supports playlists you own or collaborate on. Imports are capped at 500 entries, deduplicated, and all-or-nothing if a page fails. The source playlist is never edited.
2. Choose the mix size and discovery slots (default: 8 songs, up to 2 discoveries). Choose **Build my PR mix**. No BPM is required. Alternatively, add a local song and check **Use as a PR reference**; your own references work without Spotify.
3. Rate songs **Works for my PR**, **Not for my PR**, or **Too slow / downtime**. Negative feedback excludes them from future PR mixes; works and favorites outrank artist variety. Ordinary workout mixes are unaffected by PR-only rejection. Existing saved mixes keep their selection.
4. Optionally edit a song's **PR moment** as minutes:seconds. It is your note for manually seeking in Spotify, not automatic playback or an inferred drop. Invalid values are rejected; changed track durations preserve the note but flag it for correction.
5. **Try another selection** changes tie ordering without weakening your filters. **Use for my next PR attempt** marks only the next logged set. **Save privately to Spotify** is a separate reviewed action creating a separate target.

The selection is an explainable rule-based shortlist, not a trained model or audio analysis. Your reference songs and explicit feedback define the main pool. Optional discoveries come from nine manually written rock/metal artist-to-song links in `app/heavy.py`; other artists receive an honest coverage notice. A build makes at most nine searches, each limited to ten results. Only selected discoveries are saved. No stream-count, obscurity, measured energy or BPM claims are generated. Missing tempo stays unknown. Discovery lookup failures such as denial, rate limits, timeout or server errors fall back to your eligible reference songs; a revoked connection aborts to prevent restoring deleted data. Every successful mix contains at least one eligible own pick, with shortages explained instead of unrelated filler.

**Only reported 150–220 BPM** is optional and off by default here; unknown tempo is separately allowed by default. **Only songs I marked Works for my PR** skips untested discoveries. These choices are independent of the original strict builder below. The app never doubles a BPM to make a song fit.

Spotify-backed songs, including their reference status, feedback, favorites, BPM notes and PR moments, expire 30 days after import or a fresh explicit metadata refresh. Re-import the playlist before expiry to preserve them. Expiry/disconnect also removes local mixes that depend on those references, even if a reference was not selected. Workouts and existing Spotify playlists remain. Local songs without Spotify IDs do not have this Spotify retention deadline.

## Original PR discovery: choose a sound


Expand **Other sounds & the original fast-tempo builder**, then choose **EDM / electronic**, **Heavy / metal**, or **Rap** above **PR attempt**. The curated catalog has 34 sourced candidates across 19 artists; Spotify availability and your filters determine the actual mix. The initial UI choice is EDM, with **Fast beats only (reported 150–220 BPM)** enabled. Disabling it explicitly allows slower reported tempos. No tempos are doubled to force a match. Cross-genre wildcards are off by default; opting in allows at most one after fresh on-genre artists. Explicit Works feedback and favorites take priority. Artist repetition is a soft ranking penalty with a maximum of two per artist in this original builder. Familiar picks / album cuts are editorial labels. These labels are not verified stream counts or claims of obscurity.

**Works for my PR**, **Not for my PR** and **Too slow / too much downtime** record your explicit opinion. Rejected and too-slow tracks are excluded from future PR mixes; **Only songs I have marked as working** selects only those you approved. No energy rating is inferred from BPM, Spotify activity, or lifting results. Feedback on Spotify-linked rows is removed with those rows on disconnect or 30-day expiry. Favorites/exclusions are also respected. A manually edited BPM keeps its user annotation and is skipped by the sourced catalog with an explanation.

The button searches for matching original recordings by title, artist, album and duration. Known remaster packaging is allowed; remixes, live performances and unsupported metadata are skipped. See [all BPM sources](docs/PR_MIX.md). Reports are estimates, not measurements made by this app, and cannot guarantee constant intensity or a fast intro. Strict EDM currently leans toward drum and bass; rap can feel half-time. The catalog is finite and deterministic, not automatic Spotify-wide discovery or an ML model.

Matching choices reuse a local draft while preferences stay unchanged. A changed selection creates a new local playlist; it never rewrites an older playlist or reuses its Spotify target. Use **Review / save this playlist** for explicit private export. A known failed fill retries the same target; Protect stops that save locally. An uncertain creation stays blocked until you check Spotify and explicitly release the local draft, after which a separate copy can be made. A copy could duplicate a playlist already created by an uncertain request.

PR mode marks the **next logged set** as an attempt, then ends. An attempt is separate from an achieved weight PR. Play music manually in Spotify before the lift; Tempo does not control playback or detect physical attempts. The button never invents workouts or sets.

## Four interface designs

Use the **◈ Choose look** button beside Connect Spotify to choose Pulse Green (black/emerald), Afterhours (black/violet), Heatwave (black/orange), or Volt (black/acid yellow). All four use opaque surfaces, no glass effects and no human imagery. The original SVG headphone mascot changes accent color with your choice. Selection persists in browser local storage without changing workouts. URLs accept `?theme=pulse`, `?theme=violet`, `?theme=heat` or `?theme=volt`.

## Try the entire free workflow

1. Click **Try a sample music catalog**, or choose **Try fictional sample tracks** in Playlist Studio when your library is empty. Samples are fictional; tempos are marked estimated or unknown. Samples have no fake Spotify IDs.
2. Start `Push day`, enter bench press, 8 reps, 60 kg, and attach `Iron Pulse`. Log another heavier set for a new PR, then finish the session.
3. Select **Heavy lifting** or **Playlist studio**, choose how many songs you want, and build the mix. No BPM is required. Review selection reasons and download CSV.
4. **Progress** shows heaviest records, volume, workouts and saved mixes.
5. Add your own tracks in **Music library** using just a song title and artist. BPM is optional and tucked under Optional music details, along with tap tempo. Genre, favorite, explicit, and exclusion flags are editable. A Spotify ID is optional: the 22-character portion after `/track/` in a Spotify track URL, excluding any query string.

## Optional Spotify connection

1. Create a personal, non-commercial app at https://developer.spotify.com/dashboard. The app owner must have Premium. Add testers in Settings → Users and Access (current development mode allows up to five authenticated users).
2. Register the exact redirect `http://127.0.0.1:8000/auth/spotify/callback`. Spotify HTTP redirects must use loopback IP literals; `localhost` is not accepted.
3. Set `SPOTIFY_CLIENT_ID=your_public_client_id` in `.env`. Leave other defaults, restart, then click **Connect Spotify**. No client secret is used. Read the privacy notice and app terms and explicitly consent in the dialog. Initial permission is read-only (`user-read-currently-playing`). You must separately review and decide whether to accept Spotify’s Developer Agreement in its dashboard.
4. Play a song in Spotify. Choose the capture checkbox when logging a set. Capture requests a **snapshot at log time**, not all music throughout a set. Paused/no playback, podcasts, local files, denied permissions and errors save the set without music and show a warning.
5. Search/import individual Spotify tracks, or import your own PR playlist with the separately requested `playlist-read-private` scope. Import does **not** supply BPM or overwrite your annotations. BPM remains optional.
6. Build/review a mix and choose **Save privately to Spotify**. The first export opens a separate permission request for `playlist-modify-private`. After authorization, review the saved mix and select export again. This permission can edit private playlists generally; our code only writes to playlists it creates. Only tracks with Spotify IDs export; local-only tracks are skipped with a visible count. CSV includes all tracks. Spotify handles playback in its own app.

Changing port requires updating `APP_ORIGIN`, `SPOTIFY_REDIRECT_URI`, and Spotify's registered redirect together. HTTPS requires `COOKIE_SECURE=true`. Disconnect removes local tokens, pending OAuth states, consent, Spotify-linked tracks, captured associations and local mixes containing them; your workout sets and purely local tracks remain. Spotify-linked records also expire after 30 days, purged on startup/access or hourly while running. Revoke the grant separately at https://www.spotify.com/account/apps/ if desired. Already exported Spotify playlists stay in Spotify after local deletion.

## Tempo and personalization

**The default mix builder does not require or match BPM.** It ranks your library using favorites, artist/genre preferences and matching-phase workout history. Missing tempo remains null and does not exclude a song. Track entry asks only for title and artist. To enable tempo filtering, expand Tempo matching (optional) and opt in to Match songs to a BPM range; the API equivalent is `match_tempo=true` (default false).

No external BPM lookup API is enabled. The PR starter includes a small attributed set of published tempo reports; other songs use user entry or tap tempo. User entry and tap tempo avoid paid APIs, scraping, uncertain licenses, restricted Spotify audio endpoints, and invented metadata. The general builder uses manually added tracks, explicit Spotify imports, selected editorial discoveries, and tracks captured at log time. My PR sound uses only your references, approved songs, and its optional editorial discoveries. Entering artist names only prioritizes existing library tracks; it does not fetch their songs. Empty libraries show onboarding instead of submitting an impossible mix. There is no unlimited automatic discovery.

- Phase defaults are editable musical preferences: warm-up 110, heavy lifting 150, cooldown 85 BPM. BPM is not exercise intensity.
- `user` = entered by you, not independently verified; `estimated` = tap/other user estimate; `unknown` = null BPM. Never inferred from genre, title, or lift weight.
- Tap tempo uses the median interval from ≥5 taps, at most the last 17; a pause over 2.5 seconds resets. Estimates may be half/double perceived tempo. No audio is recorded or downloaded.
- Avoided and disallowed explicit tracks are always excluded. In optional tempo-matching mode, known tempos must fit target ± tolerance. Estimates can be excluded. Unknowns are excluded by default; explicitly enabled unknowns come last and are labeled unfiltered.
- Base score is zero in normal mode, or 100 − BPM distance in optional tempo-matching mode, +15 favorite, +12 preferred artist substring, +10 preferred genre tag, +2 per matching-phase logged set (cap 5), +3 per matching-phase historical PR association (cap 3). These history/PR bonuses apply only to tracks without Spotify IDs; Spotify-linked history is not analyzed into song-performance metrics. Ties use local track ID. No machine learning or external AI receives Spotify data.
- Results explain selection and warn about shortages. The app never silently widens ranges. A PR/song association is not evidence of causation.

Saved mixes preserve order, reasons and criteria. Track metadata is live: edits appear in older mixes. **Rebuild after BPM changes** to apply filters again.

## Workout details

Reps and external load are logged per set; pounds convert to canonical kg with `1 lb = 0.45359237 kg`. UI history displays kg. Exercise names normalize whitespace/case. Different equipment/variations should have distinct names.

A weight PR means a positive load above the previous heaviest for that exercise, regardless of reps. First positive load establishes a record. Bodyweight uses 0 external load and does not earn a weight PR. PR-at-log-time badges are historical; deletion updates current record summaries but does not rewrite past badges. Estimated 1RM uses Epley only for ≤12 reps and is not a tested max. Volume = sum(kg × reps).

Finished workouts cannot accept new sets. Delete a mistaken set and re-log in a new session. Sessions and sets can be removed. Multiple open sessions are allowed; most recent resumes on reload. Track links are labeled manual or Spotify snapshot, with capture timestamps stored.

## Repeatable offline mock run

```sh
python -m pip install -r requirements-dev.txt
python tools/mock_run.py --report mock-report.json
```

The runner exercises a complete simulated user journey plus regressions. Each test uses a temporary database; a socket guard blocks outbound connections. Spotify OAuth, search, capture, refresh, private creation, fill, failures and rate limits use fake HTTP responses. The JSON report includes test outcomes, successful route coverage, line/branch coverage, missing lines/branches, and unexecuted functions. Nonzero exit means a failed test or an application route without a successful case. Plain `python -m pytest -q` also works. Use `requirements-lock.txt` for the exact validated environment.

For an isolated **browser rehearsal**, launch from this directory:

```sh
python -m uvicorn tools.mock_app:create_mock_app --factory --host 127.0.0.1 --port 8001 --no-access-log
```

Open **http://localhost:8001** (not 127.0.0.1). The different cookie host protects your real profile. A visible MOCK TEST banner identifies the temporary environment; its connection and saves are simulated. Do not enter personal data or follow fake Spotify links. Stop with Ctrl+C; its temporary data is discarded. This mock app is a separate entry point, never enabled in production.

Latest validation (October 21, 2026): **108 passing offline checks, 38/38 routes** with successful cases, plus JavaScript syntax and input-helper checks. Browser rehearsal verified reference import, personalized selection, feedback affecting the next mix, PR moment editing, and one-set PR mode with simulated capture. OAuth and export are covered with mocked Spotify responses. These checks do not prove every input or real Spotify request works. No real Spotify writes were made for this revision. See [validation details](docs/VALIDATION.md).

## Data and security

Read the user-facing [privacy notice](http://127.0.0.1:8000/privacy) and [app terms](http://127.0.0.1:8000/terms), plus the [technical terms review](docs/TERMS_REVIEW.md). This review is not a legal/security certification or Spotify approval. The app does not accept Spotify’s developer agreement for you. The private local operator is the person running this installation; sharing requires an identified operator/contact and legal/deployment review.

The random HTTP-only SameSite cookie identifies a browser-local profile. Each browser has its own data; all API ID lookups check ownership. Writes require a CSRF header, and the configured host/origin is checked. No password login, public registration, email recovery or cloud sync is provided. Clearing cookies loses profile access. Keep the same browser and origin, and back up data.

**Download my data** exports catalog, workouts, sets, playlists and items as JSON without tokens/session secrets. JSON re-import is not implemented. For full restore, stop the server and back up the database and encryption key together; keep your browser cookie. Profile deletion cascades through local data; Spotify exports remain external. CSV escapes formula-leading text.

Spotify tokens are Fernet encrypted on the server; neither browser storage nor cookies contain tokens. State is ten-minute, single-use, browser-bound, with S256 PKCE. Tokens refresh server-side; rate-limited calls honor `Retry-After` with an app-wide cooldown. Local terms/privacy and data-use consent are required before Spotify access. No automatic write retry after uncertain creation. A created playlist ID is persisted before filling; subsequent fill attempts use idempotent replacement of the same playlist.

The generated key beside the database protects accidental token exposure, not compromise of both files. For stronger separation set `TOKEN_ENCRYPTION_KEY` externally to a Fernet key generated with:

```sh
python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())'
```

Changing/losing the key requires disconnect/reconnect; workouts remain readable. No external fonts/scripts, analytics, audio downloads or paid services. The same-origin frontend uses CSP, no-store responses and escaped dynamic text. `/openapi.json` supplies the API schema; CDN-dependent interactive docs are disabled.

This is a **local personal MVP**. Do not expose it as a public service. Production requires account authentication/recovery, a broader migration framework, distributed refresh/export locks, durable job state, traffic/request-size controls, retention policy and security review.

## API and schema

[`app/schema.sql`](app/schema.sql) is executable schema version 5; [`docs/SCHEMA.md`](docs/SCHEMA.md) describes relationships. All times are UTC ISO timestamps. Read `GET /api/status` to establish the cookie and obtain `csrf`; send `X-CSRF-Token` on writes.

| Routes | Purpose |
| --- | --- |
| `GET /privacy`, `GET /terms`, `POST /api/spotify/consent` | Notice and explicit pre-connection consent |
| `GET /health`, `GET /api/status` | Readiness and local connection state |
| `GET, POST /api/workouts` | List/start sessions |
| `GET, DELETE /api/workouts/{id}` | Inspect/remove session |
| `POST /api/workouts/{id}/sets`, `POST /api/workouts/{id}/finish` | Log/finish |
| `DELETE /api/sets/{id}`, `GET /api/prs` | Remove set; records |
| `GET, POST /api/tracks`, `PUT /api/tracks/{id}` | Catalog and full track edits |
| `GET, POST /api/playlists` | Saved mixes and generation |
| `POST /api/spotify/reference` | Read your submitted playlist into PR references; no Spotify writes |
| `POST /api/playlists/heavy-first` | Reference-led PR mix with optional discoveries and BPM filtering |
| `PATCH /api/tracks/{id}/pr-fit` | Explicit PR feedback; negative feedback affects future PR mixes |
| `POST /api/playlists/pr-attempt` | Find/reuse the attributed fast PR starter; no Spotify writes |
| `GET /api/playlists/{id}/csv`, `POST /api/playlists/{id}/spotify` | Export |
| `GET /auth/spotify/login`, `GET /auth/spotify/callback` | PKCE OAuth |
| `GET /api/spotify/search?q=…`, `POST /api/spotify/import` | Explicit search/import |
| `GET /api/spotify/current`, `POST /api/spotify/disconnect` | Snapshot/disconnect and local Spotify-data deletion |
| `GET /api/data/export`, `DELETE /api/data`, `POST /api/demo` | Backup/erase/samples |

## Troubleshooting

- **403 Spotify:** check Premium app owner, test-user allowlist, scopes and app mode. Local features work independently.
- **429:** wait at least `Retry-After`; developer-account quotas can last longer than short rate limits. No aggressive retries.
- **Empty/no matches:** import or add songs to Music library first; artist preferences only rank songs already there. BPM is optional. If you enabled tempo matching, turn it off, widen the range, or allow unknown tempo.
- **Partial export:** retry fills the stored Spotify playlist. An uncertain/failed create is conservatively blocked from automatic recreation; inspect Spotify for an empty playlist and generate a new local mix before retrying. CSV always works.
- **Missing data:** use the same browser, IP, port and launch directory. Cookie/account recovery is not implemented.
- **Port busy:** choose another local port and update `.env` plus Spotify's registered redirect together.

## Source layout

`app/main.py`: routes, ownership, sessions, OAuth and exports. `config.py`: environment validation. `db.py`: connections/encryption. `models.py`: request validation. `playlist.py`: general deterministic ranking. `heavy.py`: explicit references, bounded imports and editorial discoveries. `pr_mix.py`: original sourced-tempo starter. `spotify.py`: minimal allowed HTTP integration. `static/`: responsive frontend. `tests/`: offline integration coverage. `docs/`: verified API restrictions/schema. No embedded secrets.
