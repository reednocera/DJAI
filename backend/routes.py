"""Compile selected occurrence routes and render them through the automation engine."""

from collections import Counter
from hashlib import sha256
import json
from math import isfinite
from typing import Annotated, Literal
import wave

from fastapi import APIRouter, FastAPI, HTTPException, Request
import numpy as np
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .audio import AudioError, _check_cancel, _run_audio_tool
from .automation import AutomationRecipe, LANE_LIMITS, SAMPLE_RATE, _frame, control, render_automation
from .automation_service import _saved
from .media import MediaService, SourceError, require_source, stream_file
from .preparation import Reference, _graph, get_set, require_track
from .rehearsal import RehearsalService

MAX_OCCURRENCES = 150
MAX_ROUTE_SECONDS = 90 * 60
FRAME_BYTES = 4
CHUNK_FRAMES = 65_536
JOIN_PARAMETERS = ("tempo_ratio", "pitch", "gain", "low_db", "mid_db", "high_db", "lowpass_hz", "highpass_hz")
Mode = Literal["transitions", "full"]
Format = Literal["wav", "mp3"]


class RouteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    entry_ids: Annotated[list[Reference], Field(min_length=1, max_length=MAX_OCCURRENCES)] | None = None
    variant_ids: Annotated[list[Reference | None], Field(max_length=MAX_OCCURRENCES - 1)] | None = None
    mode: Mode = "full"


class RouteRenderRequest(RouteRequest):
    format: Format = "wav"


def _tempo_frames(deck, start, end):
    lane = next((lane for lane in deck.lanes if lane.enabled and lane.parameter == "tempo_ratio"), None)
    if lane is None:
        return end - start
    if len(lane.points) == 1:
        return np.float64(np.float32(lane.points[0].value)) * (end - start)
    frames = 0.0
    for position in range(start, end, CHUNK_FRAMES):
        times = np.arange(position, min(position + CHUNK_FRAMES, end), dtype=np.float64) / SAMPLE_RATE
        frames += float(np.sum(control(deck, "tempo_ratio", times), dtype=np.float64))
    return frames


def _boundaries(recipe):
    outgoing = _frame(recipe.source_cue) - _tempo_frames(recipe.source, 0, _frame(recipe.handoff))
    incoming = _frame(recipe.target_cue) + _tempo_frames(
        recipe.target, _frame(recipe.target_start), _frame(recipe.duration),
    )
    return round(outgoing), round(incoming)


def _non_neutral(deck, position):
    at = np.array([position])
    return [
        parameter for parameter in JOIN_PARAMETERS
        if abs(float(control(deck, parameter, at)[0]) - LANE_LIMITS[parameter][2]) > 1e-4
    ]


def _unfinished_tail(deck, start, end, duration, *, echo_default=0):
    for parameter, tail, default in (("echo", 2.25, echo_default), ("reverb", 1.013, 0)):
        first = max(start, duration - tail)
        if first >= end:
            continue
        lane = next((lane for lane in deck.lanes if lane.enabled and lane.parameter == parameter), None)
        relevant = [] if lane is None else [point.time for point in lane.points if first < point.time < end]
        # A monotone lane segment can exceed zero only if one of its endpoints does.
        times = np.array([first, *relevant, max(first, end - 1 / SAMPLE_RATE)])
        if np.any(control(deck, parameter, times, default) > 0):
            return parameter
    return None


def _issue(severity, code, message, *, entry_id=None, edge_id=None):
    return {"severity": severity, "code": code, "message": message, "entry_id": entry_id, "edge_id": edge_id}


def _recordings(connection, selected):
    tracks = {}
    for node in selected:
        track_id = node["track_id"]
        if track_id not in tracks:
            tracks[track_id] = require_track(connection, track_id)
    classification_available = connection.execute(
        "SELECT 1 FROM sqlite_schema WHERE type='table' AND name='track_classification'",
    ).fetchone()
    if classification_available:
        for track in tracks.values():
            row = connection.execute(
                "SELECT category.name FROM track_classification AS assignment "
                "JOIN classification_categories AS category ON category.id = assignment.primary_id "
                "WHERE assignment.track_id = ?", (track["id"],),
            ).fetchone()
            track["classification"] = row[0] if row else None
    return tracks


