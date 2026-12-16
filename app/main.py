from contextlib import asynccontextmanager
from pathlib import Path
from datetime import datetime, timezone
from urllib.parse import urlencode, urlparse
import base64
import hashlib
import json
import secrets
import sqlite3
import time
import csv
import io
import httpx
from fastapi import FastAPI, HTTPException, Request, Query, Body
from fastapi.responses import FileResponse, RedirectResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
from .config import Settings
from .db import Database
from .models import WorkoutIn, SetIn, TrackIn, PlaylistIn, ImportTrack, SpotifyConsent, DiscoveryIn, PrFitIn, AbandonSaveIn
from .playlist import rank_tracks
from .spotify import Spotify, SCOPES, EXPORT_SCOPES, metadata, search_items
from .privacy import CONSENT_VERSION, SPOTIFY_RETENTION_SECONDS, purge_spotify_data
from .pr_mix import resolve_starter, PR_STARTER, PR_KIND, PR_MIN_BPM, PR_MAX_BPM, candidate_seeds, balance_tracks, editorial_seed
from .models import ReferenceImport, HeavyIn
from .heavy import read_reference_playlist, taste_picks, neighbor_seeds, resolve_neighbors, select_heavy, eligible

STATIC = Path(__file__).parent / 'static'
def now():
    return datetime.now(timezone.utc).isoformat()

def public(row):
    data = dict(row)
    data.pop('user_id', None)
    return data

