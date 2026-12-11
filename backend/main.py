"""FastAPI entry point. Audio analysis and storage stay on the local machine."""

from collections import defaultdict
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Annotated, Literal
import hashlib
import json
import math
import os
import re
import shutil

from fastapi import FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, JsonValue, ValidationError

from .audio import AUDIO_FORMATS, MAX_FILE_BYTES, AudioError, analyze_audio
from .automation_draft import register_automation_drafts
from .automation_service import AutomationRehearsal, register_automation
from .classification import register_classification
from .evidence_refresh import register_evidence_refresh
from .library import Library, MAX_SCAN_FILES, SECTION_FIELDS
from .recommend import score_pair, settings
from .store import Store, fetch_all, fetch_one, identifier, insert_track, now
from .theory import camelot, transpose_key
from .media import MediaService, media_router
from .metadata_csv import register_metadata_csv
from .musical_evidence import effective_musical_evidence
from .rehearsal import RehearsalService, rehearsal_router
from .preparation import register_preparation
from .intent import register_intent, snapshot_proposal
from .rekordbox import register_rekordbox
from .route_presets import register_route_presets
from .routes import register_routes

ROOT = Path(__file__).resolve().parent.parent
Status = Literal["approved", "rejected"]
Method = Literal["blend", "loop_transition", "echo_out", "hard_cut"]
Text = Annotated[str, Field(max_length=250)]
Tempo = Annotated[float, Field(ge=20, le=350, allow_inf_nan=False)]


class TrackPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: Text | None = None
    artist: Text | None = None
    version: Text | None = None
    genre: Text | None = None
    bpm: Tempo | None = None
    key: Text | None = None
    energy: Annotated[float, Field(ge=1, le=10, allow_inf_nan=False)] | None = None
    performance_bpm: Tempo | None = None
    key_shift: Annotated[int, Field(ge=-12, le=12)] | None = None


class FolderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: Annotated[str, Field(min_length=1, max_length=4096)]
    limit: Annotated[int, Field(ge=1, le=MAX_SCAN_FILES)] | None = None
    mode: Literal["basic", "songformer", "edmformer", "both"] = "both"


class RetryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    job_id: str | None = None


SectionTime = Annotated[float, Field(ge=0, allow_inf_nan=False)]


class FeedbackSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: SectionTime
    end: SectionTime
    label: Annotated[str, Field(min_length=1, max_length=100)]


