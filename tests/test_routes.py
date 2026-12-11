from io import BytesIO
import json
from threading import Event
import wave

from fastapi.testclient import TestClient
import pytest

from backend import routes
from backend.audio import AudioCancelled
from backend.main import create_app
from backend.store import insert_track
from tests.test_api import response_json
from tests.test_automation_audio import RATE, make_source, wave_tone
from tests.test_media import wait_for


@pytest.fixture
def library(tmp_path):
    app = create_app(tmp_path / "library")
    recordings = []
    for title, frequency in (("Outgoing", 400), ("Middle", 500), ("Incoming", 600)):
        file = tmp_path / f"{title}.wav"
        source = make_source(file, 0.2 * wave_tone(frequency, 12))
        track = {"id": title.lower(), "title": title, "artist": "Fixture", "duration": 12, "bpm": 120}
        with app.state.media.store.connection(write=True) as connection:
            insert_track(connection, source.fingerprint, track)
        app.state.media.register_source(track["id"], file)
        recordings.append((track, file))
    with TestClient(app) as client:
        yield client, recordings


def add_set(client, tracks):
    record = response_json(client.post("/api/sets", json={"name": "Rehearsal"}))
    path = f"/api/sets/{record['id']}"
    for track in tracks:
        record = response_json(client.post(f"{path}/entries", json={"track_id": track["id"]}))
    return path, [entry["id"] for entry in record["entries"]]


def recipe(source_cue, target_cue, handoff, duration, **changes):
    return {"version": 1, "method": "hard_cut", "source_cue": source_cue, "target_cue": target_cue,
            "handoff": handoff, "target_start": handoff, "duration": duration, **changes}


def save(client, path, left, right, automation):
    return response_json(client.put(f"{path}/automation", json={
        "source_entry_id": left, "target_entry_id": right, "recipe": automation,
    }))


def render_result(client, path, body):
    response = response_json(client.post(path, json=body))
    return wait_for(client, f"/api/route-renders/{response['id']}")


def read_frames(response, count=None):
    assert response.is_success, response.text
    with wave.open(BytesIO(response.content), "rb") as audio:
        assert audio.getframerate() == RATE
        assert audio.getnchannels() == 2
        return audio.readframes(audio.getnframes() if count is None else count)


def test_full_route_timing_and_transition_only_wav_match_the_edge_render(library):
    client, recordings = library
    tracks, files = zip(*recordings)
    originals = [file.read_bytes() for file in files]
    path, (a, b, c) = add_set(client, tracks)
    first, second = recipe(4, 2, 1, 3), recipe(8, 3, 2, 4)
    save(client, path, a, b, first)
    save(client, path, b, c, second)

    full_plan = response_json(client.post(f"{path}/route/plan", json={"mode": "full"}))
    assert full_plan["renderable"]
    assert full_plan["entry_ids"] == [a, b, c]
    assert full_plan["duration"] == 19  # lead 3 + preview 3 + middle 2 + preview 4 + tail 7
    assert [marker["handoff"] for marker in full_plan["markers"]] == [4, 10]
    assert {issue["code"] for issue in full_plan["issues"]} == {"unverified_recipe"}
    full = render_result(client, f"{path}/route/render", {"mode": "full"})
    assert full["status"] == "ready", full
    full_pcm = read_frames(client.get(full["audio_url"]))
    assert len(full_pcm) == 19 * RATE * 4

    transitions = render_result(client, f"{path}/route/render", {"mode": "transitions"})
    assert transitions["status"] == "ready", transitions
    compact_pcm = read_frames(client.get(transitions["audio_url"]))
    assert len(compact_pcm) == 7 * RATE * 4
    direct = []
    for source, target, automation in ((tracks[0], tracks[1], first), (tracks[1], tracks[2], second)):
        created = response_json(client.post("/api/automation/rehearsals", json={
            "source_id": source["id"], "target_id": target["id"], "recipe": automation,
        }))
        job = wait_for(client, f"/api/automation/rehearsals/{created['id']}")
        direct.append(read_frames(client.get(job["audio_url"])))
    assert compact_pcm == b"".join(direct)
    assert full_pcm[3 * RATE * 4:6 * RATE * 4] == direct[0]
    assert full_pcm[8 * RATE * 4:12 * RATE * 4] == direct[1]
    assert [file.read_bytes() for file in files] == originals

    cached = response_json(client.post(f"{path}/route/render", json={"mode": "full"}))
    assert cached["id"] == full["id"] and cached["status"] == "ready"
    assert "actions" not in cached


def test_branch_selection_repeated_recording_and_unprepared_conflict(library):
    client, recordings = library
    tracks = [track for track, _ in recordings]
    path, (a, b, c) = add_set(client, tracks)
    response_json(client.post(f"{path}/entries", json={"track_id": tracks[0]["id"], "detached": True}))
    graph = response_json(client.get(f"{path}/graph"))
    branch = next(node["id"] for node in graph["nodes"] if node["position"] is None)
    response_json(client.post(f"{path}/edges", json={"source_entry_id": a, "target_entry_id": branch}))
    response_json(client.post(f"{path}/edges", json={"source_entry_id": branch, "target_entry_id": c}))
    save(client, path, a, branch, recipe(4, 2, 1, 3))

    request = {"entry_ids": [a, branch, c], "mode": "full"}
    plan = response_json(client.post(f"{path}/route/plan", json=request))
    assert plan["entry_ids"] == [a, branch, c]
    assert [entry["track_id"] for entry in plan["entries"]] == ["outgoing", "outgoing", "incoming"]
    assert not plan["renderable"]
    assert {issue["code"] for issue in plan["issues"]} >= {"repeated_recording", "unprepared"}
    assert client.post(f"{path}/route/render", json=request).status_code == 409
    assert client.post(f"{path}/route/plan", json={"entry_ids": [a, branch, a]}).status_code == 422
    assert client.post(f"{path}/route/plan", json={"entry_ids": [a, c, b]}).status_code == 422


