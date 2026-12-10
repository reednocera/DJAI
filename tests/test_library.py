import json
import os
from pathlib import Path
import subprocess
import sys
from textwrap import dedent
from time import monotonic, sleep

from fastapi.testclient import TestClient

from backend.main import create_app
from tests.audio_factory import make_wav
from tests.test_api import response_json
from tests.test_model_engine import install_fake_models


def queue_folder(client, folder, *, mode="basic", **options):
    return response_json(client.post("/api/library/folder", json={"path": str(folder), "mode": mode, **options}))


def jobs(client):
    return response_json(client.get("/api/library/jobs"))


def wait_for_job(client, job_id, expected, *, timeout=15):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        item = next(item for item in jobs(client)["items"] if item["id"] == job_id)
        if item["status"] == expected:
            return item
        if item["status"] in {"failed", "cached", "succeeded"}:
            break
        sleep(0.05)
    raise AssertionError(f"Expected job {job_id} to reach {expected}: {jobs(client)}")


def read_model_calls(models_dir):
    log = models_dir / "calls.jsonl"
    return [json.loads(line)["mode"] for line in log.read_text().splitlines()] if log.exists() else []


def test_folder_queue_is_unavailable_in_the_web_app(tmp_path):
    with TestClient(create_app(tmp_path / "data")) as client:
        assert not jobs(client)["enabled"]
        for path, body in (
            ("/api/library/folder", {"path": str(tmp_path), "mode": "basic"}),
            ("/api/library/jobs/pause", None),
            ("/api/library/jobs/resume", None),
            ("/api/library/jobs/retry", None),
        ):
            assert client.post(path, json=body).status_code in {403, 404}
        assert client.get("/api/library/benchmark").status_code in {403, 404}
        assert response_json(client.get("/api/tracks")) == []


def test_folder_queue_walks_subdirectories_limits_jobs_and_skips_unsafe_entries(tmp_path):
    folder = tmp_path / "music"
    nested = folder / "nested"
    nested.mkdir(parents=True)
    for number in range(25):
        (nested / f"{number:02}.WAV").touch()
    outside = tmp_path / "outside"
    outside.mkdir()
    escaped_file = outside / "escaped.wav"
    escaped_file.touch()
    (folder / "00-escape.wav").symlink_to(escaped_file)
    (folder / "00-outside").symlink_to(outside, target_is_directory=True)
    (nested / "00-notes.txt").write_text("Scoring notes")

    with TestClient(create_app(tmp_path / "data", allow_local_paths=True)) as client:
        assert response_json(client.post("/api/library/jobs/pause"))["paused"]
        batch = queue_folder(client, folder, limit=20)
        assert batch["queued"] == 20
        entries = jobs(client)["items"]
        assert {item["relative_path"] for item in entries} == {f"nested/{number:02}.WAV" for number in range(20)}
        assert {item["status"] for item in entries} == {"pending"}


def test_paused_work_survives_a_restart_then_failed_file_can_be_retried(tmp_path):
    data_dir = tmp_path / "data"
    folder = tmp_path / "music"
    folder.mkdir()
    wav = folder / "pulse.wav"
    wav.write_bytes(b"broken wav")

    with TestClient(create_app(data_dir, allow_local_paths=True)) as client:
        response_json(client.post("/api/library/jobs/pause"))
        item, = queue_folder(client, folder)["items"]
        job_id = item["id"]

    with TestClient(create_app(data_dir, allow_local_paths=True)) as restarted:
        before = jobs(restarted)
        assert before["paused"]
        pending, = before["items"]
        assert pending["id"] == job_id
        assert pending["status"] == "pending"
        assert pending["attempts"] == 0
        assert not response_json(restarted.post("/api/library/jobs/resume"))["paused"]
        failed = wait_for_job(restarted, job_id, "failed")
        assert failed["error"]
        assert failed["attempts"] == 1

        wav.write_bytes(make_wav(duration=6))
        assert response_json(restarted.post("/api/library/jobs/retry", json={"job_id": job_id}))["retried"] == 1
        processed = wait_for_job(restarted, job_id, "succeeded")
        assert processed["attempts"] == 2
        assert [track["id"] for track in response_json(restarted.get("/api/tracks"))] == [processed["track_id"]]
        exported, = response_json(restarted.get("/api/library/benchmark"))["items"]
        assert [attempt["status"] for attempt in exported["history"]] == ["failed", "succeeded"]


