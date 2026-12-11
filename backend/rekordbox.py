"""Preflight and build a local audio reference package for Rekordbox XML import."""

from collections import defaultdict
from decimal import Decimal
from html import escape
from io import BytesIO
import json
from pathlib import Path
import re
from typing import Annotated, Literal
from xml.etree import ElementTree as ET
from zipfile import ZIP_DEFLATED, ZipFile

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from .media import SourceError, fingerprint_file
from .automation_service import _saved
from .preparation import _graph, get_set, list_cues, list_variants, require_track
from .recommend import settings
from .store import now


SCHEMA_VERSION = "1"
COMPATIBILITY_KEY = "rekordbox_xml_compatibility"
REQUIRED_CHECKS = {
    "playlist_order": "The playlist imports in the expected order, including repeating tracks.",
    "original_audio": "The audio loads from its original path, including filenames with spaces and special characters.",
    "hot_cues": "Hot cues A through H load in the intended slots, times, and colors.",
    "memory_cues": "Memory cues load at the intended times.",
    "loops": "Memory loops load with the intended start and end times.",
}
AUDIO_KINDS = {".mp3": "MP3 File", ".wav": "WAV File", ".aif": "AIFF File",
               ".aiff": "AIFF File", ".flac": "FLAC File"}
XML_UNSUPPORTED = re.compile(r"[^\x09\x0a\x0d\x20-\ud7ff\ue000-\ufffd\U00010000-\U0010ffff]")
RGB_COLOR = re.compile(r"#[0-9a-fA-F]{6}")
HOT_CUE_SLOTS = range(8)
MEMORY_CUE_LIMIT = 10
ExportID = Annotated[str, StringConstraints(min_length=1, max_length=128)]


class PreflightRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    set_id: ExportID
    entry_ids: Annotated[list[ExportID], Field(min_length=1, max_length=150)] | None = None
    variant_ids: Annotated[list[ExportID | None], Field(max_length=149)] | None = None
    cue_choices: Annotated[dict[ExportID, ExportID], Field(max_length=5000)] = Field(default_factory=dict)


class BuildRequest(PreflightRequest):
    mode: Literal["test", "production"] = "test"


class CompatibilityRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^7\.\d+\.\d+(?:[ +_-][A-Za-z0-9.+_-]+)?$",
                                               max_length=40)]
    checks: Annotated[list[Literal["playlist_order", "original_audio", "hot_cues", "memory_cues", "loops"]],
                      Field(max_length=len(REQUIRED_CHECKS))]


def compatibility(store):
    with store.connection() as connection:
        row = connection.execute("SELECT value FROM library_settings WHERE key = ?",
                                 (COMPATIBILITY_KEY,)).fetchone()
    record = json.loads(row[0]) if row else None
    verified = bool(record and record["schema_version"] == SCHEMA_VERSION
                    and set(record["checks"]) == set(REQUIRED_CHECKS))
    return {
        "schema_version": SCHEMA_VERSION,
        "verified": verified,
        "required_checks": [{"id": name, "label": label} for name, label in REQUIRED_CHECKS.items()],
        "record": record,
    }


def save_compatibility(store, request):
    record = {
        "schema_version": SCHEMA_VERSION,
        "version": request.version,
        "checks": [name for name in REQUIRED_CHECKS if name in request.checks],
        "verified_at": now() if set(request.checks) == set(REQUIRED_CHECKS) else None,
    }
    with store.connection(write=True) as connection:
        connection.execute(
            "INSERT INTO library_settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (COMPATIBILITY_KEY, json.dumps(record)),
        )
    return compatibility(store)


def _text(value):
    return XML_UNSUPPORTED.sub("\N{REPLACEMENT CHARACTER}", str(value))


def _seconds(value):
    return format(Decimal(str(value)).normalize(), "f")


def _tonality(key):
    match = re.fullmatch(r"([A-G][b#]?)(?: (major|minor))?", key)
    if not match:
        return key
    note, mode = match.groups()
    return note + ("m" if mode == "minor" else "")


def _package_name(set_name, mode):
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", set_name).strip("-")[:64].rstrip("-") or "set"
    suffix = "-TEST" if mode == "test" else ""
    return f"DJAI-{slug}-rekordbox{suffix}.zip"


def _location(path: Path):
    uri = path.as_uri()
    return uri.replace("file:///", "file://localhost/", 1) if uri.startswith("file:///") else uri


