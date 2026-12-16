"""Explicit taste examples and editorial discoveries. No inferred audio features or ML."""
import hashlib
from fastapi import HTTPException
from .pr_mix import normalized, recording_name
from .spotify import metadata, search_items

# These links are editorial listening suggestions, not measured similarity or popularity.
NEIGHBORS = (
    ('Rob Zombie', 'White Zombie', 'More Human Than Human', 'Industrial groove and repeating guitar hooks'),
    ('Rob Zombie', 'Static-X', 'Push It', 'Mechanical rhythm and distorted riff repetition'),
    ('Korn', 'Sepultura', 'Roots Bloody Roots', 'Percussive groove and forceful vocal delivery'),
    ('Slipknot', 'Mudvayne', 'Dig', 'Rhythmic stops and aggressive vocal delivery'),
    ('Pantera', 'Machine Head', 'Davidian', 'Groove-oriented guitar accents'),
    ('Deftones', 'Helmet', 'Unsung', 'Repeating riffs and stop-start accents'),
    ('Slayer', 'Testament', 'D.N.R. (Do Not Resuscitate)', 'Thrash-oriented guitar drive'),
    ('Metallica', 'Gojira', 'Backbone', 'Dense riff repetition and percussive attack'),
    ('Avenged Sevenfold', 'Trivium', 'Like Light to the Flies', 'Melodic guitar passages and forceful vocals'),
)


def rejected(t):
    return t.get('avoided') or t.get('pr_rejected') or t.get('pr_fit') == 'too-slow'


def eligible(t, options):
    return (not rejected(t) and (options.allow_explicit or not t['explicit'])
            and (not options.tested_only or t.get('pr_fit') == 'works')
            and (not options.strict_tempo or
                 (options.include_unknown if t['bpm'] is None else 150 <= t['bpm'] <= 220)))


def taste_picks(tracks):
    return [dict(t) for t in tracks if (t['pr_anchor'] or t['pr_fit'] == 'works') and not rejected(dict(t))]


def neighbor_seeds(anchors, variation=0):
    artists = {normalized(a) for t in anchors for a in t['artist'].split(', ')}
    seeds = [s for s in NEIGHBORS if normalized(s[0]) in artists]
    return sorted(seeds, key=lambda s: hashlib.sha256(f'{variation}:{s}'.encode()).hexdigest())


async def resolve_neighbors(spotify, uid, seeds):
    resolved, missing = [], []
    for anchor_artist, artist, title, rationale in seeds:
        result = await spotify.request(uid, 'GET', '/search', params={
            'q': f'track:"{title}" artist:"{artist}"', 'type': 'track', 'limit': 10})
        match = next((t for t in search_items(result)
                      if t.get('type') == 'track' and not t.get('is_local') and t.get('is_playable', True)
                      and recording_name(str(t.get('name', ''))) == normalized(title)
                      and isinstance(t.get('artists'), list)
                      and normalized(artist) in [normalized(a.get('name', '')) for a in t['artists']
                                                if isinstance(a, dict) and isinstance(a.get('name'), str)]), None)
        try:
            if not match:
                raise HTTPException(422, 'No matching recording')
            resolved.append((metadata(match), f'Editorial suggestion from your {anchor_artist} picks: {rationale}. Untested; not measured similarity'))
        except HTTPException:
            missing.append(title)
    return resolved, missing


