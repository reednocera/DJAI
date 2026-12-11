import io
import json
import time
import wave

import pytest

from backend.store import Store
from tests.audio_factory import make_wav
from tests.test_api import client, demo_tracks, response_json


def add_set(client, *recordings):
    record = response_json(client.post("/api/sets", json={"name": "Draft evidence"}))
    path = f"/api/sets/{record['id']}"
    for recording in recordings:
        record = response_json(client.post(f"{path}/entries", json={"track_id": recording["id"]}))
    return path, [entry["id"] for entry in record["entries"]]


def mark(client, recording, name, position, **fields):
    return response_json(client.post(f"/api/tracks/{recording['id']}/cues", json={
        "name": name, "time": position, "kind": "memory", **fields,
    }))


def request_pair(source, target, **fields):
    return {"source_entry_id": source, "target_entry_id": target, **fields}


def test_saved_phrase_and_entry_cues_are_exact_and_draft_does_not_mutate(client, demo_tracks):
    outgoing, incoming, *_ = demo_tracks
    path, (source, target, repeated) = add_set(client, outgoing, incoming, outgoing)
    mark(client, outgoing, "End of phrase", 32.125)
    mark(client, incoming, "Entry · first downbeat", 1.625)
    before = {
        route: response_json(client.get(route))
        for route in (f"{path}/graph", "/api/tracks", "/api/transitions", "/api/transition-variants")
    }

    result = response_json(client.post(f"{path}/automation/draft", json=request_pair(
        source, target, phrase="End of phrase", target_bpm=134, ramp_bars=8,
    )))
    recipe = result["recipe"]
    assert recipe["source_cue"] == 32.125
    assert recipe["target_cue"] == 1.625
    assert recipe["target_start"] == recipe["handoff"]
    ratio = 134 / outgoing["bpm"]
    assert recipe["handoff"] == pytest.approx(8 * 4 * 60 / ((134 + outgoing["bpm"]) / 2))
    lane, = recipe["source"]["lanes"]
    assert lane["parameter"] == "tempo_ratio"
    assert lane["points"][-1]["value"] == pytest.approx(ratio)
    assert any("estimates" in warning for warning in result["warnings"])
    assert "End of phrase" in result["evidence"][0]
    assert "first downbeat" in result["evidence"][1]
    assert client.post(f"{path}/automation/draft", json=request_pair(
        repeated, target, source_cue=15, target_cue=1,
    )).status_code == 422

    for route, snapshot in before.items():
        assert response_json(client.get(route)) == snapshot


def test_unknown_or_ambiguous_phrase_needs_exact_manual_cue(client, demo_tracks):
    outgoing, incoming, *_ = demo_tracks
    path, (source, target) = add_set(client, outgoing, incoming)
    endpoint = f"{path}/automation/draft"
    mark(client, outgoing, "Exit marker", 24)
    mark(client, incoming, "Entry marker", 2)
    request = request_pair(source, target, phrase="Hello, tonight")
    missing = client.post(endpoint, json=request)
    assert missing.status_code == 422
    assert "exact outgoing cue" in missing.json()["detail"]

    for time_marker in (17.25, 33.33):
        mark(client, outgoing, "Hello tonight", time_marker)
    ambiguous = client.post(endpoint, json=request)
    assert ambiguous.status_code == 422
    assert "Several saved cues" in ambiguous.json()["detail"]

    exact = response_json(client.post(endpoint, json={**request, "source_cue": 33.33}))
    assert exact["recipe"]["source_cue"] == 33.33
    assert "manually" in exact["evidence"][0]