def _track_element(collection, track, source, xml_id):
    attributes = {
        "TrackID": str(xml_id),
        "Name": _text(track["title"]),
        "Artist": _text(track.get("artist") or ""),
        "Genre": _text(track.get("genre") or ""),
        "Mix": _text(track.get("version") or ""),
        "Kind": AUDIO_KINDS[source.path.suffix.lower()],
        "Size": str(source.signature[2]),
        "TotalTime": str(round(track["duration"])),
        "Location": _location(source.path),
    }
    if track.get("bpm") is not None:
        bpm = Decimal(str(track["bpm"]))
        attributes["AverageBpm"] = format(bpm, f".{max(2, -bpm.as_tuple().exponent)}f")
    if track.get("key"):
        attributes["Tonality"] = _text(_tonality(track["key"]))
    return ET.SubElement(collection, "TRACK", attributes)


def render_xml(set_name, rows, selected, mode):
    root = ET.Element("DJ_PLAYLISTS", Version="1.0.0")
    ET.SubElement(root, "PRODUCT", Name="DJAI", Version=SCHEMA_VERSION, Company="DJAI")
    collection = ET.SubElement(root, "COLLECTION", Entries=str(len(selected)))
    ids = {}
    for track_id, row in selected.items():
        xml_id = len(ids) + 1
        ids[track_id] = xml_id
        track = _track_element(collection, row["track"], row["source"], xml_id)
        for mark in row["marks"]:
            ET.SubElement(track, "POSITION_MARK", mark)

    playlists = ET.SubElement(root, "PLAYLISTS")
    folder = ET.SubElement(playlists, "NODE", Name="ROOT", Type="0", Count="1")
    name = f"DJAI TEST — {set_name}" if mode == "test" else set_name
    playlist = ET.SubElement(folder, "NODE", Name=_text(name), Type="1", KeyType="0", Entries=str(len(rows)))
    for row in rows:
        ET.SubElement(playlist, "TRACK", Key=str(ids[row["track_id"]]))
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def _snapshot(store, request):
    with store.connection() as connection:
        set_id = request.set_id
        record = get_set(connection, set_id)
        graph = _graph(connection, record)
        edges = {(edge["source_entry_id"], edge["target_entry_id"]): edge for edge in graph["edges"]}
        if request.entry_ids is not None:
            nodes = {node["id"]: node for node in graph["nodes"]}
            ids = request.entry_ids
            if len(set(ids)) != len(ids) or any(entry_id not in nodes for entry_id in ids):
                raise HTTPException(422, "Select distinct occurrences from the current set.")
            if any(pair not in edges for pair in zip(ids, ids[1:])):
                raise HTTPException(422, "Connect each adjacent occurrence in the selected route before exporting.")
            record = {**record, "entries": [{**nodes[key], "position": index} for index, key in enumerate(ids)]}
        ids = [entry["id"] for entry in record["entries"]]
        route_pairs = list(zip(ids, ids[1:]))
        picked = request.variant_ids
        if picked is not None and len(picked) != len(route_pairs):
            raise HTTPException(422, "Choose one recipe or leave it unset for each route connection.")
        if picked is not None:
            for pair, key in zip(route_pairs, picked):
                if key is not None and all(item["id"] != key for item in edges[pair]["variants"]):
                    raise HTTPException(422, "A selected recipe belongs to a different connection.")
        catalog = {
            track_id: (require_track(connection, track_id), list_cues(connection, track_id))
            for track_id in dict.fromkeys(entry["track_id"] for entry in record["entries"])
        }
        variants = list_variants(connection, set_id=set_id)
        chosen = dict(zip(route_pairs, picked or [None] * len(route_pairs)))
        kept = []
        for variant in variants:
            if variant["source_id"] not in catalog or variant["target_id"] not in catalog:
                continue
            pair = (variant["source_entry_id"], variant["target_entry_id"])
            if None not in pair and pair not in chosen:
                continue
            if None in pair and (request.entry_ids is not None or picked is not None):
                continue
            automation = _saved(connection, variant["id"])["recipe"] if variant.get("automation_revision") else None
            kept.append({**variant, "automation": automation})
        groups = defaultdict(list)
        for variant in kept:
            groups[(variant["source_entry_id"], variant["target_entry_id"])].append(variant)
        issues = []
        selected = []
        for pair, options in groups.items():
            if pair not in chosen:
                selected.extend(options)
                continue
            if chosen[pair] is not None:
                selected.extend(item for item in options if item["id"] == chosen[pair])
                continue
            executable = [variant for variant in options if variant["automation"] is not None]
            if len(executable) > 1 or (not executable and len(options) > 1):
                entries = {entry["id"]: entry for entry in record["entries"]}
                titles = [catalog[entries[entry_id]["track_id"]][0]["title"] for entry_id in pair]
                issues.append(_issue("choose_recipe", f"Choose one recipe for {' → '.join(titles)} in Route rehearsal."))
            else:
                selected.extend(executable or options)
    return record, catalog, selected, route_pairs, issues


