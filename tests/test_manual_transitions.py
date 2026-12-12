from fastapi.testclient import TestClient
from backend.main import create_app


def test_manual_preview_and_saved_pair_preserve_notes_and_identity(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        a, b, *_ = client.post('/api/demo').json()['tracks']
        pair = {'source_id': a['id'], 'target_id': b['id'], 'method': 'hard_cut'}
        preview = client.post('/api/transitions/preview', json=pair)
        assert preview.status_code == 200
        assert preview.json()['method'] == 'hard_cut'
        assert preview.json()['overlap'] == 0
        for side, track in (('source', a), ('target', b)):
            cue = preview.json()[f'{side}_cue']
            assert 0 <= cue['time'] < track['duration']
            assert cue['evidence'] == 'timeline_estimate'
        assert client.get('/api/transitions').json() == []
        saved = client.post('/api/transitions', json={**pair, 'status': 'approved', 'notes': 'Exit after chorus 2; cut on kick.'}).json()
        refreshed = client.post('/api/transitions', json={**pair, 'status': 'approved'}).json()
        assert refreshed['id'] == saved['id']
        assert refreshed['created_at'] == saved['created_at']
        assert refreshed['notes'] == saved['notes']
        edge, = client.get('/api/graph').json()['edges']
        assert edge['notes'] == saved['notes']
        assert edge['source_cue'] == preview.json()['source_cue']
        assert edge['target_cue'] == preview.json()['target_cue']
    with TestClient(create_app(tmp_path)) as client:
        edge, = client.get('/api/transitions').json()
        assert edge['notes'] == saved['notes']
        assert client.post('/api/transitions/preview', json={**pair, 'target_id': a['id']}).status_code == 422
        assert client.post('/api/transitions', json={**pair, 'status': 'approved', 'notes': 'x'*4001}).status_code == 422


def test_popularity_is_optional_persistent_and_can_be_cleared(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        track = client.post('/api/demo').json()['tracks'][0]
        path = f"/api/tracks/{track['id']}"
        assert track.get('popularity') is None
        assert client.patch(path, json={'popularity': 101}).status_code == 422
        assert client.patch(path, json={'popularity': 0}).json()['popularity'] == 0
        assert client.patch(path, json={'title': track['title']}).json()['popularity'] == 0
    with TestClient(create_app(tmp_path)) as client:
        track = next(item for item in client.get('/api/tracks').json() if item['id'] == track['id'])
        assert track['popularity'] == 0
        assert client.patch(path, json={'popularity': None}).json()['popularity'] is None
