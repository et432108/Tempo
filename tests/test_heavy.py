import httpx
import pytest
from fastapi.testclient import TestClient
from app.models import PlaylistIn
from app.heavy import NEIGHBORS
from app.pr_mix import PR_STARTER, balance_tracks
from app.playlist import rank_tracks
from test_app import add_track, token

PID='5SY5frCFqxiQ62HfjUgqw7'
def item(n=1, **kw):
    return {'id':str(n).zfill(22),'type':'track','name':f'Reference {n}','artists':[{'name':'Rob Zombie'}], 'duration_ms':180000,'explicit':False, **kw}
def mock(c, fn):
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(fn))
def build(c, **kw):
    return c.post('/api/playlists/heavy-first',json={'discoveries':0,**kw})

def test_reference_import_deduplicates_and_preserves_preferences(client):
    c=client;token(c)
    existing=add_track(c,spotify_id=str(1).zfill(22),pr_rejected=True,favorite=True,bpm=92,pr_cue_seconds=70)
    calls=[]
    def handler(r):
        calls.append(r)
        assert r.method=='GET' and r.url.path==f'/v1/playlists/{PID}/items'
        offset=int(r.url.params['offset'])
        return httpx.Response(200,json={'items':[{'item':item(1)},{'item':item(1)},{'item':None}] if offset==0 else [{'item':item(2)},{'item':item(3,type='episode')}], 'next':'https://untrusted.example/next' if offset==0 else None})
    mock(c,handler)
    res=c.post('/api/spotify/reference',json={'playlist_id':PID})
    assert res.status_code==201 and res.json()=={'imported':2,'duplicates':1,'skipped':2}
    assert len(calls)==2 and all(r.url.host=='api.spotify.com' for r in calls)
    tracks=c.get('/api/tracks').json();a=next(t for t in tracks if t['id']==existing['id'])
    assert a['pr_anchor'] and a['pr_rejected'] and a['favorite'] and a['bpm']==92 and a['pr_cue_seconds']==70
    assert all(t['pr_fit']=='unrated' for t in tracks)
    assert c.post('/api/spotify/reference',json={'playlist_id':PID}).json()['imported']==2
    assert len(c.get('/api/tracks').json())==2

def test_failed_import_is_atomic(client):
    c=client;token(c)
    def handler(r):
        return httpx.Response(200,json={'items':[{'item':item()}], 'next':'unsafe'}) if int(r.url.params['offset'])==0 else httpx.Response(500)
    mock(c,handler)
    assert c.post('/api/spotify/reference',json={'playlist_id':PID}).status_code==502
    assert not c.get('/api/tracks').json()
    assert c.post('/api/spotify/reference',json={'playlist_id':'https://attacker.test'}).status_code==422

@pytest.mark.parametrize('status',[403,429])
def test_import_denied_or_rate_limited(client,status):
    token(client);mock(client,lambda r:httpx.Response(status,headers={'Retry-After':'20'}))
    res=client.post('/api/spotify/reference',json={'playlist_id':PID})
    assert res.status_code==status and not client.get('/api/tracks').json()
    if status==429: assert res.headers['Retry-After']=='20'

def test_reference_import_disconnect_race(client):
    c=client;uid=token(c)
    def handler(r):
        from app.privacy import purge_spotify_data
        with c.app.state.db.connect() as db:purge_spotify_data(db,uid)
        return httpx.Response(200,json={'items':[{'item':item()}],'next':None})
    mock(c,handler)
    assert c.post('/api/spotify/reference',json={'playlist_id':PID}).status_code==409
    assert not c.get('/api/tracks').json()

def test_local_heavy_unknown_reference_and_negatives(client):
    c=client
    anchor=add_track(c,title='My own choice',bpm=None,bpm_source='unknown',pr_anchor=True)
    add_track(c,title='Generic catalog song',favorite=True)
    result=build(c,count=2)
    assert result.status_code==201
    p=result.json();assert [t['id'] for t in p['tracks']]==[anchor['id']]
    assert p['tracks'][0]['bpm'] is None and p['tracks'][0]['bpm_source']=='unknown'
    assert p['spotify_id'] is None and p['export_status']=='local'
    assert any('1 of 2' in s for s in p['warnings'])
    c.patch(f"/api/tracks/{anchor['id']}/pr-fit",json={'pr_fit':'not-for-pr'})
    assert build(c).status_code==422
    c.patch(f"/api/tracks/{anchor['id']}/pr-fit",json={'pr_fit':'works'})
    assert build(c,tested_only=True).json()['tracks'][0]['pr_fit']=='works'

