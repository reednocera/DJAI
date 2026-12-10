import json
from fastapi.testclient import TestClient
from backend.main import create_app
from backend.store import Store


def test_refresh_keeps_manual_method_and_unknown_user_fields(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        a,b,*_=client.post('/api/demo').json()['tracks']
        pair={'source_id':a['id'],'target_id':b['id'],'status':'approved'}
        original=client.post('/api/transitions',json={**pair,'method':'hard_cut','notes':'my set'}).json()
        original['custom_performance_data']={'cue':'user value'}
        with Store(tmp_path).connection(write=True) as db:
            db.execute('UPDATE transitions SET data=? WHERE id=?',(json.dumps(original),original['id']))
        result=client.post('/api/transitions',json=pair).json()
        assert result['method']=='hard_cut'
        assert result['notes']=='my set'
        assert result['custom_performance_data']==original['custom_performance_data']
