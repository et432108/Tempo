import httpx
from app.pr_mix import PR_STARTER, PR_KIND, PR_MIN_BPM, PR_MAX_BPM, matches_recording, candidate_seeds
from app.models import DiscoveryIn
METAL_SEEDS = candidate_seeds(DiscoveryIn())
from test_app import token, workout, log, add_track


def mock_search(c, *, wrong_version=False, disconnect=False):
    calls = []
    def handle(request):
        calls.append(request)
        assert request.method == 'GET' and request.url.path == '/v1/search'
        seed = next(s for s in PR_STARTER if f'track:"{s["title"]}"' in request.url.params['q'])
        if disconnect:
            from app.privacy import purge_spotify_data
            with c.app.state.db.connect() as db:
                purge_spotify_data(db, c.cookies.get('tempo_session'))
        item = {'id': str(PR_STARTER.index(seed)+1).zfill(22), 'type': 'track',
                'name': seed['title']+(' - Remix' if wrong_version else ''),
                'artists': [{'name': seed['artist']}], 'album': {'name': seed['album']},
                'duration_ms': seed['seconds']*1000, 'explicit': False}
        return httpx.Response(200, json={'tracks': {'items': [item]}})
    c.app.state.http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    return calls


def test_pr_starter_finds_attributed_fast_tracks_once_without_spotify_writes(client):
    c=client;token(c);calls=mock_search(c)
    unknown=add_track(c, bpm=None, bpm_source='unknown')
    result=c.post('/api/playlists/pr-attempt')
    assert result.status_code==201
    p=result.json()
    assert p['criteria']['pr_attempt_only'] is True and p['phase']=='heavy'
    assert len(p['tracks'])==8 and all(PR_MIN_BPM<=t['bpm']<=PR_MAX_BPM for t in p['tracks'])
    assert all(t['bpm_source']=='estimated' and t['bpm_reference'].startswith('https://getsongbpm.com/') for t in p['tracks'])
    assert unknown['id'] not in [t['id'] for t in p['tracks']]
    assert p['spotify_id'] is None and p['export_status']=='local'
    assert len(calls)==len(METAL_SEEDS)
    again=c.post('/api/playlists/pr-attempt').json()
    assert again['id']==p['id'] and len(calls)==len(METAL_SEEDS)
    assert len(c.get('/api/playlists').json())==1


def test_pr_starter_never_transfers_original_bpm_to_remix(client):
    c=client;token(c);mock_search(c, wrong_version=True)
    assert c.post('/api/playlists/pr-attempt').status_code==422
    assert c.get('/api/playlists').json()==[] and c.get('/api/tracks').json()==[]


def test_pr_starter_requires_connection(client):
    assert client.post('/api/playlists/pr-attempt').status_code==409
    assert client.get('/api/tracks').json()==[]


def test_pr_attempt_is_not_an_automatic_achieved_pr(client):
    c=client;w=workout(c)
    assert log(c,w,weight=100).json()['is_pr']
    attempt=log(c,w,weight=95,pr_attempt=True).json()
    assert attempt['pr_attempt'] and not attempt['is_pr']
    ordinary=log(c,w,weight=90).json()
    assert not ordinary['pr_attempt'] and not ordinary['is_pr']
    assert log(c,w,phase='warm-up',pr_attempt=True).status_code==422
    sets=c.get(f'/api/workouts/{w}').json()['sets']
    assert [bool(s['pr_attempt']) for s in sets]==[False,True,False]


def test_pr_starter_preserves_exclusions_and_user_annotations(client):
    c=client;token(c);mock_search(c)
    add_track(c,spotify_id='1'.zfill(22),bpm=100,avoided=True)
    p=c.post('/api/playlists/pr-attempt').json()
    assert len(p['tracks'])==8
    track=next(t for t in c.get('/api/tracks').json() if t['spotify_id']=='1'.zfill(22))
    assert track['avoided'] and track['bpm']==100 and track['bpm_reference'] is None