def test_strict_profile_coverage_and_cue(client):
    c=client
    a=add_track(c,title='Slower but loved',bpm=92,pr_anchor=True,pr_cue_seconds=65)
    b=add_track(c,title='Unknown',bpm=None,bpm_source='unknown',pr_anchor=True)
    assert build(c,strict_tempo=True,include_unknown=False).status_code==422
    strict=build(c,strict_tempo=True,include_unknown=True).json()
    assert [t['id'] for t in strict['tracks']]==[b['id']]
    broad=build(c).json()
    assert {t['id'] for t in broad['tracks']}=={a['id'],b['id']}
    assert any('1:05' in t['reason'] for t in broad['tracks'])
    saved=next(p for p in c.get('/api/playlists').json() if p['id']==strict['id'])
    assert saved['criteria']['strict_tempo'] is True
    assert c.post('/api/tracks',json={'title':'bad cue','artist':'a','pr_cue_seconds':180}).status_code==422

def test_feedback_before_variety_and_reproducible_rotation(client):
    c=client
    a=add_track(c,artist='Same artist',pr_anchor=True,pr_fit='works')
    b=add_track(c,artist='Same artist',title='Second',pr_anchor=True,pr_fit='works')
    add_track(c,artist='Different artist',pr_anchor=True,favorite=True)
    p=build(c,count=2).json()
    assert {t['id'] for t in p['tracks']}=={a['id'],b['id']}
    assert [t['id'] for t in build(c,count=2).json()['tracks']]==[t['id'] for t in p['tracks']]
    for v in range(5):
        assert {t['id'] for t in build(c,count=2,variation=v).json()['tracks']}=={a['id'],b['id']}
    c.patch(f"/api/tracks/{a['id']}/pr-fit",json={'pr_fit':'not-for-pr'})
    assert a['id'] not in [t['id'] for t in build(c,count=2).json()['tracks']]

def test_discoveries_have_reasons_unknown_tempo_and_feedback(client):
    c=client;token(c)
    a=add_track(c,artist='Rob Zombie',pr_anchor=True)
    calls=[]
    def handler(r):
        calls.append(r)
        assert r.method=='GET' and r.url.path=='/v1/search' and r.url.params['limit']=='10'
        seed=next(s for s in NEIGHBORS if f'track:"{s[2]}"' in r.url.params['q'])
        return httpx.Response(200,json={'tracks':{'items':[item(50+NEIGHBORS.index(seed),name=seed[2],artists=[{'name':seed[1]}])]}})
    mock(c,handler)
    p=build(c,count=3,discoveries=2).json()
    assert len(p['tracks'])==3 and len(calls)==2
    ds=[t for t in p['tracks'] if t['id']!=a['id']]
    assert all('Editorial suggestion' in t['reason'] and t['bpm'] is None and t['pr_fit']=='unrated' for t in ds)
    c.patch(f"/api/tracks/{ds[0]['id']}/pr-fit",json={'pr_fit':'not-for-pr'})
    q=build(c,count=3,discoveries=2).json()
    assert ds[0]['id'] not in [t['id'] for t in q['tracks']]
    assert any('1 of 2 discovery' in w for w in q['warnings'])

def test_explicit_and_tested_filters(client):
    c=client;a=add_track(c,pr_anchor=True,explicit=True)
    assert build(c,allow_explicit=False).status_code==422
    assert build(c,tested_only=True).status_code==422
    c.patch(f"/api/tracks/{a['id']}/pr-fit",json={'pr_fit':'works'})
    assert build(c,tested_only=True,discoveries=2).status_code==201

def test_new_routes_ownership_and_csrf(client):
    c=client;a=add_track(c,pr_anchor=True)
    assert build(c).status_code==201
    assert c.post('/api/playlists/heavy-first',json={},headers={'X-CSRF-Token':''}).status_code==403
    with TestClient(c.app,base_url='http://127.0.0.1:8000') as other:
        other.headers['X-CSRF-Token']=other.get('/api/status').json()['csrf']
        assert build(other).status_code==422
        assert other.patch(f"/api/tracks/{a['id']}/pr-fit",json={'pr_fit':'not-for-pr'}).status_code==404