def create_app(settings=None):
    settings = settings or Settings.from_env()
    settings.validate()

    @asynccontextmanager
    async def lifespan(app):
        app.state.db = Database(settings)
        async with httpx.AsyncClient(timeout=12) as client:
            app.state.http = client
            app.state.spotify = Spotify(app)
            app.state.export_locks = {}
            app.state.pr_locks = {}
            import asyncio
            async def retention_loop():
                while True:
                    await asyncio.sleep(3600)
                    with app.state.db.connect() as db:
                        db.execute('DELETE FROM oauth_states WHERE expires_at<?', (time.time(),))
                        for row in db.execute('SELECT id FROM users').fetchall():
                            purge_spotify_data(db, row[0], expired_only=True)
            cleanup_task = asyncio.create_task(retention_loop())
            try:
                yield
            finally:
                cleanup_task.cancel()
                try:
                    await cleanup_task
                except asyncio.CancelledError:
                    pass

    app = FastAPI(title='Tempo · Workout + music tracker', version='1.5.0', lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.settings = settings
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[urlparse(settings.origin).hostname])

    @app.middleware('http')
    async def browser_session(request, call_next):
        uid = request.cookies.get('tempo_session', '')
        fresh = False
        with app.state.db.connect() as db:
            db.execute('DELETE FROM oauth_states WHERE expires_at<?', (time.time(),))
            if uid:
                purge_spotify_data(db, uid, expired_only=True)
            user = db.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone() if len(uid) <= 100 else None
            if not user:
                uid, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
                db.execute('INSERT INTO users(id,csrf,created_at) VALUES(?,?,?)', (uid, csrf, now()))
                user = db.execute('SELECT * FROM users WHERE id=?', (uid,)).fetchone()
                fresh = True
        request.state.uid = uid
        request.state.csrf = user['csrf']
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            origin = request.headers.get('origin')
            csrf = request.headers.get('x-csrf-token', '')
            if (origin and origin != settings.origin) or not secrets.compare_digest(csrf, user['csrf']):
                return JSONResponse({'detail': 'Invalid CSRF token or origin. Reload the page.'}, status_code=403)
        response = await call_next(request)
        if fresh:
            response.set_cookie('tempo_session', uid, httponly=True, secure=settings.cookie_secure, samesite='lax', max_age=60*60*24*365)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Content-Security-Policy'] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        response.headers['Cache-Control'] = 'no-store'
        return response

    def owned(db, table, obj_id, uid):
        # Table names are internal constants only.
        row = db.execute(f'SELECT * FROM {table} WHERE id=? AND user_id=?', (obj_id, uid)).fetchone()
        if row is None:
            raise HTTPException(404, 'Not found')
        return public(row)

    def connection_generation(uid):
        with app.state.db.connect() as db:
            row = db.execute('SELECT spotify_generation FROM users WHERE id=?', (uid,)).fetchone()
            return row[0] if row else -1

    def require_connection_generation(db, uid, generation):
        row = db.execute('SELECT spotify_generation,spotify_tokens,spotify_consent FROM users WHERE id=?', (uid,)).fetchone()
        if not row or row[0] != generation or not row[1] or row[2] != CONSENT_VERSION:
            raise HTTPException(409, 'Spotify connection changed during the request. Please try again.')

    def upsert_track(db, uid, payload):
        values = payload.model_dump()
        if values['spotify_id']:
            values['spotify_expires_at'] = time.time()+SPOTIFY_RETENTION_SECONDS
            existing = db.execute('SELECT id FROM tracks WHERE user_id=? AND spotify_id=?', (uid, values['spotify_id'])).fetchone()
            if existing:
                # A fresh API response can renew temporary metadata without altering user preferences.
                db.execute('UPDATE tracks SET title=?,artist=?,duration_ms=?,explicit=?,spotify_expires_at=? WHERE id=?', (values['title'], values['artist'], values['duration_ms'], values['explicit'], values['spotify_expires_at'], existing[0]))
                return existing[0]
        columns = ','.join(values)
        cur = db.execute(f'INSERT INTO tracks(user_id,{columns}) VALUES({",".join("?" for _ in range(len(values)+1))})', (uid, *values.values()))
        return cur.lastrowid

    def playlist_detail(db, pid, uid):
        p = owned(db, 'playlists', pid, uid)
        p['criteria'] = json.loads(p['criteria'])
        p['warnings'] = json.loads(p['warnings'])
        p['tracks'] = [public(t) for t in db.execute('SELECT t.*,i.reason,i.position FROM playlist_items i JOIN tracks t ON t.id=i.track_id WHERE i.playlist_id=? ORDER BY i.position', (pid,))]
        p['spotify_url'] = 'https://open.spotify.com/playlist/'+p['spotify_id'] if p['spotify_id'] else None
        return p

    @app.get('/')
    async def index():
        return FileResponse(STATIC / 'index.html')

    @app.get('/api/status')
    async def status(request: Request):
        with app.state.db.connect() as db:
            u = db.execute('SELECT spotify_tokens,spotify_name,spotify_consent FROM users WHERE id=?', (request.state.uid,)).fetchone()
        can_export = False
        can_import = False
        if u[0]:
            try:
                can_export = 'playlist-modify-private' in app.state.spotify.load(request.state.uid).get('scope', '').split()
                can_import = 'playlist-read-private' in app.state.spotify.load(request.state.uid).get('scope', '').split()
            except HTTPException:
                pass
        return {'csrf': request.state.csrf, 'spotify_configured': bool(settings.spotify_client_id),
                'spotify_connected': bool(u[0]) and u[2] == CONSENT_VERSION, 'spotify_name': u[1], 'spotify_consent': u[2] == CONSENT_VERSION, 'spotify_can_export': can_export, 'spotify_can_import': can_import, 'version': '1.5.0'}

    @app.get('/health')
    async def health():
        return {'status': 'ok'}

    @app.get('/api/workouts')
    async def workouts(request: Request):
        with app.state.db.connect() as db:
            return [public(w) for w in db.execute('SELECT w.*, COUNT(s.id) AS set_count, COALESCE(SUM(s.reps*s.weight_kg),0) AS volume_kg FROM workouts w LEFT JOIN workout_sets s ON s.workout_id=w.id WHERE w.user_id=? GROUP BY w.id ORDER BY w.id DESC', (request.state.uid,))]

    @app.post('/api/workouts', status_code=201)
    async def start_workout(payload: WorkoutIn, request: Request):
        with app.state.db.connect() as db:
            wid = db.execute('INSERT INTO workouts(user_id,name,started_at) VALUES(?,?,?)', (request.state.uid, payload.name, now())).lastrowid
            return owned(db, 'workouts', wid, request.state.uid)

    @app.get('/api/workouts/{wid}')
    async def workout(wid: int, request: Request):
        with app.state.db.connect() as db:
            w = owned(db, 'workouts', wid, request.state.uid)
            w['sets'] = [dict(s) for s in db.execute('SELECT s.*,t.title AS track_title,t.artist AS track_artist,t.spotify_id,t.bpm,t.bpm_source FROM workout_sets s LEFT JOIN tracks t ON s.track_id=t.id WHERE s.workout_id=? ORDER BY s.id', (wid,))]
            return w

    @app.post('/api/workouts/{wid}/finish')
    async def finish(wid: int, request: Request):
        with app.state.db.connect() as db:
            owned(db, 'workouts', wid, request.state.uid)
            db.execute('UPDATE workouts SET ended_at=COALESCE(ended_at,?) WHERE id=?', (now(), wid))
        return {'ok': True}

    @app.delete('/api/workouts/{wid}')
    async def delete_workout(wid: int, request: Request):
        with app.state.db.connect() as db:
            owned(db, 'workouts', wid, request.state.uid)
            db.execute('DELETE FROM workouts WHERE id=?', (wid,))
        return {'ok': True}

    @app.post('/api/workouts/{wid}/sets', status_code=201)
    async def log_set(wid: int, payload: SetIn, request: Request):
        uid = request.state.uid
        with app.state.db.connect() as db:
            if owned(db, 'workouts', wid, uid)['ended_at']:
                raise HTTPException(409, 'This workout has finished. Start a new session.')
            if payload.track_id:
                owned(db, 'tracks', payload.track_id, uid)
        track_id, warning, association = payload.track_id, None, 'manual' if payload.track_id else None
        captured = None
        generation = connection_generation(uid)
        if payload.capture_spotify:
            try:
                item = await app.state.spotify.current(uid)
                if item:
                    with app.state.db.connect() as db:
                        require_connection_generation(db, uid, generation)
                        track_id = upsert_track(db, uid, metadata(item))
                    association, captured = 'spotify_snapshot', now()
                else:
                    warning = 'Set saved without music: no active non-local track. Start a song in Spotify.'
            except HTTPException as exc:
                warning = 'Set saved without music: '+str(exc.detail)
        weight = round(payload.weight * (0.45359237 if payload.unit == 'lb' else 1), 4)
        with app.state.db.connect() as db:
            # Serialize PR check + insert, and re-check session after external I/O.
            db.execute('BEGIN IMMEDIATE')
            if owned(db, 'workouts', wid, uid)['ended_at']:
                raise HTTPException(409, 'This workout has finished.')
            if association == 'spotify_snapshot':
                try:
                    require_connection_generation(db, uid, generation)
                    owned(db, 'tracks', track_id, uid)
                except HTTPException:
                    track_id, association, captured = None, None, None
                    warning = 'Set saved without music because Spotify was disconnected.'
            previous = db.execute('SELECT MAX(s.weight_kg) FROM workout_sets s JOIN workouts w ON w.id=s.workout_id WHERE w.user_id=? AND s.exercise=?', (uid, payload.exercise)).fetchone()[0]
            is_pr = int(weight > 0 and (previous is None or weight > previous+0.001))
            sid = db.execute('INSERT INTO workout_sets(workout_id,exercise,reps,weight_kg,phase,logged_at,track_id,association,captured_at,is_pr,pr_attempt) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                      (wid, payload.exercise, payload.reps, weight, payload.phase, now(), track_id, association, captured, is_pr, payload.pr_attempt)).lastrowid
        return {'id': sid, 'is_pr': bool(is_pr), 'pr_attempt': payload.pr_attempt, 'warning': warning, 'track_id': track_id}

    @app.delete('/api/sets/{sid}')
    async def delete_set(sid: int, request: Request):
        with app.state.db.connect() as db:
            row = db.execute('SELECT s.id FROM workout_sets s JOIN workouts w ON w.id=s.workout_id WHERE s.id=? AND w.user_id=?', (sid, request.state.uid)).fetchone()
            if not row:
                raise HTTPException(404, 'Not found')
            db.execute('DELETE FROM workout_sets WHERE id=?', (sid,))
        return {'ok': True}

    @app.get('/api/prs')
    async def prs(request: Request):
        with app.state.db.connect() as db:
            return [dict(r) for r in db.execute('SELECT s.exercise,MAX(s.weight_kg) AS max_weight_kg,MAX(CASE WHEN s.reps<=12 THEN s.weight_kg*(1.0+s.reps/30.0) ELSE NULL END) AS estimated_1rm_kg, COUNT(*) AS sets FROM workout_sets s JOIN workouts w ON s.workout_id=w.id WHERE w.user_id=? GROUP BY s.exercise ORDER BY s.exercise', (request.state.uid,))]

    @app.get('/api/tracks')
    async def tracks(request: Request):
        with app.state.db.connect() as db:
            return [public(t) for t in db.execute('SELECT * FROM tracks WHERE user_id=? ORDER BY id DESC', (request.state.uid,))]

    @app.post('/api/tracks', status_code=201)
    async def add_track(payload: TrackIn, request: Request):
        with app.state.db.connect() as db:
            tid = upsert_track(db, request.state.uid, payload)
            return owned(db, 'tracks', tid, request.state.uid)

    @app.put('/api/tracks/{tid}')
    async def edit_track(tid: int, payload: TrackIn, request: Request):
        with app.state.db.connect() as db:
            owned(db, 'tracks', tid, request.state.uid)
            values = payload.model_dump()
            current = owned(db, 'tracks', tid, request.state.uid)
            for field in ('pr_fit', 'pr_anchor', 'pr_rejected', 'pr_cue_seconds'):
                if field not in payload.model_fields_set:
                    values[field] = current[field]
            if values['bpm'] != current['bpm'] or values['bpm_source'] != current['bpm_source']:
                values['bpm_reference'] = None
            if current['spotify_id']:
                for key in ('spotify_id', 'title', 'artist', 'duration_ms', 'explicit'):
                    values[key] = current[key]
            if values['pr_cue_seconds'] is not None and values['pr_cue_seconds']*1000 >= values['duration_ms']:
                raise HTTPException(422, 'PR moment must be before the end of the track.')
            if values['spotify_id'] != current['spotify_id']:
                values['spotify_expires_at'] = time.time()+SPOTIFY_RETENTION_SECONDS if values['spotify_id'] else None
            try:
                db.execute(f'UPDATE tracks SET {",".join(k+"=?" for k in values)} WHERE id=?', (*values.values(), tid))
            except sqlite3.IntegrityError:
                raise HTTPException(409, 'That Spotify track is already in your catalog.')
            return owned(db, 'tracks', tid, request.state.uid)

    @app.patch('/api/tracks/{tid}/pr-fit')
    async def pr_fit(tid: int, payload: PrFitIn, request: Request):
        with app.state.db.connect() as db:
            owned(db, 'tracks', tid, request.state.uid)
            db.execute('UPDATE tracks SET pr_fit=?,pr_rejected=? WHERE id=?',
                       ('unrated' if payload.pr_fit == 'not-for-pr' else payload.pr_fit, payload.pr_fit == 'not-for-pr', tid))
            return owned(db, 'tracks', tid, request.state.uid)

    @app.post('/api/spotify/reference', status_code=201)
    async def import_reference(payload: ReferenceImport, request: Request):
        import asyncio
        uid = request.state.uid
        async with app.state.pr_locks.setdefault(uid, asyncio.Lock()):
            app.state.spotify.load(uid)
            generation = connection_generation(uid)
            try:
                songs, skipped, duplicates = await read_reference_playlist(app.state.spotify, uid, payload.playlist_id)
            except HTTPException as exc:
                if exc.status_code == 403:
                    raise HTTPException(403, 'Spotify only allows importing playlists you own or collaborate on. Enable playlist reading, or add individual tracks in Music library and mark them as PR references.') from None
                raise
            if not songs:
                raise HTTPException(422, 'No supported playable tracks were found. Nothing was imported.')
            with app.state.db.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                require_connection_generation(db, uid, generation)
                for song in songs:
                    tid = upsert_track(db, uid, song)
                    db.execute('UPDATE tracks SET pr_anchor=1 WHERE id=?', (tid,))
            return {'imported': len(songs), 'skipped': skipped, 'duplicates': duplicates}

    @app.post('/api/playlists/heavy-first', status_code=201)
    async def heavy_first(payload: HeavyIn, request: Request):
        import asyncio
        uid = request.state.uid
        async with app.state.pr_locks.setdefault(uid, asyncio.Lock()):
            with app.state.db.connect() as db:
                tracks = [dict(t) for t in db.execute('SELECT * FROM tracks WHERE user_id=?', (uid,))]
            anchors = taste_picks(tracks)
            if not anchors:
                raise HTTPException(422, 'Import your PR playlist or mark a library song as a PR reference first.')
            if not any(eligible(t, payload) for t in anchors):
                raise HTTPException(422, 'None of your reference songs fit these choices. Review explicit lyrics, tested-only and tempo filters first.')
            resolved, missing, notices = [], [], []
            generation = None
            if payload.discoveries and payload.tested_only:
                notices.append('Discovery lookup skipped: Only songs I marked Works for my PR excludes untested suggestions.')
            elif payload.discoveries and payload.strict_tempo and not payload.include_unknown:
                notices.append('Discovery lookup skipped: these suggestions have unknown tempo, which your strict choices exclude.')
            elif payload.discoveries and not payload.tested_only:
                seeds = neighbor_seeds([t for t in anchors if eligible(t, payload)], payload.variation)
                if seeds:
                    try:
                        app.state.spotify.load(uid)
                    except HTTPException:
                        notices.append('Connect Spotify to look up discoveries. Built from your available picks instead.')
                    else:
                        generation = connection_generation(uid)
                        try:
                            resolved, missing = await resolve_neighbors(app.state.spotify, uid, seeds)
                        except HTTPException as exc:
                            if exc.status_code not in (403, 404, 429, 502):
                                raise
                            notices.append('Discovery lookup is unavailable right now. Built from your own picks instead. '+str(exc.detail))
                else:
                    notices.append('No editorial discovery links for these artists yet. Your own picks remain available.')
            with app.state.db.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                if generation is not None:
                    require_connection_generation(db, uid, generation)
                tracks = [dict(t) for t in db.execute('SELECT * FROM tracks WHERE user_id=?', (uid,))]
                # Score remote candidates in memory. Persist only selected discoveries.
                existing = {t['spotify_id']: t for t in tracks if t['spotify_id']}
                discovery_reasons, discovery_payloads = {}, {}
                for i, (song, reason) in enumerate(resolved):
                    if song.spotify_id in existing:
                        track = existing[song.spotify_id]
                        for field in ('title', 'artist', 'duration_ms', 'explicit'):
                            track[field] = getattr(song, field)
                    else:
                        track = song.model_dump() | {'id': -(i+1), 'bpm_reference': None}
                        existing[song.spotify_id] = track
                        tracks.append(track)
                    tid = track['id']
                    discovery_reasons.setdefault(tid, reason)
                    discovery_payloads.setdefault(tid, song)
                selected, warnings = select_heavy(tracks, discovery_reasons, payload)
                if not selected:
                    raise HTTPException(422, 'No songs fit. Review excluded songs, turn off strict tempo, or allow unknown tempo. Your preferences were kept.')
                if missing:
                    notices.append('Unavailable discovery recordings skipped: '+', '.join(missing)+'.')
                saved, discovery_ids = [], []
                for track, reason in selected:
                    if track['id'] in discovery_payloads:
                        tid = upsert_track(db, uid, discovery_payloads[track['id']])
                        track = owned(db, 'tracks', tid, uid)
                        if not track['pr_anchor'] and track['pr_fit'] != 'works':
                            discovery_ids.append(tid)
                    saved.append((track, reason))
                selected = saved
                criteria = payload.model_dump() | {'kind': 'heavy-first-v1', 'match_tempo': payload.strict_tempo,
                    'effective_target_bpm': 185 if payload.strict_tempo else None, 'tolerance': 35,
                    'reference_ids': [t['id'] for t in taste_picks(tracks)], 'pr_attempt_only': True,
                    'discovery_track_ids': discovery_ids}
                pid = db.execute('INSERT INTO playlists(user_id,name,phase,created_at,criteria,warnings) VALUES(?,?,?,?,?,?)',
                    (uid, 'My PR sound · Heavy-first', 'heavy', now(), json.dumps(criteria), json.dumps(notices+warnings))).lastrowid
                db.executemany('INSERT INTO playlist_items VALUES(?,?,?,?)', [(pid, t['id'], i, reason) for i, (t, reason) in enumerate(selected)])
                return playlist_detail(db, pid, uid)

    @app.post('/api/playlists/pr-attempt', status_code=201)
    async def pr_starter(request: Request, payload: DiscoveryIn = Body(default=DiscoveryIn())):
        import asyncio
        uid = request.state.uid
        async with app.state.pr_locks.setdefault(uid, asyncio.Lock()):
            app.state.spotify.load(uid)
            options = payload.model_dump()
            def fingerprint(db):
                annotations = [tuple(r) for r in db.execute(
                    'SELECT id,bpm,bpm_source,bpm_reference,favorite,avoided,explicit,pr_fit,pr_rejected FROM tracks WHERE user_id=? ORDER BY id', (uid,))]
                return hashlib.sha256(json.dumps(annotations).encode()).hexdigest()
            with app.state.db.connect() as db:
                preferences = fingerprint(db)
                saved = db.execute("SELECT id FROM playlists WHERE user_id=? AND json_extract(criteria,'$.kind')=? ORDER BY id DESC", (uid, PR_KIND)).fetchall()
                for row in saved:
                    mix = playlist_detail(db, row[0], uid)
                    if (mix['export_status'] != 'locked' and mix['tracks']
                            and mix['criteria'].get('discovery') == options
                            and mix['criteria'].get('preferences') == preferences):
                        return mix
            generation = connection_generation(uid)
            resolved, missing = await resolve_starter(app.state.spotify, uid, candidate_seeds(payload))
            if not resolved:
                raise HTTPException(422, 'No matching original recordings were available. Your filters were kept; no replacement tempos were guessed.')
            label = {'edm': 'EDM', 'metal': 'Heavy', 'rap': 'Rap'}[payload.genre]
            # Rank the entire eligible pool before diversity selection, not just the first N songs.
            criteria = PlaylistIn(name='PR attempts · '+label+' discovery', phase='heavy', match_tempo=payload.strict_tempo,
                                  target_bpm=185, tolerance=35, count=len(PR_STARTER), include_unknown=False,
                                  include_estimated=True, allow_explicit=payload.allow_explicit)
            warnings = ['Familiar picks and album cuts are editorial labels, not measured play counts. Artist and sound variety depend on available matches.',
                        'Reported BPM is not sustained energy. Intros, breakdowns and half-time feel can differ. Use Works for my PR / Too slow after listening; these are your opinions, not performance scores.',
                        'For PR attempts only: play your chosen track in Spotify before the set. Tempo does not control playback.',
                        'BPM: GetSongBPM (CC BY 4.0), checked October 18, 2026; reported estimates, not independently measured.']
            if not payload.strict_tempo:
                warnings.append('Fast-tempo filter is OFF. Broader picks can include slower reported tempos; none are doubled or relabeled.')
            if missing:
                warnings.append('Unavailable original recordings skipped: '+', '.join(missing)+'.')
            with app.state.db.connect() as db:
                db.execute('BEGIN IMMEDIATE')
                require_connection_generation(db, uid, generation)
                candidates = []
                annotated_skips = 0
                for track_payload, seed in resolved:
                    tid = upsert_track(db, uid, track_payload)
                    track = owned(db, 'tracks', tid, uid)
                    if track['avoided'] or track['pr_rejected'] or track['pr_fit'] == 'too-slow' or (payload.tested_only and track['pr_fit'] != 'works'):
                        continue
                    if track['bpm'] is None:
                        db.execute("UPDATE tracks SET bpm=?,bpm_source='estimated',bpm_reference=? WHERE id=?", (seed['bpm'], seed['reference'], tid))
                    track = owned(db, 'tracks', tid, uid)
                    if track['bpm_reference'] == seed['reference']:
                        candidates.append(track)
                    else:
                        annotated_skips += 1
                if annotated_skips:
                    warnings.append(f'{annotated_skips} songs skipped because you edited their BPM/source. Your annotations were preserved.')
                ranked, _, target = rank_tracks(candidates, {}, criteria)
                ranked = [(t, reason.replace('From your library', 'From the editorial starter catalog')) for t, reason in ranked]
                ranked = balance_tracks(ranked, payload.count, payload.genre, payload.wildcards)
                if not ranked:
                    raise HTTPException(422, 'No songs fit these choices. Try turning off Only songs I have tested, allow explicit lyrics, or review your excluded songs. Your BPM annotations and preferences were kept.')
                if len(ranked) < payload.count:
                    warnings.append(f'Found {len(ranked)} of {payload.count} requested songs. Kept your filters instead of filling with unrelated tracks.')
                if len({editorial_seed(t)['sound'] for t,_ in ranked}) < 3:
                    warnings.append('Fewer than three sound groups fit these choices. Broaden your choices only if you want more variety.')
                stored = criteria.model_dump() | {'count': payload.count, 'kind': PR_KIND, 'style': payload.genre,
                    'discovery': options, 'preferences': fingerprint(db),
                    'curation': 'Familiar picks + album cuts · editorial, not play counts',
                    'editorial_tracks': {str(t['id']): {'role': editorial_seed(t)['role'], 'sound': editorial_seed(t)['sound'],
                        'wildcard': editorial_seed(t)['genre'] != payload.genre} for t,_ in ranked},
                    'pr_attempt_only': True, 'effective_target_bpm': target}
                # New selections have no external target; older saved playlists stay untouched.
                pid = db.execute('INSERT INTO playlists(user_id,name,phase,created_at,criteria,warnings) VALUES(?,?,?,?,?,?)',
                    (uid, criteria.name, 'heavy', now(), json.dumps(stored), json.dumps(warnings))).lastrowid
                db.executemany('INSERT INTO playlist_items VALUES(?,?,?,?)',
                    [(pid, t['id'], i, reason+'; BPM report: GetSongBPM') for i, (t, reason) in enumerate(ranked)])
                return playlist_detail(db, pid, uid)

    @app.post('/api/playlists', status_code=201)
    async def generate(payload: PlaylistIn, request: Request):
        with app.state.db.connect() as db:
            tracks = db.execute('SELECT * FROM tracks WHERE user_id=?', (request.state.uid,)).fetchall()
            history = {r['track_id']: dict(r) for r in db.execute('SELECT s.track_id,COUNT(*) AS uses,SUM(s.is_pr) AS prs FROM workout_sets s JOIN workouts w ON s.workout_id=w.id WHERE w.user_id=? AND s.phase=? AND s.track_id IS NOT NULL AND s.track_id IN (SELECT id FROM tracks WHERE spotify_id IS NULL) GROUP BY s.track_id', (request.state.uid, payload.phase))}
            if not tracks:
                raise HTTPException(422, 'Your music library is empty. Add your own tracks or try the fictional sample catalog before building a mix.')
            ranked, warnings, target = rank_tracks(tracks, history, payload)
            if not ranked:
                raise HTTPException(422, 'No matching tracks. Add tracks with BPM, widen the range, or allow unknown tempo.' if payload.match_tempo else 'All your songs are excluded by your preferences. Allow explicit lyrics or unexclude songs in Music library.')
            criteria = payload.model_dump() | {'effective_target_bpm': target}
            pid = db.execute('INSERT INTO playlists(user_id,name,phase,created_at,criteria,warnings) VALUES(?,?,?,?,?,?)', (request.state.uid, payload.name, payload.phase, now(), json.dumps(criteria), json.dumps(warnings))).lastrowid
            db.executemany('INSERT INTO playlist_items VALUES(?,?,?,?)', [(pid, t['id'], i, reason) for i, (t, reason) in enumerate(ranked)])
            return playlist_detail(db, pid, request.state.uid)

    @app.get('/api/playlists')
    async def playlists(request: Request):
        with app.state.db.connect() as db:
            ids = db.execute('SELECT id FROM playlists WHERE user_id=? ORDER BY id DESC', (request.state.uid,)).fetchall()
            return [playlist_detail(db, r[0], request.state.uid) for r in ids]

    @app.post('/api/playlists/{pid}/copy', status_code=201)
    async def copy_playlist(pid: int, request: Request):
        # A separate local test keeps the existing Spotify playlist entirely untouched.
        with app.state.db.connect() as db:
            source = playlist_detail(db, pid, request.state.uid)
            if source['export_status'] in ('creating', 'filling'):
                raise HTTPException(409, 'This save is unfinished. If creation is uncertain, check Spotify then release the draft. If filling failed, retry the same target or protect it first.')
            new_id = db.execute('INSERT INTO playlists(user_id,name,phase,created_at,criteria,warnings) VALUES(?,?,?,?,?,?)',
                (request.state.uid, source['name'][:85]+' · test copy', source['phase'], now(), json.dumps(source['criteria']),
                 json.dumps(source['warnings']))).lastrowid
            db.executemany('INSERT INTO playlist_items VALUES(?,?,?,?)',
                [(new_id, t['id'], i, t['reason']) for i,t in enumerate(source['tracks'])])
            return playlist_detail(db, new_id, request.state.uid)

    @app.post('/api/playlists/{pid}/abandon')
    async def abandon_unknown_save(pid: int, payload: AbandonSaveIn, request: Request):
        import asyncio
        async with app.state.export_locks.setdefault((request.state.uid, pid), asyncio.Lock()):
            with app.state.db.connect() as db:
                owned(db, 'playlists', pid, request.state.uid)
                changed = db.execute("UPDATE playlists SET export_status='locked' WHERE id=? AND user_id=? AND export_status='creating' AND spotify_id IS NULL", (pid, request.state.uid))
                if changed.rowcount != 1:
                    raise HTTPException(409, 'Only an uncertain creation can be released this way.')
                return playlist_detail(db, pid, request.state.uid)

    @app.post('/api/playlists/{pid}/protect')
    async def protect_playlist(pid: int, request: Request):
        import asyncio
        lock = app.state.export_locks.setdefault((request.state.uid, pid), asyncio.Lock())
        async with lock:
            with app.state.db.connect() as db:
                p = playlist_detail(db, pid, request.state.uid)
                if p['export_status'] == 'local':
                    raise HTTPException(409, 'Not saved to Spotify; nothing to protect.')
                if not p['spotify_id'] or p['export_status'] == 'creating':
                    raise HTTPException(409, 'The Spotify target is not known. Check Spotify before creating another playlist.')
                changed = db.execute("UPDATE playlists SET export_status='locked' WHERE id=? AND user_id=? AND export_status IN ('filling','complete','locked') AND spotify_id IS NOT NULL", (pid, request.state.uid))
                if changed.rowcount != 1:
                    raise HTTPException(409, 'Playlist state changed. Reload before trying again.')
                return playlist_detail(db, pid, request.state.uid)

    @app.get('/api/playlists/{pid}/csv')
    async def export_csv(pid: int, request: Request):
        with app.state.db.connect() as db:
            p = playlist_detail(db, pid, request.state.uid)
        out = io.StringIO()
        writer = csv.writer(out)
        writer.writerow(['Title', 'Artist', 'BPM', 'Tempo source', 'Spotify URL', 'Reason'])
        def safe(v):
            v = str(v if v is not None else '')
            return "'"+v if v.lstrip().startswith(('=', '+', '-', '@', '\t', '\r', '\n')) else v
        for t in p['tracks']:
            writer.writerow([safe(t['title']), safe(t['artist']), t['bpm'], t['bpm_source'], 'https://open.spotify.com/track/'+t['spotify_id'] if t['spotify_id'] else '', safe(t['reason'])])
        return Response(out.getvalue(), media_type='text/csv', headers={'Content-Disposition': f'attachment; filename="tempo-playlist-{pid}.csv"'})

    @app.get('/privacy')
    async def privacy_page():
        return FileResponse(STATIC / 'privacy.html')

    @app.get('/terms')
    async def terms_page():
        return FileResponse(STATIC / 'terms.html')

    @app.post('/api/spotify/consent')
    async def spotify_consent(payload: SpotifyConsent, request: Request):
        with app.state.db.connect() as db:
            db.execute('UPDATE users SET spotify_consent=?,spotify_consent_at=? WHERE id=?', (CONSENT_VERSION, now(), request.state.uid))
        return {'ok': True, 'version': CONSENT_VERSION}

    @app.get('/auth/spotify/login')
    async def spotify_login(request: Request, purpose: str = 'read'):
        if request.headers.get('sec-fetch-site') not in (None, 'same-origin', 'none'):
            raise HTTPException(403, 'Start the Spotify connection from Tempo.')
        if not settings.spotify_client_id:
            raise HTTPException(409, 'Set SPOTIFY_CLIENT_ID in .env and restart. No client secret is needed.')
        with app.state.db.connect() as db:
            user = db.execute('SELECT spotify_consent,spotify_generation FROM users WHERE id=?', (request.state.uid,)).fetchone()
            if user[0] != CONSENT_VERSION:
                raise HTTPException(409, 'Read and accept the app terms and privacy notice using Connect Spotify first.')
        if purpose not in ('read', 'export', 'import'):
            raise HTTPException(422, 'Unknown Spotify connection purpose.')
        requested_scope = EXPORT_SCOPES if purpose == 'export' else SCOPES
        if purpose == 'import':
            requested_scope += ' playlist-read-private'
        try:
            granted = app.state.spotify.load(request.state.uid).get('scope', '').split()
        except HTTPException:
            granted = []
        # Retain previously granted capabilities without silently adding a new one.
        requested_scope = ' '.join(sorted(set(requested_scope.split()) | (set(granted) & {'user-read-currently-playing', 'playlist-modify-private', 'playlist-read-private'})))
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
        with app.state.db.connect() as db:
            db.execute('DELETE FROM oauth_states WHERE expires_at < ? OR user_id=?', (time.time(), request.state.uid))
            db.execute('INSERT INTO oauth_states(state_hash,user_id,verifier,expires_at,requested_scope,requested_generation) VALUES(?,?,?,?,?,?)', (hashlib.sha256(state.encode()).hexdigest(), request.state.uid, verifier, time.time()+600, requested_scope, user[1]))
        return RedirectResponse('https://accounts.spotify.com/authorize?'+urlencode({'client_id': settings.spotify_client_id, 'response_type': 'code', 'redirect_uri': settings.redirect_uri, 'scope': requested_scope, 'state': state, 'code_challenge_method': 'S256', 'code_challenge': challenge}))

    @app.get('/auth/spotify/callback')
    async def callback(request: Request, state: str = '', code: str = '', error: str = ''):
        with app.state.db.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            hashed = hashlib.sha256(state.encode()).hexdigest()
            row = db.execute('SELECT * FROM oauth_states WHERE state_hash=? AND user_id=?', (hashed, request.state.uid)).fetchone()
            if not row or row['expires_at'] < time.time():
                raise HTTPException(400, 'OAuth state missing, expired or already used. Connect again in this browser.')
            db.execute('DELETE FROM oauth_states WHERE state_hash=?', (hashed,))
        if error:
            return RedirectResponse('/?spotify=denied', status_code=303)
        if not code:
            raise HTTPException(400, 'Spotify did not return an authorization code.')
        async with app.state.spotify.lock(request.state.uid):
            with app.state.db.connect() as db:
                consent = db.execute('SELECT spotify_consent,spotify_generation FROM users WHERE id=?', (request.state.uid,)).fetchone()
                if not consent or consent[0] != CONSENT_VERSION or consent[1] != row['requested_generation']:
                    raise HTTPException(409, 'Spotify was disconnected during authorization. Start again.')
            tokens = await app.state.spotify.token_request({'grant_type': 'authorization_code', 'code': code, 'redirect_uri': settings.redirect_uri, 'client_id': settings.spotify_client_id, 'code_verifier': row['verifier']})
            tokens.setdefault('scope', row['requested_scope'])
            app.state.spotify.save(request.state.uid, tokens)
        return RedirectResponse('/?spotify=connected', status_code=303)

    @app.post('/api/spotify/disconnect')
    async def disconnect(request: Request):
        async with app.state.spotify.lock(request.state.uid):
            with app.state.db.connect() as db:
                removed = purge_spotify_data(db, request.state.uid)
        return {'ok': True, 'removed_spotify_tracks': removed}

    @app.get('/api/spotify/search')
    async def search(request: Request, q: str = Query(min_length=1, max_length=200)):
        data = await app.state.spotify.request(request.state.uid, 'GET', '/search', params={'q': q, 'type': 'track', 'limit': 10})
        results = []
        for item in search_items(data):
            if item.get('is_local'):
                continue
            try:
                results.append(metadata(item).model_dump())
            except HTTPException:
                continue
        return results

    @app.post('/api/spotify/import')
    async def import_track(payload: ImportTrack, request: Request):
        generation = connection_generation(request.state.uid)
        item = await app.state.spotify.request(request.state.uid, 'GET', '/tracks/'+payload.spotify_id)
        with app.state.db.connect() as db:
            require_connection_generation(db, request.state.uid, generation)
            tid = upsert_track(db, request.state.uid, metadata(item))
            return owned(db, 'tracks', tid, request.state.uid)

    @app.get('/api/spotify/current')
    async def current(request: Request):
        item = await app.state.spotify.current(request.state.uid)
        return metadata(item).model_dump() if item else None

    @app.post('/api/playlists/{pid}/spotify')
    async def export_spotify(pid: int, request: Request):
        import asyncio
        lock = app.state.export_locks.setdefault((request.state.uid, pid), asyncio.Lock())
        async with lock:
            with app.state.db.connect() as db:
                p = playlist_detail(db, pid, request.state.uid)
            if p['export_status'] == 'locked':
                raise HTTPException(409, 'This older playlist is protected. Make a separate local copy to save a new Spotify playlist.')
            uris = ['spotify:track:'+t['spotify_id'] for t in p['tracks'] if t['spotify_id']]
            if not uris:
                raise HTTPException(422, 'No Spotify IDs in this playlist. Download CSV or add Spotify track IDs.')
            if p['export_status'] == 'complete':
                return {'url': p['spotify_url'], 'exported': len(uris), 'skipped': len(p['tracks'])-len(uris)}
            if p['export_status'] == 'creating':
                raise HTTPException(409, 'An earlier create request had an uncertain result. Check Spotify for the playlist, then use Release draft to prepare a separate copy. Saving a copy can create a duplicate.')
            sid = p['spotify_id']
            if not sid:
                # Fail before reserving create if no local token. Never blindly retry POST.
                token = app.state.spotify.load(request.state.uid)
                if 'playlist-modify-private' not in token.get('scope', '').split():
                    raise HTTPException(409, 'Review and approve private-playlist permission before exporting.')
                with app.state.db.connect() as db:
                    changed = db.execute("UPDATE playlists SET export_status='creating' WHERE id=? AND user_id=? AND export_status='local' AND spotify_id IS NULL", (pid, request.state.uid))
                    if changed.rowcount != 1:
                        raise HTTPException(409, 'Another save already reserved this playlist. Reload to check its state.')
                try:
                    created = await app.state.spotify.request(request.state.uid, 'POST', '/me/playlists', json={'name': p['name'], 'public': False, 'description': 'Tempo workout mix. Tempo is user supplied or estimated; no Spotify audio analysis.'})
                except HTTPException as exc:
                    if not getattr(exc, 'creation_may_have_succeeded', False):
                        with app.state.db.connect() as db:
                            db.execute("UPDATE playlists SET export_status='local' WHERE id=? AND user_id=? AND export_status='creating' AND spotify_id IS NULL", (pid, request.state.uid))
                    raise
                if not isinstance(created, dict) or not isinstance(created.get('id'), str) or not created['id'].isascii() or not created['id'].isalnum():
                    raise HTTPException(502, 'Spotify returned no usable playlist ID. Check Spotify before creating another playlist.')
                sid = created['id']
                with app.state.db.connect() as db:
                    db.execute("UPDATE playlists SET spotify_id=?,export_status='filling' WHERE id=?", (sid, pid))
            # <=100 tracks. Replacement is idempotent; retry fills the same saved playlist.
            await app.state.spotify.request(request.state.uid, 'PUT', f'/playlists/{sid}/items', json={'uris': uris})
            with app.state.db.connect() as db:
                db.execute("UPDATE playlists SET export_status='complete' WHERE id=?", (pid,))
            return {'url': 'https://open.spotify.com/playlist/'+sid, 'exported': len(uris), 'skipped': len(p['tracks'])-len(uris)}

    @app.get('/api/data/export')
    async def export_data(request: Request):
        with app.state.db.connect() as db:
            data = {table: [dict(r) for r in db.execute(f'SELECT * FROM {table} WHERE user_id=?', (request.state.uid,))] for table in ('workouts', 'tracks', 'playlists')}
            data['sets'] = [dict(r) for r in db.execute('SELECT s.* FROM workout_sets s JOIN workouts w ON w.id=s.workout_id WHERE w.user_id=?', (request.state.uid,))]
            data['playlist_items'] = [dict(r) for r in db.execute('SELECT i.* FROM playlist_items i JOIN playlists p ON p.id=i.playlist_id WHERE p.user_id=?', (request.state.uid,))]
            for rows in data.values():
                for row in rows:
                    row.pop('user_id', None)
        return JSONResponse(data, headers={'Content-Disposition': 'attachment; filename="tempo-data.json"'})

    @app.delete('/api/data')
    async def clear_data(request: Request):
        async with app.state.spotify.lock(request.state.uid):
            with app.state.db.connect() as db:
                db.execute('DELETE FROM users WHERE id=?', (request.state.uid,))
        response = JSONResponse({'ok': True})
        response.delete_cookie('tempo_session')
        return response

    @app.post('/api/demo')
    async def demo(request: Request):
        with app.state.db.connect() as db:
            if db.execute('SELECT 1 FROM tracks WHERE user_id=?', (request.state.uid,)).fetchone():
                raise HTTPException(409, 'Demo is only available for an empty catalog.')
            # Fictional, explicitly labeled sample tracks. Never exported to Spotify.
            for title, artist, bpm, genre in [('First Light', 'Demo / Meridian', 108, 'electronic'), ('Switch On', 'Demo / Relay', 120, 'electronic'), ('Iron Pulse', 'Demo / Voltage', 148, 'rock'), ('One More Rep', 'Demo / Relay', 155, 'hip-hop'), ('Gravity', 'Demo / Voltage', 140, 'rock'), ('Night Drive', 'Demo / Meridian', 160, 'electronic'), ('Afterglow', 'Demo / Low Tide', 82, 'ambient'), ('Slow Return', 'Demo / Low Tide', 90, 'ambient'), ('Unmeasured', 'Demo / Relay', None, 'hip-hop')]:
                upsert_track(db, request.state.uid, TrackIn(title=title, artist=artist, bpm=bpm, bpm_source='estimated' if bpm else 'unknown', genre=genre, favorite=title=='Iron Pulse'))
        return {'ok': True, 'message': 'Fictional sample catalog loaded. All tempo values are examples, not measured metadata.'}

    app.mount('/static', StaticFiles(directory=STATIC), name='static')
    return app

app = create_app()