def test_manual_bpm_change_removes_external_attribution(client):
    c=client;token(c);mock_search(c)
    t=c.post('/api/playlists/pr-attempt').json()['tracks'][0]
    result=c.put(f'/api/tracks/{t["id"]}',json={'title':t['title'],'artist':t['artist'],
        'spotify_id':t['spotify_id'],'bpm':150,'bpm_source':'user'})
    assert result.status_code==200 and result.json()['bpm_reference'] is None


def test_disconnect_during_pr_lookup_cannot_restore_data(client):
    c=client;token(c);mock_search(c,disconnect=True)
    assert c.post('/api/playlists/pr-attempt').status_code==409
    assert c.get('/api/tracks').json()==[] and c.get('/api/playlists').json()==[]


def test_matching_accepts_mastering_but_rejects_different_performance():
    seed=next(s for s in PR_STARTER if s['title']=='Master of Puppets')
    item={'id':'1'*22,'name':'Master of Puppets - Remastered','artists':[{'name':'Metallica'}],
          'album':{'name':'Master of Puppets (Remastered Deluxe Box Set)'},'duration_ms':518000}
    assert matches_recording(item,seed)
    for title in ('Master of Puppets - Live','Master of Puppets - Remix','Master of Puppets - Re-recorded','Master of Puppets - Sped Up'):
        assert not matches_recording(item|{'name':title},seed)
    assert not matches_recording(item|{'artists':[{'name':'EDM Cover Project'}]},seed)


def test_new_pr_revision_preserves_old_local_and_spotify_playlist(client):
    import json
    c=client;uid=token(c);old_track=add_track(c,title='Old electronic track')
    old=c.post('/api/playlists',json={'count':1}).json()
    with c.app.state.db.connect() as db:
        db.execute("UPDATE playlists SET criteria=?,spotify_id=?,export_status='complete' WHERE id=?",
            (json.dumps({'kind':'pr-starter-v1','pr_attempt_only':True}),'original-id',old['id']))
    calls=mock_search(c)
    p=c.post('/api/playlists/pr-attempt').json()
    assert p['id']!=old['id'] and p['spotify_id'] is None and p['export_status']=='local'
    assert p['criteria']['kind']==PR_KIND
    original=next(x for x in c.get('/api/playlists').json() if x['id']==old['id'])
    assert original['spotify_id']=='original-id' and original['export_status']=='complete'
    assert [t['id'] for t in original['tracks']]==[old_track['id']]
    assert all(r.method=='GET' for r in calls)


def test_balanced_metal_mix_has_roles_variety_and_artist_cap(client):
    from collections import Counter
    c=client;token(c);mock_search(c)
    p=c.post('/api/playlists/pr-attempt').json()
    assert len(p['tracks'])==8
    roles=p['criteria']['editorial_tracks']
    assert set(r['role'] for r in roles.values())=={'Familiar pick','Album cut'}
    assert len(set(r['sound'] for r in roles.values()))>=3
    assert max(Counter(t['artist'] for t in p['tracks']).values())==2
    assert all(a['artist']!=b['artist'] for a,b in zip(p['tracks'],p['tracks'][1:]))
    assert len({t['artist'] for t in p['tracks']})>=3


def test_separate_copy_keeps_original_spotify_playlist_untouched(client):
    c=client;uid=token(c);mock_search(c)
    p=c.post('/api/playlists/pr-attempt').json()
    with c.app.state.db.connect() as db:
        db.execute("UPDATE playlists SET spotify_id=?,export_status='complete' WHERE id=?",('original-id',p['id']))
    calls=[]
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:calls.append(r) or httpx.Response(500)))
    copy=c.post(f"/api/playlists/{p['id']}/copy").json()
    assert copy['id']!=p['id'] and copy['spotify_id'] is None and copy['export_status']=='local'
    assert [t['id'] for t in copy['tracks']]==[t['id'] for t in p['tracks']]
    assert calls==[]
    original=next(x for x in c.get('/api/playlists').json() if x['id']==p['id'])
    assert original['spotify_id']=='original-id' and original['export_status']=='complete'
    assert c.post('/api/playlists/999999/copy').status_code==404


