from io import BytesIO
from threading import Event
import wave

from fastapi.testclient import TestClient
import numpy as np
import pytest

from backend.main import create_app
from backend import rehearsal
from tests.audio_factory import encode_wav
from tests.test_media import upload, wait_for


def tone(hz):
    rate = 22_050
    time = np.arange(12 * rate) / rate
    return encode_wav(16_000 * np.sin(2 * np.pi * hz * time), rate)


def peak_frequency(content):
    with wave.open(BytesIO(content), "rb") as wav:
        sample_rate = wav.getframerate()
        frames = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2")
        samples = frames.reshape(-1, wav.getnchannels())[:, 0]
    samples = samples[sample_rate // 2:sample_rate * 3 // 2]
    spectrum = np.abs(np.fft.rfft(samples * np.hanning(len(samples))))
    return np.argmax(spectrum) * sample_rate / len(samples)


@pytest.fixture
def session(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        outgoing = upload(client, "A.wav", tone(440))
        incoming = upload(client, "B.wav", tone(330))
        for track in (outgoing, incoming):
            response = client.patch(f"/api/tracks/{track['id']}", json={"bpm": 120})
            assert response.is_success, response.text
        request = {
            "source_id": outgoing["id"], "target_id": incoming["id"],
            "source_cue": 6, "target_cue": 3, "overlap": 4, "method": "blend",
            "source_mode": "planned", "source_bpm": 150, "source_key_shift": 3,
            "target_mode": "original", "target_bpm": 80, "target_key_shift": 12,
        }
        yield client, request


def test_planned_pitch_and_tempo_are_independent_and_original_mode_ignores_plan(session):
    client, body = session
    response = client.post("/api/rehearsals", json=body)
    assert response.is_success, response.text
    job_id = response.json()["id"]
    ready = wait_for(client, f"/api/rehearsals/{job_id}")
    assert ready["status"] == "ready", ready
    assert ready["source"]["tempo_ratio"] == 1.25
    assert ready["source"]["cue_offset"] == pytest.approx(4.8)
    assert ready["source"]["duration"] == pytest.approx(8.8, abs=0.01)
    assert ready["target"]["duration"] == pytest.approx(9)
    assert ready["target"]["tempo_ratio"] == 1
    assert ready["target"]["key_shift"] == 0
    assert ready["target"]["source_start"] == 3
    a = client.get(ready["source"]["audio_url"])
    b = client.get(ready["target"]["audio_url"])
    assert a.is_success and b.is_success
    assert peak_frequency(a.content) == pytest.approx(440 * 2 ** (3 / 12), abs=1)
    assert peak_frequency(b.content) == pytest.approx(330, abs=1)
    assert client.post("/api/rehearsals", json=body).json() == ready
    altered = client.post("/api/rehearsals", json={**body, "source_key_shift": 2})
    assert altered.json()["id"] != job_id


def test_extreme_supported_tempo_and_pitch_still_produce_a_bounded_clip(session):
    client, body = session
    response = client.patch(f"/api/tracks/{body['source_id']}", json={"bpm": 350})
    assert response.is_success, response.text
    response = client.post("/api/rehearsals", json={**body, "source_bpm": 20, "source_key_shift": 12})
    assert response.is_success, response.text
    ready = wait_for(client, f"/api/rehearsals/{response.json()['id']}")
    assert ready["status"] == "ready", ready
    assert ready["source"]["duration"] == pytest.approx(12, abs=0.01)
    assert ready["source"]["cue_offset"] == pytest.approx(8)
    a = client.get(ready["source"]["audio_url"])
    assert peak_frequency(a.content) == pytest.approx(880, abs=2)


def test_cancelling_does_not_publish_partial_clip_and_retry_completes(session, monkeypatch):
    client, body = session
    started = Event()
    original_render = rehearsal.render_clip

    def render(source, clip, output, cancel):
        started.set()
        assert cancel.wait(5)
        raise rehearsal.AudioError("Cancelled test render.")

    monkeypatch.setattr(rehearsal, "render_clip", render)
    response = client.post("/api/rehearsals", json=body)
    assert response.is_success, response.text
    path = f"/api/rehearsals/{response.json()['id']}"
    assert started.wait(5)
    assert client.delete(path).json()["status"] == "cancelled"
    assert client.get(f"{path}/audio/a").status_code == 409
    monkeypatch.setattr(rehearsal, "render_clip", original_render)
    assert client.post("/api/rehearsals", json=body).is_success
    assert wait_for(client, path)["status"] == "ready"


def test_rehearsal_validates_cues_and_supports_same_track_hard_cut(session):
    client, body = session
    bad = client.post("/api/rehearsals", json={**body, "target_cue": 12.1})
    assert bad.status_code == 422
    response = client.post("/api/rehearsals", json={**body, "method": "hard_cut", "target_id": body["source_id"]})
    assert response.is_success, response.text
    ready = wait_for(client, f"/api/rehearsals/{response.json()['id']}")
    assert ready["status"] == "ready", ready
    assert ready["overlap"] == 0
    assert ready["source"]["duration"] == pytest.approx(ready["source"]["cue_offset"], abs=0.01)