def test_worker_rejects_a_symlink_substituted_after_the_scan(tmp_path):
    folder = tmp_path / "music"
    subfolder = folder / "album"
    subfolder.mkdir(parents=True)
    wav = subfolder / "song.wav"
    wav.write_bytes(make_wav(duration=6))

    with TestClient(create_app(tmp_path / "data", allow_local_paths=True)) as client:
        response_json(client.post("/api/library/jobs/pause"))
        item, = queue_folder(client, folder)["items"]
        outside = tmp_path / "outside"
        subfolder.rename(outside)
        subfolder.symlink_to(outside, target_is_directory=True)

        response_json(client.post("/api/library/jobs/resume"))
        assert wait_for_job(client, item["id"], "failed")["track_id"] is None
        assert response_json(client.get("/api/tracks")) == []


def test_folder_relinks_an_exact_legacy_file_without_overwriting_edits_or_transitions(tmp_path):
    data_dir = tmp_path / "data"
    folder = tmp_path / "music"
    folder.mkdir()
    initial = make_wav(duration=6)
    wav = folder / "same audio different filename.wav"
    wav.write_bytes(initial)

    with TestClient(create_app(data_dir)) as original:
        first, second = response_json(original.post("/api/import", files=[
            ("files", ("Original.wav", initial, "audio/wav")),
            ("files", ("Next.wav", make_wav(tonic_midi=62, duration=6), "audio/wav")),
        ]))["tracks"]
        track_url = f"/api/tracks/{first['id']}"
        edits = {"title": "My track", "artist": "Local artists", "bpm": 134, "key": "Gb major", "key_shift": 2}
        response_json(original.patch(track_url, json=edits))
        transition = response_json(original.post("/api/transitions", json={
            "source_id": first["id"], "target_id": second["id"], "status": "approved", "notes": "Use the edit.",
        }))

    with TestClient(create_app(data_dir, allow_local_paths=True)) as upgraded:
        item, = queue_folder(upgraded, folder)["items"]
        cached = wait_for_job(upgraded, item["id"], "cached")
        assert cached["track_id"] == first["id"]
        tracks = response_json(upgraded.get("/api/tracks"))
        assert {track["id"] for track in tracks} == {first["id"], second["id"]}
        retained = next(track for track in tracks if track["id"] == first["id"])
        assert {key: retained[key] for key in edits} == edits
        saved, = response_json(upgraded.get("/api/transitions"))
        assert saved == transition
        graph = response_json(upgraded.get("/api/graph"))
        assert [edge["id"] for edge in graph["edges"]] == [transition["id"]]


