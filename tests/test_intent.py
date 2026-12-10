import json

from backend import intent
from backend.store import Store, fetch_one
from tests.test_api import client, demo_tracks, response_json


def test_discovery_goals_diversity_and_constraints_use_library_values(client, demo_tracks):
    source, lift, same_style, release = demo_tracks
    path = "/api/discovery"
    options = {"source_id": source["id"], "allowed_methods": ["hard_cut"], "max_tempo_pct": 0}
    building = response_json(client.post(path, json={**options, "goal": "build"}))["proposals"]
    dropping = response_json(client.post(path, json={**options, "goal": "release"}))["proposals"]
    assert building[0]["target_id"] == lift["id"]
    assert dropping[0]["target_id"] == release["id"]
    assert {option["target_id"] for option in building} == {lift["id"], same_style["id"], release["id"]}
    assert all(option["method"] == "hard_cut" and option["tempo_match_pct"] is None for option in building)
    assert building[0]["breakdown"]["vocals"]["score"] is None
    assert "score" not in building[0]

    no_fit = response_json(client.post(path, json={
        **options, "target_id": lift["id"], "allowed_methods": ["blend"],
    }))
    assert no_fit["proposals"] == []
    assert no_fit["warnings"]
    within = response_json(client.post(path, json={
        **options, "target_id": lift["id"], "max_tempo_pct": 5, "max_key_shift": 1, "allowed_methods": ["blend"],
    }))["proposals"]
    proposal, = within
    assert proposal["target_settings"]["key"] == proposal["source_settings"]["key"]
    assert abs(proposal["target_settings"]["key_shift"]) == 1
    assert proposal["overlap_bpm"] == source["bpm"]
    assert proposal["tempo_match_pct"] < 5
    assert client.post(path, json={**options, "candidate_ids": ["invented"]}).status_code == 422


def test_planned_discovery_uses_next_occurrence_and_corrected_section_times(client, demo_tracks, tmp_path):
    source, other, *_ = demo_tracks
    record = response_json(client.post("/api/sets", json={"name": "Reprise"}))
    path = f"/api/sets/{record['id']}"
    for track in (source, source, other):
        record = response_json(client.post(f"{path}/entries", json={"track_id": track["id"]}))
    record = response_json(client.patch(path, json={"locked": True}))
    first, second, last = record["entries"]

    with Store(tmp_path).connection(write=True) as connection:
        track = fetch_one(connection, "SELECT data FROM tracks WHERE id = ?", (source["id"],))
        track["analysis"]["dj_sections"] = [{"start": 1, "end": 15, "label": "intro"}]
        track["analysis"]["section_feedback"] = {"songformer": {
            "sections": [{"start": 2.25, "end": 24.5, "label": "Intro"},
                         {"start": 210.125, "end": 238, "label": "Outro"}],
        }}
        connection.execute("UPDATE tracks SET data = ? WHERE id = ?", (json.dumps(track), source["id"]))

    controls = {"mode": "planned", "source_id": source["id"], "set_id": record["id"], "source_entry_id": first["id"]}
    received = response_json(client.post("/api/discovery", json=controls))
    assert 1 <= len(received["proposals"]) <= 3
    assert len({proposal["method"] for proposal in received["proposals"]}) == len(received["proposals"])
    for proposal in received["proposals"]:
        assert proposal["target_id"] == source["id"]
        assert proposal["source_entry_id"] == first["id"]
        assert proposal["target_entry_id"] == second["id"]
        assert proposal["source_cue"]["time"] == 210.125
        assert proposal["target_cue"]["time"] == 2.25
        assert proposal["target_cue"]["evidence"] == "corrected"
        assert proposal["target_cue"]["model"] == "songformer"
    assert client.post("/api/discovery", json={**controls, "target_entry_id": last["id"]}).status_code == 422
    assert response_json(client.post("/api/discovery", json={**controls, "avoid_used": True}))["proposals"] == []
    assert response_json(client.get(path)) == record
    assert response_json(client.get("/api/transition-variants")) == []


def test_local_assistant_returns_validated_control_draft_with_no_writes(client, demo_tracks, monkeypatch):
    source, target, *_ = demo_tracks
    calls = []

    def fake_ollama(path, *, data=None, timeout):
        calls.append((path, data, timeout))
        if path == "/api/tags":
            return {"models": [{"name": "qwen3:4b"}]}
        return {"message": {"content": json.dumps({
            "goal": "release", "max_tempo_pct": 2, "candidate_ids": [target["id"]],
        })}}

    monkeypatch.setattr(intent, "_ollama", fake_ollama)
    assert response_json(client.get("/api/assistant/status"))["available"]
    response = response_json(client.post("/api/assistant/interpret", json={
        "message": "Lower energy and keep tempo changes under 2 percent.",
        "context": {"source_id": source["id"], "candidate_ids": [target["id"]]},
    }))
    assert response["controls"]["source_id"] == source["id"]
    assert response["controls"]["goal"] == "release"
    assert response["controls"]["max_tempo_pct"] == 2
    assert response["changed_fields"] == ["goal", "max_tempo_pct"]
    assert "Release energy" in response["explanation"]
    _, payload, timeout = calls[-1]
    assert timeout <= 30
    assert payload["model"] == "qwen3:4b" and payload["think"] is False and payload["stream"] is False
    assert payload["format"]["additionalProperties"] is False
    assert set(json.loads(payload["messages"][1]["content"])["candidates"][0]) == {"id", "title", "artist", "genre"}
    assert response_json(client.get("/api/transition-variants")) == []


