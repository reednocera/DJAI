import re

import pytest
from fastapi.testclient import TestClient

from backend.main import create_app
from tests.audio_factory import encode_wav, make_wav


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(tmp_path)) as test_client:
        yield test_client


def response_json(response):
    assert response.is_success, response.text
    return response.json()


@pytest.fixture
def demo_tracks(client):
    data = response_json(client.post("/api/demo"))
    assert data["errors"] == []
    assert len(data["tracks"]) >= 4
    return data["tracks"]


def save_transition(client, source, target, status="approved"):
    return response_json(
        client.post(
            "/api/transitions",
            json={"source_id": source["id"], "target_id": target["id"], "status": status},
        )
    )


def test_import_analyzes_actual_wav_and_rejects_invalid_files(client):
    result = response_json(
        client.post(
            "/api/import",
            files=[
                ("files", ("Pulse Edit.wav", make_wav(), "audio/wav")),
                ("files", ("corrupt.wav", b"not a waveform", "audio/wav")),
                ("files", ("notes.txt", b"plain text", "text/plain")),
            ],
        )
    )

    assert {error["filename"] for error in result["errors"]} == {"corrupt.wav", "notes.txt"}
    track, = result["tracks"]
    assert track["bpm"] == pytest.approx(120, abs=3)
    assert track["key"] == "C major"
    analysis = track["analysis"]
    segments = analysis["segments"]
    assert len(segments) > 1
    assert segments[0]["start"] == pytest.approx(0)
    assert segments[-1]["end"] == pytest.approx(18, abs=0.1)
    assert all(segment["start"] < segment["end"] for segment in segments)
    assert all(first["end"] == second["start"] for first, second in zip(segments, segments[1:]))
    assert any(segment["label"] == "Low energy" for segment in segments)
    assert any(bar > 0 for bar in analysis["waveform"])
    assert all(0 <= bar <= 1 for bar in analysis["waveform"])
    assert [item["id"] for item in response_json(client.get("/api/tracks"))] == [track["id"]]


def test_import_preserves_distinct_audio_with_the_same_filename(client):
    result = response_json(
        client.post(
            "/api/import",
            files=[
                ("files", ("Club Mix.wav", make_wav(tonic_midi=60), "audio/wav")),
                ("files", ("Club Mix.wav", make_wav(tonic_midi=62), "audio/wav")),
            ],
        )
    )

    assert result["errors"] == []
    first, second = result["tracks"]
    assert first["id"] != second["id"]
    assert {first["key"], second["key"]} == {"C major", "D major"}
    assert {track["id"] for track in response_json(client.get("/api/tracks"))} == {
        first["id"], second["id"]
    }


def test_reimporting_the_same_audio_keeps_existing_track(client):
    audio = make_wav()
    result = response_json(client.post("/api/import", files={"files": ("Original.wav", audio, "audio/wav")}))
    assert result["errors"] == []
    original, = result["tracks"]
    response_json(client.patch(f"/api/tracks/{original['id']}", json={"title": "My edit"}))

    result = response_json(client.post("/api/import", files={"files": ("Another name.wav", audio, "audio/wav")}))
    assert result["errors"] == []
    reimported, = result["tracks"]
    assert reimported["id"] == original["id"]
    assert reimported["title"] == "My edit"
    assert len(response_json(client.get("/api/tracks"))) == 1


def test_import_silence_marks_tempo_and_key_as_unknown(client):
    audio = encode_wav([0] * 22050, 22050)
    result = response_json(client.post("/api/import", files={"files": ("Silence.wav", audio, "audio/wav")}))
    assert result["errors"] == []
    track, = result["tracks"]
    assert track["duration"] == 1
    assert track["bpm"] is None
    assert track["key"] is None
    assert not any(track["analysis"]["waveform"])


@pytest.mark.parametrize(
    "changes",
    [
        {"bpm": 19},
        {"performance_bpm": 351},
        {"bpm": "NaN"},
        {"key_shift": 13},
        {"key_shift": -13},
    ],
)
def test_reject_invalid_track_settings(client, demo_tracks, changes):
    source = demo_tracks[0]
    response = client.patch(f"/api/tracks/{source['id']}", json=changes)
    assert response.status_code == 422
    stored = next(item for item in response_json(client.get("/api/tracks")) if item["id"] == source["id"])
    assert all(stored[field] == source[field] for field in changes)


