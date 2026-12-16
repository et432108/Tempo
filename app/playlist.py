"""Deterministic ranking over the user's own catalog; no ML or remote recommendations."""
DEFAULT_BPM = {'warm-up': 110, 'heavy': 150, 'cooldown': 85}

def rank_tracks(tracks, history, criteria):
    target = (criteria.target_bpm or DEFAULT_BPM[criteria.phase]) if criteria.match_tempo else None
    ranked = []
    unknown_count = 0
    for track in tracks:
        t = dict(track)
        if t['avoided'] or (t['explicit'] and not criteria.allow_explicit):
            continue
        bpm = t['bpm']
        if criteria.match_tempo and bpm is None:
            unknown_count += 1
            if not criteria.include_unknown:
                continue
        elif criteria.match_tempo and ((t['bpm_source'] == 'estimated' and not criteria.include_estimated) or abs(bpm-target) > criteria.tolerance):
            continue
        stats = history.get(t['id'], {})
        reasons = []
        score = (100 - abs(bpm-target)) if criteria.match_tempo and bpm is not None else 0
        if not criteria.match_tempo:
            reasons.append('From your library')
        elif bpm is not None:
            reasons.append(f'{bpm:g} BPM · {t["bpm_source"]}')
        else:
            reasons.append('Tempo unknown; unfiltered fallback')
        if t['favorite']:
            score += 15
            reasons.append('Favorite')
        if any(a in t['artist'].casefold() for a in criteria.preferred_artists):
            score += 12
            reasons.append('Preferred artist')
        if t['genre'].casefold() in criteria.preferred_genres:
            score += 10
            reasons.append('Preferred genre tag')
        if stats.get('uses'):
            score += min(stats['uses'], 5) * 2
            reasons.append('Used in this workout phase')
        if stats.get('prs'):
            score += min(stats['prs'], 3) * 3
            reasons.append('Linked to a past PR (association only)')
        t['_rank_score'] = score
        ranked.append((criteria.match_tempo and bpm is None, -score, t['id'], t, '; '.join(reasons)))
    ranked.sort(key=lambda x: x[:3])
    result = [(v[3], v[4]) for v in ranked[:criteria.count]]
    warnings = []
    if len(result) < criteria.count:
        warnings.append(f'Found {len(result)} of {criteria.count} requested tracks. '+('Add BPM metadata or widen the range.' if criteria.match_tempo else 'Add more songs to your library for a longer mix.'))
    if unknown_count and not criteria.include_unknown:
        warnings.append(f'{unknown_count} track(s) with missing BPM were excluded.')
    if criteria.match_tempo and any(t['bpm'] is None for t, _ in result):
        warnings.append('Unknown-tempo tracks are appended; their tempo has not been matched.')
    if criteria.match_tempo and any(t['bpm_source'] == 'estimated' for t, _ in result):
        warnings.append('Estimated BPM is unverified and may be half or double the perceived beat.')
    if not criteria.match_tempo:
        warnings.append('Built from your library, favorites, preferences and training history. Tempo has not been checked.')
    return result, warnings, target