def test_model_timelines_cache_by_audio_bytes_and_keep_manual_feedback(tmp_path):
    data_dir = tmp_path / "data"
    models_dir = install_fake_models(data_dir)
    folder = tmp_path / "music"
    folder.mkdir()
    wav = folder / "pulse.wav"
    wav.write_bytes(make_wav(duration=6))

    with TestClient(create_app(data_dir, allow_local_paths=True)) as client:
        batch = queue_folder(client, folder, mode="both")
        first, = batch["items"]
        completed = wait_for_job(client, first["id"], "succeeded")
        track, = response_json(client.get("/api/tracks"))
        assert completed["track_id"] == track["id"]
        assert sorted(read_model_calls(models_dir)) == ["edmformer", "songformer"]
        sections = track["analysis"]
        assert [section["label"] for section in sections["musical_sections"]] == ["intro", "chorus"]
        assert [section["label"] for section in sections["dj_sections"]] == ["intro", "drop"]
        assert sections["musical_sections"][0]["end"] != sections["dj_sections"][0]["end"]
        assert all("confidence" not in section for section in sections["musical_sections"] + sections["dj_sections"])

        feedback_url = f"/api/tracks/{track['id']}/section_feedback"
        correction = {"model": "songformer", "sections": [{"start": 0, "end": 6, "label": "verse"}]}
        invalid = {"model": "songformer", "sections": [{"start": 0, "end": 60, "label": "verse"}]}
        assert client.patch(feedback_url, json=invalid).status_code in {400, 422}
        corrected = response_json(client.patch(feedback_url, json=correction))
        feedback = corrected["analysis"]["section_feedback"]["songformer"]
        assert feedback["sections"] == correction["sections"]
        assert feedback["engine_identity"] == sections["section_provenance"]["songformer"]["engine_identity"]
        benchmark = client.get("/api/library/benchmark", params={"batch_id": batch["batch_id"]})
        assert benchmark.headers["Content-Disposition"].startswith("attachment;")
        report = response_json(benchmark)
        assert report["batch_id"] == batch["batch_id"]
        exported, = report["items"]
        assert exported["section_feedback"]["songformer"] == feedback
        assert set(exported["timings"]) >= {"total", "songformer", "edmformer"}
        attempt, = exported["history"]
        assert attempt["status"] == "succeeded"
        assert str(folder) not in benchmark.text

        copied, = queue_folder(client, folder, mode="both")["items"]
        assert wait_for_job(client, copied["id"], "cached")["track_id"] == track["id"]
        assert len(read_model_calls(models_dir)) == 2
        retained, = response_json(client.get("/api/tracks"))
        assert retained["analysis"]["section_feedback"]["songformer"] == feedback

        (models_dir / "songformer-f32.gguf").write_bytes(b"Updated weights with a new identity")
        rerun, = queue_folder(client, folder, mode="both")["items"]
        analyzed = wait_for_job(client, rerun["id"], "succeeded")
        assert analyzed["track_id"] == track["id"]
        assert analyzed["models"]["edmformer"]["status"] == "cached"
        assert read_model_calls(models_dir)[2:] == ["songformer"]
        refreshed, = response_json(client.get("/api/tracks"))
        assert refreshed["analysis"]["section_provenance"]["songformer"]["engine_identity"] != feedback["engine_identity"]
        assert refreshed["analysis"]["section_feedback"]["songformer"] == feedback

        old_stat = wav.stat()
        wav.write_bytes(make_wav(tonic_midi=62, duration=6))
        os.utime(wav, ns=(old_stat.st_atime_ns, old_stat.st_mtime_ns))
        assert wav.stat().st_size == old_stat.st_size
        updated, = queue_folder(client, folder, mode="both")["items"]
        result = wait_for_job(client, updated["id"], "succeeded")
        assert result["track_id"] != track["id"]
        assert len(read_model_calls(models_dir)) == 5
        tracks = {entry["id"]: entry for entry in response_json(client.get("/api/tracks"))}
        assert tracks[track["id"]]["analysis"]["section_feedback"]["songformer"] == feedback


def test_two_processes_do_not_run_the_same_claimed_job(tmp_path):
    data_dir = tmp_path / "data"
    models_dir = install_fake_models(data_dir, timeout_seconds=20)
    (models_dir / "behavior.json").write_text(json.dumps({"wait_for_release": True}))
    folder = tmp_path / "music"
    folder.mkdir()
    (folder / "pulse.wav").write_bytes(make_wav(duration=6))

    subprocess_script = dedent('''\
        from pathlib import Path
        import sys
        from time import sleep

        from fastapi.testclient import TestClient

        from backend.main import create_app

        with TestClient(create_app(Path(sys.argv[1]), allow_local_paths=True)) as client:
            sleep(0.5)
            item, = client.get("/api/library/jobs").json()["items"]
            assert item["status"] == "running" and item["attempts"] == 1, item
    ''')
    with TestClient(create_app(data_dir, allow_local_paths=True)) as first:
        item, = queue_folder(first, folder, mode="songformer")["items"]
        wait_for_job(first, item["id"], "running")
        deadline = monotonic() + 5
        while monotonic() < deadline and not read_model_calls(models_dir):
            sleep(0.025)
        assert read_model_calls(models_dir) == ["songformer"]
        try:
            contender = subprocess.run(
                [sys.executable, "-c", subprocess_script, str(data_dir)], timeout=10,
                cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True,
            )
            assert contender.returncode == 0, contender.stderr
        finally:
            (models_dir / "release").touch()
        completed = wait_for_job(first, item["id"], "succeeded")
        assert completed["attempts"] == 1
        assert read_model_calls(models_dir) == ["songformer"]
