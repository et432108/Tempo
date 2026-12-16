import sqlite3
import time
from urllib.parse import parse_qs, urlparse
import httpx
from fastapi.testclient import TestClient
from app.privacy import CONSENT_VERSION
from app.db import Database
from app.config import Settings
from test_app import add_track, workout, log, token, TRACK


def test_consent_required_and_no_prechecked_consent(client):
    c=client
    c.post('/api/spotify/disconnect')
    assert c.get('/auth/spotify/login',follow_redirects=False).status_code==409
    assert c.post('/api/spotify/consent',json={'terms_accepted':False,'privacy_accepted':True,'data_use_accepted':True}).status_code==422
    assert c.get('/privacy').status_code==200 and '30 days' in c.get('/privacy').text
    assert c.get('/terms').status_code==200 and 'third-party beneficiary' in c.get('/terms').text
    html=c.get('/').text
    for name in ('terms_accepted','privacy_accepted','data_use_accepted'):
        assert f'name="{name}" type="checkbox" required' in html
        assert f'name="{name}" type="checkbox" checked' not in html
    assert c.post('/api/spotify/consent',json={'terms_accepted':True,'privacy_accepted':True,'data_use_accepted':True}).status_code==200
    assert c.get('/api/status').json()['spotify_consent']


def test_read_first_then_separate_export_permission(client):
    c=client
    params=parse_qs(urlparse(c.get('/auth/spotify/login',follow_redirects=False).headers['location']).query)
    assert params['scope']==['user-read-currently-playing']
    upgrade=parse_qs(urlparse(c.get('/auth/spotify/login?purpose=export',follow_redirects=False).headers['location']).query)
    assert 'playlist-modify-private' in upgrade['scope'][0]
    uid=c.cookies.get('tempo_session')
    c.app.state.spotify.save(uid,{'access_token':'read-only','refresh_token':'read-refresh','expires_in':3600,'scope':'user-read-currently-playing'})
    add_track(c,spotify_id=TRACK)
    mix=c.post('/api/playlists',json={}).json()
    calls=[]
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:calls.append(r) or httpx.Response(500)))
    assert not c.get('/api/status').json()['spotify_can_export']
    assert c.post(f"/api/playlists/{mix['id']}/spotify").status_code==409
    assert calls==[]
    assert c.get('/api/playlists').json()[0]['export_status']=='local'


def test_disconnect_deletes_spotify_data_preserves_workouts_and_manual_tracks(client):
    c=client;uid=token(c)
    linked=add_track(c,spotify_id=TRACK)
    manual=add_track(c,title='My own track')
    w=workout(c)
    log(c,w,track_id=linked['id'])
    log(c,w,track_id=manual['id'])
    c.post('/api/playlists',json={})
    c.get('/auth/spotify/login',follow_redirects=False)
    r=c.post('/api/spotify/disconnect')
    assert r.status_code==200 and r.json()['removed_spotify_tracks']==1
    assert [t['id'] for t in c.get('/api/tracks').json()]==[manual['id']]
    sets=c.get(f'/api/workouts/{w}').json()['sets']
    assert len(sets)==2 and sets[0]['weight_kg']==100
    assert sets[0]['track_id'] is None and sets[0]['association'] is None and sets[0]['captured_at'] is None
    assert sets[1]['track_id']==manual['id']
    assert c.get('/api/playlists').json()==[]
    with c.app.state.db.connect() as db:
        row=db.execute('SELECT spotify_tokens,spotify_name,spotify_consent,spotify_consent_at FROM users WHERE id=?',(uid,)).fetchone()
        assert all(v is None for v in row)
        assert db.execute('SELECT COUNT(*) FROM oauth_states WHERE user_id=?',(uid,)).fetchone()[0]==0
        assert db.execute('PRAGMA secure_delete').fetchone()[0]==1


def test_expiry_clears_metadata_and_associations_without_api_call(client):
    c=client;uid=token(c)
    linked=add_track(c,spotify_id=TRACK)
    manual=add_track(c,title='Manual')
    w=workout(c);log(c,w,track_id=linked['id'])
    c.post('/api/playlists',json={})
    with c.app.state.db.connect() as db:
        db.execute('UPDATE tracks SET spotify_expires_at=? WHERE id=?',(time.time()-1,linked['id']))
    calls=[]
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:calls.append(r) or httpx.Response(500)))
    assert [t['id'] for t in c.get('/api/tracks').json()]==[manual['id']]
    assert c.get(f'/api/workouts/{w}').json()['sets'][0]['track_id'] is None
    assert c.get('/api/playlists').json()==[]
    assert calls==[]
    assert c.get('/api/status').json()['spotify_connected']


