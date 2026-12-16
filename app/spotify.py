import asyncio
import json
import httpx
import time
from fastapi import HTTPException
from cryptography.fernet import InvalidToken

SCOPES = 'user-read-currently-playing'
EXPORT_SCOPES = SCOPES + ' playlist-modify-private'
API = 'https://api.spotify.com/v1'
TOKEN_URL = 'https://accounts.spotify.com/api/token'

class SpotifyRequestError(HTTPException):
    def __init__(self, status_code, detail, *, uncertain=False, headers=None):
        super().__init__(status_code, detail, headers=headers)
        self.creation_may_have_succeeded = uncertain

class Spotify:
    def __init__(self, app):
        self.app = app
        self.locks = {}
        self.blocked_until = 0

    def lock(self, uid):
        return self.locks.setdefault(uid, asyncio.Lock())

    def load(self, uid):
        with self.app.state.db.connect() as db:
            row = db.execute('SELECT spotify_tokens,spotify_consent FROM users WHERE id=?', (uid,)).fetchone()
        from .privacy import CONSENT_VERSION
        if row and row[1] != CONSENT_VERSION:
            raise HTTPException(409, 'Review the Spotify privacy notice and consent before connecting.')
        if not row or not row[0]:
            raise HTTPException(409, 'Connect Spotify first. Local features remain available.')
        try:
            return json.loads(self.app.state.db.cipher.decrypt(row[0]))
        except InvalidToken:
            raise HTTPException(409, 'Token encryption key changed. Disconnect and reconnect Spotify.')

    def save(self, uid, data, previous=None):
        if not data.get('access_token'):
            raise HTTPException(502, 'Spotify returned an invalid token response.')
        token = {'access_token': data['access_token'],
                 'refresh_token': data.get('refresh_token') or (previous or {}).get('refresh_token'),
                 'expires_at': time.time() + data.get('expires_in', 3600),
                 'scope': data.get('scope', (previous or {}).get('scope', SCOPES))}
        encrypted = self.app.state.db.cipher.encrypt(json.dumps(token).encode())
        with self.app.state.db.connect() as db:
            db.execute('UPDATE users SET spotify_tokens=? WHERE id=?', (encrypted, uid))

    async def token_request(self, data):
        try:
            r = await self.app.state.http.post(TOKEN_URL, data=data)
        except httpx.HTTPError:
            raise HTTPException(502, 'Could not reach Spotify. Try again later.') from None
        if r.status_code in (400, 401):
            try:
                invalid_grant = r.json().get('error') == 'invalid_grant'
            except (ValueError, AttributeError):
                invalid_grant = False
            if invalid_grant:
                raise HTTPException(401, 'Spotify authorization is no longer valid.')
        if r.status_code >= 400:
            raise HTTPException(409, 'Spotify authorization expired or was denied. Reconnect Spotify.')
        try:
            result = r.json()
            if not isinstance(result, dict) or not isinstance(result.get('access_token'), str) or not result['access_token']:
                raise ValueError()
            expires = result.get('expires_in', 3600)
            if not isinstance(expires, (int, float)) or not 0 < expires <= 86400:
                raise ValueError()
            if 'scope' in result and not isinstance(result['scope'], str):
                raise ValueError()
            return result
        except (ValueError, TypeError):
            raise HTTPException(502, 'Spotify returned an invalid authorization response. Reconnect later.') from None

    async def refresh(self, uid, token):
        if not token.get('refresh_token'):
            raise HTTPException(409, 'Reconnect Spotify to renew access.')
        try:
            data = await self.token_request({'grant_type': 'refresh_token',
                     'refresh_token': token['refresh_token'], 'client_id': self.app.state.settings.spotify_client_id})
        except HTTPException as exc:
            if exc.status_code == 401:
                from .privacy import purge_spotify_data
                with self.app.state.db.connect() as db:
                    purge_spotify_data(db, uid)
                raise HTTPException(409, 'Spotify access ended. Spotify-linked local data was removed. Reconnect if you want to authorize again.') from None
            raise
        self.save(uid, data, token)
        return self.load(uid)

    async def request(self, uid, method, path, **kwargs):
        # Serialize per-user calls so refresh token rotation cannot race with another call.
        async with self.lock(uid):
            if time.time() < self.blocked_until:
                wait = max(1, int(self.blocked_until-time.time()))
                raise HTTPException(429, 'Spotify quota cooldown. Local features still work.', headers={'Retry-After': str(wait)})
            token = self.load(uid)
            if method != 'GET' and 'playlist-modify-private' not in token.get('scope', '').split():
                raise HTTPException(409, 'Approve private-playlist permission using Save to Spotify before exporting.')
            if token['expires_at'] < time.time()+30:
                token = await self.refresh(uid, token)
            for attempt in range(2):
                try:
                    r = await self.app.state.http.request(method, API+path,
                        headers={'Authorization': 'Bearer '+token['access_token']}, **kwargs)
                except httpx.HTTPError:
                    raise SpotifyRequestError(502, 'Spotify request failed. Local data was retained.', uncertain=True) from None
                if r.status_code == 401 and attempt == 0:
                    token = await self.refresh(uid, token)
                    continue
                if r.status_code == 401:
                    raise HTTPException(409, 'Spotify rejected renewed authorization. Reconnect Spotify.')
                if r.status_code == 429:
                    try:
                        wait = max(1, min(int(r.headers.get('Retry-After', '60')), 86400))
                    except ValueError:
                        wait = 60
                    self.blocked_until = time.time()+wait
                    raise HTTPException(429, 'Spotify rate or account quota limit reached. Try later.', headers={'Retry-After': str(wait)})
                if r.status_code == 403:
                    raise HTTPException(403, 'Spotify denied access. Check Premium app owner, tester allowlist, and scopes. Local features still work.')
                if r.status_code >= 400:
                    operation = 'saving playlist tracks' if path.endswith('/items') else 'creating the playlist' if path=='/me/playlists' else 'processing this request'
                    raise SpotifyRequestError(r.status_code if r.status_code < 500 else 502,
                        f'Spotify returned {r.status_code} while {operation}. This failed operation was not retried.',
                        uncertain=r.status_code >= 500)
                if r.status_code == 204 or (not r.content and method in ('PUT', 'DELETE')):
                    return None
                try:
                    return r.json()
                except ValueError:
                    raise SpotifyRequestError(502, 'Spotify returned an unreadable response. Check the saved playlist before trying again.', uncertain=True) from None
            raise HTTPException(409, 'Reconnect Spotify.')

    async def current(self, uid):
        data = await self.request(uid, 'GET', '/me/player/currently-playing')
        if data is None:
            return None
        if not isinstance(data, dict):
            raise HTTPException(502, 'Spotify returned an invalid playback response.')
        if not data.get('is_playing'):
            return None
        item = data.get('item')
        if not isinstance(item, dict) or item.get('type') != 'track' or item.get('is_local'):
            return None
        return item

def search_items(data):
    if not isinstance(data, dict) or not isinstance(data.get('tracks'), dict):
        raise HTTPException(502, 'Spotify returned an invalid search response. Try later.')
    items = data['tracks'].get('items')
    if not isinstance(items, list):
        raise HTTPException(502, 'Spotify returned an invalid search response. Try later.')
    return [item for item in items if isinstance(item, dict)]


def metadata(item):
    # Preserve exact supplied metadata. Invalid/overlong responses are skipped, never fabricated.
    from .models import TrackIn
    try:
        if not isinstance(item, dict):
            raise ValueError()
        if not isinstance(item.get('id'), str):
            raise ValueError()
        artists = item.get('artists') or []
        if not isinstance(artists, list) or not artists or any(not isinstance(a, dict) or not isinstance(a.get('name'), str) for a in artists):
            raise ValueError()
        return TrackIn(spotify_id=item['id'], title=item['name'],
                       artist=', '.join(a['name'] for a in artists),
                       duration_ms=item.get('duration_ms', 180000), explicit=item.get('explicit', False))
    except (ValueError, TypeError, KeyError):
        raise HTTPException(502, 'Spotify returned unsupported track metadata. Your workout can still be saved without music.') from None
