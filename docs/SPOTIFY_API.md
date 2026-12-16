# Spotify compatibility review

Verified from official documentation **October 18, 2026**. Availability depends on account/app mode and may change. OAuth was connected by the account owner during local setup; automated network tests remain mocked. The four-track PR starter also completed a live private export; rate-limit and failure scenarios remain mocked.

- [Current quota modes](https://developer.spotify.com/documentation/web-api/concepts/quota-modes): app owner needs Premium; up to five authenticated users, each allowlisted. The subscription requirement belongs to Spotify. The local app and all its APIs are free.
- [February announcement with March update](https://developer.spotify.com/blog/2026-02-06-update-on-developer-access-and-platform-security): reduced endpoint set for new development clients; endpoint changes for existing integrations postponed. We target the current supported routes rather than grandfathered behavior.
- [July 2026 changelog](https://developer.spotify.com/documentation/web-api/references/changes/july-2026): limit increased from one to **25 client IDs** per developer; development quotas count across the developer account; quota exhaustion returns 429, possibly with `QUOTA_EXCEEDED`. July supersedes February's one-app rule.
- [May 2026 changelog](https://developer.spotify.com/documentation/web-api/references/changes/may-2026): `account_id` introduced for stable account linking. This local MVP does not link profiles across browsers or use user IDs for playlist creation.
- [February 2026 migration](https://developer.spotify.com/documentation/web-api/references/changes/february-2026): new `/me/playlists` creation; `/items` playlist operations; search limit ≤10. Removed/reduced fields are not assumed.
- [November 2024 restrictions](https://developer.spotify.com/blog/2024-11-27-changes-to-the-web-api): new use cases/development apps lost audio features, audio analysis, recommendations, related artists and other discovery/editorial functionality. None are called.

## Chosen endpoints

| Request | Scope / use |
| --- | --- |
| Accounts `/authorize`, `/api/token` | Authorization code + S256 PKCE; refresh, no secret/implicit flow |
| `GET /v1/search?type=track&limit=10` | Explicit catalog search |
| `GET /v1/playlists/{id}/items` | `playlist-read-private`; submitted reference playlist only, 50 items/page, app cap 500 |
| `GET /v1/tracks/{id}` | Single-track import, no bulk endpoints |
| `GET /v1/me/player/currently-playing` | `user-read-currently-playing`, on-demand only |
| `POST /v1/me/playlists` | `playlist-modify-private`, `public=false` |
| `PUT /v1/playlists/{id}/items` | Same private scope, idempotent replacement, ≤100 items |

Initial OAuth requests only `user-read-currently-playing`; `playlist-read-private` is requested separately for reference import; `playlist-modify-private` is requested separately for export. Already granted supported scopes are retained. A versioned local privacy/terms/data-use consent gate precedes OAuth. No playback control, listening history, saved-library, top-item or email scope. Snapshot association is metadata only; playback stays in Spotify. Track metadata in the UI links back to the corresponding Spotify track; exported playlists link to Spotify.

Official endpoint references: [currently playing](https://developer.spotify.com/documentation/web-api/reference/get-the-users-currently-playing-track), [search](https://developer.spotify.com/documentation/web-api/reference/search), [single track](https://developer.spotify.com/documentation/web-api/reference/get-track), [create playlist](https://developer.spotify.com/documentation/web-api/reference/create-playlist), [replace playlist items](https://developer.spotify.com/documentation/web-api/reference/reorder-or-replace-playlists-items). Security: [PKCE](https://developer.spotify.com/documentation/web-api/tutorials/code-pkce-flow), [redirect URI rules](https://developer.spotify.com/documentation/web-api/concepts/redirect_uri), [rate limits](https://developer.spotify.com/documentation/web-api/concepts/rate-limits).

## BPM source choice

**User-entered BPM, explicitly estimated tap tempo, and a small attributed PR starter catalog.** The starter reports come from GetSongBPM’s CC BY 4.0 database; its source URLs are stored and shown. No external BPM API is called and no provider key is needed for this curated subset. See PR_MIX.md. All sourced values are marked estimated, not independently verified. Missing BPM is always null. No scraping, undocumented/private API access, audio extraction, downloads, previews, reverse engineering, or AI training on Spotify content. Phase defaults are music preferences and do not estimate track metadata. Fixed local ranking uses only user-entered preferences and the user's own set associations; it makes no causal performance claim.

Keep the project personal/non-commercial; review [Spotify Developer Policy](https://developer.spotify.com/policy) before expanding distribution. Public/extended access is a separate approval process, not guaranteed by this implementation.

## Friendly default mode

Playlist generation defaults to `match_tempo=false`. Songs with unknown BPM are eligible and are ranked by favorites, preferences and phase-specific logged history; the result states tempo was not checked. The optional advanced tempo setting enables the original strict BPM filtering. Neither path guesses missing tempo. The separate original PR-starter uses sourced tempo reports and an optional strict 150–220 BPM range. My PR sound defaults to explicit references with no tempo filter; new discoveries have unknown BPM.

## Terms-related processing limit

Spotify-linked records are subject to 30-day expiry and complete local disconnect cleanup. History/PR scoring is restricted to tracks without Spotify IDs; imported/captured Spotify metadata is not analyzed into listener or performance profiles. See TERMS_REVIEW.md for the conservative implementation choices, remaining operator obligations, and review limitations.

## October 18 review follow-up

The official replacement reference still documents `PUT /v1/playlists/{id}/items`. The live separate metal test returned 404 at this operation after removing the unnecessary details update. Spotify's own web player also reports this test target unavailable; deletion, account mismatch, and other access causes have not been distinguished. No repeated creates or original-playlist overwrite were attempted. Search uses the authenticated user's market; no undocumented `market=from_token` argument was added.

## October 21 reference-import review

The [current playlist-items endpoint](https://developer.spotify.com/documentation/web-api/reference/get-playlists-items) uses `/items`, permits only owner/collaborator playlists, and accepts at most 50 entries per page. The importer accepts current `item` and legacy `track` response fields; it never follows remote pagination URLs. Private reading is separately authorized. Failed pagination leaves the local catalog unchanged.

[Search documentation](https://developer.spotify.com/documentation/web-api/reference/search) limits results to ten and states that a valid user token supplies the account country, overriding a market parameter. The app uses that token and respects an explicit `is_playable=false`; playback availability may still change. No guessed market or unsupported `from_token` value is sent.

The new discovery path makes at most nine exact title/artist searches per build; no recommendations, related-artists, audio features, audio analysis or popularity-derived ranking is used. Unselected search results are not persisted. 403/404/429/5xx and network failures have local-reference fallbacks. Revocation/disconnect is handled separately with cleanup and a reconnect error.
