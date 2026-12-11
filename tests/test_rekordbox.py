from hashlib import sha256
from io import BytesIO
import json
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET
from zipfile import ZipFile

from fastapi.testclient import TestClient
import pytest

from backend.main import create_app
from backend.media import MediaService
from backend.rekordbox import REQUIRED_CHECKS
from backend.store import Store, insert_track
from tests.audio_factory import make_wav


EXPORT = "/api/export/rekordbox"


def _ok(response):
    assert response.is_success, response.text
    return response.json()


@pytest.fixture
def workspace(tmp_path):
    data_dir = tmp_path / "library"
    store = Store(data_dir)
    media = MediaService(store)
    paths = (tmp_path / "Beyoncé #1 & 100%.wav", tmp_path / "Next tune.wav")
    tracks = []
    for index, path in enumerate(paths):
        audio = make_wav(tonic_midi=60 + index, duration=8)
        path.write_bytes(audio)
        track = {
            "id": f"track{index}", "title": 'A & B <Live> "Mix"' if index == 0 else "Next tune",
            "artist": "Beyoncé", "filename": path.name, "genre": "House", "version": "Extended",
            "bpm": 124 + index, "key": "Db minor", "energy": 6, "duration": 8.0,
            "performance_bpm": 131, "key_shift": 2, "is_demo": False,
            "analysis": {"beat_offset": 0.1},
        }
        with store.connection(write=True) as connection:
            insert_track(connection, sha256(audio).hexdigest(), track)
        media.register_source(track["id"], path)
        tracks.append(track)
    media.close()
    with TestClient(create_app(data_dir, allow_local_paths=True)) as client:
        set_record = _ok(client.post("/api/sets", json={"name": 'Friday & "Friends"'}))
        for track in (tracks[0], tracks[1], tracks[0]):
            set_record = _ok(client.post(f"/api/sets/{set_record['id']}/entries", json={"track_id": track["id"]}))
        yield client, set_record, paths


def _cue(client, track_id, **values):
    return _ok(client.post(f"/api/tracks/{track_id}/cues", json=values))


def _build(client, set_record, **values):
    return client.post(f"{EXPORT}/build", json={"set_id": set_record["id"], **values})


def _archive(response):
    assert response.is_success, response.text
    assert response.headers["content-type"] == "application/zip"
    with ZipFile(BytesIO(response.content)) as archive:
        assert set(archive.namelist()) == {"rekordbox.xml", "performance-notes.html"}
        xml = archive.read("rekordbox.xml")
        return ET.fromstring(xml), xml, archive.read("performance-notes.html").decode("utf-8")


def test_test_package_xml_round_trip_and_native_audio(workspace):
    client, set_record, paths = workspace
    before = [path.read_bytes() for path in paths]
    _cue(client, "track0", name="Mix & lift", kind="memory", time=1.25)
    for index in reversed(range(8)):
        _cue(client, "track0", name=f"Hot {index + 1}", kind="hot", time=index + 0.3,
             slot=index, color="#28E214")
    response = _build(client, set_record)
    assert "-TEST.zip" in response.headers["content-disposition"]
    root, raw_xml, notes = _archive(response)

    assert root.tag == "DJ_PLAYLISTS"
    tracks = root.findall("./COLLECTION/TRACK")
    playlist = root.find("./PLAYLISTS/NODE/NODE")
    assert root.find("./COLLECTION").attrib["Entries"] == "2"
    assert playlist.attrib == {"Name": 'DJAI TEST — Friday & "Friends"', "Type": "1", "KeyType": "0", "Entries": "3"}
    assert [element.get("Key") for element in playlist] == [tracks[0].get("TrackID"), tracks[1].get("TrackID"),
                                                          tracks[0].get("TrackID")]
    assert tracks[0].get("Name") == 'A & B <Live> "Mix"'
    assert b'A &amp; B &lt;Live&gt; &quot;Mix&quot;' in raw_xml
    assert tracks[0].get("AverageBpm") == "124.00"
    assert tracks[0].get("Tonality") == "Dbm"
    assert tracks[0].find("TEMPO") is None
    audio_uri = tracks[0].get("Location")
    assert "Beyonc%C3%A9%20%231%20%26%20100%25.wav" in audio_uri
    source = urlsplit(audio_uri)
    assert (source.scheme, source.netloc, source.query, source.fragment) == ("file", "localhost", "", "")
    assert unquote(source.path) == str(paths[0].resolve())
    assert [path.read_bytes() for path in paths] == before

    markers = [mark.attrib for mark in tracks[0].findall("POSITION_MARK")]
    assert [mark["Num"] for mark in markers if mark["Num"] != "-1"] == list(map(str, range(8)))
    assert [mark["Start"] for mark in markers if mark["Num"] != "-1"] == [f"{index}.3" for index in range(8)]
    assert [{key: mark[key] for key in ("Red", "Green", "Blue")} for mark in markers if mark["Num"] != "-1"] == [
        {"Red": "40", "Green": "226", "Blue": "20"}
    ] * 8
    assert {"Name": "Mix & lift", "Num": "-1", "Start": "1.25", "Type": "0"} in markers
    assert "131 BPM" in notes and "+2 semitones" in notes
    assert "Hot cue H · Hot 8 · 7.3 s · #28E214" in notes
    assert "Test export" in notes and "&lt;Live&gt;" in notes


