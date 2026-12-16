"""Small, attributed fast-tempo starter. No scraping, BPM API key, or Spotify analysis."""
import unicodedata
import re
from .spotify import metadata

# Manually curated GetSongBPM reports (CC BY 4.0), checked 2026-10-18.
# No audio-feature, popularity, or energy fields are imported.
import json
from pathlib import Path
PR_KIND = 'pr-discovery-v3'
PR_MIN_BPM, PR_MAX_BPM = 150, 220
PR_STARTER = tuple(json.loads(Path(__file__).with_name('catalog.json').read_text()))


def candidate_seeds(options):
    return [s for s in PR_STARTER if (s['genre'] == options.genre or options.wildcards)
            and (not options.strict_tempo or PR_MIN_BPM <= s['bpm'] <= PR_MAX_BPM)]


def normalized(value):
    return unicodedata.normalize('NFKC', value).strip().casefold()

def recording_name(value):
    # Only known mastering/packaging suffixes. Live, remix and re-recorded remain distinct.
    value = normalized(value)
    return re.sub(r"(?: - (?:[0-9]{4} )?remaster(?:ed)?(?: [0-9]{4})?| \((?:[0-9]{4} )?remaster(?:ed)?(?: [0-9]{4})?\)| \((?:remastered )?(?:deluxe(?: edition| box set)?|bonus track version)\))$", '', value)

def title_matches(title, seed):
    return recording_name(title) in [normalized(v) for v in [seed['title'], *seed.get('aliases', [])]]

def matches_recording(item, seed):
    """Require original title, artist, album and similar duration; never guess a remix's BPM."""
    if not isinstance(item, dict):
        return False
    album_data = item.get('album') or {}
    artists = item.get('artists') or []
    if not isinstance(album_data, dict) or not isinstance(artists, list):
        return False
    album = recording_name(str(album_data.get('name') or ''))
    return (not item.get('is_local') and item.get('type', 'track') == 'track'
            and isinstance(item.get('name'), str) and title_matches(item['name'], seed)
            and normalized(seed['artist']) in [normalized(a['name']) for a in artists if isinstance(a, dict) and isinstance(a.get('name'), str)]
            and album == normalized(seed['album'])
            and isinstance(item.get('duration_ms'), (int, float))
            and abs(item['duration_ms']/1000-seed['seconds']) <= 8
            and item.get('is_playable', True) is not False
            and isinstance(item.get('id'), str) and re.fullmatch(r'[A-Za-z0-9]{22}', item['id']) is not None)

def editorial_seed(track):
    credits = [normalized(a) for a in track['artist'].split(', ')]
    return next((s for s in PR_STARTER if title_matches(track['title'], s)
                 and normalized(s['artist']) in credits), None)


def balance_tracks(ranked, count, genre='metal', wildcards=False):
    """Spread artists before repeats; editorial roles never imply measured popularity."""
    remaining = [(t, reason, editorial_seed(t)) for t, reason in ranked]
    remaining = [r for r in remaining if r[2]]
    result, artists, sounds = [], {}, {}
    wildcard_count = 0
    while remaining and len(result) < count:
        eligible = [r for r in remaining if artists.get(r[2]['artist'], 0) < 2
                    and (r[2]['genre'] == genre or (wildcards and wildcard_count < 1))]
        if not eligible:
            break
        # Only use an opted-in wildcard after at least one on-genre selection.
        if not result:
            eligible = [r for r in eligible if r[2]['genre'] == genre]
            if not eligible:
                break
        desired = 'Familiar pick' if len(result) % 2 == 0 else 'Album cut'
        previous = editorial_seed(result[-1][0])['artist'] if result else None
        track, reason, seed = min(eligible, key=lambda r: (
            r[0].get('pr_fit') != 'works', not r[0]['favorite'],
            -r[0].get('_rank_score', 0) + 5*artists.get(r[2]['artist'], 0)
            + 3*(r[2]['artist'] == previous),
            ranked.index((r[0], r[1]))))
        label = 'Wildcard · ' if seed['genre'] != genre else ''
        result.append((track, label + seed['role'] + ' · ' + seed['sound'] + '; ' + reason))
        artists[seed['artist']] = artists.get(seed['artist'], 0) + 1
        sounds[seed['sound']] = sounds.get(seed['sound'], 0) + 1
        wildcard_count += seed['genre'] != genre
        remaining.remove((track, reason, seed))
    return result


async def resolve_starter(spotify, uid, seeds=None):
    resolved, missing = [], []
    for seed in (PR_STARTER if seeds is None else seeds):
        title, artist = seed['title'].replace(chr(34), ''), seed['artist'].replace(chr(34), '')
        result = await spotify.request(uid, 'GET', '/search', params={
            'q': f'track:"{title}" artist:"{artist}"', 'type': 'track', 'limit': 10})
        from .spotify import search_items
        candidate = next((t for t in search_items(result) if matches_recording(t, seed)), None)
        if candidate:
            from fastapi import HTTPException
            try:
                resolved.append((metadata(candidate), seed))
            except HTTPException:
                missing.append(seed['title'])
        else:
            missing.append(seed['title'])
    return resolved, missing
