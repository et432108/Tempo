import json
import time
from urllib.parse import urlparse, parse_qs
import httpx
from fastapi.testclient import TestClient

TRACK='4iV5W9uYEdYUVa79Axb7Rh'

def add_track(c, **kwargs):
    return c.post('/api/tracks', json={'title':'Test song','artist':'Test artist','bpm':150,'bpm_source':'user',**kwargs}).json()
def workout(c):
    return c.post('/api/workouts', json={'name':'Push day'}).json()['id']
def log(c,w,**kwargs):
    return c.post(f'/api/workouts/{w}/sets', json={'exercise':' Bench   Press ','weight':100,'reps':8,**kwargs})
def token(c,expired=False):
    uid=c.cookies.get('tempo_session')
    c.app.state.spotify.save(uid, {'access_token':'super-secret-access', 'refresh_token':'super-secret-refresh','expires_in':-1 if expired else 3600,'scope':'user-read-currently-playing playlist-modify-private'})
    return uid

def test_full_local_flow_and_prs(client):
    c=client;t=add_track(c);w=workout(c)
    assert log(c,w,track_id=t['id']).json()['is_pr']
    assert not log(c,w,weight=220.462,unit='lb').json()['is_pr']
    assert log(c,w,weight=105).json()['is_pr']
    detail=c.get(f'/api/workouts/{w}').json()
    assert len(detail['sets'])==3 and detail['sets'][0]['exercise']=='bench press'
    assert 'user_id' not in detail and 'user_id' not in t
    assert detail['sets'][0]['association']=='manual'
    assert c.get('/api/prs').json()[0]['max_weight_kg']==105
    p=c.post('/api/playlists',json={'count':1}).json()
    assert p['tracks'][0]['id']==t['id'] and 'PR' in p['tracks'][0]['reason']
    assert 'Test song' in c.get(f"/api/playlists/{p['id']}/csv").text
    assert c.post(f'/api/workouts/{w}/finish').status_code==200
    assert log(c,w).status_code==409
    assert c.delete('/api/sets/'+str(detail['sets'][2]['id'])).status_code==200
    assert c.get('/api/prs').json()[0]['max_weight_kg']==100
    export=c.get('/api/data/export').text
    assert 'spotify_tokens' not in export and 'csrf' not in export

def test_ownership_csrf_and_host(client):
    c=client;w=workout(c);t=add_track(c)
    with TestClient(c.app,base_url='http://127.0.0.1:8000') as other:
        other.headers['X-CSRF-Token']=other.get('/api/status').json()['csrf']
        assert other.get(f'/api/workouts/{w}').status_code==404
        assert other.delete(f'/api/workouts/{w}').status_code==404
        w2=workout(other)
        assert log(other,w2,track_id=t['id']).status_code==404
        assert other.get('/api/tracks').json()==[]
    assert c.post('/api/workouts',json={'name':'bad'},headers={'X-CSRF-Token':''}).status_code==403
    assert c.post('/api/workouts',json={'name':'bad'},headers={'Origin':'https://attacker.test'}).status_code==403
    assert c.get('/api/status',headers={'Host':'attacker.test'}).status_code==400

def test_validation_and_unknown_bpm(client):
    c=client
    assert c.post('/api/tracks',json={'title':'x','artist':'y','bpm':150}).status_code==422
    assert c.post('/api/tracks',json={'title':'x','artist':'y','spotify_id':'../../foo'}).status_code==422
    assert log(c,workout(c),reps=0).status_code==422
    assert c.post('/api/workouts',json={'name':'   '}).status_code==422
    add_track(c,bpm=None,bpm_source='unknown')
    assert c.post('/api/playlists',json={'match_tempo':True}).status_code==422
    p=c.post('/api/playlists',json={'include_unknown':True,'match_tempo':True}).json()
    assert p['tracks'][0]['bpm'] is None and any('Unknown' in x for x in p['warnings'])
    assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==422

def test_ranking_constraints_preferences_history(client):
    c=client
    a=add_track(c,title='A')
    b=add_track(c,title='B',favorite=True,artist='Preferred',genre='rock')
    add_track(c,title='Excluded',avoided=True)
    add_track(c,title='Explicit',explicit=True)
    add_track(c,title='Wrong tempo',bpm=80)
    add_track(c,title='Estimated',bpm_source='estimated')
    w=workout(c);log(c,w,track_id=b['id'])
    p=c.post('/api/playlists',json={'match_tempo':True,'preferred_artists':['preferred'],'preferred_genres':['rock'],'allow_explicit':False,'include_estimated':False}).json()
    assert [t['id'] for t in p['tracks']]==[b['id'],a['id']]
    assert 'Preferred artist' in p['tracks'][0]['reason']
    # Phase defaults and history separation.
    cool=c.post('/api/playlists',json={'phase':'cooldown','match_tempo':True}).json()
    assert cool['criteria']['effective_target_bpm']==85
    assert cool['tracks'][0]['title']=='Wrong tempo'

