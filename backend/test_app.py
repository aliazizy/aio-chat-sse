import json
import sqlite3
import pytest
from fastapi.testclient import TestClient
from app import create_app

ORIGIN = 'http://127.0.0.1:8375'

@pytest.fixture
def fixture(tmp_path):
    path=tmp_path/'test.sqlite'
    with TestClient(create_app(path,delay=0)) as client:
        session=client.get('/api/session').json()
        headers={'Origin':ORIGIN,'X-Demo-CSRF':session['csrf']}
        cid=client.post('/api/conversations',headers=headers).json()['id']
        yield client,headers,cid,path

def events(response):
    assert response.headers['content-type'].startswith('text/event-stream')
    return [(block.splitlines()[0][7:],json.loads(block.splitlines()[1][6:])) for block in response.text.strip().split('\n\n')]

def test_named_events_and_persisted_completion(fixture):
    c,h,cid,_=fixture
    received=events(c.post(f'/api/conversations/{cid}/stream',headers=h,json={'content':'Synthetic hotel request'}))
    assert [x[0] for x in received[:2]]==['user','citations']
    assert received[-1][0]=='done' and received[-1][1]['status']=='completed'
    history=c.get(f'/api/conversations/{cid}').json()['turns']
    assert history[0]['answer']==''.join(v['text'] for k,v in received if k=='delta')
    assert history[0]['status']=='completed'

def test_provider_failure_saves_partial_and_never_emits_done(fixture):
    c,h,cid,_=fixture
    received=events(c.post(f'/api/conversations/{cid}/stream',headers=h,json={'content':'Synthetic','scenario':'failure'}))
    assert received[-1][0]=='error' and all(k!='done' for k,_ in received)
    turn=c.get(f'/api/conversations/{cid}').json()['turns'][0]
    assert turn['status']=='failed' and turn['answer'] and len(turn['answer'])<300

@pytest.mark.parametrize('body',[{'content':''},{'content':'   '},{'content':42},{'content':'x'*2001},{'content':'x','scenario':'live'},{'content':'x','api_key':'not-accepted'}])
def test_strict_input_validation(fixture,body):
    c,h,cid,_=fixture;assert c.post(f'/api/conversations/{cid}/stream',headers=h,json=body).status_code==422

def test_browser_origin_and_csrf(fixture):
    c,h,cid,_=fixture
    assert c.post('/api/conversations',headers={'Origin':'https://evil.example','X-Demo-CSRF':h['X-Demo-CSRF']}).status_code==403
    assert c.post('/api/conversations',headers={'Origin':ORIGIN}).status_code==403
    assert c.post(f'/api/conversations/{cid}/stop',headers=h).status_code==200

def test_session_ownership_and_unknown_thread(fixture):
    c,_,cid,path=fixture
    with TestClient(create_app(path,delay=0)) as stranger:
        token=stranger.get('/api/session').json()['csrf'];h={'Origin':ORIGIN,'X-Demo-CSRF':token}
        assert stranger.get('/api/conversations').json()==[]
        assert stranger.get(f'/api/conversations/{cid}').status_code==404
        assert stranger.post(f'/api/conversations/{cid}/stop',headers=h).status_code==404
        assert stranger.post(f'/api/conversations/{cid}/stream',headers=h,json={'content':'denied'}).status_code==404
    assert c.get('/api/conversations/unknown').status_code==404

def test_parallel_request_conflict_and_restart_preserves_partial(fixture):
    c,h,cid,path=fixture
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO turns(id,conversation,question,answer,status,scenario) VALUES ('interrupted',?,'synthetic','saved partial','running','normal')",(cid,))
    assert c.post(f'/api/conversations/{cid}/stream',headers=h,json={'content':'conflict'}).status_code==409
    cookies=dict(c.cookies)
    with TestClient(create_app(path,delay=0)) as restarted:
        restarted.cookies.update(cookies)
        turn=restarted.get(f'/api/conversations/{cid}').json()['turns'][0]
        assert turn['answer']=='saved partial' and turn['status']=='interrupted'

def test_untrusted_host_rejected(fixture):
    c,_,_,_=fixture;assert c.get('/api/session',headers={'Host':'evil.example'}).status_code==400
