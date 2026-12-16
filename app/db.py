from contextlib import contextmanager
from pathlib import Path
import sqlite3
from cryptography.fernet import Fernet
import time
import os

class Database:
    def __init__(self, settings):
        self.path = Path(settings.database_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        key_path = self.path.parent / 'token.key'
        if settings.encryption_key:
            key = settings.encryption_key.encode()
        else:
            if not key_path.exists():
                try:
                    fd = os.open(key_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                    with os.fdopen(fd, 'wb') as f:
                        f.write(Fernet.generate_key())
                except FileExistsError:
                    pass
            key = key_path.read_bytes()
        self.cipher = Fernet(key)
        with self.connect() as db:
            db.execute('PRAGMA secure_delete=ON')
            db.executescript(Path(__file__).with_name('schema.sql').read_text())
            # Additive migration for existing local installations; never resets workouts.
            additions = {
                'users': {'spotify_consent': 'TEXT', 'spotify_consent_at': 'TEXT', 'spotify_generation': 'INTEGER NOT NULL DEFAULT 0'},
                'tracks': {'spotify_expires_at': 'REAL', 'bpm_reference': 'TEXT', 'pr_fit': "TEXT NOT NULL DEFAULT 'unrated'", 'pr_anchor': 'INTEGER NOT NULL DEFAULT 0', 'pr_rejected': 'INTEGER NOT NULL DEFAULT 0', 'pr_cue_seconds': 'INTEGER'},
                'workout_sets': {'pr_attempt': 'INTEGER NOT NULL DEFAULT 0'},
                'oauth_states': {'requested_scope': "TEXT NOT NULL DEFAULT 'user-read-currently-playing'", 'requested_generation': 'INTEGER NOT NULL DEFAULT 0'},
            }
            for table, columns in additions.items():
                present = {r[1] for r in db.execute(f'PRAGMA table_info({table})')}
                for column, definition in columns.items():
                    if column not in present:
                        db.execute(f'ALTER TABLE {table} ADD COLUMN {column} {definition}')
            db.execute('UPDATE tracks SET spotify_expires_at=? WHERE spotify_id IS NOT NULL AND spotify_expires_at IS NULL', (time.time()+30*86400,))
            db.execute('PRAGMA user_version=5')
            db.execute('UPDATE users SET spotify_name=NULL')
            db.execute('DELETE FROM oauth_states WHERE expires_at<?', (time.time(),))
            from .privacy import purge_spotify_data
            for row in db.execute('SELECT id FROM users').fetchall():
                purge_spotify_data(db, row[0], expired_only=True)
        os.chmod(self.path, 0o600)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA secure_delete=ON')
        try:
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()