def test_draft_rejects_invalid_source_cues_and_infeasible_tempo_targets(client, demo_tracks):
    outgoing, incoming, *_ = demo_tracks
    path, (source, target) = add_set(client, outgoing, incoming)
    endpoint = f"{path}/automation/draft"
    valid = request_pair(source, target, source_cue=1, target_cue=2)
    cases = (
        ({"source_cue": outgoing["duration"] + 1}, "inside its original recording"),
        ({"target_cue": incoming["duration"]}, "inside its original recording"),
        ({"target_bpm": 130}, "both the ending BPM"),
        ({"target_bpm": 130, "ramp_bars": 8}, "seconds of audio before the outgoing cue"),
        ({"target_bpm": 350, "ramp_bars": 8}, "Choose an ending BPM"),
    )
    for override, reason in cases:
        response = client.post(endpoint, json={**valid, **override})
        assert response.status_code == 422
        assert reason in response.json()["detail"]
    assert client.post(endpoint, json={**valid, "source_cue": "1"}).status_code == 422


def test_latest_corrected_sections_supply_source_boundaries_before_estimates(client, demo_tracks, tmp_path):
    outgoing, incoming, *_ = demo_tracks
    path, (source, target) = add_set(client, outgoing, incoming)
    endpoint = f"{path}/automation/draft"
    incomplete = client.post(endpoint, json=request_pair(source, target))
    assert incomplete.status_code == 422

    with Store(tmp_path).connection(write=True) as connection:
        for recording, section in [
            (outgoing, {"label": "Chorus", "start": 28.0, "end": 37.25}),
            (incoming, {"label": "Intro", "start": 1.75, "end": 12.0}),
        ]:
            stored = json.loads(connection.execute("SELECT data FROM tracks WHERE id = ?", (recording["id"],)).fetchone()[0])
            stored["analysis"]["section_feedback"] = {"songformer": {"sections": [section], "updated_at": "2026-12-01"}}
            connection.execute("UPDATE tracks SET data = ? WHERE id = ?", (json.dumps(stored), recording["id"]))

    draft = response_json(client.post(endpoint, json=request_pair(source, target)))
    assert draft["recipe"]["source_cue"] == 37.25
    assert draft["recipe"]["target_cue"] == 1.75
    assert all("corrected section" in detail for detail in draft["evidence"])


def test_approved_source_audio_renders_the_draft_with_a_saved_loop(client):
    uploaded = response_json(client.post("/api/import", files=[
        ("files", ("Outgoing fixture.wav", make_wav(duration=16), "audio/wav")),
        ("files", ("Incoming fixture.wav", make_wav(duration=12, tonic_midi=67), "audio/wav")),
    ]))
    outgoing, incoming = uploaded["tracks"]
    path, (source, target) = add_set(client, outgoing, incoming)
    mark(client, outgoing, "Exit", 10.0)
    mark(client, outgoing, "Two second drums", 6.0, kind="loop", end_time=8.0)
    mark(client, incoming, "Entry", 1.0)
    result = response_json(client.post(f"{path}/automation/draft", json=request_pair(
        source, target, method="loop_transition",
    )))
    loop = result["recipe"]["source"]["loop"]
    assert (loop["start"], loop["end"]) == (6.0, 8.0)
    assert loop["from_time"] == result["recipe"]["target_start"]
    assert loop["to_time"] == result["recipe"]["handoff"]
    assert "Two second drums" in result["evidence"][2]

    job = response_json(client.post("/api/automation/rehearsals", json={
        "source_id": outgoing["id"], "target_id": incoming["id"], "recipe": result["recipe"],
    }))
    deadline = time.monotonic() + 15
    while job["status"] in {"pending", "rendering"} and time.monotonic() < deadline:
        time.sleep(0.04)
        job = response_json(client.get(f"/api/automation/rehearsals/{job['id']}"))
    assert job["status"] == "ready", job
    audio = client.get(job["audio_url"])
    assert audio.is_success
    with wave.open(io.BytesIO(audio.content)) as wav:
        assert wav.getnchannels() == 2
        assert wav.getnframes() / wav.getframerate() == pytest.approx(result["recipe"]["duration"], abs=0.001)