def _tested_cues(variants):
    cues = defaultdict(list)
    for variant in variants:
        if variant["status"] != "tested_by_ear" or any(
            variant[field] is None for field in ("source_entry_id", "target_entry_id")
        ):
            continue
        for side in ("source", "target"):
            entry_id = variant[f"{side}_entry_id"]
            proposal = variant["proposal"] or {}
            cue = proposal.get(f"{side}_cue")
            if entry_id is not None and cue is not None:
                role = "Exit" if side == "source" else "Entry"
                cues[entry_id].append({
                    "name": f"{role} · {variant['name']}", "time": cue["time"], "kind": "memory",
                })
    return cues


def _marks(cues):
    marks = []
    memory_times = set()
    for cue in cues:
        kind = cue["kind"]
        if kind == "hot":
            number = cue["slot"]
            if not _valid_hot_slot(number):
                continue  # Preflight reports invalid slots and blocks the package.
        else:
            number = -1
            identity = (kind, cue["time"], cue.get("end_time"))
            if identity in memory_times:
                continue
            memory_times.add(identity)
        mark = {"Name": _text(cue["name"]), "Type": "4" if kind == "loop" else "0",
                "Start": _seconds(cue["time"]), "Num": str(number)}
        if kind == "loop":
            mark["End"] = _seconds(cue["end_time"])
        color = cue.get("color") or ""
        if kind == "hot" and RGB_COLOR.fullmatch(color):
            for channel, start in (("Red", 1), ("Green", 3), ("Blue", 5)):
                mark[channel] = str(int(color[start:start + 2], 16))
        marks.append(mark)
    return sorted(marks, key=lambda mark: (Decimal(mark["Start"]), int(mark["Num"])))


def _valid_hot_slot(slot):
    return type(slot) is int and slot in HOT_CUE_SLOTS


def _mark_signature(marks):
    return frozenset(tuple(sorted(mark.items())) for mark in marks)


def _occurrence_choices(rows):
    choices = []
    for row in rows:
        label = f"Position {row['position'] + 1} — {row['track']['title']}"
        cues = [{"name": cue["name"], "time": cue["time"]} for cue in row["extra_cues"]]
        if cues:
            label += " · " + ", ".join(f"{_seconds(cue['time'])} s" for cue in cues)
        choices.append({"id": row["id"], "position": row["position"], "label": label, "cues": cues})
    return choices


def _issue(code, message, **context):
    return {"code": code, "message": message, **context}


def _source(media, track_id):
    source, _ = media.source_and_track(track_id)
    if source.path.suffix.lower() not in AUDIO_KINDS:
        raise SourceError("Use the original MP3, WAV, AIFF or FLAC audio.", "invalid")
    source.check()
    try:
        actual, signature = fingerprint_file(source.path)
    except OSError as exc:
        raise SourceError("The audio file is unavailable. Reconnect its drive or relink it.") from exc
    if actual != source.fingerprint or signature != source.signature:
        raise SourceError("The file changed. Relink a copy of the original audio.", "changed")
    return source