def test_spotify_links_do_not_generate_per_song_pr_or_listening_scores(client):
    c=client
    linked=add_track(c,spotify_id=TRACK)
    w=workout(c);log(c,w,track_id=linked['id'])
    mix=c.post('/api/playlists',json={}).json()
    reason=mix['tracks'][0]['reason']
    assert 'PR' not in reason and 'Used in this workout phase' not in reason
    assert c.get('/api/prs').json()[0]['max_weight_kg']==100


def test_disconnect_invalidates_pending_oauth_callback(client):
    c=client
    state=parse_qs(urlparse(c.get('/auth/spotify/login',follow_redirects=False).headers['location']).query)['state'][0]
    c.post('/api/spotify/disconnect')
    calls=[]
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:calls.append(r) or httpx.Response(500)))
    assert c.get('/auth/spotify/callback',params={'state':state,'code':'nope'}).status_code==400
    assert calls==[]


def test_metadata_import_cannot_resurrect_disconnected_data(client):
    c=client;uid=token(c)
    def handle(request):
        # Simulate revocation between the response and the route's persistence step.
        with c.app.state.db.connect() as db:
            db.execute('UPDATE users SET spotify_tokens=NULL,spotify_generation=spotify_generation+1 WHERE id=?',(uid,))
        return httpx.Response(200,json={'id':TRACK,'name':'Returned after disconnect','artists':[{'name':'Artist'}]})
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(handle))
    assert c.post('/api/spotify/import',json={'spotify_id':TRACK}).status_code==409
    assert c.get('/api/tracks').json()==[]


def test_linked_metadata_cannot_be_overwritten_with_fabricated_titles(client):
    c=client
    t=add_track(c,spotify_id=TRACK)
    payload={k:t[k] for k in ('spotify_id','title','artist','duration_ms','bpm','bpm_source','genre','favorite','avoided','explicit')}
    payload.update(title='Changed',artist='Incorrect',favorite=True)
    r=c.put(f"/api/tracks/{t['id']}",json=payload)
    assert r.status_code==200
    assert r.json()['title']==t['title'] and r.json()['artist']==t['artist']
    assert r.json()['favorite']


def test_v1_database_migrates_without_resetting_workouts(tmp_path):
    path=tmp_path/'old.sqlite3'
    with sqlite3.connect(path) as db:
        db.executescript('''
        CREATE TABLE users(id TEXT PRIMARY KEY,csrf TEXT NOT NULL,created_at TEXT NOT NULL,spotify_tokens BLOB,spotify_name TEXT);
        CREATE TABLE workouts(id INTEGER PRIMARY KEY,user_id TEXT,name TEXT,started_at TEXT,ended_at TEXT);
        CREATE TABLE tracks(id INTEGER PRIMARY KEY,user_id TEXT,spotify_id TEXT,title TEXT,artist TEXT,duration_ms INTEGER,bpm REAL,bpm_source TEXT,genre TEXT,favorite INTEGER,avoided INTEGER,explicit INTEGER);
        CREATE TABLE oauth_states(state_hash TEXT PRIMARY KEY,user_id TEXT,verifier TEXT,expires_at REAL);
        INSERT INTO users VALUES('owner','csrf','date',NULL,NULL);
        INSERT INTO workouts VALUES(9,'owner','Keep my workout','date',NULL);
        INSERT INTO tracks VALUES(5,'owner','4iV5W9uYEdYUVa79Axb7Rh','Track','Artist',180000,NULL,'unknown','',0,0,0);
        PRAGMA user_version=1;
        ''')
    upgraded=Database(Settings(database_path=str(path)))
    with upgraded.connect() as db:
        assert db.execute('PRAGMA user_version').fetchone()[0]==5
        assert db.execute('SELECT name FROM workouts WHERE id=9').fetchone()[0]=='Keep my workout'
        assert db.execute('SELECT spotify_expires_at FROM tracks WHERE id=5').fetchone()[0]>time.time()
        assert 'spotify_consent' in {r[1] for r in db.execute('PRAGMA table_info(users)')}


def test_invalid_refresh_grant_clears_spotify_data(client):
    c=client;token(c,expired=True)
    add_track(c,spotify_id=TRACK)
    w=workout(c)
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(400,json={'error':'invalid_grant'})))
    r=c.get('/api/spotify/current')
    assert r.status_code==409 and 'removed' in r.json()['detail']
    assert not c.get('/api/status').json()['spotify_connected']
    assert c.get('/api/tracks').json()==[]
    assert c.get(f'/api/workouts/{w}').status_code==200