def test_unreadable_create_response_is_not_retried(client):
    c=client;token(c);mock_search(c)
    p=c.post('/api/playlists/pr-attempt').json()
    calls=[]
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:calls.append(r) or httpx.Response(201,content=b'')))
    assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==502
    assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==409
    assert len(calls)==1 and calls[0].method=='POST'


def test_unfinished_saves_cannot_be_copied_and_locked_cannot_write(client):
    c=client;token(c);mock_search(c)
    p=c.post('/api/playlists/pr-attempt').json()
    calls=[]
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:calls.append(r) or httpx.Response(500)))
    for status in ('creating','filling'):
        with c.app.state.db.connect() as db:
            db.execute('UPDATE playlists SET export_status=? WHERE id=?',(status,p['id']))
        assert c.post(f"/api/playlists/{p['id']}/copy").status_code==409
    with c.app.state.db.connect() as db:
        db.execute("UPDATE playlists SET export_status='locked',spotify_id='protected-id' WHERE id=?",(p['id'],))
    assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==409
    assert calls==[]
    copy=c.post(f"/api/playlists/{p['id']}/copy").json()
    assert copy['name'].endswith(' · test copy') and copy['spotify_id'] is None


def test_definitive_create_failure_is_retryable_without_duplicate(client):
    c=client;token(c);mock_search(c)
    p=c.post('/api/playlists/pr-attempt').json()
    for status in (400,403,404,429):
        c.app.state.spotify.blocked_until=0
        c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(status)))
        assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==status
        assert c.get('/api/playlists').json()[0]['export_status']=='local'
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(503)))
    c.app.state.spotify.blocked_until=0
    assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==502
    assert c.get('/api/playlists').json()[0]['export_status']=='creating'


def test_local_cooldown_does_not_mark_create_uncertain(client):
    import time
    c=client;token(c);mock_search(c)
    p=c.post('/api/playlists/pr-attempt').json()
    calls=[]
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:calls.append(r) or httpx.Response(500)))
    c.app.state.spotify.blocked_until=time.time()+60
    assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==429
    assert c.get('/api/playlists').json()[0]['export_status']=='local' and calls==[]


def test_invalid_create_object_keeps_uncertain_state(client):
    c=client;token(c);mock_search(c)
    p=c.post('/api/playlists/pr-attempt').json()
    calls=[]
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:calls.append(r) or httpx.Response(201,json={})))
    assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==502
    assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==409
    assert len(calls)==1


def test_protect_known_pending_target_prevents_reuse_and_writes(client):
    c=client;token(c);mock_search(c)
    old=c.post('/api/playlists/pr-attempt').json()
    with c.app.state.db.connect() as db:
        db.execute("UPDATE playlists SET spotify_id='protected-id',export_status='filling' WHERE id=?",(old['id'],))
    calls=[]
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:calls.append(r) or httpx.Response(500)))
    protected=c.post(f"/api/playlists/{old['id']}/protect")
    assert protected.status_code==200 and protected.json()['export_status']=='locked'
    assert c.post(f"/api/playlists/{old['id']}/spotify").status_code==409 and calls==[]
    assert c.post(f"/api/playlists/{old['id']}/protect").json()['export_status']=='locked'
    copy=c.post(f"/api/playlists/{old['id']}/copy").json()
    assert copy['spotify_id'] is None and copy['id']!=old['id']
    mock_search(c)
    new=c.post('/api/playlists/pr-attempt').json()
    assert new['id']!=old['id'] and new['spotify_id'] is None
    assert c.post(f"/api/playlists/{new['id']}/protect").status_code==409
    assert c.post('/api/playlists/999999/protect').status_code==404
