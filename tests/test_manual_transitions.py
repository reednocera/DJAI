from fastapi.testclient import TestClient
from backend.main import create_app


def test_manual_preview_and_saved_pair_preserve_notes_and_identity(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        a, b, *_ = client.post('/api/demo').json()['tracks']
        pair = {'source_id': a['id'], 'target_id': b['id'], 'method': 'hard_cut'}
        preview = client.post('/api/transitions/preview', json=pair)
        assert preview.status_code == 200
        assert preview.json()['method'] == 'hard_cut'
        assert client.get('/api/transitions').json() == []
        saved = client.post('/api/transitions', json={**pair, 'status': 'approved', 'notes': 'Exit after chorus 2; cut on kick.'}).json()
        refreshed = client.post('/api/transitions', json={**pair, 'status': 'approved'}).json()
        assert refreshed['id'] == saved['id']
        assert refreshed['created_at'] == saved['created_at']
        assert refreshed['notes'] == saved['notes']
        edge, = client.get('/api/graph').json()['edges']
        assert edge['notes'] == saved['notes']
    with TestClient(create_app(tmp_path)) as client:
        edge, = client.get('/api/transitions').json()
        assert edge['notes'] == saved['notes']
        assert client.post('/api/transitions/preview', json={**pair, 'target_id': a['id']}).status_code == 422
        assert client.post('/api/transitions', json={**pair, 'status': 'approved', 'notes': 'x'*4001}).status_code == 422
