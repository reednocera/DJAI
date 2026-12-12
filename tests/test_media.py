import hashlib
import subprocess
from time import monotonic, sleep

from fastapi.testclient import TestClient
import pytest

from backend.main import create_app
from backend.store import Store, insert_track
from desktop.runtime import SessionMiddleware
from tests.audio_factory import make_wav


def wait_for(client, path, state_field="status"):
    deadline = monotonic() + 10
    while monotonic() < deadline:
        response = client.get(path)
        assert response.is_success, response.text
        data = response.json()
        if data[state_field] not in ("pending", "rendering"):
            return data
        sleep(0.03)
    pytest.fail(f"Timed out waiting for {path}")


def upload(client, name, audio):
    response = client.post("/api/import", files={"files": (name, audio, "application/octet-stream")})
    assert response.is_success, response.text
    result = response.json()
    assert result["errors"] == []
    track, = result["tracks"]
    return track


@pytest.mark.parametrize(("extension", "codec"), [("mp3", "libmp3lame"), ("flac", "flac")])
def test_preview_artwork_extracts_embedded_cover_only_on_request(tmp_path, extension, codec):
    audio = tmp_path / "Track.wav"
    audio.write_bytes(make_wav(duration=4))
    picture = tmp_path / "Cover.png"
    subprocess.run([
        "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=orange:s=640x480",
        "-frames:v", "1", "-threads:v", "1", str(picture),
    ], check=True)
    tagged = audio.with_suffix(f".{extension}")
    subprocess.run([
        "ffmpeg", "-v", "error", "-i", str(audio), "-i", str(picture),
        "-map", "0:a", "-map", "1:v", "-c:a", codec, "-c:v", "copy",
        "-disposition:v", "attached_pic", str(tagged),
    ], check=True)
    data = tmp_path / "store"
    with TestClient(create_app(data)) as client:
        track = upload(client, tagged.name, tagged.read_bytes())
        plain = upload(client, audio.name, audio.read_bytes())
        assert not list(data.glob("media-cache/*/*artwork*"))
        url = f"/api/media/{track['id']}/artwork"
        cover = client.get(url)
        assert cover.status_code == 200
        assert cover.headers["content-type"] == "image/png"
        assert cover.content.startswith(b"\x89PNG\r\n\x1a\n")
        assert int.from_bytes(cover.content[16:20], "big") == 320
        assert int.from_bytes(cover.content[20:24], "big") == 240
        assert client.get(url).content == cover.content
        assert client.get(f"/api/media/{plain['id']}/artwork").status_code == 404


def test_uploaded_audio_keeps_source_across_restart_and_supports_ranges(tmp_path):
    audio_data = make_wav(duration=4)
    with TestClient(create_app(tmp_path)) as client:
        track = upload(client, "Upload.wav", audio_data)
    desktop_app = SessionMiddleware(create_app(tmp_path), origin="http://testserver", launch_token="test-token")
    with TestClient(desktop_app) as client:
        url = f"/api/media/{track['id']}"
        assert client.get(f"{url}/audio").status_code == 403
        launch = client.get("/?session=test-token", follow_redirects=False)
        assert launch.status_code == 303
        status = client.get(f"{url}/status").json()
        assert status["available"] and status["playback_status"] == "ready"
        response = client.get(status["audio_url"], headers={"Range": "bytes=8-31"})
        assert response.status_code == 206
        assert response.content == audio_data[8:32]
        assert response.headers["content-range"] == f"bytes 8-31/{len(audio_data)}"
        assert response.headers["accept-ranges"] == "bytes"
        tail = client.get(status["audio_url"], headers={"Range": "bytes=-13"})
        assert tail.content == audio_data[-13:]
        head = client.head(status["audio_url"], headers={"Range": "bytes=13-"})
        assert head.status_code == 206
        assert int(head.headers["content-length"]) == len(audio_data) - 13
        invalid = client.get(status["audio_url"], headers={"Range": f"bytes={len(audio_data)}-"})
        assert invalid.status_code == 416
        assert invalid.headers["content-range"] == f"bytes */{len(audio_data)}"