def test_demo_and_csv_injection_and_delete(client):
    c=client
    assert c.post('/api/demo').status_code==200
    assert c.post('/api/demo').status_code==409
    add_track(c,title='=HYPERLINK("x")',artist='+SUM(1)')
    p=c.post('/api/playlists',json={}).json()
    csv=c.get(f"/api/playlists/{p['id']}/csv").text
    assert "'+SUM(1)" in csv and "'=HYPERLINK" in csv
    assert c.delete('/api/data').status_code==200
    assert c.get('/api/tracks').json()==[]
    assert c.get('/api/workouts').json()==[]

def test_capture_error_preserves_set_and_no_playback(client):
    c=client;w=workout(c)
    r=log(c,w,capture_spotify=True)
    assert r.status_code==201 and r.json()['warning']
    token(c)
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(204)))
    assert log(c,w,capture_spotify=True).json()['track_id'] is None

def test_capture_and_import_preserve_user_bpm(client):
    c=client;uid=token(c)
    existing=add_track(c,spotify_id=TRACK)
    def handle(r):
        assert 'audio-features' not in str(r.url)
        return httpx.Response(200,json={'is_playing':True,'item':{'type':'track','id':TRACK,'name':'From Spotify','artists':[{'name':'Artist'}],'duration_ms':180000}})
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(handle))
    w=workout(c);r=log(c,w,capture_spotify=True)
    assert r.json()['track_id']==existing['id']
    t=c.get('/api/tracks').json()[0]
    assert t['bpm']==150 and t['bpm_source']=='user'
    detail=c.get(f'/api/workouts/{w}').json()['sets'][0]
    assert detail['association']=='spotify_snapshot' and detail['captured_at']
    with c.app.state.db.connect() as db:
        blob=db.execute('SELECT spotify_tokens FROM users WHERE id=?',(uid,)).fetchone()[0]
    assert b'super-secret' not in blob

def test_oauth_state_pkce_replay_and_binding(client):
    c=client
    r=c.get('/auth/spotify/login',follow_redirects=False)
    q=parse_qs(urlparse(r.headers['location']).query)
    assert q['code_challenge_method']==['S256'] and 'client_secret' not in q
    state=q['state'][0]
    assert c.get('/auth/spotify/callback?state=bogus&code=x').status_code==400
    with TestClient(c.app,base_url='http://127.0.0.1:8000') as other:
        assert other.get('/auth/spotify/callback',params={'state':state,'code':'x'}).status_code==400
    calls=[]
    def handle(r):
        calls.append(r)
        if 'api/token' in str(r.url):
            assert b'code_verifier=' in r.content and b'client_secret' not in r.content
            return httpx.Response(200,json={'access_token':'access','refresh_token':'refresh','expires_in':3600})
        return httpx.Response(200,json={'display_name':'Tester','account_id':'account'})
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(handle))
    r=c.get('/auth/spotify/callback',params={'state':state,'code':'auth-code'},follow_redirects=False)
    assert r.status_code==303
    assert c.get('/api/status').json()['spotify_connected']
    assert c.get('/auth/spotify/callback',params={'state':state,'code':'auth-code'}).status_code==400
    assert c.post('/api/spotify/disconnect').status_code==200
    assert not c.get('/api/status').json()['spotify_connected']

def test_expired_and_denied_oauth(client):
    c=client
    q=parse_qs(urlparse(c.get('/auth/spotify/login',follow_redirects=False).headers['location']).query)
    with c.app.state.db.connect() as db:
        db.execute('UPDATE oauth_states SET expires_at=?',(time.time()-1,))
    assert c.get('/auth/spotify/callback',params={'state':q['state'][0],'code':'x'}).status_code==400
    q=parse_qs(urlparse(c.get('/auth/spotify/login',follow_redirects=False).headers['location']).query)
    assert c.get('/auth/spotify/callback',params={'state':q['state'][0],'error':'access_denied'},follow_redirects=False).status_code==303

def test_refresh_rate_limit_and_403(client):
    c=client;token(c,expired=True);calls=[]
    def handle(r):
        calls.append(r)
        if 'api/token' in str(r.url):
            return httpx.Response(200,json={'access_token':'renewed','expires_in':3600})
        assert r.headers['Authorization']=='Bearer renewed'
        return httpx.Response(429,headers={'Retry-After':'3'})
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(handle))
    r=c.get('/api/spotify/current');assert r.status_code==429 and r.headers['Retry-After']=='3'
    assert c.get('/api/spotify/current').status_code==429 and len(calls)==2
    c.app.state.spotify.blocked_until=0
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(403)))
    assert c.get('/api/spotify/current').status_code==403

