import json
from urllib.parse import parse_qs, urlparse
import httpx
import pytest
from test_app import token, workout, log, add_track, TRACK
from test_pr_mix import mock_search
from app.pr_mix import PR_STARTER, matches_recording, editorial_seed

@pytest.mark.parametrize('bad', [None, [], {'album':None,'artists':None}, {'name':'x','album':[],'artists':17}, {'id':'/'*22}])
def test_invalid_recordings_rejected(bad):
    assert not matches_recording(bad,PR_STARTER[0])

@pytest.mark.parametrize('item', [None, {'type':'episode'}, {'id':TRACK,'name':'X','type':'track','artists':None},
    {'id':TRACK,'name':'X','type':'track','artists':[{'name':'Long name'*30}]*30},
    {'id':'wrong','name':'X','type':'track','artists':[{'name':'A'}]}])
def test_bad_capture_never_loses_the_workout_set(client,item):
    c=client;token(c);w=workout(c)
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(200,json={'is_playing':True,'item':item})))
    response=log(c,w,capture_spotify=True)
    assert response.status_code==201 and response.json()['warning']
    assert response.json()['track_id'] is None
    assert len(c.get(f'/api/workouts/{w}').json()['sets'])==1


def test_search_skips_invalid_metadata(client):
    c=client;token(c)
    items=[None,{'id':TRACK,'name':'broken','artists':None},{'id':TRACK,'name':'Valid','artists':[{'name':'Artist'}]}]
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(200,json={'tracks':{'items':items}})))
    assert [t['title'] for t in c.get('/api/spotify/search?q=anything').json()]==['Valid']
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(200,json=[])))
    assert c.get('/api/spotify/search?q=anything').status_code==502

@pytest.mark.parametrize('body', [b'not json',b'[]',b'{}',b'{"access_token":42}',b'{"access_token":"mock","expires_in":null}'])
def test_invalid_token_response_is_actionable(client, body):
    c=client
    state=parse_qs(urlparse(c.get('/auth/spotify/login',follow_redirects=False).headers['location']).query)['state'][0]
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(200,content=body)))
    assert c.get('/auth/spotify/callback',params={'state':state,'code':'fake'}).status_code==502
    assert not c.get('/api/status').json()['spotify_connected']


def test_uncertain_save_requires_explicit_release_before_copy(client):
    c=client;token(c);mock_search(c)
    p=c.post('/api/playlists/pr-attempt').json()
    calls=[]
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:calls.append(r) or httpx.Response(503)))
    assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==502
    assert c.post('/api/playlists/pr-attempt').json()['id']==p['id']
    assert c.post(f"/api/playlists/{p['id']}/copy").status_code==409
    assert c.post(f"/api/playlists/{p['id']}/abandon",json={'checked_spotify':False}).status_code==422
    assert c.post(f"/api/playlists/{p['id']}/abandon",json={'checked_spotify':True}).json()['export_status']=='locked'
    assert len(calls)==1
    copy=c.post(f"/api/playlists/{p['id']}/copy").json()
    assert copy['spotify_id'] is None and copy['id']!=p['id']
    assert c.post(f"/api/playlists/{copy['id']}/abandon",json={'checked_spotify':True}).status_code==409


def test_404_fill_protect_then_copy_has_no_hidden_writes(client):
    c=client;token(c);mock_search(c)
    p=c.post('/api/playlists/pr-attempt').json();calls=[]
    def handle(r):
        calls.append((r.method,r.url.path))
        return httpx.Response(201,json={'id':'knownTarget'}) if r.method=='POST' else httpx.Response(404)
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(handle))
    assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==404
    assert c.post(f"/api/playlists/{p['id']}/spotify").status_code==404
    assert len([x for x in calls if x[0]=='POST'])==1
    assert c.post(f"/api/playlists/{p['id']}/protect").status_code==200
    copy=c.post(f"/api/playlists/{p['id']}/copy").json()
    assert copy['spotify_id'] is None and len(calls)==3


def test_library_edit_preserves_omitted_feedback_and_explains_annotations(client):
    c=client;token(c);mock_search(c)
    p=c.post('/api/playlists/pr-attempt').json();t=p['tracks'][0]
    c.patch(f"/api/tracks/{t['id']}/pr-fit",json={'pr_fit':'works'})
    edited=c.put(f"/api/tracks/{t['id']}",json={'title':t['title'],'artist':t['artist'],'bpm':t['bpm'],'bpm_source':'user'}).json()
    assert edited['pr_fit']=='works' and edited['bpm_reference'] is None
    next_mix=c.post('/api/playlists/pr-attempt').json()
    assert any('edited their BPM/source' in warning for warning in next_mix['warnings'])
    assert t['id'] not in [x['id'] for x in next_mix['tracks']]


def test_quoted_artist_query_and_later_wildcard(client):
    c=client;token(c);calls=mock_search(c)
    p=c.post('/api/playlists/pr-attempt',json={'genre':'rap','wildcards':True}).json()
    royce=[r.url.params['q'] for r in calls if 'Royce' in r.url.params['q']]
    assert royce and all(q.count('"')==4 and 'artist:"Royce Da 5\'9"' in q for q in royce)
    assert editorial_seed(p['tracks'][0])['genre']=='rap'


def test_mid_lookup_429_leaves_no_partial_mix(client):
    c=client;token(c);n=0
    def handle(r):
        nonlocal n
        n+=1
        if n==2:return httpx.Response(429,headers={'Retry-After':'2'})
        return httpx.Response(200,json={'tracks':{'items':[]}})
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(handle))
    assert c.post('/api/playlists/pr-attempt').status_code==429
    assert c.get('/api/tracks').json()==[] and c.get('/api/playlists').json()==[]
    assert n==2
