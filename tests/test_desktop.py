import socket
from urllib.parse import urlsplit

import httpx
import pytest

from desktop.runtime import DesktopServer


def bootstrap_session(client, server):
    response = client.get(server.url, follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    assert client.cookies.get("djai_session")
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "samesite=strict" in cookie

    home = client.get("/")
    assert home.is_success
    assert home.headers["content-type"].startswith("text/html")


def test_desktop_server_requires_session_and_uses_loopback(tmp_path):
    with DesktopServer(tmp_path) as server:
        origin = urlsplit(server.origin)
        assert origin.scheme == "http"
        assert origin.hostname == "127.0.0.1"
        assert origin.port is not None and origin.port > 0

        with httpx.Client(base_url=server.origin, trust_env=False) as client:
            assert client.get("/").status_code == 403
            assert client.get("/api/tracks").status_code == 403
            assert client.post("/api/demo").status_code == 403
            assert client.get("/?session=wrong").status_code == 403
            assert client.cookies.get("djai_session") is None

            bootstrap_session(client, server)
            assert client.get("/api/tracks").raise_for_status().json() == []
            assert client.get("/api/tracks", headers={"Host": "untrusted.example"}).status_code == 403

        with httpx.Client(base_url=server.origin, trust_env=False) as unauthenticated:
            assert unauthenticated.get("/api/tracks").status_code == 403
            assert unauthenticated.get(server.url).status_code == 403
            assert unauthenticated.cookies.get("djai_session") is None


def test_desktop_server_blocks_cross_origin_writes_with_authenticated_cookie(tmp_path):
    with DesktopServer(tmp_path) as server:
        with httpx.Client(base_url=server.origin, trust_env=False) as client:
            bootstrap_session(client, server)

            assert client.post(
                "/api/demo", headers={"Origin": "https://untrusted.example"}
            ).status_code == 403
            assert client.post(
                "/api/demo", headers={"Sec-Fetch-Site": "cross-site"}
            ).status_code == 403
            assert client.get("/api/tracks").raise_for_status().json() == []

            result = client.post(
                "/api/demo", headers={"Origin": server.origin, "Sec-Fetch-Site": "same-origin"}
            ).raise_for_status().json()
            track_id = result["tracks"][0]["id"]
            assert client.patch(
                f"/api/tracks/{track_id}",
                headers={"Origin": "null"},
                json={"title": "Cross-origin edit"},
            ).status_code == 403
            assert client.delete(
                f"/api/tracks/{track_id}", headers={"Origin": "https://untrusted.example"}
            ).status_code == 403
            track = next(
                track for track in client.get("/api/tracks").raise_for_status().json()
                if track["id"] == track_id
            )
            assert track["title"] == result["tracks"][0]["title"]


def test_desktop_server_persists_decisions_on_restart_and_releases_listener(tmp_path):
    with DesktopServer(tmp_path) as server:
        origin = urlsplit(server.origin)
        launch_url = server.url
        with httpx.Client(base_url=server.origin, trust_env=False) as client:
            bootstrap_session(client, server)
            old_session = client.cookies.get("djai_session")
            source, target, *_ = client.post("/api/demo").raise_for_status().json()["tracks"]
            approval = client.post(
                "/api/transitions",
                json={"source_id": source["id"], "target_id": target["id"], "status": "approved"},
            ).raise_for_status().json()

    with pytest.raises(OSError):
        with socket.create_connection((origin.hostname, origin.port), timeout=1):
            pass

    with DesktopServer(tmp_path) as restarted:
        assert restarted.url != launch_url
        with httpx.Client(base_url=restarted.origin, trust_env=False) as client:
            assert client.get(
                "/api/graph", headers={"Cookie": f"djai_session={old_session}"}
            ).status_code == 403
            bootstrap_session(client, restarted)
            graph = client.get("/api/graph").raise_for_status().json()
            assert {track["id"] for track in graph["nodes"]} >= {source["id"], target["id"]}
            saved, = graph["edges"]
            assert saved["id"] == approval["id"]
            assert saved["status"] == "approved"