def preflight(store, media, request):
    record, catalog, variants, route_pairs, errors = _snapshot(store, request)
    warnings = []
    if not record["entries"]:
        errors.append(_issue("empty_set", "Add at least one track to the set."))
    tested_cues = _tested_cues(variants)
    sources = {}
    hot_cue_count = 0
    for track_id, (track, track_cues) in catalog.items():
        hot_slots = [cue["slot"] for cue in track_cues if cue["kind"] == "hot"]
        hot_cue_count += len(hot_slots)
        if len(hot_slots) > len(HOT_CUE_SLOTS):
            errors.append(_issue("hot_cue_limit", f"{track['title']} has more than eight hot cues.",
                                 track_id=track_id))
        elif any(not _valid_hot_slot(slot) for slot in hot_slots) or len(set(hot_slots)) != len(hot_slots):
            errors.append(_issue("hot_cue_slot", f"{track['title']} needs a distinct slot from A to H for each hot cue.",
                                 track_id=track_id))
        if track.get("is_demo"):
            errors.append(_issue("demo_track", f"{track['title']} is a demo track. Replace it with a local audio track.",
                                 track_id=track_id))
            continue
        try:
            sources[track_id] = _source(media, track_id)
        except SourceError as error:
            errors.append(_issue(f"source_{error.status}", f"{track['title']}: {error}", track_id=track_id))
        except HTTPException as error:
            if error.status_code != 404:
                raise
            errors.append(_issue("source_missing", f"{track['title']} is no longer in the library.", track_id=track_id))

    rows, groups, selected = [], defaultdict(list), {}
    for entry in record["entries"]:
        track_id = entry["track_id"]
        track, track_cues = catalog[track_id]
        extra_cues = tested_cues[entry["id"]]
        cues = track_cues + extra_cues
        row = {**entry, "track": track, "source": sources.get(track_id), "extra_cues": extra_cues,
               "marks": _marks(cues)}
        rows.append(row)
        groups[track_id].append(row)
    for track_id, occurrences in groups.items():
        chosen_id = request.cue_choices.get(track_id)
        chosen = next((item for item in occurrences if item["id"] == chosen_id), None)
        track_name = occurrences[0]["track"]["title"]
        conflict = len({_mark_signature(item["marks"]) for item in occurrences}) > 1
        if chosen_id is not None and chosen is None:
            errors.append(_issue("invalid_cue_choice", f"Choose a current occurrence for {track_name}.",
                                 track_id=track_id, occurrences=_occurrence_choices(occurrences)))
        elif conflict and chosen is None:
            errors.append(_issue("cue_conflict", f"{track_name} has different cues across the set. "
                                 "Choose the occurrence whose markers should be applied to the audio track.",
                                 track_id=track_id, occurrences=_occurrence_choices(occurrences)))
        chosen = chosen or occurrences[0]
        selected[track_id] = chosen
        memory = sum(mark["Num"] == "-1" for mark in chosen["marks"])
        if memory > MEMORY_CUE_LIMIT:
            errors.append(_issue("memory_cue_limit", f"{track_name} has more than ten combined memory cues and loops.",
                                 track_id=track_id))

    for track_id in request.cue_choices.keys() - groups.keys():
        errors.append(_issue("invalid_cue_choice", "A selected cue occurrence belongs to a track outside the set.",
                             track_id=track_id))
    marks = [mark for row in selected.values() for mark in row["marks"]]
    state = compatibility(store)
    if not state["verified"]:
        warnings.append(_issue("compatibility_unverified", "Use the test package to validate this XML in Rekordbox 7."))
    if variants:
        warnings.append(_issue("performance_notes", "Transition instructions and draft cue estimates are in the companion notes."))
    prepared = {(variant["source_entry_id"], variant["target_entry_id"]) for variant in variants}
    unprepared = sum(pair not in prepared for pair in route_pairs)
    if unprepared:
        warnings.append(_issue("unprepared_edges", f"{unprepared} route connections have no saved transition recipe."))
    if any(variant["status"] != "tested_by_ear" for variant in variants):
        warnings.append(_issue("unverified_edges", "Rehearse and verify draft transitions before relying on them live."))
    warnings.append(_issue("beatgrids", "Check each beatgrid in Rekordbox before performing."))
    report = {
        "ready": not errors,
        "production_ready": not errors and state["verified"],
        "errors": errors,
        "warnings": warnings,
        "compatibility": state,
        "counts": {
            "tracks": len(catalog),
            "playlist_entries": len(rows),
            "hot_cues": hot_cue_count,
            "memory_cues": sum(mark["Num"] == "-1" and mark["Type"] == "0" for mark in marks),
            "loops": sum(mark["Type"] == "4" for mark in marks),
        },
    }
    return report, record, rows, selected, variants


IMPORT_STEPS = (
    "Extract the ZIP on the computer running Rekordbox. Keep the original audio at its current absolute paths "
    "and reconnect any drives used by the set.",
    "Open Rekordbox 7 in Export mode. In Preferences, find the rekordbox xml settings, "
    "set Imported Library to the extracted rekordbox.xml, then enable the rekordbox xml item in the layout "
    "settings if it is hidden.",
    "In the rekordbox xml browser, expand Playlists and import the DJAI playlist into your collection. "
    "Test first in a separate library or after making a Rekordbox library backup.",
    "Check that the files load, the playlist order and repeated entries match the track list, and each "
    "exported cue and loop lands on the intended audio. Verify beatgrids and practice the transition settings below.",
)


