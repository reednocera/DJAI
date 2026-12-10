import json

from backend.store import Store
from tests.test_api import client, demo_tracks, response_json


def test_named_set_keeps_repeated_occurrences_and_enforces_revision_and_lock(client, demo_tracks):
    first, second, *_ = demo_tracks
    record = response_json(client.post("/api/sets", json={"name": "Late set"}))
    path = f"/api/sets/{record['id']}"

    for track in (first, second, first):
        record = response_json(client.post(f"{path}/entries", json={
            "track_id": track["id"], "revision": record["revision"],
        }))
    a, b, reprise = record["entries"]
    assert a["track_id"] == reprise["track_id"] == first["id"]
    assert a["id"] != reprise["id"]
    assert client.patch(path, json={"entry_ids": [a["id"], a["id"], b["id"]]}).status_code == 422
    record = response_json(client.patch(path, json={
        "entry_ids": [reprise["id"], a["id"], b["id"]], "revision": record["revision"], "locked": True,
    }))
    assert record["entries"][0]["id"] == reprise["id"]
    assert client.patch(path, json={"locked": False, "revision": 0}).status_code == 409
    assert client.delete(f"{path}/entries/{a['id']}").status_code == 409
    assert client.post(f"{path}/entries", json={"track_id": first["id"]}).status_code == 409

    record = response_json(client.patch(path, json={"locked": False, "revision": record["revision"]}))
    record = response_json(client.delete(f"{path}/entries/{a['id']}?revision={record['revision']}"))
    assert [entry["id"] for entry in record["entries"]] == [reprise["id"], b["id"]]
    record = response_json(client.post(f"{path}/entries", json={
        "track_id": first["id"], "entry_id": a["id"], "revision": record["revision"],
    }))
    assert record["entries"][-1]["id"] == a["id"]
    assert [entry["position"] for entry in record["entries"]] == [0, 1, 2]
    assert response_json(client.get("/api/sets")) == [record]


def test_cues_support_hot_memory_and_loop_with_checked_times(client, demo_tracks):
    track = demo_tracks[0]
    path = f"/api/tracks/{track['id']}/cues"
    for index in range(8):
        cue = response_json(client.post(path, json={"name": f"Hot {index + 1}", "time": index}))
        assert cue["kind"] == "hot"
    assert client.post(path, json={"name": "Ninth", "time": 10}).status_code == 409
    memory = response_json(client.post(path, json={"name": "Play in", "time": 13.125, "kind": "memory"}))
    assert client.patch(f"{path}/{memory['id']}", json={"kind": "hot"}).status_code == 409
    assert client.post(path, json={"name": "End", "time": track["duration"]}).status_code == 422
    assert client.post(path, json={"name": "Backwards", "time": 12, "kind": "loop", "end_time": 11}).status_code == 422
    loop = response_json(client.post(path, json={
        "name": "Percussion", "time": 11.125, "kind": "loop", "end_time": 19.25, "color": "#fc1717",
    }))
    assert loop["end_time"] == 19.25
    assert loop["color"] == "#FC1717"
    assert response_json(client.get(path))[-2:] == [loop, memory]
    assert response_json(client.patch(f"{path}/{loop['id']}", json={"kind": "memory"}))["end_time"] is None
    assert client.delete(f"{path}/{loop['id']}").status_code == 204


def test_variant_status_is_explicit_and_alternatives_leave_legacy_pair_unchanged(client, demo_tracks):
    source, target, *_ = demo_tracks
    pair = {"source_id": source["id"], "target_id": target["id"]}
    original = response_json(client.post("/api/transitions", json={**pair, "status": "approved"}))
    record = response_json(client.post("/api/sets", json={"name": "Warehouse"}))
    path = f"/api/sets/{record['id']}"
    for track in (source, target):
        record = response_json(client.post(f"{path}/entries", json={"track_id": track["id"]}))
    first_entry, second_entry = [entry["id"] for entry in record["entries"]]
    data = {**pair, "set_id": record["id"], "source_entry_id": first_entry, "target_entry_id": second_entry,
            "legacy_transition_id": original["id"]}
    variant_path = "/api/transition-variants"
    assert client.post(variant_path, json={**data, "status": "tested_by_ear"}).status_code == 422
    assert client.post(variant_path, json={**data, "target_entry_id": first_entry}).status_code == 422
    first = response_json(client.post(variant_path, json={**data, "proposal": {"method": "blend"}}))
    second = response_json(client.post(variant_path, json={**data, "proposal": {"method": "hard_cut"}}))
    assert first["status"] == second["status"] == "draft"
    assert first["verification_updated_at"] is None
    checked = response_json(client.patch(f"{variant_path}/{first['id']}", json={
        "status": "tested_by_ear", "notes": "Checked both cue regions.",
    }))
    assert checked["verification_updated_at"]
    assert checked["status"] == "tested_by_ear"
    assert response_json(client.get(variant_path, params={"set_id": record["id"]})) == [checked, second]
    assert response_json(client.get("/api/transitions")) == [original]

    response_json(client.delete(f"{path}/entries/{second_entry}"))
    assert response_json(client.get(variant_path, params={"target_entry_id": second_entry})) == [checked, second]


def test_hot_cue_slots_remain_stable_when_adding_or_editing_earlier_cues(client, demo_tracks, tmp_path):
    track = demo_tracks[0]
    path = f"/api/tracks/{track['id']}/cues"
    original = response_json(client.post(path, json={"name": "Original", "time": 30}))
    assert original["slot"] == 0
    with Store(tmp_path).connection(write=True) as connection:
        legacy = {field: value for field, value in original.items() if field != "slot"}
        connection.execute("UPDATE track_cues SET data = ? WHERE id = ?", (json.dumps(legacy), original["id"]))

    assert response_json(client.get(path))[0]["slot"] == 0
    earlier = response_json(client.post(path, json={"name": "Earlier", "time": 12}))
    assert earlier["slot"] == 1
    assert [(cue["id"], cue["slot"]) for cue in response_json(client.get(path))] == [
        (earlier["id"], 1), (original["id"], 0),
    ]
    assert client.patch(f"{path}/{earlier['id']}", json={"slot": 0}).status_code == 409
    moved = response_json(client.patch(f"{path}/{earlier['id']}", json={"time": 10, "slot": 7}))
    assert moved["slot"] == 7
    assert response_json(client.patch(f"{path}/{earlier['id']}", json={"time": 8}))["slot"] == 7
    assert client.post(path, json={"name": "Invalid", "time": 4, "slot": 8}).status_code == 422
    assert client.post(path, json={"name": "Memory", "time": 4, "kind": "memory", "slot": 2}).status_code == 422
    assert client.delete(f"{path}/{original['id']}").status_code == 204
    assert response_json(client.post(path, json={"name": "Replacement", "time": 40}))["slot"] == 0
