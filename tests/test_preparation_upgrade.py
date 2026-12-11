"""Regression coverage for opening a pre-preparation library in the new app."""

from contextlib import closing
import json
import sqlite3

from fastapi.testclient import TestClient

from backend.main import create_app


LEGACY_SCHEMA = """
CREATE TABLE tracks (
    id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL, data TEXT NOT NULL
);
CREATE TABLE transitions (
    id TEXT PRIMARY KEY, source_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    target_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE, data TEXT NOT NULL,
    UNIQUE (source_id, target_id)
);
CREATE TABLE library_jobs (
    id TEXT PRIMARY KEY, batch_id TEXT NOT NULL, status TEXT NOT NULL,
    created_at TEXT NOT NULL, data TEXT NOT NULL
);
CREATE TABLE library_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE library_cache (
    fingerprint TEXT NOT NULL, model TEXT NOT NULL, identity TEXT NOT NULL, data TEXT NOT NULL,
    PRIMARY KEY (fingerprint, model, identity)
);
"""


def stored_rows(connection):
    return {
        table: connection.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
        for table in ("tracks", "transitions", "library_jobs", "library_settings", "library_cache")
    }


def test_opening_legacy_library_preserves_edits_analysis_transitions_and_queue(tmp_path):
    database = tmp_path / "djai.sqlite3"
    timestamp = "2026-01-01T12:00:00+00:00"
    first = {
        "id": "first",
        "filename": "Original.wav",
        "title": "My hand-edited title",
        "artist": "Original artist",
        "version": "Extended",
        "genre": "House",
        "bpm": 124,
        "key": "C major",
        "energy": 7.5,
        "duration": 90,
        "imported_at": timestamp,
        "performance_bpm": 126,
        "key_shift": 2,
        "is_demo": False,
        "analysis": {
            "confidence": 0.9,
            "beat_offset": 0.2,
            "warnings": [],
            "segments": [{"start": 0, "end": 32, "label": "Steady"}],
            "waveform": [0.3, 0.6, 0.4],
            "musical_sections": [{"start": 0, "end": 16, "label": "intro"}],
            "section_provenance": {
                "songformer": {"model": "songformer", "engine_identity": "legacy-model"},
            },
            "section_feedback": {
                "songformer": {
                    "engine_identity": "legacy-model",
                    "updated_at": timestamp,
                    "sections": [{"start": 0, "end": 12, "label": "My intro cue"}],
                },
            },
        },
    }
    second = {**first, "id": "second", "title": "My target", "filename": "Target.wav"}
    settings = {"bpm": 126, "key": "D major", "camelot": "10B", "key_shift": 2}
    transition = {
        "id": "saved-transition",
        "source_id": first["id"],
        "target_id": second["id"],
        "source_settings": settings,
        "target_settings": settings,
        "source_native_bpm": 124,
        "target_native_bpm": 124,
        "method": "loop_transition",
        "status": "approved",
        "notes": "Use my cue, four bars before the phrase.",
        "warnings": [],
        "custom_performance_data": {"cue": "4B"},
        "created_at": timestamp,
        "updated_at": timestamp,
    }
    queued_job = {
        "id": "queued-job",
        "batch_id": "earlier-batch",
        "status": "pending",
        "root": "/legacy-music",
        "relative_path": "Earlier.wav",
        "track_id": None,
        "created_at": timestamp,
    }
    with closing(sqlite3.connect(database)) as connection, connection:
        connection.executescript(LEGACY_SCHEMA)
        connection.executemany(
            "INSERT INTO tracks VALUES (?, ?, ?)",
            [(first["id"], "1" * 64, json.dumps(first)), (second["id"], "2" * 64, json.dumps(second))],
        )
        connection.execute(
            "INSERT INTO transitions VALUES (?, ?, ?, ?)",
            (transition["id"], first["id"], second["id"], json.dumps(transition)),
        )
        connection.execute(
            "INSERT INTO library_jobs VALUES (?, ?, ?, ?, ?)",
            (queued_job["id"], queued_job["batch_id"], queued_job["status"], timestamp, json.dumps(queued_job)),
        )
        connection.execute("INSERT INTO library_settings VALUES (?, ?)", ("paused", "1"))
        connection.execute(
            "INSERT INTO library_cache VALUES (?, ?, ?, ?)",
            ("1" * 64, "songformer", "legacy-model", '{"sections":[]}'),
        )
        original_rows = stored_rows(connection)

    with TestClient(create_app(tmp_path, allow_local_paths=True)) as client:
        tracks = client.get("/api/tracks")
        tracks.raise_for_status()
        for actual, original in zip(tracks.json(), (first, second), strict=True):
            assert {key: actual[key] for key in original} == original

        graph = client.get("/api/graph")
        graph.raise_for_status()
        restored, = graph.json()["edges"]
        assert {key: restored[key] for key in transition if key != "warnings"} == {
            key: value for key, value in transition.items() if key != "warnings"
        }
        queue = client.get("/api/library/jobs")
        queue.raise_for_status()
        assert queue.json()["paused"]
        assert queue.json()["items"] == [{key: value for key, value in queued_job.items() if key != "root"}]

    with closing(sqlite3.connect(database)) as connection:
        assert stored_rows(connection) == original_rows
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        tables = {name for name, in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {"named_sets", "set_entries", "track_cues", "transition_variants"} <= tables

    backups = list(tmp_path.glob("**/djai*.sqlite3"))
    backups.remove(database)
    snapshot, = backups
    with closing(sqlite3.connect(snapshot)) as connection:
        assert stored_rows(connection) == original_rows
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert not connection.execute("SELECT 1 FROM sqlite_master WHERE name = 'named_sets'").fetchone()


def test_preparation_database_has_recovery_snapshot_before_automation_schema(tmp_path):
    from backend.store import Store

    with Store(tmp_path).connection(write=True) as connection:
        for table in ("automation_verifications", "automation_revisions", "occurrence_edges",
                      "detached_occurrences", "track_classification"):
            connection.execute(f"DROP TABLE {table}")
        connection.execute("INSERT INTO library_settings VALUES ('manual-setting', 'keep')")
    with Store(tmp_path).connection() as connection:
        assert connection.execute("SELECT count(*) FROM automation_revisions").fetchone() == (0,)
        assert connection.execute("SELECT value FROM library_settings WHERE key = 'manual-setting'").fetchone() == ("keep",)

    backup = tmp_path / "djai.before-automation-v1.sqlite3"
    with closing(sqlite3.connect(backup)) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert connection.execute("SELECT value FROM library_settings WHERE key = 'manual-setting'").fetchone() == ("keep",)
        assert connection.execute(
            "SELECT count(*) FROM sqlite_schema WHERE name='automation_revisions'"
        ).fetchone() == (0,)