def test_reject_nonfinite_number_in_request_body(client, demo_tracks):
    source = demo_tracks[0]
    response = client.patch(
        f"/api/tracks/{source['id']}",
        content='{"bpm":NaN}',
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code in {400, 422}


def test_cannot_save_a_self_transition(client, demo_tracks):
    source = demo_tracks[0]
    response = client.post(
        "/api/transitions",
        json={"source_id": source["id"], "target_id": source["id"], "status": "approved"},
    )

    assert response.status_code in {400, 422}
    assert response_json(client.get("/api/transitions")) == []


def test_recommendation_scores_incompatible_pair(client, demo_tracks):
    source, target, *_ = demo_tracks
    for track, key in ((source, "C major"), (target, "Gb major")):
        response_json(client.patch(f"/api/tracks/{track['id']}", json={"key": key, "key_shift": 0}))

    recommendations = response_json(client.get(f"/api/recommendations/{source['id']}"))
    assert {item["target_id"] for item in recommendations} == {
        track["id"] for track in demo_tracks if track["id"] != source["id"]
    }
    scores = [item["score"] for item in recommendations]
    assert scores == sorted(scores, reverse=True)
    incompatible = next(item for item in recommendations if item["target_id"] == target["id"])
    breakdown = incompatible["breakdown"]
    assert {criterion: details["max"] for criterion, details in breakdown.items()} == {
        "harmony": 20,
        "tempo": 15,
        "phrasing": 20,
        "energy": 15,
        "vocals": 10,
        "genre": 10,
        "execution": 10,
    }
    assert breakdown["harmony"]["score"] < breakdown["harmony"]["max"]
    assert incompatible["score"] == pytest.approx(
        sum(details["score"] for details in breakdown.values()), abs=0.2
    )
    assert all(isinstance(step, str) and step for step in incompatible["recipe"])
    assert len(re.findall(r"\b\d{2}:\d{2}\.\d{2}\b", " ".join(incompatible["recipe"]))) >= 2
    assert incompatible["method"] in {"blend", "echo_out", "hard_cut", "loop_transition"}


def test_saved_branches_persist_and_flag_conflicting_settings(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        first, middle, third, fourth, *_ = response_json(client.post("/api/demo"))["tracks"]
        incoming = save_transition(client, first, middle)
        response_json(
            client.patch(f"/api/tracks/{middle['id']}", json={"performance_bpm": 139, "key_shift": 2})
        )
        outgoing = save_transition(client, middle, third)
        branch = save_transition(client, middle, fourth)
        rejected = save_transition(client, first, fourth, status="rejected")

    with TestClient(create_app(tmp_path)) as client:
        graph = response_json(client.get("/api/graph"))
        assert {node["id"] for node in graph["nodes"]} == {
            track["id"] for track in (first, middle, third, fourth)
        }
        assert {edge["id"] for edge in graph["edges"]} == {incoming["id"], outgoing["id"], branch["id"]}
        assert any(
            warning["track_id"] == middle["id"] and "between saved incoming and outgoing" in warning["message"]
            for warning in graph["warnings"]
        )
        history = response_json(client.get("/api/transitions"))
        assert {item["id"]: item["status"] for item in history} == {
            incoming["id"]: "approved",
            outgoing["id"]: "approved",
            branch["id"]: "approved",
            rejected["id"]: "rejected",
        }


def test_native_bpm_edit_warns_that_saved_recipe_uses_an_older_bpm(client, demo_tracks):
    source, target, *_ = demo_tracks
    source_url = f"/api/tracks/{source['id']}"
    response_json(client.patch(source_url, json={"performance_bpm": 128}))
    saved = save_transition(client, source, target)
    response_json(client.patch(source_url, json={"bpm": 125}))

    stored, = response_json(client.get("/api/transitions"))
    assert stored["id"] == saved["id"]
    assert stored["source_settings"]["bpm"] == 128
    assert stored["source_native_bpm"] == source["bpm"]
    assert stored["recipe"] == saved["recipe"]
    assert any("older track BPM" in warning for warning in stored["warnings"])


def test_track_edit_and_delete_update_library_and_graph(client, demo_tracks):
    source, target, *_ = demo_tracks
    source_url = f"/api/tracks/{source['id']}"
    changes = {
        "title": "Pulse",
        "artist": "Example DJ",
        "version": "Extended Mix",
        "key": "Db major",
        "bpm": 124,
        "performance_bpm": 126,
        "key_shift": 1,
    }
    updated = response_json(client.patch(source_url, json=changes))
    assert {field: updated[field] for field in changes} == changes
    candidates = response_json(client.get(f"/api/recommendations/{source['id']}"))
    candidate = next(item for item in candidates if item["target_id"] == target["id"])
    assert candidate["source_settings"]["key"] == "D major"
    assert candidate["source_settings"]["camelot"] == "10B"
    assert candidate["source_settings"]["bpm"] == 126
    transition = save_transition(client, source, target)
    transition_url = f"/api/transitions/{transition['id']}"
    assert response_json(client.patch(transition_url, json={"status": "rejected"}))["status"] == "rejected"
    assert response_json(client.get("/api/graph"))["edges"] == []

    assert client.delete(source_url).is_success
    assert source["id"] not in {track["id"] for track in response_json(client.get("/api/tracks"))}
    assert response_json(client.get("/api/transitions")) == []
    assert client.patch(source_url, json={"title": "Missing track"}).status_code == 404