def _select_edges(connection, graph, selected, requested):
    indexes = {(edge["source_entry_id"], edge["target_entry_id"]): edge for edge in graph["edges"]}
    count = max(0, len(selected) - 1)
    if requested is not None and len(requested) != count:
        raise HTTPException(422, "Provide one variant ID or null for each connection in the route.")
    requested = requested if requested is not None else [None] * count
    result = []
    for variant_id, (left, right) in zip(requested, zip(selected, selected[1:])):
        edge = indexes.get((left["id"], right["id"]))
        if edge is None:
            raise HTTPException(422, f"Connect {left['title']} to {right['title']} before selecting this route.")
        variants = {variant["id"]: variant for variant in edge["variants"]}
        if variant_id is not None and variant_id not in variants:
            raise HTTPException(422, "A selected recipe belongs to a different connection.")
        saved = {key: _saved(connection, key) for key in variants}
        executable = [key for key, value in saved.items() if value["recipe"] is not None]
        chosen = variant_id if variant_id is not None else executable[0] if len(executable) == 1 else None
        result.append((
            {"id": edge["id"], "source_entry_id": left["id"], "target_entry_id": right["id"],
             "variant_id": chosen,
             "candidates": [
                 {"id": key, "name": item.get("name"), "revision": saved[key]["revision"],
                  "executable": key in executable}
                 for key, item in variants.items()
             ]},
            variants.get(chosen),
            saved.get(chosen),
        ))
    return result


def _finite_number(value):
    return value if type(value) in (int, float) and isfinite(value) else None


def _duration(track):
    value = _finite_number(track.get("duration"))
    return value if value is not None and value > 0 else None


def _entry_summary(node, track):
    analysis = track.get("analysis") or {}
    if not isinstance(analysis, dict):
        analysis = {}
    return {
        **node, "duration": _duration(track), "bpm": _finite_number(track.get("bpm")),
        "energy": _finite_number(track.get("energy")), "classification": track.get("classification"),
        "familiarity": _finite_number(track.get("familiarity")),
        "vocal_density": _finite_number(analysis.get("vocal_density")),
    }


def _original(track_id, first, last):
    return {"kind": "original", "track_id": track_id, "start_frame": first, "frames": max(0, last - first)}


def _actions_for_full(selected, tracks, clips, issues):
    actions = []
    for index, node in enumerate(selected):
        track_id = node["track_id"]
        duration = _frame(tracks[track_id]["duration"])
        previous = clips[index - 1] if index else None
        next_clip = clips[index] if index < len(clips) else None
        entry = previous["target_end_frame"] if previous else 0
        exit = next_clip["source_start_frame"] if next_clip else duration
        if previous and entry > duration + 1:
            issues.append(_issue("blocker", "ending_after_recording",
                                 f"Shorten the incoming timeline on {node['title']} so it ends inside the recording.",
                                 entry_id=node["id"], edge_id=previous["edge_id"]))
        if previous and next_clip and entry > exit + 1:
            issues.append(_issue("blocker", "overlapping_edge_windows",
                                 f"Move or shorten the automation around {node['title']}. Its outgoing transition "
                                 "starts before its incoming transition finishes in original recording time.",
                                 entry_id=node["id"], edge_id=next_clip["edge_id"]))
        if not previous and exit < 0:
            issues.append(_issue("warning", "initial_silence",
                                 f"The first automation begins before {node['title']}. Its silent lead-in is retained.",
                                 entry_id=node["id"]))
        if next_clip and (previous or exit > 0):
            recipe = AutomationRecipe.model_validate(next_clip["recipe"])
            parameters = _non_neutral(recipe.source, 0)
            if parameters or (recipe.source.loop and recipe.source.loop.from_time == 0):
                issues.append(_issue("blocker", "outgoing_join_state",
                                     f"Start {node['title']}'s outgoing automation from its original settings "
                                     "and activate loops after the start for continuous rehearsal.",
                                     entry_id=node["id"], edge_id=next_clip["edge_id"]))
        if previous and (next_clip or entry < duration):
            recipe = AutomationRecipe.model_validate(previous["recipe"])
            endpoint = (_frame(recipe.duration) - 1) / SAMPLE_RATE
            parameters = _non_neutral(recipe.target, endpoint)
            if parameters or (recipe.target.loop and recipe.target.loop.to_time == recipe.duration):
                issues.append(_issue("blocker", "incoming_join_state",
                                     f"End {node['title']}'s incoming automation at its original settings "
                                     "and release loops before the end for continuous rehearsal.",
                                     entry_id=node["id"], edge_id=previous["edge_id"]))
        if exit > entry:
            actions.append(_original(track_id, entry, exit))
        if next_clip:
            recipe = AutomationRecipe.model_validate(next_clip["recipe"])
            echo = 0.65 if recipe.method == "echo_out" else 0
            if (_unfinished_tail(recipe.source, 0, recipe.handoff, recipe.duration, echo_default=echo)
                    or _unfinished_tail(recipe.target, recipe.target_start, recipe.duration, recipe.duration)):
                issues.append(_issue("blocker", "effect_tail",
                                     f"Leave room for effect tails at the end of the transition after "
                                     f"{node['title']} or use transition-only rehearsal.",
                                     entry_id=node["id"], edge_id=next_clip["edge_id"]))
            actions.append(next_clip)
    return actions


