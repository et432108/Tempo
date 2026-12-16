"""Disposable browser rehearsal: localhost:8001, fake connection, intercepted Spotify.
Run: python -m uvicorn tools.mock_app:create_mock_app --factory --host 127.0.0.1 --port 8001
Open http://localhost:8001 (different cookie host from the real app).
"""
from contextlib import asynccontextmanager
from pathlib import Path
import tempfile
import time
import httpx
from fastapi.responses import HTMLResponse
from app.config import Settings
from app.main import create_app
from app.pr_mix import PR_STARTER
from app.heavy import NEIGHBORS
from app.privacy import CONSENT_VERSION


def item(seed):
    return {'id':str(PR_STARTER.index(seed)+1).zfill(22),'type':'track','name':seed['title'],
            'artists':[{'name':seed['artist']}], 'album':{'name':seed['album']},
            'duration_ms':seed['seconds']*1000,'explicit':False}


def create_mock_app():
    workspace=tempfile.TemporaryDirectory(prefix='tempo-mock-')
    app=create_app(Settings(database_path=str(Path(workspace.name)/'test.sqlite3'),origin='http://localhost:8001'))
    original_lifespan=app.router.lifespan_context
    playlists={}
    def fake_spotify(request):
        path=request.url.path
        if request.method=='GET' and path=='/v1/search':
            query=request.url.params['q'].casefold()
            matches=[s for s in PR_STARTER if s['title'].casefold() in query or query in (s['title']+' '+s['artist']).casefold()]
            neighbors=[{'id':str(900+i).zfill(22),'type':'track','name':s[2],'artists':[{'name':s[1]}], 'duration_ms':210000,'explicit':False} for i,s in enumerate(NEIGHBORS) if f'track:"{s[2].casefold()}"' in query]
            if neighbors:
                return httpx.Response(200,json={'tracks':{'items':neighbors}})
            return httpx.Response(200,json={'tracks':{'items':[item(s) for s in matches[:10]]}})
        if request.method=='GET' and path.endswith('/items'):
            return httpx.Response(200,json={'items':[{'item':item(s)} for s in (*PR_STARTER[:8],PR_STARTER[0])],'next':None})
        if request.method=='GET' and path=='/v1/me/player/currently-playing':
            return httpx.Response(200,json={'is_playing':True,'item':item(PR_STARTER[12])})
        if request.method=='GET' and path.startswith('/v1/tracks/'):
            return httpx.Response(200,json=item(PR_STARTER[int(path.rsplit('/',1)[-1])-1]))
        if request.method=='POST' and path=='/v1/me/playlists':
            sid='mock'+str(len(playlists)+1).zfill(18)
            playlists[sid]=[]
            return httpx.Response(201,json={'id':sid})
        if request.method=='PUT' and path.endswith('/items'):
            import json
            sid=path.split('/')[-2]
            if sid not in playlists:return httpx.Response(404)
            playlists[sid]=json.loads(request.content)['uris']
            return httpx.Response(200,json={'snapshot_id':'mock-snapshot'})
        raise AssertionError('Unexpected mocked Spotify operation: '+request.method+' '+path)
    @asynccontextmanager
    async def lifespan(app):
        try:
            async with original_lifespan(app):
                async with httpx.AsyncClient(transport=httpx.MockTransport(fake_spotify)) as transport:
                    app.state.http=transport
                    yield
        finally:
            workspace.cleanup()
    app.router.lifespan_context=lifespan
    @app.middleware('http')
    async def rehearsal(request, call_next):
        response=await call_next(request)
        if 'tempo_session=' in response.headers.get('set-cookie','') and request.method=='GET':
            uid=request.state.uid
            with app.state.db.connect() as db:
                db.execute('UPDATE users SET spotify_consent=?,spotify_consent_at=? WHERE id=?',(CONSENT_VERSION,str(time.time()),uid))
            app.state.spotify.save(uid,{'access_token':'fictional-browser-token','expires_in':86400,'scope':'user-read-currently-playing playlist-modify-private playlist-read-private'})
        if request.url.path=='/' and response.status_code==200:
            body=b''.join([chunk async for chunk in response.body_iterator]).decode()
            body=body.replace('<main>','<main><p class="warning">MOCK TEST — disposable data. Spotify connection and saves are simulated. Do not enter personal data.</p>')
            headers=dict(response.headers);headers.pop('content-length',None)
            return HTMLResponse(body,headers=headers)
        return response
    return app