def test_earlier_hot_cue_keeps_existing_hot_slot(workspace):
    client, record, _ = workspace
    _cue(client, "track0", name="Break", kind="hot", time=4.25)
    _cue(client, "track0", name="Intro", kind="hot", time=1.5)
    _cue(client, "track0", name="Last slot", kind="hot", time=0.5, slot=7)
    root, _, _ = _archive(_build(client, record))
    assert [(mark.get("Name"), mark.get("Num")) for mark in root.findall(".//POSITION_MARK")] == [
        ("Last slot", "7"), ("Intro", "1"), ("Break", "0"),
    ]


def test_export_uses_library_slots_for_legacy_cues(workspace, tmp_path):
    client, record, _ = workspace
    late = _cue(client, "track0", name="Late legacy", kind="hot", time=6, slot=6)
    early = _cue(client, "track0", name="Early legacy", kind="hot", time=4, slot=5)
    _cue(client, "track0", name="Pinned A", kind="hot", time=7, slot=0)
    with Store(tmp_path / "library").connection(write=True) as connection:
        for cue in (late, early):
            cue.pop("slot")
            connection.execute("UPDATE track_cues SET data = ? WHERE id = ?", (json.dumps(cue), cue["id"]))

    def markers():
        root, _, _ = _archive(_build(client, record))
        return [(mark.get("Name"), mark.get("Num")) for mark in root.findall(".//POSITION_MARK")]

    assert markers() == [("Early legacy", "1"), ("Late legacy", "2"), ("Pinned A", "0")]
    _cue(client, "track0", name="New intro", kind="hot", time=2)
    assert markers() == [
        ("New intro", "3"), ("Early legacy", "1"), ("Late legacy", "2"), ("Pinned A", "0"),
    ]


@pytest.mark.parametrize(("slots", "error_code"), [
    ([None] * 9, "hot_cue_limit"),
    ([0, 0], "hot_cue_slot"),
    ([-1], "hot_cue_slot"),
])
def test_invalid_stored_hot_cue_layout_blocks_package(workspace, tmp_path, slots, error_code):
    client, record, _ = workspace
    cue = _cue(client, "track0", name="Hot cue", kind="hot", time=0)
    with Store(tmp_path / "library").connection(write=True) as connection:
        connection.execute("DELETE FROM track_cues WHERE id = ?", (cue["id"],))
        for index, slot in enumerate(slots):
            legacy = {**cue, "id": f"old-{index}", "time": index / 2, "slot": slot}
            connection.execute("INSERT INTO track_cues (id, track_id, kind, time, data) VALUES (?, ?, ?, ?, ?)",
                               (legacy["id"], "track0", "hot", legacy["time"], json.dumps(legacy)))

    response = _build(client, record)
    assert response.status_code == 409
    report = response.json()["detail"]["preflight"]
    assert report["counts"]["hot_cues"] == len(slots)
    assert [(error["code"], error["track_id"]) for error in report["errors"]] == [
        (error_code, "track0"),
    ]


def test_requires_reported_rekordbox_7_import_for_production(workspace):
    client, set_record, _ = workspace
    initial = _ok(client.get(f"{EXPORT}/compatibility"))
    assert initial["record"] is None and initial["verified"] is False
    assert _build(client, set_record, mode="production").status_code == 409
    assert client.post(f"{EXPORT}/compatibility", json={"version": "6.8.5", "checks": list(REQUIRED_CHECKS)}).status_code == 422

    partial = _ok(client.post(f"{EXPORT}/compatibility", json={"version": "7.0.5", "checks": ["playlist_order"]}))
    assert partial["verified"] is False and partial["record"]["verified_at"] is None
    reported = _ok(client.post(f"{EXPORT}/compatibility", json={"version": "7.0.5", "checks": list(REQUIRED_CHECKS)}))
    assert reported["verified"] is True
    assert _ok(client.get(f"{EXPORT}/compatibility")) == reported
    response = _build(client, set_record, mode="production")
    assert "-TEST.zip" not in response.headers["content-disposition"]
    root, _, notes = _archive(response)
    assert root.find("./PLAYLISTS/NODE/NODE").get("Name") == set_record["name"]
    assert "The DJ recorded a successful test in Rekordbox 7.0.5" in notes


def test_missing_or_changed_sources_block_package_even_after_preflight(workspace):
    client, set_record, paths = workspace
    body = {"set_id": set_record["id"]}
    initial = _ok(client.post(f"{EXPORT}/preflight", json=body))
    assert initial["ready"] is True
    paths[0].unlink()
    paths[1].write_bytes(b"changed audio")
    response = _build(client, set_record)
    assert response.status_code == 409
    assert response.headers["content-type"] == "application/json"
    report = response.json()["detail"]["preflight"]
    assert {(error["track_id"], error["code"]) for error in report["errors"]} == {
        ("track0", "source_missing"), ("track1", "source_changed"),
    }