def _html(value):
    return escape(_text(value))


def _display_settings(performance):
    if not isinstance(performance, dict):
        return "Deck settings to be verified"
    values = []
    if type(performance.get("bpm")) in (int, float):
        values.append(f"{performance['bpm']:g} BPM")
    if isinstance(performance.get("key"), str):
        values.append(performance["key"])
    if type(performance.get("key_shift")) is int:
        values.append(f"{performance['key_shift']:+d} semitones")
    return _html(" · ".join(values) or "Deck settings to be verified")


def _marker_notes(row):
    lines = []
    for mark in row["marks"]:
        kind = "Hot cue " + chr(65 + int(mark["Num"])) if mark["Num"] != "-1" else "Memory cue"
        marker_time = f"{mark['Start']} s"
        color = ""
        if "Red" in mark:
            color = " · #" + "".join(f"{int(mark[channel]):02X}" for channel in ("Red", "Green", "Blue"))
        if mark["Type"] == "4":
            kind = "Memory loop"
            marker_time = f"{mark['Start']}–{mark['End']} s"
        lines.append(f"<li>{kind} · {_html(mark['Name'])} · {marker_time}{color}</li>")
    return "<ul>" + "".join(lines) + "</ul>" if lines else "<p>No exported markers.</p>"


def _variant_notes(variant, entries, tracks):
    proposal = variant["proposal"] or {}
    labels = []
    setup = []
    for side, role in (("source", "Outgoing"), ("target", "Incoming")):
        entry = entries.get(variant[f"{side}_entry_id"])
        track = tracks[variant[f"{side}_id"]]["track"]
        title = _html(track["title"])
        labels.append(f"{entry['position'] + 1}. {title}" if entry else title)
        cue = proposal.get(f"{side}_cue")
        detail = f"{_seconds(cue['time'])} s" if cue else ""
        if cue and isinstance(cue.get("label"), str):
            detail += f" · {_html(cue['label'])}"
        deck = _display_settings(proposal.get(f"{side}_settings"))
        setup.append(f"<li>{role} deck · {deck}" + (f" · cue {detail}" if detail else "") + "</li>")
    steps = proposal.get("recipe")
    recipe = ""
    if isinstance(steps, list):
        recipe = "".join(f"<li>{_html(step)}</li>" for step in steps if isinstance(step, str))
    status = variant["status"].replace("_", " ")
    method = proposal.get("method", "").replace("_", " ")
    method = f" · {_html(method)}" if method else ""
    notes = f"<p>{_html(variant['notes'])}</p>" if variant["notes"] else ""
    recipe_html = f"<ol>{recipe}</ol>" if recipe else ""
    automation = _automation_notes(variant.get("automation"))
    return (f"<section><h3>{_html(variant['name'])}</h3><p>{' → '.join(labels)} · {_html(status)}{method}</p>"
            f"<ul>{''.join(setup)}</ul>{recipe_html}{automation}{notes}</section>")


def _automation_notes(recipe):
    if recipe is None:
        return ""
    duration = _seconds(recipe["duration"])
    handoff = _seconds(recipe["handoff"])
    start = _seconds(recipe["target_start"])
    items = [f"<h4>DJAI automation</h4><p>Timeline {duration} s · incoming starts {start} s · handoff {handoff} s. "
             "Recreate these actions manually in Rekordbox. The XML carries supported cue markers.</p>"]
    for side, name in (("source", "Outgoing"), ("target", "Incoming")):
        deck = recipe[side]
        key_lock = "on" if deck["key_lock"] else "off"
        items.append(f"<p>{name} deck · key lock {key_lock}</p><ul>")
        if loop := deck["loop"]:
            items.append(f"<li>Loop {_seconds(loop['start'])}–{_seconds(loop['end'])} s in the recording, "
                         f"active {_seconds(loop['from_time'])}–{_seconds(loop['to_time'])} s on the timeline.</li>")
        for lane in deck["lanes"]:
            if lane["enabled"]:
                label = _html(lane["parameter"].replace("_", " "))
                points = ", ".join(f"{_seconds(point['time'])} s → {_seconds(point['value'])} ({_html(point['curve'])})"
                                   for point in lane["points"])
                items.append(f"<li>{label} · {points}</li>")
        items.append("</ul>")
    return "".join(items)