def compile_route(media: MediaService, set_id: str, request: RouteRequest):
    """Return the public plan and the exact private render actions on its sample clock."""
    with media.store.connection() as connection:
        record = get_set(connection, set_id)
        graph = _graph(connection, record)
        entry_ids = request.entry_ids if request.entry_ids is not None else [
            entry["id"] for entry in record["entries"]
        ]
        if len(entry_ids) > MAX_OCCURRENCES:
            raise HTTPException(422, f"Choose a route of at most {MAX_OCCURRENCES} occurrences.")
        if len(set(entry_ids)) != len(entry_ids):
            raise HTTPException(422, "Choose each occurrence at most once. Add a new occurrence to repeat a recording.")
        all_nodes = {node["id"]: node for node in graph["nodes"]}
        if any(entry_id not in all_nodes for entry_id in entry_ids):
            raise HTTPException(422, "Choose occurrences from this set's graph.")
        selected = [all_nodes[entry_id] for entry_id in entry_ids]
        tracks = _recordings(connection, selected)
        edges = _select_edges(connection, graph, selected, request.variant_ids)

    issues, public_edges, clips = [], [], []
    repeats = Counter(node["track_id"] for node in selected)
    if any(count > 1 for count in repeats.values()):
        issues.append(_issue("warning", "repeated_recording", "This route repeats a recording at distinct occurrences."))
    if not selected or (request.mode == "transitions" and len(selected) < 2):
        issues.append(_issue("blocker", "empty_route", "Choose a route containing playable occurrences for this mode."))

    for track_id, track in tracks.items():
        if _duration(track) is None:
            issues.append(_issue("blocker", "missing_duration",
                                 f"Analyze {track['title']} or relink its recording to determine its duration."))
        try:
            _, _, source = media._find(track_id)
            if source is None:
                raise SourceError("No source audio is linked.")
            source.check()
        except SourceError as exc:
            issues.append(_issue("blocker", "missing_media", f"{track['title']}: {exc}"))
    for index, (edge, variant, saved) in enumerate(edges):
        left, right = selected[index:index + 2]
        source, target = (tracks[node["track_id"]] for node in (left, right))
        label = f"{left['title']} → {right['title']}"
        public_edges.append(edge)
        if saved is None or saved["recipe"] is None:
            choose = len(edge["candidates"]) > 1 and variant is None
            issues.append(_issue("blocker", "choose_recipe" if choose else "unprepared",
                                 f"Choose a recipe for {label}." if choose else f"Save executable automation for {label}.",
                                 edge_id=edge["id"]))
            continue
        if _duration(source) is None or _duration(target) is None:
            continue
        try:
            recipe = AutomationRecipe.model_validate(saved["recipe"])
            recipe.validate_durations(source["duration"], target["duration"])
        except (ValidationError, AudioError):
            issues.append(_issue("blocker", "invalid_recipe",
                                 f"Reopen {label} and correct its automation before rehearsal.", edge_id=edge["id"]))
            continue
        if variant.get("status") != "tested_by_ear":
            issues.append(_issue("warning", "unverified_recipe", f"{label} has not been marked tested by ear.",
                                 edge_id=edge["id"]))
        outgoing_start, incoming_end = _boundaries(recipe)
        frames = _frame(recipe.duration)
        edge.update(method=recipe.method, duration=frames / SAMPLE_RATE, revision=saved["revision"],
                    status=variant.get("status"), difficulty=(variant.get("proposal") or {}).get("difficulty"))
        clips.append({"kind": "automation", "edge_id": edge["id"], "frames": frames,
                      "source_id": source["id"], "target_id": target["id"], "revision": saved["revision"],
                      "source_start_frame": outgoing_start, "target_end_frame": incoming_end,
                      "recipe": saved["recipe"]})
    actions = []
    if selected and len(clips) == len(edges) and not any(issue["code"] == "missing_duration" for issue in issues):
        actions = clips if request.mode == "transitions" else _actions_for_full(selected, tracks, clips, issues)
    frames = sum(action["frames"] for action in actions)
    if frames > MAX_ROUTE_SECONDS * SAMPLE_RATE:
        issues.append(_issue("blocker", "route_limit",
                             f"Choose a route of at most {MAX_ROUTE_SECONDS // 60} minutes per render."))
    offset = 0
    markers = []
    for action in actions:
        if action["kind"] == "automation":
            recipe = action["recipe"]
            markers.append({"edge_id": action["edge_id"], "start": offset / SAMPLE_RATE,
                            "handoff": (offset + _frame(recipe["handoff"])) / SAMPLE_RATE})
        offset += action["frames"]
    timeline_valid = not any(issue["code"] in ("overlapping_edge_windows", "ending_after_recording")
                             for issue in issues)
    renderable = bool(frames) and not any(issue["severity"] == "blocker" for issue in issues)
    plan = {
        "set_id": set_id, "set_revision": graph["revision"], "mode": request.mode, "entry_ids": entry_ids,
        "entries": [_entry_summary(node, tracks[node["track_id"]]) for node in selected],
        "edges": public_edges, "markers": markers if timeline_valid else [],
        "duration": frames / SAMPLE_RATE if frames and timeline_valid else None,
        "issues": issues, "renderable": renderable,
    }
    return plan, actions