def select_heavy(tracks, discoveries, options):
    """Explicit feedback wins over variety; discovery budget is a user choice, not a taste score."""
    tracks = [dict(t) for t in tracks]
    anchors = [t for t in taste_picks(tracks) if eligible(t, options)]
    if not anchors:
        return [], ['No eligible reference songs. Adjust your filters before adding discoveries.']
    anchor_ids = {t['id'] for t in taste_picks(tracks)}
    exploratory = [t for t in tracks if t['id'] in discoveries and t['id'] not in anchor_ids and eligible(t, options)]
    seen, artists, selected = set(), {}, []
    def identity(t):
        return t.get('spotify_id') or ('local', t['id'])
    def take(pool, n, discovery=False):
        available = [t for t in pool if identity(t) not in seen]
        for _ in range(n):
            if not available:
                break
            # Variety only breaks ties within the same explicit preference tier.
            t = min(available, key=lambda t: (
                t.get('pr_fit') != 'works', not t.get('favorite'),
                artists.get(normalized(t['artist']), 0),
                hashlib.sha256(f'{options.variation}:{identity(t)}'.encode()).hexdigest()))
            reason = discoveries[t['id']] if discovery else 'Your PR reference' if t['pr_anchor'] else 'Marked Works for my PR'
            if t.get('pr_fit') == 'works':
                reason += '; you marked this as working for your PR'
            if t.get('favorite'):
                reason += '; favorite'
            reason += '; tempo unknown' if t['bpm'] is None else f'; {t["bpm"]:g} BPM ({t["bpm_source"]})'
            if t.get('pr_cue_seconds') is not None and t['pr_cue_seconds']*1000 < t['duration_ms']:
                cue = t['pr_cue_seconds']
                reason += f'; your PR moment {cue//60}:{cue%60:02d}'
            selected.append((t, reason))
            seen.add(identity(t))
            artists[normalized(t['artist'])] = artists.get(normalized(t['artist']), 0) + 1
            available = [v for v in available if identity(v) not in seen]
    take(anchors, options.count-options.discoveries)
    take(exploratory, options.discoveries, True)
    take(anchors, options.count-len(selected))
    warnings = []
    if any(t.get('pr_cue_seconds') is not None and t['pr_cue_seconds']*1000 >= t['duration_ms'] for t, _ in selected):
        warnings.append('A saved PR moment is beyond the current track duration. Edit it in your reference songs; the saved value was kept.')
    actual = sum(t['id'] in discoveries and t['id'] not in anchor_ids for t, _ in selected)
    if actual < options.discoveries:
        warnings.append(f'{actual} of {options.discoveries} discovery slots filled. Used your picks where possible; no unrelated filler.')
    if len(selected) < options.count:
        warnings.append(f'{len(selected)} of {options.count} songs fit. Add more reference songs or adjust your filters.')
    references = taste_picks(tracks)
    if options.strict_tempo:
        low = sum(t['bpm'] is not None and not 150 <= t['bpm'] <= 220 for t in references)
        unknown = sum(t['bpm'] is None for t in references)
        warnings.append(f'Tempo filter: {low} reference songs outside 150–220 BPM; {unknown} with unknown tempo ({"allowed, unfiltered" if options.include_unknown else "excluded"}).')
    if any(t['bpm'] is None for t, _ in selected):
        warnings.append('Some tempos are unknown. They have not been guessed or matched to a beat range.')
    warnings.append('Built from your picks and explicit feedback. Discovery reasons are editorial suggestions, not measured energy or play counts. Playback and PR moments are manual in Spotify.')
    return selected, warnings


async def read_reference_playlist(spotify, uid, playlist_id):
    """Bounded, all-or-nothing import; never follow remote next URLs or write to Spotify."""
    songs, seen, skipped, duplicates = [], set(), 0, 0
    for offset in range(0, 500, 50):
        page = await spotify.request(uid, 'GET', f'/playlists/{playlist_id}/items', params={'limit': 50, 'offset': offset})
        if not isinstance(page, dict) or not isinstance(page.get('items'), list) or len(page['items']) > 50:
            raise HTTPException(502, 'Spotify returned an invalid playlist page. Nothing was imported.')
        for row in page['items']:
            t = (row.get('item') or row.get('track')) if isinstance(row, dict) else None
            if (not isinstance(t, dict) or row.get('is_local') or t.get('is_local')
                    or t.get('type') != 'track' or t.get('is_playable', True) is False):
                skipped += 1
                continue
            try:
                payload = metadata(t)
                if not payload.spotify_id:
                    raise HTTPException(502, 'No playable track ID')
            except HTTPException:
                skipped += 1
                continue
            if payload.spotify_id in seen:
                duplicates += 1
                continue
            seen.add(payload.spotify_id)
            songs.append(payload)
        if not page.get('next'):
            return songs, skipped, duplicates
    raise HTTPException(413, 'Choose a reference playlist of at most 500 entries. Nothing was imported.')
