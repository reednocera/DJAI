import json
import sqlite3

from fastapi.testclient import TestClient

from backend.main import create_app
from tests.test_api import client, demo_tracks, response_json


URL = "/api/classifications"
DEFAULT_LABELS = [
    "House (Less Lyrics)", "House Beat (Lyrics)", "Standard EDM", "Pop House Remixes", "Dance Pop",
    "Party Anthems", "Throwbacks", "Hip-Hop / Rap", "Hip-Hop Remixes", "Disco / Groove", "Holiday",
]


def _change(track, primary, *secondary, **fields):
    return {"track_id": track["id"], "primary": primary, "secondary": list(secondary), **fields}


def _save(client, *changes, **options):
    return client.put(f"{URL}/tracks", json={"changes": changes, **options})


def test_defaults_manual_state_and_custom_names_survive_existing_library_restart(tmp_path):
    database = tmp_path / "djai.sqlite3"
    original = {"id": "legacy-recording", "title": "Existing recording", "user_note": "preserve my note"}
    row = (original["id"], "original-fingerprint", json.dumps(original))
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE tracks (id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL, data TEXT NOT NULL)")
        connection.execute("INSERT INTO tracks VALUES (?, ?, ?)", row)
    with TestClient(create_app(tmp_path)) as first:
        state = response_json(first.get(URL))
        assert [category["name"] for category in state["categories"]] == DEFAULT_LABELS
        assert all(category["default"] for category in state["categories"])
        assert state["tracks"] == {original["id"]: {
            "primary": None, "secondary": [], "locked": False, "provenance": "unknown", "revision": 0,
        }}
        assert first.post(f"{URL}/categories", json={"name": "  STANDARD EDM "}).status_code == 409
        custom = response_json(first.post(f"{URL}/categories", json={"name": "Club openings"}))
        assert first.patch(f"{URL}/categories/standard-edm", json={"name": "EDM"}).status_code == 409
        assert response_json(first.patch(f"{URL}/categories/{custom['id']}", json={"name": "Early slots"}))["id"] == custom["id"]
        classifications = response_json(_save(first, _change(original, "holiday", custom["id"], locked=True)))["tracks"]
    with TestClient(create_app(tmp_path)) as reopened:
        state = response_json(reopened.get(URL))
        assert state["tracks"] == classifications
        assert [category["name"] for category in state["categories"]] == [*DEFAULT_LABELS, "Early slots"]
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT id, fingerprint, data FROM tracks").fetchall() == [row]


def test_preview_atomic_updates_revisions_and_explicit_locked_override(client, demo_tracks):
    first, second, *_ = demo_tracks
    original = response_json(client.get(URL))["tracks"]
    change = _change(first, "house-beat-lyrics", "party-anthems", locked=True, revision=0)
    preview = response_json(client.post(f"{URL}/tracks/preview", json={"changes": [change]}))
    assert preview["affected"] == 1
    assert preview["changes"][0]["before"] == original[first["id"]]
    assert response_json(client.get(URL))["tracks"] == original
    saved = response_json(_save(client, change))["tracks"][first["id"]]
    assert saved == preview["changes"][0]["after"] == {
        "primary": "house-beat-lyrics", "secondary": ["party-anthems"], "locked": True,
        "provenance": "manual", "revision": 1,
    }

    before = response_json(client.get(URL))["tracks"]
    valid = _change(second, "throwbacks", revision=0)
    locked = _change(first, "dance-pop", revision=1)
    invalid = _change(first, "nonexistent-category")
    duplicate = _change(first, "dance-pop", "dance-pop")
    assert _save(client, valid, locked).status_code == 409
    assert _save(client, valid, invalid).status_code == 422
    assert _save(client, valid, duplicate).status_code == 422
    assert _save(client, valid, _change(first, "holiday", revision=0), override_locked=True).status_code == 409
    assert _save(client, valid, valid).status_code == 422
    assert response_json(client.get(URL))["tracks"] == before

    unlocked = _change(first, "dance-pop", locked=False, revision=1)
    applied = response_json(_save(client, valid, unlocked, override_locked=True))["tracks"]
    assert applied[first["id"]]["locked"] is False
    assert applied[first["id"]]["revision"] == 2
    assert applied[second["id"]]["primary"] == "throwbacks"
    assert response_json(_save(client, _change(first, "dance-pop", revision=2)))["tracks"][first["id"]] == applied[first["id"]]


def test_playlist_preview_combines_rules_and_updates_current_membership(client, demo_tracks):
    first, second, third, last = demo_tracks
    response_json(_save(client, _change(first, "house-beat-lyrics", "party-anthems"),
                        _change(second, "house-beat-lyrics"), _change(third, "party-anthems")))
    playlist_url = f"{URL}/playlists"
    request = {
        "name": "Vocal house warmup",
        "filters": {"classification_ids": ["house-beat-lyrics", "party-anthems"], "classification_match": "all",
                    "bpm_min": 123, "bpm_max": 130, "energy_min": 7.5},
        "manual_track_ids": [last["id"]],
    }
    preview = response_json(client.post(f"{playlist_url}/preview", json=request))
    assert preview["track_ids"] == [last["id"], first["id"]]
    assert response_json(client.get(URL))["playlists"] == []
    playlist = response_json(client.post(playlist_url, json=request))
    path = f"{playlist_url}/{playlist['id']}"
    assert playlist == {**preview, "id": playlist["id"], "revision": 1}
    response_json(_save(client, _change(second, "house-beat-lyrics", "party-anthems")))
    assert response_json(client.get(URL))["playlists"][0]["track_ids"] == [last["id"], first["id"], second["id"]]

    unknown = {**request, "filters": {"familiarity_min": 7}, "revision": 1}
    updated = response_json(client.put(path, json=unknown))
    assert updated["track_ids"] == [last["id"]]
    assert updated["revision"] == 2
    assert client.put(path, json=unknown).status_code == 409
    assert client.post(playlist_url, json={**request, "filters": {"bpm_min": 130, "bpm_max": 123}}).status_code == 422
    assert client.delete(f"{path}?revision=1").status_code == 409
    assert client.delete(f"{path}?revision=2").status_code == 204
    assert response_json(client.get(URL))["playlists"] == []