def test_relink_folder_reuses_legacy_id_and_checks_moved_or_changed_source(tmp_path):
    data = tmp_path / "store"
    original = make_wav(duration=4)
    legacy_track = {"id": "legacy-id", "title": "Previously edited title"}
    with Store(data).connection(write=True) as connection:
        insert_track(connection, hashlib.sha256(original).hexdigest(), legacy_track)
    library = tmp_path / "Music"
    library.mkdir()
    unmatched = library / "Unmatched.wav"
    unmatched.write_bytes(make_wav(tonic_midi=65, duration=4))
    matched = library / "Original.wav"
    matched.write_bytes(original)
    with TestClient(create_app(data, allow_local_paths=True)) as client:
        status_url = f"/api/media/{legacy_track['id']}/status"
        assert client.get(status_url).json()["status"] == "missing"
        wrong = client.post("/api/media/relink", json={"path": str(unmatched), "track_id": legacy_track["id"]})
        assert wrong.status_code == 422
        response = client.post("/api/media/relink", json={"path": str(library)})
        assert response.json()["matched"] == [legacy_track["id"]]
        assert response.json()["scanned"] == 2
        assert client.get(status_url).json()["status"] == "available"
        matched.write_bytes(unmatched.read_bytes())
        changed = client.get(status_url).json()
        assert changed["status"] == "changed"
        assert client.get(changed["audio_url"]).status_code == 409
        matched.unlink()
        assert client.get(status_url).json()["status"] == "missing"
        new_path = library / "Moved original.wav"
        new_path.write_bytes(original)
        response = client.post("/api/media/relink", json={"path": str(new_path), "track_id": legacy_track["id"]})
        assert response.json()["matched"] == [legacy_track["id"]]
        assert client.get(f"/api/media/{legacy_track['id']}/audio").content == original
    with Store(data).connection() as connection:
        row = connection.execute("SELECT id, data FROM tracks").fetchone()
    assert row[0] == legacy_track["id"] and legacy_track["title"] in row[1]


def test_transcoded_source_and_waveform_are_seekable_and_bounded(tmp_path):
    original = tmp_path / "Original.wav"
    original.write_bytes(make_wav(duration=6))
    flac = original.with_suffix(".flac")
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(original), str(flac)], check=True)
    data = tmp_path / "store"
    with TestClient(create_app(data)) as client:
        track = upload(client, flac.name, flac.read_bytes())
        url = f"/api/media/{track['id']}"
        status = wait_for(client, f"{url}/status", "playback_status")
        assert status["playback_status"] == "ready", status
        preview = client.get(status["audio_url"], headers={"Range": "bytes=0-3"})
        assert preview.status_code == 206
        assert preview.content == b"RIFF" and preview.headers["content-type"] == "audio/wav"
        overview = wait_for(client, f"{url}/waveform")
        detail = wait_for(client, f"{url}/waveform?level=detail")
        assert detail["status"] == overview["status"] == "ready"
        assert detail["duration"] == pytest.approx(6, abs=0.01)
        assert detail["seconds_per_peak"] < overview["seconds_per_peak"]
        assert 100 < len(detail["peaks"]) < 24_000
        assert all(-1 <= low <= high <= 1 for low, high in detail["peaks"])
        assert client.get(f"{url}/waveform?level=detail").json() == detail
        response = client.post("/api/media/relink", json={"path": str(flac)})
        assert response.status_code == 403


def test_cached_folder_import_registers_legacy_audio_without_reanalysis(tmp_path):
    data = tmp_path / "store"
    music = tmp_path / "Music"
    music.mkdir()
    original = make_wav(duration=4)
    (music / "Original.wav").write_bytes(original)
    legacy = {"id": "legacy-folder-id", "title": "Retained title"}
    with Store(data).connection(write=True) as connection:
        insert_track(connection, hashlib.sha256(original).hexdigest(), legacy)
    with TestClient(create_app(data, allow_local_paths=True)) as client:
        status_path = f"/api/media/{legacy['id']}/status"
        assert client.get(status_path).json()["status"] == "missing"
        response = client.post("/api/library/folder", json={"path": str(music), "mode": "basic"})
        assert response.status_code == 202
        batch = response.json()["batch_id"]
        deadline = monotonic() + 10
        while monotonic() < deadline:
            jobs = client.get("/api/library/jobs", params={"batch_id": batch}).json()["items"]
            job, = jobs
            if job["status"] not in ("pending", "running"):
                break
            sleep(0.03)
        assert job["status"] == "cached", job
        assert job["track_id"] == legacy["id"]
        media = client.get(status_path).json()
        assert media["available"]
        assert client.get(media["audio_url"]).content == original
