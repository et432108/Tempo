import socket

ROUTE_VISITS = {}


import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.config import Settings

@pytest.fixture(autouse=True)
def offline_only(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError('Tests must not open network connections; use a mock transport.')
    monkeypatch.setattr(socket.socket, 'connect', blocked)
    monkeypatch.setattr(socket.socket, 'connect_ex', blocked)


@pytest.fixture
def client(tmp_path):
    app = create_app(Settings(database_path=str(tmp_path/'test.sqlite3'), spotify_client_id='test-client'))
    @app.middleware('http')
    async def record_routes(request, call_next):
        response = await call_next(request)
        route = request.scope.get('route')
        if route and hasattr(route, 'path'):
            key = request.method + ' ' + route.path
            ROUTE_VISITS.setdefault(key, set()).add(response.status_code)
        return response
    with TestClient(app, base_url='http://127.0.0.1:8000') as c:
        status = c.get('/api/status').json()
        c.headers['X-CSRF-Token'] = status['csrf']
        assert c.post('/api/spotify/consent', json={'terms_accepted':True,'privacy_accepted':True,'data_use_accepted':True}).status_code==200
        yield c