def _copy_wav(wav_path, writer, frames, cancel, *, tolerance=0):
    with wave.open(str(wav_path), "rb") as reader:
        if (reader.getframerate(), reader.getnchannels(), reader.getsampwidth()) != (SAMPLE_RATE, 2, 2):
            raise AudioError("A route segment has an unexpected PCM format.")
        available = reader.getnframes()
        if available + tolerance < frames:
            raise AudioError("A recording ended before its planned route position. Relink or adjust its cue.")
        for offset in range(0, frames, CHUNK_FRAMES):
            _check_cancel(cancel)
            count = min(frames - offset, CHUNK_FRAMES)
            chunk = reader.readframes(count)
            writer.writeframesraw(chunk.ljust(count * FRAME_BYTES, b"\0"))


def _decode_original(media, start_frame, frames, path, cancel):
    _run_audio_tool(
        ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{start_frame / SAMPLE_RATE:.9f}", *media.input_options(),
         "-map", "0:a:0", "-vn", "-ac", "2", "-ar", str(SAMPLE_RATE), "-t", f"{frames / SAMPLE_RATE:.9f}",
         "-c:a", "pcm_s16le", "-y", str(path)],
        timeout=120, cancel=cancel,
    )
    media.check()


class RouteRenderer(RehearsalService):
    artifacts = ("mix.audio",)
    cache_name = "route-cache"
    render_version = "v1"
    cache_budget_bytes = 2 * 1024**3

    def create(self, set_id, request):
        plan, actions = compile_route(self.media, set_id, request)
        if not plan["renderable"]:
            blockers = [issue["message"] for issue in plan["issues"] if issue["severity"] == "blocker"]
            raise HTTPException(409, " ".join(blockers))
        sources = {node["track_id"]: None for node in plan["entries"]}
        for track_id in sources:
            sources[track_id], _ = require_source(self.media, track_id)
        identity = [self.render_version, request.format, plan, actions,
                    {key: value.fingerprint for key, value in sources.items()}]
        job_id = sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
        return self.submit({
            "id": job_id, "status": "pending", "error": None, "plan": plan, "actions": actions,
            "format": request.format, "audio_url": f"/api/route-renders/{job_id}/audio",
        }, sources, None)

    def render_artifacts(self, job, sources, _target, pending):
        wav_path = pending / ("assembled.wav" if job.data["format"] == "mp3" else "mix.audio")
        segment_path = pending / "segment.wav"
        with wave.open(str(wav_path), "wb") as writer:
            writer.setnchannels(2)
            writer.setsampwidth(2)
            writer.setframerate(SAMPLE_RATE)
            for action in job.data["actions"]:
                _check_cancel(job.cancel)
                frames = action["frames"]
                tolerance = 0
                if action["kind"] == "automation":
                    recipe = AutomationRecipe.model_validate(action["recipe"])
                    metrics = render_automation(sources[action["source_id"]], sources[action["target_id"]],
                                                recipe, segment_path, job.cancel)
                    if job.data["plan"]["mode"] == "full" and metrics["master_gain"] < 1:
                        raise AudioError("An edge requires peak protection. Lower the edge's gains to avoid a "
                                         "level jump in the full route, or render only its transitions.")
                else:
                    _decode_original(sources[action["track_id"]], action["start_frame"], frames, segment_path, job.cancel)
                    tolerance = _frame(0.002)
                _copy_wav(segment_path, writer, frames, job.cancel, tolerance=tolerance)
                segment_path.unlink()
        if job.data["format"] == "mp3":
            _run_audio_tool(
                ["ffmpeg", "-nostdin", "-v", "error", "-i", str(wav_path), "-map", "0:a:0",
                 "-codec:a", "libmp3lame", "-q:a", "2", "-f", "mp3", "-y", str(pending / "mix.audio")],
                timeout=240, cancel=job.cancel,
            )
        return {"duration": job.data["plan"]["duration"], "sample_rate": SAMPLE_RATE}


