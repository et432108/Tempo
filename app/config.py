from dataclasses import dataclass
import os
from urllib.parse import urlparse
from dotenv import load_dotenv

@dataclass
class Settings:
    database_path: str = 'data/tempo.sqlite3'
    origin: str = 'http://127.0.0.1:8000'
    spotify_client_id: str = ''
    redirect_uri: str = 'http://127.0.0.1:8000/auth/spotify/callback'
    encryption_key: str = ''
    cookie_secure: bool = False

    @classmethod
    def from_env(cls):
        load_dotenv()
        return cls(os.getenv('DATABASE_PATH', 'data/tempo.sqlite3'),
                   os.getenv('APP_ORIGIN', 'http://127.0.0.1:8000').rstrip('/'),
                   os.getenv('SPOTIFY_CLIENT_ID', ''),
                   os.getenv('SPOTIFY_REDIRECT_URI', 'http://127.0.0.1:8000/auth/spotify/callback'),
                   os.getenv('TOKEN_ENCRYPTION_KEY', ''), os.getenv('COOKIE_SECURE', 'false').lower() == 'true')

    def validate(self):
        origin, redirect = urlparse(self.origin), urlparse(self.redirect_uri)
        if origin.scheme not in ('http', 'https') or not origin.hostname or origin.path not in ('', '/'):
            raise ValueError('APP_ORIGIN must be an origin without a path')
        if origin.scheme == 'http' and origin.hostname not in ('127.0.0.1', 'localhost', '::1'):
            raise ValueError('Use loopback HTTP, or HTTPS with secure cookies')
        if origin.scheme == 'https' and not self.cookie_secure:
            raise ValueError('HTTPS requires COOKIE_SECURE=true')
        if self.spotify_client_id and (redirect.scheme not in ('http', 'https') or
            (redirect.scheme == 'http' and redirect.hostname not in ('127.0.0.1', '::1')) or
            f'{redirect.scheme}://{redirect.netloc}' != self.origin):
            raise ValueError('Spotify redirect must use the same origin and an IP literal for HTTP')
