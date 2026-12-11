from fastapi.testclient import TestClient

from backend.main import create_app


def test_metadata_csv_preview_apply_protects_cells_and_preserves_analysis(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        client.post("/api/demo")
        track = client.get("/api/tracks").json()[0]
        track_id = track["id"]
        response = client.patch(f"/api/tracks/{track_id}", json={"title": "=1+1"})
        assert response.is_success
        path = "/api/library/metadata"
        exported = client.post(f"{path}/export", json={"track_ids": [track_id]})
        assert exported.is_success
        assert '"\'=1+1"' in exported.content.decode("utf-8-sig")

        def body(blob):
            return {"file": ("collection.csv", blob, "text/csv")}

        preview = client.post(f"{path}/preview", files=body(exported.content)).json()
        assert preview["affected"] == 0
        changed = exported.content.replace(b"'=1+1", b"=literal")
        preview = client.post(f"{path}/preview", files=body(changed)).json()
        assert preview["affected"] == 1
        client.patch(f"/api/tracks/{track_id}", json={"artist": "Concurrent edit"})
        stale = client.post(f"{path}/apply", files=body(changed), data={"revision": preview["revision"]})
        assert stale.status_code == 409
        new_preview = client.post(f"{path}/preview", files=body(changed)).json()
        applied = client.post(f"{path}/apply", files=body(changed), data={"revision": new_preview["revision"]})
        assert applied.json() == {"affected": 1}
        current = next(item for item in client.get("/api/tracks").json() if item["id"] == track_id)
        assert current["title"] == "=literal"
        assert current["analysis"] == track["analysis"]

        foreign = changed.replace(track_id.encode(), b"missing-recording")
        assert client.post(f"{path}/preview", files=body(foreign)).status_code == 422