def _public_job(data):
    return {key: value for key, value in data.items() if key != "actions"}


def register_routes(app: FastAPI, media: MediaService):
    service = RouteRenderer(media)
    router = APIRouter(prefix="/api")

    @router.post("/sets/{set_id}/route/plan")
    def plan(set_id: str, body: RouteRequest):
        return compile_route(media, set_id, body)[0]

    @router.post("/sets/{set_id}/route/render")
    def render(set_id: str, body: RouteRenderRequest):
        return _public_job(service.create(set_id, body))

    @router.get("/route-renders/{job_id}")
    def status(job_id: str):
        return _public_job(service.status(job_id))

    @router.delete("/route-renders/{job_id}")
    def cancel(job_id: str):
        return _public_job(service.cancel(job_id))

    @router.get("/route-renders/{job_id}/audio")
    @router.head("/route-renders/{job_id}/audio", include_in_schema=False)
    def audio(job_id: str, request: Request, download: bool = False):
        job = service.status(job_id)
        if job["status"] != "ready":
            raise HTTPException(409, "This route mix is not ready.")
        format_name = job["format"]
        response = stream_file(service.cache / job_id / "mix.audio", request,
                               "audio/wav" if format_name == "wav" else "audio/mpeg")
        if download:
            response.headers["Content-Disposition"] = f'attachment; filename="DJAI-rehearsal.{format_name}"'
        return response

    app.include_router(router)
    return service