def test_repeat_uses_authoritative_occurrence_markers_and_preserves_notes(workspace):
    client, record, _ = workspace
    first, target, last = record["entries"]
    variant = _ok(client.post("/api/transition-variants", json={
        "name": "My repeat plan", "notes": "<script>marker</script>", "set_id": record["id"],
        "source_id": first["track_id"], "target_id": target["track_id"],
        "source_entry_id": first["id"], "target_entry_id": target["id"],
        "proposal": {
            "method": "hard_cut", "source_cue": {"time": 6.125, "label": "Break"},
            "target_cue": {"time": 1.375, "label": "Intro"},
            "source_settings": {"bpm": 131, "key": "Eb minor", "key_shift": 2},
            "recipe": ["Keep the bass EQ low."],
        },
    }))
    draft_xml, _, notes = _archive(_build(client, record))
    assert draft_xml.find(".//POSITION_MARK") is None
    assert "6.125 s" in notes and "Keep the bass EQ low." in notes
    assert "&lt;script&gt;marker&lt;/script&gt;" in notes and "<script>" not in notes

    _ok(client.patch(f"/api/transition-variants/{variant['id']}", json={"status": "tested_by_ear"}))
    report = _ok(client.post(f"{EXPORT}/preflight", json={"set_id": record["id"]}))
    error, = report["errors"]
    assert error["code"] == "cue_conflict"
    assert [item["id"] for item in error["occurrences"]] == [first["id"], last["id"]]
    assert _build(client, record, cue_choices={"track0": target["id"]}).status_code == 409
    root, _, notes = _archive(_build(client, record, cue_choices={"track0": first["id"]}))
    marks = root.findall("./COLLECTION/TRACK/POSITION_MARK")
    assert [mark.get("Start") for mark in marks] == ["6.125", "1.375"]
    assert all(mark.get("Num") == "-1" for mark in marks)
    assert "XML cue layout from position 1" in notes

    other, _, _ = _archive(_build(client, record, cue_choices={"track0": last["id"]}))
    assert [mark.get("Start") for mark in other.findall(".//POSITION_MARK")] == ["1.375"]


def test_exports_explicit_memory_loop_with_native_start_and_end(workspace):
    client, record, _ = workspace
    _cue(client, "track0", name="Four-count", kind="loop", time=2.25, end_time=4.125)
    root, _, notes = _archive(_build(client, record))
    mark, = root.findall(".//POSITION_MARK")
    assert mark.attrib == {"Name": "Four-count", "Num": "-1", "Type": "4", "Start": "2.25", "End": "4.125"}
    assert "2.25–4.125 s" in notes


def test_memory_points_and_loops_share_ten_marker_limit(workspace):
    client, record, _ = workspace
    for index in range(5):
        _cue(client, "track0", name=f"Point {index}", kind="memory", time=index)
        _cue(client, "track0", name=f"Loop {index}", kind="loop", time=index, end_time=index + 0.5)
    root, _, _ = _archive(_build(client, record))
    marks = root.findall(".//POSITION_MARK")
    assert len(marks) == 10
    assert sum(mark.get("Type") == "4" for mark in marks) == 5
    assert all(mark.get("Num") == "-1" for mark in marks)

    _cue(client, "track0", name="One more loop", kind="loop", time=5, end_time=6)
    response = _build(client, record)
    assert response.status_code == 409
    report = response.json()["detail"]["preflight"]
    assert report["counts"]["memory_cues"] == 5 and report["counts"]["loops"] == 6
    assert [(error["code"], error["track_id"]) for error in report["errors"]] == [
        ("memory_cue_limit", "track0"),
    ]


def test_export_resolves_only_the_selected_route_variant(workspace):
    client, record, _ = workspace
    first, second, last = record["entries"]

    def variant(source, target, label, cue):
        saved = _ok(client.post("/api/transition-variants", json={
            "name": label,
            "set_id": record["id"], "source_id": source["track_id"], "target_id": target["track_id"],
            "source_entry_id": source["id"], "target_entry_id": target["id"],
            "proposal": {"method": "hard_cut", "source_cue": {"time": cue}},
        }))
        _ok(client.patch(f"/api/transition-variants/{saved['id']}", json={"status": "tested_by_ear"}))
        return saved["id"]

    chosen = variant(first, second, "Chosen edge", 2)
    variant(first, second, "Other take", 3)
    variant(first, last, "Shortcut", 4)
    route = [first["id"], second["id"], last["id"]]
    blocked = _build(client, record, entry_ids=route)
    assert blocked.status_code == 409
    assert [item["code"] for item in blocked.json()["detail"]["preflight"]["errors"]] == ["choose_recipe"]

    response = _build(client, record, entry_ids=route, variant_ids=[chosen, None],
                      cue_choices={"track0": first["id"]})
    root, _, notes = _archive(response)
    assert [mark.get("Start") for mark in root.findall(".//POSITION_MARK")] == ["2"]
    assert "Chosen edge" in notes and "Other take" not in notes and "Shortcut" not in notes
