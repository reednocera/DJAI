from tests.test_api import client, demo_tracks, response_json


def discover(client, **controls):
    return response_json(client.post("/api/discovery", json=controls))


def test_previous_ranks_predecessors_in_playback_direction_with_intent(client, demo_tracks):
    focus, high_energy, _, low_energy = demo_tracks
    controls = {"direction": "previous", "source_id": focus["id"], "allowed_methods": ["hard_cut"],
                "candidate_ids": [high_energy["id"], low_energy["id"]]}
    build = discover(client, **controls, goal="build")["proposals"]
    release = discover(client, **controls, goal="release")["proposals"]
    assert all(item["target_id"] == focus["id"] for item in (*build, *release))
    assert build[0]["source_id"] == low_energy["id"]
    assert release[0]["source_id"] == high_energy["id"]
    assert build[0]["breakdown"]["vocals"]["score"] is None
    assert discover(client, **{**controls, "candidate_ids": []})["proposals"] == []
    assert response_json(client.get("/api/transition-variants")) == []


def test_planned_previous_uses_exact_repeated_occurrence_without_changing_locked_route(client, demo_tracks):
    first, second, *_ = demo_tracks
    record = response_json(client.post("/api/sets", json={"name": "Repeat in reverse"}))
    route = f"/api/sets/{record['id']}"
    for track in (first, second, first, first):
        record = response_json(client.post(f"{route}/entries", json={"track_id": track["id"]}))
    record = response_json(client.patch(route, json={"locked": True}))
    start, second_entry, third, selected = record["entries"]
    controls = {"direction": "previous", "mode": "planned", "set_id": record["id"],
                "source_id": first["id"], "source_entry_id": selected["id"], "allowed_methods": ["hard_cut"]}
    result = discover(client, **controls)
    item, = result["proposals"]
    assert item["source_id"] == item["target_id"] == first["id"]
    assert item["source_entry_id"] == third["id"]
    assert item["target_entry_id"] == selected["id"]
    assert discover(client, **{**controls, "source_entry_id": start["id"]})["proposals"] == []
    assert client.post("/api/discovery", json={**controls, "source_entry_id": None}).status_code == 422
    assert response_json(client.get(route)) == record

    response_json(client.patch(route, json={"locked": False}))
    response_json(client.delete(f"{route}/entries/{third['id']}"))
    after_removal, = discover(client, **controls)["proposals"]
    assert after_removal["source_entry_id"] == second_entry["id"]


def test_bridge_connects_both_legs_with_shared_middle_settings_and_constraints(client, demo_tracks):
    source, middle, target, release = demo_tracks
    controls = {"direction": "bridge", "source_id": source["id"], "target_id": target["id"],
                "candidate_ids": [middle["id"]], "allowed_methods": ["hard_cut"]}
    result = discover(client, **controls)
    match, = result["bridges"]
    assert result["proposals"] == []
    assert match["track_id"] == middle["id"]
    first, second = match["incoming"], match["outgoing"]
    assert (first["source_id"], first["target_id"]) == (source["id"], middle["id"])
    assert (second["source_id"], second["target_id"]) == (middle["id"], target["id"])
    assert first["target_settings"] == second["source_settings"]
    assert first["target_cue"]["time"] < second["source_cue"]["time"]
    assert first["method"] == second["method"] == "hard_cut"
    empty = discover(client, **{**controls, "candidate_ids": [source["id"], target["id"]]})
    assert empty["bridges"] == []
    assert empty["warnings"]
    limited = discover(client, **{**controls, "candidate_ids": [release["id"]], "allowed_methods": ["blend"],
                                  "max_tempo_pct": 0})
    assert limited["bridges"] == []
    assert client.post("/api/discovery", json={**controls, "target_id": None}).status_code == 422
    assert response_json(client.get("/api/transitions")) == []
    assert response_json(client.get("/api/transition-variants")) == []
