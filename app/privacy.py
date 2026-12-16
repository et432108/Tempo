"""Local data lifecycle. No network calls and no copying data to a processor."""
import time

CONSENT_VERSION = '2026-10-18-v1'
SPOTIFY_RETENTION_SECONDS = 30 * 24 * 60 * 60

def purge_spotify_data(db, uid, *, expired_only=False):
    condition = ' AND spotify_expires_at<=?' if expired_only else ''
    params = (uid, time.time()) if expired_only else (uid,)
    ids = [row[0] for row in db.execute('SELECT id FROM tracks WHERE user_id=? AND spotify_id IS NOT NULL'+condition, params)]
    if ids:
        placeholders = ','.join('?' for _ in ids)
        # Reasons, selection order, and playlist copies can contain derived Spotify data.
        db.execute(f'DELETE FROM playlists WHERE user_id=? AND id IN (SELECT playlist_id FROM playlist_items WHERE track_id IN ({placeholders}))', (uid, *ids))
        db.execute(f"DELETE FROM playlists WHERE user_id=? AND EXISTS (SELECT 1 FROM json_each(criteria, '$.reference_ids') WHERE value IN ({placeholders}))", (uid, *ids))
        db.execute(f'UPDATE workout_sets SET track_id=NULL,association=NULL,captured_at=NULL WHERE track_id IN ({placeholders})', ids)
        db.execute(f'DELETE FROM tracks WHERE id IN ({placeholders})', ids)
    if not expired_only:
        db.execute('DELETE FROM playlists WHERE user_id=? AND spotify_id IS NOT NULL', (uid,))
        db.execute("UPDATE workout_sets SET association=NULL,captured_at=NULL WHERE association='spotify_snapshot' AND workout_id IN (SELECT id FROM workouts WHERE user_id=?)", (uid,))
        db.execute('UPDATE users SET spotify_tokens=NULL,spotify_name=NULL,spotify_consent=NULL,spotify_consent_at=NULL,spotify_generation=spotify_generation+1 WHERE id=?', (uid,))
        db.execute('DELETE FROM oauth_states WHERE user_id=?', (uid,))
    return len(ids)