def test_local_assistant_refuses_invalid_outputs_and_controls_still_work(client, demo_tracks, monkeypatch):
    source, candidate, *_ = demo_tracks
    request = {"message": "Draft settings", "context": {
        "source_id": source["id"], "candidate_ids": [candidate["id"]],
    }}
    for invalid in ({"goal": "fake"}, {"max_tempo_pct": -1}, {"max_key_shift": 13}, {"candidate_ids": ["unknown"]},
                    {"allowed_methods": ["hard_cut", "hard_cut"]}, {"execute": True}):
        monkeypatch.setattr(intent, "_ollama", lambda *args, **kwargs: {
            "message": {"content": json.dumps(invalid)},
        })
        assert client.post("/api/assistant/interpret", json=request).status_code == 502

    def offline(*args, **kwargs):
        raise TimeoutError

    monkeypatch.setattr(intent, "_ollama", offline)
    assert response_json(client.get("/api/assistant/status"))["available"] is False
    assert client.post("/api/assistant/interpret", json=request).status_code == 504
    assert response_json(client.post("/api/discovery", json=request["context"]))["proposals"]


def test_discover_set_context_keeps_library_pool_and_can_filter_used_tracks(client, demo_tracks):
    source, used, *available = demo_tracks
    record = response_json(client.post("/api/sets", json={"name": "Context"}))
    for track in (source, used):
        response_json(client.post(f"/api/sets/{record['id']}/entries", json={"track_id": track["id"]}))
    controls = {"source_id": source["id"], "set_id": record["id"], "allowed_methods": ["hard_cut"]}
    all_candidates = response_json(client.post("/api/discovery", json=controls))["proposals"]
    assert {item["target_id"] for item in all_candidates} == {used["id"], *(track["id"] for track in available)}
    unused_candidates = response_json(client.post("/api/discovery", json={**controls, "avoid_used": True}))["proposals"]
    assert {item["target_id"] for item in unused_candidates} == {track["id"] for track in available}


def test_legacy_recommendations_award_no_credit_for_unknown_factors(client, demo_tracks):
    source, target, *_ = demo_tracks
    response_json(client.patch(f"/api/tracks/{target['id']}", json={"genre": "", "bpm": None, "key": None}))
    pair = response_json(client.post("/api/transitions/preview", json={
        "source_id": source["id"], "target_id": target["id"], "method": "hard_cut",
    }))
    for unknown in ("vocals", "genre", "harmony", "tempo", "phrasing"):
        assert pair["breakdown"][unknown]["known"] is False
        assert pair["breakdown"][unknown]["score"] == 0
    assert pair["score"] == sum(factor["score"] for factor in pair["breakdown"].values())


def test_explicit_proposal_approval_saves_selected_cues_and_rebuilds_recipe(client, demo_tracks):
    source, target, *_ = demo_tracks
    pair = {"source_id": source["id"], "target_id": target["id"]}
    proposal, = response_json(client.post("/api/discovery", json={
        **pair, "allowed_methods": ["blend"],
    }))["proposals"]
    proposal["source_cue"] = {"time": 170.125, "evidence": "manual"}
    proposal["target_cue"] = {"time": 8.5, "evidence": "manual"}
    proposal["recipe"] = ["Client-provided stale recipe"]
    approval = {"status": "approved", "proposal": proposal, **pair}
    saved = response_json(client.post("/api/transitions", json=approval))
    assert saved["status"] == "approved"
    assert saved["source_cue"]["time"] == 170.125
    assert saved["target_cue"]["time"] == 8.5
    assert saved["target_settings"]["key_shift"] == proposal["target_settings"]["key_shift"]
    assert "02:50.125" in saved["recipe"][1] and "00:08.500" in saved["recipe"][1]
    assert "Client-provided stale recipe" not in saved["recipe"]
    assert response_json(client.get("/api/transitions"))[0]["warnings"] == saved["warnings"]

    rejected = response_json(client.post("/api/transitions", json={**pair, "status": "rejected"}))
    assert rejected["status"] == "rejected"
    assert rejected["proposal"] == saved["proposal"]
    assert rejected["recipe"] == saved["recipe"]

    proposal["target_cue"]["time"] = target["duration"]
    assert client.post("/api/transitions", json=approval).status_code == 422
    unchanged = response_json(client.get("/api/transitions"))[0]
    assert unchanged["target_cue"]["time"] == 8.5
    assert unchanged["status"] == "rejected"

    proposal["target_cue"]["time"] = 8.5
    proposal["extra"] = {"invalid": float("nan")}
    assert client.post("/api/transitions", content=json.dumps(approval),
                       headers={"Content-Type": "application/json"}).status_code == 422
    assert response_json(client.get("/api/transitions"))[0] == unchanged