def test_retention_removes_mix_dependent_on_unselected_reference(client):
    c=client;uid=token(c)
    a=add_track(c,title='Kept local',pr_anchor=True,pr_fit='works')
    add_track(c,spotify_id=str(2).zfill(22),pr_anchor=True)
    p=build(c,count=1).json();assert p['tracks'][0]['id']==a['id']
    from app.privacy import purge_spotify_data
    with c.app.state.db.connect() as db:purge_spotify_data(db,uid)
    assert c.get('/api/playlists').json()==[]
    assert [t['id'] for t in c.get('/api/tracks').json()]==[a['id']]

def test_rank_survives_legacy_balancer_and_feedback(client):
    tracks=[]
    for i,s in enumerate(PR_STARTER[:2]):
        tracks.append(dict(id=i,title=s['title'],artist=s['artist'],bpm=185,bpm_source='user',favorite=False,avoided=False,explicit=False,genre='metal',pr_fit='unrated'))
    assert balance_tracks([(tracks[1],'top'),(tracks[0],'second')],1)[0][0]['id']==1
    tracks[0]['pr_fit']='works'
    ranked,_,_=rank_tracks(tracks,{},PlaylistIn(count=2))
    assert balance_tracks(ranked,1)[0][0]['id']==0

def test_import_scope_keeps_export_permission(client):
    c=client;token(c)
    from urllib.parse import parse_qs,urlparse
    q=parse_qs(urlparse(c.get('/auth/spotify/login?purpose=import',follow_redirects=False).headers['location']).query)
    assert set(q['scope'][0].split())=={'user-read-currently-playing','playlist-modify-private','playlist-read-private'}

@pytest.mark.parametrize('status',[403,404,429,500])
def test_discovery_outage_falls_back_to_reference_songs(client,status):
    c=client;token(c)
    a=add_track(c,artist='Rob Zombie',pr_anchor=True)
    mock(c,lambda r:httpx.Response(status))
    p=build(c,discoveries=2)
    assert p.status_code==201
    assert [t['id'] for t in p.json()['tracks']]==[a['id']]
    assert any('unavailable right now' in w for w in p.json()['warnings'])

def test_import_limit_and_missing_id(client):
    c=client;token(c);calls=[]
    def handler(r):
        calls.append(r)
        return httpx.Response(200,json={'items':[{'item':item(id=None)}],'next':'untrusted-next'})
    mock(c,handler)
    assert c.post('/api/spotify/reference',json={'playlist_id':PID}).status_code==413
    assert len(calls)==10 and not c.get('/api/tracks').json()

def test_heavy_export_uses_separate_target(client):
    c=client;token(c)
    a=add_track(c,spotify_id=str(1).zfill(22),pr_anchor=True)
    p=build(c).json();writes=[]
    def handler(r):
        writes.append((r.method,r.url.path))
        return httpx.Response(201,json={'id':'x'*22}) if r.method=='POST' else httpx.Response(200,json={'snapshot_id':'mock'})
    mock(c,handler)
    assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==200
    assert writes==[('POST','/v1/me/playlists'),('PUT','/v1/playlists/'+'x'*22+'/items')]

def test_only_selected_discoveries_are_saved(client):
    c=client;token(c)
    a=add_track(c,artist='Rob Zombie',pr_anchor=True)
    def handler(r):
        seed=next(s for s in NEIGHBORS if f'track:"{s[2]}"' in r.url.params['q'])
        return httpx.Response(200,json={'tracks':{'items':[item(50+NEIGHBORS.index(seed),name=seed[2],artists=[{'name':seed[1]}])]}})
    mock(c,handler)
    p=build(c,count=2,discoveries=1).json()
    assert len(p['tracks'])==2
    assert {t['id'] for t in c.get('/api/tracks').json()}=={t['id'] for t in p['tracks']}
    assert len(p['criteria']['discovery_track_ids'])==1

def test_no_discovery_only_mix_or_pointless_strict_lookup(client):
    c=client;token(c);a=add_track(c,artist='Rob Zombie',explicit=True,pr_anchor=True,bpm=170)
    calls=[];mock(c,lambda r:calls.append(r) or httpx.Response(500))
    assert build(c,discoveries=2,allow_explicit=False).status_code==422
    assert calls==[]
    p=build(c,discoveries=2,strict_tempo=True,include_unknown=False)
    assert p.status_code==201 and calls==[]
    assert [t['id'] for t in p.json()['tracks']]==[a['id']]