def test_export_modern_routes_retry_same_playlist(client):
    c=client;token(c);add_track(c,spotify_id=TRACK);add_track(c,title='Manual')
    p=c.post('/api/playlists',json={}).json();calls=[];failed=False
    def handle(r):
        nonlocal failed
        calls.append((r.method,r.url.path))
        if r.method=='POST':
            assert r.url.path=='/v1/me/playlists' and json.loads(r.content)['public'] is False
            return httpx.Response(201,json={'id':'playlist123'})
        assert r.method=='PUT' and r.url.path=='/v1/playlists/playlist123/items'
        assert json.loads(r.content)=={'uris':['spotify:track:'+TRACK]}
        if not failed:
            failed=True
            return httpx.Response(503)
        return httpx.Response(200,json={'snapshot_id':'snapshot'})
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(handle))
    assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==502
    r=c.post(f"/api/playlists/{p['id']}/spotify")
    assert r.status_code==200 and r.json()['skipped']==1
    assert sum(method=='POST' for method,path in calls)==1
    before=len(calls)
    assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==200 and len(calls)==before

def test_ambiguous_create_is_not_retried(client):
    c=client;token(c);add_track(c,spotify_id=TRACK);p=c.post('/api/playlists',json={}).json();calls=[]
    def handle(r):
        calls.append(r)
        raise httpx.ReadTimeout('lost reply')
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(handle))
    assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==502
    assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==409
    assert len(calls)==1

def test_search_limit_and_single_track_import(client):
    c=client;token(c);calls=[]
    item={'id':TRACK,'name':'Track','artists':[{'name':'Artist'}],'duration_ms':200000}
    def handle(r):
        calls.append(r)
        if r.url.path.endswith('/search'):
            assert r.url.params['limit']=='10'
            return httpx.Response(200,json={'tracks':{'items':[item]}})
        assert r.url.path=='/v1/tracks/'+TRACK
        return httpx.Response(200,json=item)
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(handle))
    assert c.get('/api/spotify/search?q=test').json()[0]['bpm'] is None
    imported=c.post('/api/spotify/import',json={'spotify_id':TRACK}).json()
    assert imported['bpm_source']=='unknown'

def test_static_security_and_no_credentials(client):
    c=client
    r=c.get('/')
    assert r.status_code==200 and 'Tempo' in r.text
    assert "frame-ancestors 'none'" in r.headers['Content-Security-Policy']
    assert c.get('/static/app.js').status_code==200
    assert c.get('/.env').status_code==404
    assert c.get('/data/tempo.sqlite3').status_code==404


def test_empty_catalog_is_explained_and_samples_are_explicit(client):
    c=client
    empty=c.post('/api/playlists',json={})
    assert empty.status_code==422
    assert 'library is empty' in empty.json()['detail']
    assert 'fictional sample' in empty.json()['detail']
    assert c.get('/api/tracks').json()==[]  # No silent demo data insertion.
    assert c.post('/api/demo').status_code==200
    mix=c.post('/api/playlists',json={'phase':'heavy','target_bpm':150,'match_tempo':True})
    assert mix.status_code==201
    assert len(mix.json()['tracks'])>0
    assert all(t['bpm'] is not None and 130<=t['bpm']<=170 for t in mix.json()['tracks'])
    assert all(t['spotify_id'] is None for t in mix.json()['tracks'])


def test_default_mix_needs_no_bpm_and_keeps_metadata_unknown(client):
    c=client
    a=add_track(c,title='No BPM',bpm=None,bpm_source='unknown')
    b=add_track(c,title='Favorite without BPM',bpm=None,bpm_source='unknown',favorite=True)
    add_track(c,title='Avoided',bpm=None,bpm_source='unknown',avoided=True)
    mix=c.post('/api/playlists',json={'count':5}).json()
    assert mix['criteria']['match_tempo'] is False
    assert mix['criteria']['effective_target_bpm'] is None
    assert [t['id'] for t in mix['tracks']]==[b['id'],a['id']]
    assert all(t['bpm'] is None and t['bpm_source']=='unknown' for t in mix['tracks'])
    assert any('Tempo has not been checked' in w for w in mix['warnings'])
    assert not any('were excluded' in w or 'BPM metadata' in w for w in mix['warnings'])
    assert c.post('/api/playlists',json={'match_tempo':True}).status_code==422


def test_simple_mix_prefers_phase_history_without_inventing_tempo(client):
    c=client
    a=add_track(c,title='A',bpm=None,bpm_source='unknown')
    b=add_track(c,title='B',bpm=None,bpm_source='unknown')
    log(c,workout(c),track_id=b['id'],phase='cooldown')
    mix=c.post('/api/playlists',json={'phase':'cooldown'}).json()
    assert mix['tracks'][0]['id']==b['id']
    assert 'Used in this workout phase' in mix['tracks'][0]['reason']
    assert all(t['bpm'] is None for t in mix['tracks'])