def test_requires_explicit_alternative_and_detects_overlapping_windows(library):
    client, recordings = library
    path, (a, b, c) = add_set(client, [track for track, _ in recordings])
    primary = save(client, path, a, b, recipe(4, 2, 1, 3))
    alternate = save(client, path, a, b, recipe(5, 2, 1, 3))
    last = save(client, path, b, c, recipe(4.5, 3, 2, 4))
    plan = response_json(client.post(f"{path}/route/plan", json={"mode": "full"}))
    assert plan["issues"][0]["code"] == "choose_recipe"
    assert {variant["id"] for variant in plan["edges"][0]["candidates"]} == {
        primary["variantId"], alternate["variantId"],
    }
    request = {"variant_ids": [primary["variantId"], last["variantId"]], "mode": "full"}
    chosen = response_json(client.post(f"{path}/route/plan", json=request))
    assert not chosen["renderable"]
    assert any(issue["code"] == "overlapping_edge_windows" for issue in chosen["issues"])
    compact = response_json(client.post(f"{path}/route/plan", json={**request, "mode": "transitions"}))
    assert compact["renderable"] and compact["duration"] == 7
    wrong = {**request, "variant_ids": [last["variantId"], primary["variantId"]]}
    assert client.post(f"{path}/route/plan", json=wrong).status_code == 422


def test_active_boundary_or_tail_blocks_full_mode_but_allows_isolated_previews(library):
    client, recordings = library
    path, (a, b) = add_set(client, [track for track, _ in recordings[:2]])
    save(client, path, a, b, recipe(
        4, 2, 1, 2, method="echo_out",
        target={"lanes": [{"parameter": "pitch", "points": [{"time": 0, "value": 1}]}]},
    ))
    full = response_json(client.post(f"{path}/route/plan", json={}))
    assert not full["renderable"]
    assert {issue["code"] for issue in full["issues"]} >= {"incoming_join_state", "effect_tail"}
    compact = response_json(client.post(f"{path}/route/plan", json={"mode": "transitions"}))
    assert compact["renderable"]


def test_mp3_route_download_range_and_missing_audio(library):
    client, recordings = library
    track, original = recordings[0]
    path, _ = add_set(client, [track])
    before = original.read_bytes()
    job = render_result(client, f"{path}/route/render", {"format": "mp3"})
    assert job["status"] == "ready", job
    partial = client.get(job["audio_url"] + "?download=true", headers={"Range": "bytes=0-9"})
    assert partial.status_code == 206
    assert partial.headers["content-type"] == "audio/mpeg"
    assert partial.headers["content-disposition"].endswith('rehearsal.mp3"')
    assert partial.content[:3] == b"ID3"
    assert original.read_bytes() == before
    original.unlink()
    plan = response_json(client.post(f"{path}/route/plan", json={}))
    assert not plan["renderable"]
    assert [issue["code"] for issue in plan["issues"]] == ["missing_media"]


def test_legacy_recording_without_a_duration_requests_analysis(library):
    client, recordings = library
    track, _ = recordings[0]
    path, _ = add_set(client, [track])
    older_track = {key: value for key, value in track.items() if key != "duration"}
    with client.app.state.media.store.connection(write=True) as connection:
        connection.execute("UPDATE tracks SET data = ? WHERE id = ?", (json.dumps(older_track), track["id"]))
    plan = response_json(client.post(f"{path}/route/plan", json={}))
    assert plan["entries"][0]["duration"] is None
    assert plan["duration"] is None and not plan["renderable"]
    assert [issue["code"] for issue in plan["issues"]] == ["missing_duration"]


def test_cancelling_route_render_removes_partial_output_and_allows_retry(library, monkeypatch):
    client, recordings = library
    path, _ = add_set(client, [recordings[0][0]])
    started = Event()
    decode = routes._decode_original

    def block(media, start, frames, output, cancel):
        output.write_bytes(b"partial")
        started.set()
        assert cancel.wait(5)
        raise AudioCancelled("Route cancelled.")

    monkeypatch.setattr(routes, "_decode_original", block)
    job = response_json(client.post(f"{path}/route/render", json={}))
    assert started.wait(5)
    status = f"/api/route-renders/{job['id']}"
    assert response_json(client.delete(status))["status"] == "cancelled"
    assert client.get(job["audio_url"]).status_code == 409
    monkeypatch.setattr(routes, "_decode_original", decode)
    retried = render_result(client, f"{path}/route/render", {})
    assert retried["status"] == "ready"
    assert len(read_frames(client.get(retried["audio_url"]))) == 12 * RATE * 4