def render_notes(record, rows, selected, variants, state, mode):
    name = _html(record["name"])
    if mode == "test":
        purpose = "Test export · Verify in Rekordbox 7 before relying on this package for a performance."
    else:
        version = _html(state["record"]["version"])
        purpose = f"Production export · The DJ recorded a successful test in Rekordbox {version}."
    import_steps = "".join(f"<li>{step}</li>" for step in IMPORT_STEPS)
    checks = "".join(f"<li>{label}</li>" for label in REQUIRED_CHECKS.values())
    guide = [f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{name} · DJAI performance notes</title>
<style>
body {{ color: #20201c; max-width: 48rem; padding: 1.5rem; margin: auto;
       font: 1rem/1.5 system-ui, sans-serif; }}
section {{ padding: .5rem 0; border-top: 1px solid #c9c5bd; }}
h2 {{ margin-top: 2rem; }} code {{ overflow-wrap: anywhere; }}
li {{ margin-block: .3rem; }} p {{ white-space: pre-wrap; }}
</style>
</head>
<body>
<h1>{name}</h1>
<p>{purpose}</p>
<h2>Import and verify</h2>
<ol>{import_steps}</ol>
<p>The XML links to the original audio files. Deck settings below are for manual performance. Use Rekordbox to
analyze and verify beatgrids and to export to your device.</p>
<h3>Rekordbox 7 test checklist</h3>
<ul>{checks}</ul>
<h2>Track order</h2>
<ol>"""]
    for row in rows:
        track = row["track"]
        audio = _html(row["source"].path)
        title = _html(track["title"])
        artist = f" · {_html(track['artist'])}" if track.get("artist") else ""
        position = selected[row["track_id"]]["position"]
        reference = f"<p>XML cue layout from position {position + 1}.</p>" if position != row["position"] else ""
        deck = _display_settings(settings(track))
        guide.append(
            f"<li><strong>{title}{artist}</strong><br><code>{audio}</code><br>{deck}{reference}</li>"
        )
    guide.append("</ol><h2>Markers in the XML</h2>")
    for row in selected.values():
        guide.append(f"<section><h3>{_html(row['track']['title'])}</h3>{_marker_notes(row)}</section>")
    entries = {row["id"]: row for row in rows}
    if variants:
        guide.append("<h2>Transition variants</h2>")
        guide.extend(_variant_notes(variant, entries, selected) for variant in variants)
    guide.append("</body></html>")
    return "\n".join(guide)


def _zip(record, rows, selected, variants, state, mode):
    data = BytesIO()
    with ZipFile(data, "w", compression=ZIP_DEFLATED) as package:
        package.writestr("rekordbox.xml", render_xml(record["name"], rows, selected, mode))
        package.writestr("performance-notes.html", render_notes(record, rows, selected, variants, state, mode))
    return data.getvalue()


def register_rekordbox(app, store, media):
    router = APIRouter(prefix="/api/export/rekordbox")

    @router.get("/compatibility")
    def read_compatibility():
        return compatibility(store)

    @router.post("/compatibility")
    def record_compatibility(request: CompatibilityRequest):
        return save_compatibility(store, request)

    @router.post("/preflight")
    def export_preflight(request: PreflightRequest):
        report, *_ = preflight(store, media, request)
        return report

    @router.post("/build", response_class=Response)
    def build_package(request: BuildRequest):
        report, record, rows, selected, variants = preflight(store, media, request)
        if not report["ready"]:
            raise HTTPException(409, {"message": "Resolve the preflight issues before exporting.",
                                      "preflight": report})
        if request.mode == "production" and not report["production_ready"]:
            raise HTTPException(409, {"message": "Record a successful Rekordbox 7 test before production export.",
                                      "preflight": report})
        data = _zip(record, rows, selected, variants, report["compatibility"], request.mode)
        for row in selected.values():
            try:
                row["source"].check()
            except SourceError as error:
                raise HTTPException(409, {"message": f"{row['track']['title']}: {error}"}) from error
        headers = {
            "Content-Disposition": f'attachment; filename="{_package_name(record["name"], request.mode)}"',
            "Cache-Control": "private, no-store",
        }
        return Response(data, media_type="application/zip", headers=headers)

    app.include_router(router)
