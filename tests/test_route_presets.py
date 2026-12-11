from fastapi.testclient import TestClient

from backend.main import create_app
from backend.store import Store
from tests.test_api import client, demo_tracks, response_json


def _set(client, tracks):
    record = response_json(client.post("/api/sets", json={"name": "Primary set"}))
    path = f"/api/sets/{record['id']}"
    for track in tracks:
        record = response_json(client.post(f"{path}/entries", json={"track_id": track["id"]}))
    return path, record, [entry["id"] for entry in record["entries"]]


def _variant(client, record, source, target, first, second):
    return response_json(client.post("/api/transition-variants", json={
        "set_id": record["id"], "source_id": source["id"], "target_id": target["id"],
        "source_entry_id": first, "target_entry_id": second, "proposal": {"method": "hard_cut"},
    }))["id"]


def test_route_preset_repeated_recordings_restart_plan_update_and_delete(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        first, second, *_ = response_json(client.post("/api/demo"))["tracks"]
        path, record, (a, b, reprise) = _set(client, [first, second, first])
        selected = _variant(client, record, first, second, a, b)
        url = f"{path}/route/presets"
        payload = {"name": "  Late reprise  ", "entry_ids": [a, b, reprise], "variant_ids": [selected, None],
                   "notes": "  Return to the opener  ", "duration_target": 540.5}
        created = response_json(client.post(url, json=payload))
        assert created == {**payload, "id": created["id"], "name": "Late reprise", "revision": 1,
                           "notes": "Return to the opener", "outdated": False, "issues": []}
        assert response_json(client.get(path)) == record

    with TestClient(create_app(tmp_path)) as client:
        assert response_json(client.get(url)) == [created]
        plan = response_json(client.post(f"{path}/route/plan", json={
            "entry_ids": created["entry_ids"], "variant_ids": created["variant_ids"],
        }))
        assert [entry["track_id"] for entry in plan["entries"]] == [first["id"], second["id"], first["id"]]
        assert plan["edges"][0]["variant_id"] == selected

        item = f"{url}/{created['id']}"
        update = {"name": "Short route", "entry_ids": [a, b], "duration_target": 360, "revision": 1}
        updated = response_json(client.put(item, json=update))
        assert updated["revision"] == 2 and updated["variant_ids"] == [None]
        assert client.put(item, json=update).status_code == 409
        assert client.delete(item, params={"revision": 1}).status_code == 409
        assert client.delete(item, params={"revision": 2}).status_code == 204
        assert response_json(client.get(url)) == []
        assert response_json(client.get(path)) == record

        response_json(client.post(url, json={"name": "Still saved", "entry_ids": [a]}))
        assert client.delete(path).status_code == 204
        with Store(tmp_path).connection() as connection:
            assert connection.execute("SELECT count(*) FROM route_presets").fetchone()[0] == 0
            assert connection.execute("SELECT count(*) FROM tracks").fetchone()[0] >= 2


def test_route_preset_rejects_disconnected_chains_and_recipes_from_other_occurrences(client, demo_tracks):
    first, second, third, *_ = demo_tracks
    path, record, (a, b, c) = _set(client, [first, second, third])
    wrong_variant = _variant(client, record, second, third, b, c)
    url = f"{path}/route/presets"
    invalid = [
        {"entry_ids": [a, c]},
        {"entry_ids": [a, a]},
        {"entry_ids": [a, b], "variant_ids": [wrong_variant]},
        {"entry_ids": [a, b], "variant_ids": []},
        {"entry_ids": [a, b], "duration_target": -1},
        {"entry_ids": [a, "missing"]},
    ]
    for selection in invalid:
        assert client.post(url, json={"name": "Invalid route", **selection}).status_code == 422
    assert response_json(client.get(url)) == []


def test_route_presets_keep_archived_occurrences_and_removed_recipes_until_repaired(client, demo_tracks):
    first, second, third, *_ = demo_tracks
    path, record, (a, b, c) = _set(client, [first, second, third])
    selected = _variant(client, record, second, third, b, c)
    url = f"{path}/route/presets"
    saved = response_json(client.post(url, json={"name": "Alternate end", "entry_ids": [b, c], "variant_ids": [selected]}))

    response_json(client.delete(f"{path}/entries/{c}"))
    stale, = response_json(client.get(url))
    assert stale["id"] == saved["id"] and stale["revision"] == saved["revision"]
    assert stale["outdated"] and [issue["code"] for issue in stale["issues"]] == ["missing_occurrence"]
    assert stale["entry_ids"] == [b, c] and stale["variant_ids"] == [selected]

    response_json(client.post(f"{path}/entries", json={"track_id": third["id"], "entry_id": c}))
    assert response_json(client.get(url)) == [saved]
    assert client.delete(f"/api/transition-variants/{selected}").status_code == 204
    stale, = response_json(client.get(url))
    assert stale["outdated"] and [issue["code"] for issue in stale["issues"]] == ["missing_variant"]
    response_json(client.patch(path, json={"entry_ids": [b, a, c]}))
    stale, = response_json(client.get(url))
    assert stale["outdated"] and [issue["code"] for issue in stale["issues"]] == ["missing_connection"]
