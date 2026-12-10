from fastapi.testclient import TestClient
from backend.main import create_app


def test_transition_undo_redo_preserves_snapshot_and_refuses_stale_state(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        a,b,*_=client.post('/api/demo').json()['tracks']
        pair={'source_id':a['id'],'target_id':b['id']}
        saved=client.post('/api/transitions',json={**pair,'status':'approved','method':'echo_out','notes':'My mix'}).json()
        assert client.post('/api/transitions/restore',json={**pair,'transition':None,'expected_updated_at':'old'}).status_code==409
        assert client.post('/api/transitions/restore',json={**pair,'transition':None,'expected_updated_at':saved['updated_at']}).json()=={'transition':None}
        assert client.get('/api/transitions').json()==[]
        restored=client.post('/api/transitions/restore',json={**pair,'transition':saved,'expected_updated_at':None}).json()['transition']
        assert restored['id']==saved['id'] and restored['notes']=='My mix' and restored['recipe']==saved['recipe']
        assert client.post('/api/transitions/restore',json={**pair,'transition':saved,'expected_updated_at':None}).status_code==409
        inventory=client.get('/api/media/inventory').json()['items']
        assert len(inventory)==4 and all(i['status']=='missing' for i in inventory)
