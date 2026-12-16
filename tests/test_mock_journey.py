"""One continuous rehearsal through the API, with all Spotify traffic intercepted."""
import json
import httpx
from urllib.parse import parse_qs, urlparse
from test_app import TRACK
from test_pr_mix import mock_search


def test_full_mock_user_journey(client):
    c=client
    assert c.get('/health').json()=={'status':'ok'}
    assert c.get('/openapi.json').status_code==200
    assert c.get('/').status_code==200
    assert c.get('/privacy').status_code==200 and c.get('/terms').status_code==200
    auth=c.get('/auth/spotify/login?purpose=export',follow_redirects=False)
    params=parse_qs(urlparse(auth.headers['location']).query)
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(lambda r:httpx.Response(200,json={
        'access_token':'mock-access','refresh_token':'mock-refresh','expires_in':3600})))
    assert c.get('/auth/spotify/callback',params={'state':params['state'][0],'code':'mock-code'},follow_redirects=False).status_code==303
    assert c.get('/api/status').json()['spotify_connected']
    item={'id':TRACK,'name':'Mock song','artists':[{'name':'Mock artist'}],'duration_ms':180000,'type':'track'}
    def response(r):
        if r.url.path.endswith('/search'):return httpx.Response(200,json={'tracks':{'items':[item]}})
        if r.url.path.endswith('/currently-playing'):return httpx.Response(200,json={'is_playing':True,'item':item})
        assert r.url.path.endswith('/tracks/'+TRACK)
        return httpx.Response(200,json=item)
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(response))
    assert c.get('/api/spotify/search?q=mock').json()[0]['title']=='Mock song'
    imported=c.post('/api/spotify/import',json={'spotify_id':TRACK}).json()
    assert imported['bpm'] is None
    assert c.get('/api/spotify/current').json()['spotify_id']==TRACK
    manual=c.post('/api/tracks',json={'title':'Manual tune','artist':'Me'}).json()
    assert c.put('/api/tracks/'+str(manual['id']),json={'title':'Manual tune','artist':'Me','favorite':True}).json()['favorite']
    w=c.post('/api/workouts',json={'name':'Mock workout'}).json()['id']
    first=c.post(f'/api/workouts/{w}/sets',json={'exercise':'Squat','reps':1,'weight':100,'capture_spotify':True,'pr_attempt':True}).json()
    assert first['is_pr'] and first['track_id']==imported['id']
    assert c.get('/api/prs').json()[0]['max_weight_kg']==100
    assert c.get(f'/api/workouts/{w}').json()['sets'][0]['association']=='spotify_snapshot'
    assert c.get('/api/workouts').json()[0]['set_count']==1
    assert c.post(f'/api/workouts/{w}/finish').status_code==200
    mix=c.post('/api/playlists',json={'count':2}).json()
    assert len(mix['tracks'])==2
    assert c.get(f"/api/playlists/{mix['id']}/csv").status_code==200
    calls=[]
    def export(r):
        calls.append((r.method,r.url.path))
        if r.method=='POST':
            assert json.loads(r.content)['public'] is False
            return httpx.Response(201,json={'id':'mockPlaylist01'})
        assert json.loads(r.content)=={'uris':['spotify:track:'+TRACK]}
        return httpx.Response(200,json={'snapshot_id':'mock'})
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(export))
    saved=c.post(f"/api/playlists/{mix['id']}/spotify").json()
    assert saved['exported']==1 and saved['skipped']==1
    assert calls==[('POST','/v1/me/playlists'),('PUT','/v1/playlists/mockPlaylist01/items')]
    assert c.post(f"/api/playlists/{mix['id']}/protect").json()['export_status']=='locked'
    assert c.post(f"/api/playlists/{mix['id']}/copy").json()['spotify_id'] is None
    mock_search(c)
    pr=c.post('/api/playlists/pr-attempt',json={'genre':'edm'}).json()
    assert pr['tracks'] and pr['spotify_id'] is None
    assert c.patch(f"/api/tracks/{pr['tracks'][0]['id']}/pr-fit",json={'pr_fit':'works'}).json()['pr_fit']=='works'
    export_data=c.get('/api/data/export')
    assert 'mock-access' not in export_data.text and 'spotify_tokens' not in export_data.text
    assert c.post('/api/spotify/disconnect').status_code==200
    assert not c.get('/api/status').json()['spotify_connected']
    assert len(c.get(f'/api/workouts/{w}').json()['sets'])==1
    assert c.delete('/api/sets/'+str(first['id'])).status_code==200
    assert c.delete(f'/api/workouts/{w}').status_code==200
    assert c.delete('/api/data').status_code==200
    c.headers['X-CSRF-Token']=c.get('/api/status').json()['csrf']
    assert c.get('/api/tracks').json()==[]
    assert c.post('/api/demo').status_code==200
    assert c.post('/api/playlists',json={}).status_code==201
