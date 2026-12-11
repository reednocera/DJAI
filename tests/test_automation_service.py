from copy import deepcopy
from io import BytesIO
import wave

from fastapi.testclient import TestClient

from backend.main import create_app
from tests.audio_factory import make_wav
from tests.test_media import upload, wait_for


def test_occurrence_automation_preview_history_and_verification(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as client:
        source = upload(client, "Source.wav", make_wav(60))
        target = upload(client, "Target.wav", make_wav(67))
        set_id = client.post("/api/sets", json={"name": "Sequence"}).json()["id"]
        root = f"/api/sets/{set_id}"
        for track in (source, target):
            record = client.post(f"{root}/entries", json={"track_id": track["id"]}).json()
        a, b = [entry["id"] for entry in record["entries"]]
        recipe = {
            "version": 1, "method": "hard_cut", "duration": 3, "handoff": 1.5,
            "source_cue": 2, "target_cue": 1, "target_start": 1.5,
            "source": {"lanes": [{"parameter": "gain", "points": [{"time": 0, "value": 0.7}]}]},
            "target": {},
        }
        preview_body = {"source_id": source["id"], "target_id": target["id"], "recipe": recipe}
        response = client.post("/api/automation/rehearsals", json=preview_body)
        assert response.is_success, response.text
        job = wait_for(client, f"/api/automation/rehearsals/{response.json()['id']}")
        assert job["status"] == "ready", job
        with wave.open(BytesIO(client.get(job["audio_url"]).content)) as audio:
            assert (audio.getnchannels(), audio.getframerate(), audio.getnframes()) == (2, 44100, 132300)
        assert client.get(f"{root}/graph").json()["edges"][0]["variants"] == []
        body = {"source_entry_id": a, "target_entry_id": b, "recipe": recipe}
        response = client.put(f"{root}/automation", json=body)
        assert response.is_success, response.text
        saved = response.json()
        assert saved["revision"] == 1
        variant_url = f"/api/transition-variants/{saved['variantId']}/automation"
        verify_url = f"{variant_url}/verification"
        assert client.post(verify_url, json={"revision": 1, "status": "tested_by_ear"}).status_code == 409
        assert client.post(verify_url, json={"revision": 1, "status": "auditioned"}).status_code == 409
        for state in ("auditioned", "tested_by_ear"):
            assert client.post(verify_url, json={"revision": 1, "status": state,
                                                "rehearsal_id": job["id"]}).json()["status"] == state

        modified = deepcopy(recipe)
        modified["source"]["lanes"][0]["hidden"] = True
        cached = client.post("/api/automation/rehearsals", json={**preview_body, "recipe": modified})
        assert cached.json()["id"] == job["id"]
        body.update(variant_id=saved["variantId"], revision=1, recipe=modified)
        assert client.put(f"{root}/automation", json=body).json()["revision"] == 2
        assert client.get(f"{root}/graph").json()["edges"][0]["variants"][0]["status"] == "tested_by_ear"
        assert client.put(f"{root}/automation", json=body).status_code == 409

        modified["source"]["lanes"][0]["points"][0]["value"] = 0.4
        assert client.put(f"{root}/automation", json={**body, "revision": 2}).json()["revision"] == 3
        assert client.get(f"{root}/graph").json()["edges"][0]["variants"][0]["status"] == "draft"
        assert client.post(verify_url, json={"revision": 2, "status": "auditioned"}).status_code == 409
        history = client.get(f"{variant_url}/history").json()
        assert [item["revision"] for item in history] == [3, 2, 1]
        assert [item["status"] for item in history[-1]["verification"]] == ["auditioned", "tested_by_ear"]

    with TestClient(create_app(tmp_path)) as current:
        assert current.get(variant_url).json()["recipe"]["source"]["lanes"][0]["points"][0]["value"] == 0.4
