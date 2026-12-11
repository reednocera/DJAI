from fastapi.testclient import TestClient

from backend.main import create_app
from tests.test_api import client, demo_tracks, response_json


def _add(client, path, track, **options):
    return response_json(client.post(f"{path}/entries", json={"track_id": track["id"], **options}))


def _connect(client, path, source, target, **options):
    return client.post(f"{path}/edges", json={
        "source_entry_id": source, "target_entry_id": target, **options,
    })


def test_branch_graph_persists_without_replacing_ordered_set_or_recordings(tmp_path):
    with TestClient(create_app(tmp_path)) as first_client:
        track, second, *_ = response_json(first_client.post("/api/demo"))["tracks"]
        record = response_json(first_client.post("/api/sets", json={"name": "Branches"}))
        path = f"/api/sets/{record['id']}"
        _add(first_client, path, track)
        record = _add(first_client, path, second)
        source, target = [entry["id"] for entry in record["entries"]]
        record = _add(first_client, path, track, detached=True)
        graph = response_json(first_client.get(f"{path}/graph"))
        a, b, branch = graph["nodes"]
        assert [entry["id"] for entry in record["entries"]] == [source, target]
        assert [node["position"] for node in graph["nodes"]] == [0, 1, None]
        assert [node["track_id"] for node in (a, b, branch)] == [track["id"], second["id"], track["id"]]
        assert len({node["id"] for node in graph["nodes"]}) == 3
        implicit, = graph["edges"]
        assert implicit["implicit"] and implicit["variants"] == []

        graph = response_json(_connect(first_client, path, source, branch["id"], revision=record["revision"]))
        assert response_json(_connect(first_client, path, source, branch["id"], revision=record["revision"])) == graph
        graph = response_json(_connect(first_client, path, branch["id"], target, revision=graph["revision"]))
        assert graph["edges"][0] == implicit
        assert all(not edge["implicit"] and not edge["variants"] for edge in graph["edges"][1:])

    with TestClient(create_app(tmp_path)) as restarted:
        assert response_json(restarted.get(f"{path}/graph")) == graph
        edge = graph["edges"][1]
        updated = response_json(restarted.delete(f"{path}/edges/{edge['id']}?revision={graph['revision']}"))
        assert updated["nodes"] == graph["nodes"]
        assert updated["edges"] == [implicit, graph["edges"][2]]
        assert track["id"] in {recording["id"] for recording in response_json(restarted.get("/api/tracks"))}


def test_graph_applies_only_exact_occurrence_recipes_and_preserves_archived_recipes(client, demo_tracks):
    first, second, *_ = demo_tracks
    pair = {"source_id": first["id"], "target_id": second["id"]}
    legacy = response_json(client.post("/api/transitions", json={**pair, "status": "approved"}))
    record = response_json(client.post("/api/sets", json={"name": "Recipe context"}))
    path = f"/api/sets/{record['id']}"
    for track in (first, second, first, second):
        record = _add(client, path, track)
    a, b, c, d = [entry["id"] for entry in record["entries"]]
    variants = "/api/transition-variants"
    recipe = response_json(client.post(variants, json={
        **pair, "set_id": record["id"], "source_entry_id": a, "target_entry_id": b,
        "legacy_transition_id": legacy["id"], "proposal": {"method": "blend"},
    }))
    graph = response_json(client.get(f"{path}/graph"))
    assert [(edge["source_entry_id"], edge["target_entry_id"], edge["variants"]) for edge in graph["edges"]] == [
        (a, b, [recipe]), (b, c, []), (c, d, []),
    ]
    graph = response_json(_connect(client, path, a, b))
    edge_id = graph["edges"][0]["id"]
    assert client.delete(f"{path}/edges/{edge_id}").status_code == 409
    response_json(client.delete(f"{path}/entries/{a}"))
    assert a not in [node["id"] for node in response_json(client.get(f"{path}/graph"))["nodes"]]
    assert response_json(client.get(variants, params={"set_id": record["id"]})) == [recipe]
    _add(client, path, first, detached=True, entry_id=a)
    assert any(edge["id"] == edge_id and edge["variants"] == [recipe]
               for edge in response_json(client.get(f"{path}/graph"))["edges"])
    assert response_json(client.get("/api/transitions")) == [legacy]


def test_graph_rejects_stale_locked_cross_set_self_and_cyclic_edits(client, demo_tracks):
    first, second, *_ = demo_tracks
    record = response_json(client.post("/api/sets", json={"name": "Locked route"}))
    path = f"/api/sets/{record['id']}"
    _add(client, path, first)
    record = _add(client, path, second)
    a, b = [entry["id"] for entry in record["entries"]]
    other = response_json(client.post("/api/sets", json={"name": "Unrelated"}))
    other = _add(client, f"/api/sets/{other['id']}", second)
    outside = other["entries"][0]["id"]
    assert _connect(client, path, a, a).status_code == 422
    assert _connect(client, path, a, outside).status_code == 422
    assert _connect(client, path, a, b, revision=0).status_code == 409
    assert _connect(client, path, b, a).status_code == 409
    assert client.post("/api/transition-variants", json={
        "set_id": record["id"], "source_id": second["id"], "target_id": first["id"],
        "source_entry_id": b, "target_entry_id": a, "proposal": {"method": "blend"},
    }).status_code == 409
    original = response_json(_connect(client, path, a, b))
    assert client.patch(path, json={"entry_ids": [b, a]}).status_code == 409
    response_json(client.patch(path, json={"locked": True}))
    assert client.delete(f"{path}/edges/{original['edges'][0]['id']}").status_code == 409
    assert client.post(f"{path}/entries", json={"track_id": first["id"], "detached": True}).status_code == 409