class SectionFeedback(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: Literal["songformer", "edmformer"]
    sections: Annotated[list[FeedbackSection], Field(max_length=500)]


class TransitionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str
    target_id: str
    status: Status
    method: Method | None = None
    notes: Annotated[str, Field(max_length=4000)] | None = None
    proposal: dict[str, JsonValue] | None = None


class TransitionPreview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str
    target_id: str
    method: Method | None = None


class TransitionPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Status


class TransitionRestore(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: str
    target_id: str
    transition: dict[str, JsonValue] | None
    expected_updated_at: str | None = None


def _get_track(connection, track_id: str) -> dict:
    track = fetch_one(connection, "SELECT data FROM tracks WHERE id = ?", (track_id,))
    if track is None:
        raise HTTPException(404, "Track not found.")
    return track


def _get_transition(connection, transition_id: str) -> dict:
    transition = fetch_one(connection, "SELECT data FROM transitions WHERE id = ?", (transition_id,))
    if transition is None:
        raise HTTPException(404, "Transition not found.")
    return transition


def _public_track(track: dict) -> dict:
    performance = settings(track)
    return {
        **track,
        "musical_evidence": effective_musical_evidence(track),
        "key_camelot": camelot(track["key"]) if track["key"] else None,
        "performance_key": performance["key"],
        "performance_camelot": performance["camelot"],
    }


def _all_tracks(connection) -> list[dict]:
    return fetch_all(connection, "SELECT data FROM tracks ORDER BY rowid")


def _all_transitions(connection) -> list[dict]:
    return fetch_all(connection, "SELECT data FROM transitions ORDER BY rowid")


def _transition_warnings(transition: dict, tracks: dict[str, dict]) -> dict:
    warnings = list(transition["warnings"])
    for side in ("source", "target"):
        track = tracks[transition[f"{side}_id"]]
        if transition.get(f"{side}_input_settings", transition[f"{side}_settings"]) != settings(track):
            warnings.append(f"Saved settings differ from current performance settings for {track['title']}.")
        native_bpm_field = f"{side}_native_bpm"
        if native_bpm_field in transition and transition[native_bpm_field] != track["bpm"]:
            warnings.append(f"Saved recipe uses an older track BPM for {track['title']}.")
    return {**transition, "warnings": warnings}


def _import_track(store: Store, upload: UploadFile, filename: str, media=None) -> dict:
    extension = Path(filename).suffix.lower()
    if extension not in AUDIO_FORMATS:
        raise AudioError("Supported audio formats are MP3, WAV, AIFF and FLAC.")
    digest = hashlib.sha256()
    with TemporaryDirectory(prefix="djai-import-") as directory:
        path = Path(directory) / f"upload{extension}"
        size = 0
        with path.open("wb") as output:
            while chunk := upload.file.read(1024 * 1024):
                size += len(chunk)
                if size > MAX_FILE_BYTES:
                    raise AudioError("File exceeds the 100 MB per-track limit.")
                digest.update(chunk)
                output.write(chunk)
        track = _import_path(store, path, filename, digest.hexdigest())
        if media is not None:
            media.register_source(track["id"], path, managed=True)
        return track


def _import_path(
    store: Store, path: Path, filename: str, fingerprint: str, confirm_source=None, cancel=None,
) -> dict:
    with store.connection() as connection:
        existing = fetch_one(connection, "SELECT data FROM tracks WHERE fingerprint = ?", (fingerprint,))
    if existing:
        return existing
    name = Path(filename)
    analyzed = analyze_audio(path, name.suffix.lower(), cancel=cancel)
    if confirm_source:
        confirm_source()
    artist_guess, delimiter, title_guess = name.stem.partition(" - ")
    if not delimiter:
        title_guess, artist_guess = artist_guess, ""
    version_guess = re.search(r"\(([^()]*(?:mix|edit|version|remix|bootleg)[^()]*)\)\s*$", title_guess, re.I)
    stored = {
        **analyzed,
        "title": analyzed["title"] or title_guess.strip() or filename,
        "artist": analyzed["artist"] or artist_guess.strip(),
        "version": analyzed["version"] or (version_guess.group(1) if version_guess else ""),
        "id": identifier(),
        "filename": filename,
        "imported_at": now(),
        "performance_bpm": None,
        "key_shift": 0,
        "is_demo": False,
    }
    with store.connection(write=True) as connection:
        return insert_track(connection, fingerprint, stored)


DEMO_TRACKS = (
    ("Amber Frequency", "Juniper Circuit", "Extended mix", 124, "Db major", 7.8, 254, "House"),
    ("Afterhours Signal", "Static Orchard", "Club edit", 128, "D major", 8.6, 232, "House"),
    ("Night Terrace", "Glass Arcade", "Original mix", 122, "Ab major", 7.3, 218, "House"),
    ("Slow Arrival", "Mile Marker", "Original mix", 104, "Bb minor", 5.3, 190, "Downtempo"),
)


def _demo_record(index: int, values: tuple) -> dict:
    title, artist, version, bpm, key, energy, duration, genre = values
    return {
        "id": identifier(),
        "title": title,
        "artist": artist,
        "version": version,
        "bpm": bpm,
        "key": key,
        "energy": energy,
        "duration": duration,
        "genre": genre,
        "filename": "",
        "imported_at": now(),
        "performance_bpm": None,
        "key_shift": 0,
        "is_demo": True,
        "analysis": {
            "confidence": 0,
            "beat_offset": 0,
            "warnings": ["Sample metadata with an illustrative waveform. No audio was analyzed."],
            "segments": [
                {"start": 0, "end": 16, "label": "Low energy"},
                {"start": 16, "end": duration // 2, "label": "Steady"},
                {"start": duration // 2, "end": duration - 40, "label": "Energy lift"},
                {"start": duration - 40, "end": duration, "label": "Low energy"},
            ],
            "waveform": [
                round((0.65 + 0.34 * math.sin(part * (0.51 + 0.03 * index)) ** 2)
                      * (0.27 + 0.73 * math.sin((part + 3) * math.pi / 127) ** 0.9), 3)
                for part in range(120)
            ],
        },
    }


def create_app(
    data_dir: Path | str | None = None, *, allow_local_paths: bool = False, model_engine=None,
) -> FastAPI:
    directory = data_dir or os.environ.get("DJAI_DATA_DIR") or ROOT / ".data"
    store = Store(Path(directory).expanduser().resolve())
    media = MediaService(store)
    rehearsal = RehearsalService(media)
    automation = AutomationRehearsal(media)

    def import_local(path, filename, fingerprint, confirm, cancel):
        track = _import_path(store, path, filename, fingerprint, confirm, cancel)
        confirm()
        media.register_source(track["id"], path)
        return track

    library = Library(
        store,
        import_local,
        enabled=allow_local_paths, engine=model_engine,
        source_registered=lambda track_id, path: media.register_source(track_id, path),
    )

    @asynccontextmanager
    async def lifespan(_app):
        library.start()
        try:
            yield
        finally:
            library.shutdown()
            rehearsal.close()
            automation.close()
            route_renderer.close()
            media.close()

    app = FastAPI(title="DJ AI", version="0.3.0-beta.1", lifespan=lifespan)
    app.state.media = media
    app.state.rehearsal = rehearsal
    app.include_router(media_router(media, allow_local_paths=allow_local_paths))
    app.include_router(rehearsal_router(rehearsal))
    register_preparation(app, store)
    register_automation(app, automation)
    register_automation_drafts(app, store)
    register_classification(app, store)
    register_metadata_csv(app, store)
    register_evidence_refresh(app, media, library)
    route_renderer = register_routes(app, media)
    register_route_presets(app, store)
    register_intent(app, store, assistant_slot=library.assistant_slot)
    if allow_local_paths:
        register_rekordbox(app, store, media)

    def require_local_paths():
        if not allow_local_paths:
            raise HTTPException(403, "Folder analysis is available in the local desktop app.")


    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, error: RequestValidationError):
        # Raw invalid input may contain NaN or Infinity, which cannot be sent as JSON.
        details = [{key: issue[key] for key in ("type", "loc", "msg")} for issue in error.errors()]
        return JSONResponse({"detail": details}, status_code=422)

    @app.get("/api/health")
    def health():
        return {"status": "ok", "ffmpeg": bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))}

    @app.get("/api/library/jobs")
    def library_jobs(batch_id: str | None = None):
        return library.overview(batch_id)

    @app.post("/api/library/folder", status_code=202)
    def queue_library_folder(request: FolderRequest):
        require_local_paths()
        try:
            return library.enqueue(request.path, request.mode, request.limit)
        except (OSError, ValueError, RuntimeError) as exc:
            raise HTTPException(422, f"Could not scan the folder. {exc}") from exc

    @app.post("/api/library/jobs/pause")
    def pause_library():
        require_local_paths()
        return library.pause(True)

    @app.post("/api/library/jobs/resume")
    def resume_library():
        require_local_paths()
        return library.pause(False)

    @app.post("/api/library/jobs/retry")
    def retry_library(request: RetryRequest | None = None):
        require_local_paths()
        return library.retry(request.job_id if request else None)

    @app.get("/api/library/benchmark")
    def library_benchmark(batch_id: str | None = None):
        require_local_paths()
        return JSONResponse(
            library.overview(batch_id, benchmark=True),
            headers={"Content-Disposition": 'attachment; filename="djai-library-benchmark.json"'},
        )

    @app.patch("/api/tracks/{track_id}/section_feedback")
    def update_section_feedback(track_id: str, patch: SectionFeedback):
        with store.connection(write=True) as connection:
            track = _get_track(connection, track_id)
            analysis = track["analysis"]
            feedback = analysis.setdefault("section_feedback", {})
            if not patch.sections:
                feedback.pop(patch.model, None)
            else:
                provenance = analysis.get("section_provenance", {}).get(patch.model)
                if not provenance or not analysis.get(SECTION_FIELDS[patch.model]):
                    raise HTTPException(422, "Analyze this track with the selected model before saving corrections.")
                previous_end = 0.0
                sections = []
                for section in patch.sections:
                    label = section.label.strip()
                    if not label or not previous_end <= section.start < section.end <= track["duration"]:
                        raise HTTPException(422, "Use ordered, non-overlapping sections within the track duration.")
                    sections.append({"start": section.start, "end": section.end, "label": label})
                    previous_end = section.end
                feedback[patch.model] = {"sections": sections, "updated_at": now(),
                                         "engine_identity": provenance["engine_identity"]}
            connection.execute("UPDATE tracks SET data = ? WHERE id = ?", (json.dumps(track), track_id))
            return _public_track(track)

    @app.get("/api/tracks")
    def get_tracks():
        with store.connection() as connection:
            return [_public_track(track) for track in _all_tracks(connection)]

    @app.post("/api/import")
    def import_tracks(files: Annotated[list[UploadFile], File()]):
        result = {"tracks": [], "errors": []}
        for upload in files:
            filename = Path((upload.filename or "").replace("\\", "/")).name or "Untitled"
            try:
                result["tracks"].append(_public_track(_import_track(store, upload, filename, media)))
            except AudioError as exc:
                result["errors"].append({"filename": filename, "message": str(exc)})
            finally:
                upload.file.close()
        return result

    @app.post("/api/demo")
    def demo_tracks():
        with store.connection(write=True) as connection:
            tracks = [
                _public_track(insert_track(connection, f"demo-{index}", _demo_record(index, values)))
                for index, values in enumerate(DEMO_TRACKS)
            ]
        return {"tracks": tracks, "errors": []}

    @app.patch("/api/tracks/{track_id}")
    def update_track(track_id: str, patch: TrackPatch):
        changes = patch.model_dump(exclude_unset=True)
        for field in ("title", "artist", "version", "genre"):
            if field in changes:
                changes[field] = (changes[field] or "").strip()
        if changes.get("title") == "":
            raise HTTPException(422, "Track title must not be blank.")
        if any(field in changes and changes[field] is None for field in ("energy", "key_shift")):
            raise HTTPException(422, "Energy and key shift require a number.")
        if "key" in changes:
            try:
                key = changes["key"]
                changes["key"] = transpose_key(key, 0) if key and key.strip() else None
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
        with store.connection(write=True) as connection:
            track = _get_track(connection, track_id)
            track.update(changes)
            connection.execute("UPDATE tracks SET data = ? WHERE id = ?", (json.dumps(track), track_id))
            return _public_track(track)

    @app.delete("/api/tracks/{track_id}", status_code=204)
    def delete_track(track_id: str):
        with store.connection(write=True) as connection:
            _get_track(connection, track_id)
            connection.execute("DELETE FROM tracks WHERE id = ?", (track_id,))
        return Response(status_code=204)

    @app.get("/api/recommendations/{source_id}")
    def get_recommendations(source_id: str):
        with store.connection() as connection:
            source = _get_track(connection, source_id)
            tracks = _all_tracks(connection)
            decisions = {
                item["target_id"]: item["status"]
                for item in fetch_all(connection, "SELECT data FROM transitions WHERE source_id = ?", (source_id,))
            }
        recommendations = [
            {**score_pair(source, target), "status": decisions.get(target["id"])}
            for target in tracks if target["id"] != source_id
        ]
        return sorted(recommendations, key=lambda item: item["score"], reverse=True)

    @app.get("/api/transitions")
    def get_transitions():
        with store.connection() as connection:
            tracks = {track["id"]: track for track in _all_tracks(connection)}
            return [_transition_warnings(transition, tracks) for transition in _all_transitions(connection)]

    @app.post("/api/transitions/restore")
    def restore_transition(request: TransitionRestore):
        snapshot = request.transition
        if snapshot is not None:
            try:
                if len(json.dumps(snapshot, allow_nan=False)) > 100_000:
                    raise ValueError
                validated = TransitionRequest.model_validate({
                    key: snapshot.get(key) for key in ("source_id", "target_id", "status", "method", "notes")
                })
                if (validated.source_id != request.source_id or validated.target_id != request.target_id
                        or not isinstance(snapshot.get("id"), str) or not snapshot["id"]):
                    raise ValueError
            except (ValidationError, ValueError, TypeError) as error:
                raise HTTPException(422, "Invalid saved connection snapshot.") from error
        with store.connection(write=True) as connection:
            _get_track(connection, request.source_id)
            _get_track(connection, request.target_id)
            current = fetch_one(connection, "SELECT data FROM transitions WHERE source_id = ? AND target_id = ?",
                                (request.source_id, request.target_id))
            if (current or {}).get("updated_at") != request.expected_updated_at:
                raise HTTPException(409, "The connection changed since this action. Reload it before undoing.")
            if snapshot is None:
                if current:
                    connection.execute("DELETE FROM transitions WHERE id = ?", (current["id"],))
                return {"transition": None}
            restored = {**snapshot, "updated_at": now()}
            collision = fetch_one(connection, "SELECT data FROM transitions WHERE id = ?", (restored["id"],))
            if collision and (collision["source_id"], collision["target_id"]) != (request.source_id, request.target_id):
                raise HTTPException(409, "This connection identity belongs to a different pair.")
            connection.execute(
                "INSERT INTO transitions (id, source_id, target_id, data) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(source_id, target_id) DO UPDATE SET data = excluded.data",
                (restored["id"], request.source_id, request.target_id, json.dumps(restored)),
            )
            return {"transition": restored}

    @app.post("/api/transitions/preview")
    def preview_transition(request: TransitionPreview):
        if request.source_id == request.target_id:
            raise HTTPException(422, "Choose two different tracks.")
        with store.connection() as connection:
            source = _get_track(connection, request.source_id)
            target = _get_track(connection, request.target_id)
        return score_pair(source, target, request.method)

    @app.post("/api/transitions")
    def save_transition(request: TransitionRequest):
        if request.source_id == request.target_id:
            raise HTTPException(422, "Choose two different tracks.")
        with store.connection(write=True) as connection:
            source = _get_track(connection, request.source_id)
            target = _get_track(connection, request.target_id)
            existing = fetch_one(
                connection, "SELECT data FROM transitions WHERE source_id = ? AND target_id = ?",
                (request.source_id, request.target_id),
            )
            time = now()
            selected_method = request.method
            if existing and "method" not in request.model_fields_set:
                selected_method = existing.get("method")
            authored = request.proposal is not None
            retain_authored = bool(existing and existing.get("proposal") and not (
                {"method", "proposal"} & request.model_fields_set))
            baseline = dict(existing or {})
            if not authored and not retain_authored:
                for field in ("proposal", "source_cue", "target_cue", "target_input_settings", "source_input_settings",
                              "overlap_bars", "overlap_bpm", "tempo_match_pct", "target_overlap_tempo_pct"):
                    baseline.pop(field, None)
            if authored:
                if request.method is not None and request.method != request.proposal.get("method"):
                    raise HTTPException(422, "The selected method does not match the proposal.")
                computed = snapshot_proposal(request.proposal, source, target)
                computed["proposal"] = {**request.proposal, **computed}
            elif retain_authored:
                computed = {}
            else:
                computed = score_pair(source, target, selected_method)
            transition = {
                **baseline,
                **computed,
                "id": existing["id"] if existing else identifier(),
                "status": request.status,
                "source_native_bpm": baseline.get("source_native_bpm", source["bpm"]) if retain_authored else source["bpm"],
                "target_native_bpm": baseline.get("target_native_bpm", target["bpm"]) if retain_authored else target["bpm"],
                "created_at": existing["created_at"] if existing else time,
                "updated_at": time,
            }
            if "notes" in request.model_fields_set:
                transition["notes"] = (request.notes or "").strip()
            connection.execute(
                """INSERT INTO transitions (id, source_id, target_id, data) VALUES (?, ?, ?, ?)
                   ON CONFLICT(source_id, target_id) DO UPDATE SET data = excluded.data""",
                (transition["id"], request.source_id, request.target_id, json.dumps(transition)),
            )
        return transition

    @app.patch("/api/transitions/{transition_id}")
    def update_transition(transition_id: str, patch: TransitionPatch):
        with store.connection(write=True) as connection:
            transition = _get_transition(connection, transition_id)
            transition.update(status=patch.status, updated_at=now())
            connection.execute(
                "UPDATE transitions SET data = ? WHERE id = ?", (json.dumps(transition), transition_id),
            )
            tracks = {
                transition[f"{side}_id"]: _get_track(connection, transition[f"{side}_id"])
                for side in ("source", "target")
            }
            return _transition_warnings(transition, tracks)

    @app.get("/api/graph")
    def get_graph():
        with store.connection() as connection:
            tracks = {track["id"]: track for track in _all_tracks(connection)}
            edges = [
                _transition_warnings(transition, tracks) for transition in _all_transitions(connection)
                if transition["status"] == "approved"
            ]
        incoming, outgoing = defaultdict(list), defaultdict(list)
        for edge in edges:
            outgoing[edge["source_id"]].append(edge)
            incoming[edge["target_id"]].append(edge)
        warnings = []
        for track_id, track in tracks.items():
            exit_count = len(outgoing[track_id])
            if exit_count < 2:
                detail = "no approved outgoing transitions" if exit_count == 0 else "only one approved outgoing transition"
                warnings.append({"track_id": track_id, "message": f"{track['title']} has {detail}."})
            if any(
                arrival["target_settings"] != departure["source_settings"]
                for arrival in incoming[track_id] for departure in outgoing[track_id]
            ):
                warnings.append({
                    "track_id": track_id,
                    "message": f"Performance setting conflict at {track['title']} between saved incoming and outgoing transitions.",
                })
        return {"nodes": [_public_track(track) for track in tracks.values()], "edges": edges, "warnings": warnings}

    app.mount("/", StaticFiles(directory=ROOT / "frontend", html=True), name="frontend")
    return app


app = create_app()