def test_generic_heavy_is_not_pr_only(client):
    c=client;a=add_track(c,pr_anchor=True,pr_rejected=True)
    assert build(c).status_code==422
    p=c.post('/api/playlists',json={'phase':'heavy','count':1})
    assert p.status_code==201 and p.json()['tracks'][0]['id']==a['id']

@pytest.mark.parametrize('page', [{'items':{}}, {'items':[{}]*51}])
def test_malformed_playlist_page_is_atomic(client,page):
    c=client;token(c);mock(c,lambda r:httpx.Response(200,json=page))
    assert c.post('/api/spotify/reference',json={'playlist_id':PID}).status_code==502
    assert c.get('/api/tracks').json()==[]

def test_import_exact_500_and_legacy_items(client):
    c=client;token(c)
    def handler(r):
        offset=int(r.url.params['offset'])
        rows=[{'item':None,'track':item(offset+i+1)} for i in range(50)]
        return httpx.Response(200,json={'items':rows,'next':'ignored-next' if offset<450 else None})
    mock(c,handler)
    assert c.post('/api/spotify/reference',json={'playlist_id':PID}).json()['imported']==500
    assert len(c.get('/api/tracks').json())==500

def test_small_default_and_explicit_discovery_count(client):
    add_track(client,pr_anchor=True)
    assert client.post('/api/playlists/heavy-first',json={'count':1}).status_code==201
    assert client.post('/api/playlists/heavy-first',json={'count':1,'discoveries':2}).status_code==422

def test_cue_survives_metadata_duration_change_with_warning(client):
    c=client;token(c)
    a=add_track(c,pr_anchor=True,spotify_id=str(1).zfill(22),pr_cue_seconds=150)
    mock(c,lambda r:httpx.Response(200,json={'items':[{'item':item(duration_ms=120000)}],'next':None}))
    assert c.post('/api/spotify/reference',json={'playlist_id':PID}).status_code==201
    p=build(c).json()
    assert p['tracks'][0]['pr_cue_seconds']==150
    assert any('beyond the current track' in w for w in p['warnings'])
    assert '2:30' not in p['tracks'][0]['reason']

@pytest.mark.parametrize('site',['cross-site','same-site'])
def test_cross_site_cannot_initiate_new_scope(client,site):
    assert client.get('/auth/spotify/login?purpose=import',headers={'Sec-Fetch-Site':site}).status_code==403


def test_discovery_timeout_falls_back(client):
    c=client;token(c)
    a=add_track(c,artist='Rob Zombie',pr_anchor=True)
    def handler(r):
        raise httpx.ReadTimeout('mock timeout',request=r)
    mock(c,handler)
    p=build(c,discoveries=2)
    assert p.status_code==201
    assert [t['id'] for t in p.json()['tracks']]==[a['id']]
    assert any('unavailable right now' in w for w in p.json()['warnings'])


def test_v4_migration_preserves_data_and_adds_defaults(tmp_path):
    import sqlite3
    from pathlib import Path
    from app.db import Database
    from app.config import Settings
    path=tmp_path/'v4.sqlite3'
    schema=Path('app/schema.sql').read_text().replace(' pr_anchor INTEGER NOT NULL DEFAULT 0, pr_rejected INTEGER NOT NULL DEFAULT 0, pr_cue_seconds INTEGER,\n','').replace('user_version = 5','user_version = 4')
    with sqlite3.connect(path) as db:
        db.executescript(schema)
        db.execute("INSERT INTO users(id,csrf,created_at) VALUES('owner','csrf','date')")
        db.execute("INSERT INTO workouts(id,user_id,name,started_at) VALUES(1,'owner','Keep my workout','date')")
        db.execute("INSERT INTO tracks(id,user_id,title,artist,bpm_source,pr_fit) VALUES(1,'owner','Keep song','Artist','unknown','works')")
        db.execute("INSERT INTO workout_sets(workout_id,exercise,reps,weight_kg,phase,logged_at,track_id) VALUES(1,'bench',1,100,'heavy','date',1)")
    upgraded=Database(Settings(database_path=str(path)))
    with upgraded.connect() as db:
        assert db.execute('PRAGMA user_version').fetchone()[0]==5
        assert db.execute('PRAGMA foreign_key_check').fetchall()==[]
        assert db.execute('SELECT COUNT(*) FROM workout_sets').fetchone()[0]==1
        row=dict(db.execute('SELECT * FROM tracks').fetchone())
        assert row['title']=='Keep song' and row['pr_fit']=='works'
        assert row['pr_anchor']==0 and row['pr_rejected']==0 and row['pr_cue_seconds'] is None
