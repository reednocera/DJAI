import json

from fastapi.testclient import TestClient

from backend import evidence_refresh
from backend.library import _lock_worker
from backend.main import create_app
from backend.store import Store
from tests.audio_factory import make_wav
from tests.test_media import upload


def _legacy_track(store, track_id):
    with store.connection(write=True) as connection:
        (data,) = connection.execute("SELECT data FROM tracks WHERE id = ?", (track_id,)).fetchone()
        track = json.loads(data)
        track["title"] = "Manually edited title"
        track["bpm"] = 116.25
        track["analysis"].pop("musical_evidence")
        track["analysis"]["section_feedback"] = {
            "edmformer": {"sections": [{"start": 3, "end": 9, "label": "drop"}]},
        }
        connection.execute("UPDATE tracks SET data = ? WHERE id = ?", (json.dumps(track), track_id))
    return track


def _stored(store, track_id):
    with store.connection() as connection:
        (data,) = connection.execute("SELECT data FROM tracks WHERE id = ?", (track_id,)).fetchone()
        return json.loads(data)


def test_selected_refresh_preserves_manual_and_concurrent_edits_and_reuses_evidence(tmp_path, monkeypatch):
    app = create_app(tmp_path)
    store = Store(tmp_path)
    original = make_wav(bpm=120, duration=18)
    seen = []
    native_analyze = evidence_refresh.analyze_audio
    with TestClient(app) as client:
        track = upload(client, "Legacy.wav", original)
        track_id = track["id"]
        before = _legacy_track(store, track_id)
        source, _ = app.state.media.source_and_track(track_id)
        url = f"/api/tracks/{track_id}/musical-evidence/refresh"

        def read_verified_copy(path, extension, cancel):
            assert path != source.path and path.read_bytes() == original
            seen.append(path)
            analyzed = native_analyze(path, extension, cancel)
            with store.connection(write=True) as connection:
                (data,) = connection.execute("SELECT data FROM tracks WHERE id = ?", (track_id,)).fetchone()
                editing = json.loads(data)
                editing["analysis"]["user_note"] = "Edited during refresh"
                connection.execute("UPDATE tracks SET data = ? WHERE id = ?", (json.dumps(editing), track_id))
            return analyzed

        monkeypatch.setattr(evidence_refresh, "analyze_audio", read_verified_copy)
        response = client.post(url)
        assert response.is_success, response.text
        result = response.json()
        assert result["status"] == "refreshed" and result["track_id"] == track_id
        assert result["musical_evidence"]["local_windows"][0]["bpm"]["value"] > 119
        assert [(point["time"], point["provenance"]) for point in result["musical_evidence"]["opportunities"]] == [
            (3, "user_corrected"),
        ]

        after = _stored(store, track_id)
        assert after["analysis"].pop("musical_evidence")["version"] == 1
        before["analysis"]["user_note"] = "Edited during refresh"
        assert after == before
        assert client.post(url).json() == {**result, "status": "cached"}
        assert len(seen) == 1
        assert client.post(url, params={"force": True}).json()["status"] == "refreshed"
        assert len(seen) == 2
        assert all(not path.exists() for path in seen)
        assert source.path.read_bytes() == original


def test_source_changes_after_analysis_prevent_evidence_commit(tmp_path, monkeypatch):
    app = create_app(tmp_path)
    store = Store(tmp_path)
    native_analyze = evidence_refresh.analyze_audio
    with TestClient(app) as client:
        track = upload(client, "Source.wav", make_wav(duration=10))
        track_id = track["id"]
        before = _legacy_track(store, track_id)
        source, _ = app.state.media.source_and_track(track_id)
        seen = []

        def replace_recording(path, extension, cancel):
            seen.append(path)
            analyzed = native_analyze(path, extension, cancel)
            source.path.write_bytes(make_wav(tonic_midi=67, duration=10))
            return analyzed

        monkeypatch.setattr(evidence_refresh, "analyze_audio", replace_recording)
        response = client.post(f"/api/tracks/{track_id}/musical-evidence/refresh")
        assert response.status_code == 409 and "changed" in response.json()["detail"]
        assert _stored(store, track_id) == before
        assert len(seen) == 1 and not seen[0].exists()


def test_refresh_reports_missing_media_and_respects_interactive_workload_slot(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        demo = client.post("/api/demo").json()["tracks"][0]
        missing = client.post(f"/api/tracks/{demo['id']}/musical-evidence/refresh")
        assert missing.status_code == 409 and "Relink" in missing.json()["detail"]
        assert client.post("/api/tracks/unknown/musical-evidence/refresh").status_code == 404

        imported = upload(client, "Source.wav", make_wav(duration=10))
        url = f"/api/tracks/{imported['id']}/musical-evidence/refresh"
        with (tmp_path / "interactive-workload.lock").open("ab") as lock:
            _lock_worker(lock)
            assert client.post(url).json()["status"] == "cached"
            busy = client.post(url, params={"force": True})
            assert busy.status_code == 409 and "active" in busy.json()["detail"]
