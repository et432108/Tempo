from collections import Counter
import httpx
import pytest
from app.pr_mix import PR_STARTER, editorial_seed, candidate_seeds
from app.models import DiscoveryIn
from test_app import token, add_track, workout
from test_pr_mix import mock_search

@pytest.mark.parametrize('genre', ['edm','metal','rap'])
def test_genre_strictness_and_diversity(client, genre):
    token(client); calls=mock_search(client)
    response=client.post('/api/playlists/pr-attempt',json={'genre':genre})
    assert response.status_code==201
    p=response.json()
    assert all(editorial_seed(t)['genre']==genre for t in p['tracks'])
    assert all(150<=t['bpm']<=220 and t['bpm_reference'] for t in p['tracks'])
    assert max(Counter(t['artist'] for t in p['tracks']).values())<=2
    available=len({s['artist'] for s in candidate_seeds(DiscoveryIn(genre=genre))})
    # Variety is now a soft preference; it cannot override the actual rank.
    assert len({t['artist'] for t in p['tracks']}) >= min(3, available)
    assert len({editorial_seed(t)['sound'] for t in p['tracks']})>=3
    assert all(r.method=='GET' for r in calls)


def test_filters_are_in_cache_key_and_original_stays_unchanged(client):
    c=client;token(c);calls=mock_search(c)
    a=c.post('/api/playlists/pr-attempt',json={'genre':'edm'}).json()
    b=c.post('/api/playlists/pr-attempt',json={'genre':'rap'}).json()
    assert a['id']!=b['id']
    before=len(calls)
    assert c.post('/api/playlists/pr-attempt',json={'genre':'rap'}).json()['id']==b['id']
    assert len(calls)==before
    t=b['tracks'][0]
    assert c.patch(f"/api/tracks/{t['id']}/pr-fit",json={'pr_fit':'too-slow'}).status_code==200
    d=c.post('/api/playlists/pr-attempt',json={'genre':'rap'}).json()
    assert d['id']!=b['id'] and t['id'] not in [x['id'] for x in d['tracks']]
    previous=next(x for x in c.get('/api/playlists').json() if x['id']==b['id'])
    assert [x['id'] for x in previous['tracks']]==[x['id'] for x in b['tracks']]
    assert d['spotify_id'] is None


def test_pr_feel_is_user_opinion_not_bpm_inference(client):
    c=client;token(c);mock_search(c)
    initial=c.post('/api/playlists/pr-attempt').json()
    assert all(t['pr_fit']=='unrated' for t in initial['tracks'])
    assert c.post('/api/playlists/pr-attempt',json={'tested_only':True}).status_code==422
    t=initial['tracks'][0]
    c.patch(f"/api/tracks/{t['id']}/pr-fit",json={'pr_fit':'works'})
    p=c.post('/api/playlists/pr-attempt',json={'tested_only':True}).json()
    assert [x['id'] for x in p['tracks']]==[t['id']]
    assert any('Found 1 of 8' in w for w in p['warnings'])
    assert p['tracks'][0]['bpm']==t['bpm']
    assert c.patch(f"/api/tracks/{t['id']}/pr-fit",json={'pr_fit':'measured-energy-100'}).status_code==422
    assert c.patch('/api/tracks/999999/pr-fit',json={'pr_fit':'works'}).status_code==404


def test_broader_tempo_never_doubles_slow_reports(client):
    c=client;token(c);mock_search(c)
    p=c.post('/api/playlists/pr-attempt',json={'genre':'rap','strict_tempo':False,'count':20}).json()
    kendrick=next(t for t in p['tracks'] if t['title']=='DNA.')
    assert kendrick['bpm']==72
    assert any('filter is OFF' in w for w in p['warnings'])
    assert len(p['tracks'])<20
    assert all(t['bpm']==editorial_seed(t)['bpm'] for t in p['tracks'])


def test_wildcards_opt_in_and_max_one(client):
    c=client;token(c);mock_search(c)
    p=c.post('/api/playlists/pr-attempt',json={'genre':'rap','wildcards':True,'count':20}).json()
    wild=[t for t in p['tracks'] if editorial_seed(t)['genre']!='rap']
    assert len(wild)==1
    assert 'Wildcard' in wild[0]['reason']
    assert editorial_seed(p['tracks'][0])['genre']=='rap'


def test_collaborator_credit_still_matches_and_feedback_is_owner_scoped(client):
    from fastapi.testclient import TestClient
    c=client;token(c);mock_search(c)
    t=c.post('/api/playlists/pr-attempt',json={'genre':'rap'}).json()['tracks'][0]
    assert editorial_seed(t|{'artist':t['artist']+', Guest Artist'}) is not None
    with TestClient(c.app,base_url='http://127.0.0.1:8000') as other:
        other.headers['X-CSRF-Token']=other.get('/api/status').json()['csrf']
        assert other.patch(f"/api/tracks/{t['id']}/pr-fit",json={'pr_fit':'too-slow'}).status_code==404


def test_explicit_filter_and_no_off_genre_fallback(client):
    c=client;token(c)
    def handle(r):
        seed=next(s for s in PR_STARTER if f'track:"{s["title"]}"' in r.url.params['q'])
        return httpx.Response(200,json={'tracks':{'items':[{'id':str(PR_STARTER.index(seed)+1).zfill(22),
            'name':seed['title'],'artists':[{'name':seed['artist']}], 'album':{'name':seed['album']},
            'duration_ms':seed['seconds']*1000,'explicit':True}]}})
    c.app.state.http=httpx.AsyncClient(transport=httpx.MockTransport(handle))
    assert c.post('/api/playlists/pr-attempt',json={'genre':'rap','allow_explicit':False}).status_code==422
    assert c.get('/api/playlists').json()==[]


def test_catalog_integrity_and_sources():
    assert 30<=len(PR_STARTER)<=40
    assert len({(s['artist'],s['title']) for s in PR_STARTER})==len(PR_STARTER)
    assert {s['genre'] for s in PR_STARTER}=={'edm','metal','rap'}
    assert all(s['reference'].startswith('https://getsongbpm.com/') for s in PR_STARTER)
    assert all(', ' not in s['artist'] for s in PR_STARTER)
    assert not any('energy' in s or 'popularity' in s for s in PR_STARTER)
