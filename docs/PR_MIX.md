# Reference-led PR mixes (October 21, 2026)

**My PR sound** is the primary reference-led flow. It uses user-selected examples and explicit feedback, optional discoveries from the nine editorial links in `app/heavy.py`, and optional tempo filtering. Missing BPM is never inferred. It does not claim to recognize heaviness, drops, popularity or song-performance causality from Spotify data. See the README for selection, retention and feedback behavior.

The remainder documents the separate original sourced-tempo catalog, kept under **Other sounds & the original fast-tempo builder**. Its strict defaults and previous saved mixes remain available. Feedback and rank now survive its variety pass; positive feedback outranks soft artist-variety penalties.

# PR catalog and tempo provenance

34 manually curated candidates. Source: [GetSongBPM](https://getsongbpm.com/about), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), checked October 18, 2026. BPM values are unchanged reported estimates. No Spotify audio-features, recommendations, popularity, energy values, audio downloads, runtime scraping, or paid APIs are used. Artist/album/duration matching protects against transferring a report to a remix or live version.

Genre, sound grouping and familiar/album-cut role are editorial. They do not establish low streaming numbers. Strict 150–220 BPM is enabled by default; slower catalog entries appear only when explicitly disabled. Values are never automatically halved or doubled. PR feel is a user's optional opinion, not an inferred energy/performance score.

| Track | Artist | Genre / sound | Role | Reported BPM | Source |
|---|---|---|---|---:|---|
| The Trooper | Iron Maiden | metal / Classic heavy metal | Familiar pick | 161 | [Report](https://getsongbpm.com/song/the-trooper/EMVAN) |
| Metabolic | Slipknot | metal / Percussive extreme metal | Album cut | 194 | [Report](https://getsongbpm.com/album/iowa/jPzY) |
| Master of Puppets | Metallica | metal / Thrash metal | Familiar pick | 220 | [Report](https://getsongbpm.com/album/master-of-puppets/OEBp) |
| Suffocating Sight | Trivium | metal / Melodic metalcore | Album cut | 159 | [Report](https://getsongbpm.com/album/ascendancy/4R0p1) |
| The Heretic Anthem | Slipknot | metal / Percussive extreme metal | Familiar pick | 200 | [Report](https://getsongbpm.com/album/iowa/jPzY) |
| Damage, Inc. | Metallica | metal / Thrash metal | Album cut | 182 | [Report](https://getsongbpm.com/album/master-of-puppets/OEBp) |
| Like Light to the Flies | Trivium | metal / Melodic metalcore | Familiar pick | 212 | [Report](https://getsongbpm.com/album/ascendancy/4R0p1) |
| Deja-Vu | Iron Maiden | metal / Classic heavy metal | Album cut | 188 | [Report](https://getsongbpm.com/song/deja-vu/P1zpz) |
| Backbone | Gojira | metal / Progressive groove metal | Familiar pick | 180 | [Report](https://getsongbpm.com/album/from-mars-to-sirius/0YGMv) |
| From the Sky | Gojira | metal / Progressive groove metal | Album cut | 174 | [Report](https://getsongbpm.com/album/from-mars-to-sirius/0YGMv) |
| Incurably Innocent | At the Drive-In | metal / Post-hardcore | Familiar pick | 184 | [Report](https://getsongbpm.com/album/in-ter-a-li-a/1njAG) |
| Pendulum in a Peasant Dress | At the Drive-In | metal / Post-hardcore | Album cut | 172 | [Report](https://getsongbpm.com/album/in-ter-a-li-a/1njAG) |
| Rock It | Sub Focus | edm / Festival drum and bass | Familiar pick | 174 | [Report](https://getsongbpm.com/album/sub-focus/m7N2E) |
| Deep Space | Sub Focus | edm / Festival drum and bass | Album cut | 174 | [Report](https://getsongbpm.com/album/sub-focus/m7N2E) |
| Witchcraft | Pendulum | edm / Rock / drum and bass | Familiar pick | 172 | [Report](https://getsongbpm.com/album/immersion/XkQPl) |
| Under the Waves | Pendulum | edm / Rock / drum and bass | Album cut | 172 | [Report](https://getsongbpm.com/album/immersion/XkQPl) |
| Mantra | Noisia | edm / Technical drum and bass | Familiar pick | 171 | [Report](https://getsongbpm.com/album/outer-edges/4DB2g) |
| Anomaly | Noisia | edm / Technical drum and bass | Album cut | 171 | [Report](https://getsongbpm.com/album/outer-edges/4DB2g) |
| We Are the Energy | Metrik | edm / Melodic drum and bass | Familiar pick | 174 | [Report](https://getsongbpm.com/album/ex-machina/K2vEn) |
| Thunderblade | Metrik | edm / Melodic drum and bass | Album cut | 174 | [Report](https://getsongbpm.com/album/ex-machina/K2vEn) |
| Omen | The Prodigy | edm / Rave / big beat | Familiar pick | 144 | [Report](https://getsongbpm.com/album/invaders-must-die/m2g9R) |
| Run with the Wolves | The Prodigy | edm / Rave / big beat | Album cut | 165 | [Report](https://getsongbpm.com/album/invaders-must-die/m2g9R) |
| Elektrobank | The Chemical Brothers | edm / Psychedelic breaks | Album cut | 167 | [Report](https://getsongbpm.com/album/dig-your-own-hole/89025) |
| Harder, Better, Faster, Stronger | Daft Punk | edm / French house | Familiar pick | 123 | [Report](https://getsongbpm.com/album/discovery/B610k) |
| Superheroes | Daft Punk | edm / French house | Album cut | 140 | [Report](https://getsongbpm.com/album/discovery/B610k) |
| 'Till I Collapse | Eminem | rap / Anthem rap | Familiar pick | 172 | [Report](https://getsongbpm.com/album/the-eminem-show/EzgN) |
| Lie, Cheat, Steal | Run The Jewels | rap / Industrial rap | Familiar pick | 166 | [Report](https://getsongbpm.com/album/run-the-jewels-2/EXNQl) |
| Jeopardy | Run The Jewels | rap / Industrial rap | Album cut | 179 | [Report](https://getsongbpm.com/album/run-the-jewels-2/EXNQl) |
| PERCS / PERCZ | Denzel Curry | rap / Hard-edged rap | Familiar pick | 160 | [Report](https://getsongbpm.com/album/ta13oo/8xoYl) |
| I Don't Age | Royce Da 5'9" | rap / Lyrical rap | Album cut | 164 | [Report](https://getsongbpm.com/album/the-allegory/4qqn1) |
| Pendulum | Royce Da 5'9" | rap / Lyrical rap | Album cut | 175 | [Report](https://getsongbpm.com/album/the-allegory/4qqn1) |
| Blood on the Leaves | Kanye West | rap / Experimental rap | Familiar pick | 171 | [Report](https://getsongbpm.com/album/yeezus/Zrqyg) |
| Black Skinhead | Kanye West | rap / Experimental rap | Familiar pick | 64 | [Report](https://getsongbpm.com/album/yeezus/Zrqyg) |
| DNA. | Kendrick Lamar | rap / West Coast rap | Familiar pick | 72 | [Report](https://getsongbpm.com/song/dnapoint/EqjBJm) |

Selection preserves incoming ranking, prioritizes Works feedback and favorites, and applies a soft artist repetition penalty with a maximum of two per artist. Sound-group and familiarity labels describe the catalog; they are not enforced coverage guarantees. When enabled, at most one wildcard can cross genres; an on-genre track starts the mix. Shortages remain visible rather than relaxing filters. Songs marked too slow or excluded never enter a new PR mix. Only-tested mode requires explicit Works feedback. Your manual BPM edits are preserved and skipped by this sourced catalog, with a warning.

Catalog options and a hash of track preferences determine local reuse. A changed selection gets a new local playlist; earlier item orders and Spotify targets remain intact. Metadata stays live in old playlists, so annotations may change there. User feedback on Spotify-linked tracks expires/deletes with those tracks. The catalog is deterministic, finite and presently weighted toward drum and bass in strict EDM mode. Fast reported tempo cannot guarantee sustained energy; intros, breakdowns and half-time perception vary.
