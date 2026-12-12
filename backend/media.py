"""Relinkable local sources and cached browser playback data."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from tempfile import mkstemp
from threading import Event, Lock
from time import monotonic
from typing import Annotated, Literal
import wave

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response, StreamingResponse
import numpy as np
from pydantic import BaseModel, ConfigDict, Field
from starlette.background import BackgroundTask

from .audio import AUDIO_FORMATS, MAX_DURATION, MAX_FILE_BYTES, AudioError, _run_audio_tool
from .library import MAX_SCAN_FILES, _scan

SAMPLE_RATE = 8_000
CACHE_VERSION = "v1"
CHUNK_BYTES = 1024 * 1024
RETRY_DELAY = 15
MAX_ACTIVE_JOBS = 32
MAX_FAILED_JOBS = 64
RANGE = re.compile(r"bytes=(\d{0,20})-(\d{0,20})")
MEDIA_SCHEMA = """
CREATE TABLE IF NOT EXISTS media_sources (
    track_id TEXT PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    signature TEXT NOT NULL,
    managed INTEGER NOT NULL
);
"""


class SourceError(AudioError):
    def __init__(self, message: str, status: str = "missing"):
        super().__init__(message)
        self.status = status


def signature(file_stat):
    return file_stat.st_dev, file_stat.st_ino, file_stat.st_size, file_stat.st_mtime_ns, file_stat.st_ctime_ns


def open_source(path: Path):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    flags |= getattr(os, "O_BINARY", 0)
    source = os.fdopen(os.open(path, flags), "rb")
    if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
        source.close()
        raise OSError("The source is not a regular file.")
    return source


def fingerprint_file(path: Path, output=None):
    digest = hashlib.sha256()
    with open_source(path) as source:
        initial = signature(os.fstat(source.fileno()))
        if initial[2] > MAX_FILE_BYTES:
            raise SourceError("File exceeds the 100 MB per-track limit.", "changed")
        length = 0
        while chunk := source.read(CHUNK_BYTES):
            length += len(chunk)
            if length > MAX_FILE_BYTES:
                raise SourceError("File exceeds the 100 MB per-track limit.", "changed")
            digest.update(chunk)
            if output is not None:
                output.write(chunk)
        if signature(os.fstat(source.fileno())) != initial or signature(path.stat()) != initial:
            raise SourceError("The source changed while DJAI was reading it.", "changed")
    return digest.hexdigest(), initial


@dataclass(frozen=True)
class Source:
    path: Path
    fingerprint: str
    signature: tuple
    managed: bool

    def check(self):
        try:
            if self.path.resolve(strict=True) != self.path:
                raise SourceError("The audio path changed. Relink the original audio.", "changed")
            if signature(self.path.stat()) != self.signature:
                raise SourceError("The audio file changed. Relink the original audio.", "changed")
        except (OSError, RuntimeError) as exc:
            raise SourceError("The audio file is unavailable. Reconnect its drive or relink it.") from exc

    def input_options(self):
        self.check()
        return ["-protocol_whitelist", "file,pipe", "-f", AUDIO_FORMATS[self.path.suffix.lower()],
                "-i", str(self.path)]


@contextmanager
def pending_file(destination: Path):
    destination.parent.mkdir(parents=True, exist_ok=True)
    descriptor, filename = mkstemp(prefix=".pending-", suffix=destination.suffix, dir=destination.parent)
    os.close(descriptor)
    path = Path(filename)
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)


def stream_file(path: Path, request: Request, content_type: str, expected_signature=None):
    """Serve a single HTTP byte range against the file handle that was verified."""
    try:
        source = open_source(path)
    except OSError as exc:
        raise HTTPException(404, "Audio is unavailable.") from exc
    file_signature = signature(os.fstat(source.fileno()))
    if expected_signature is not None and file_signature != expected_signature:
        source.close()
        raise HTTPException(409, "The audio file changed. Relink the original audio.")
    length = file_signature[2]
    start, end = 0, length - 1
    headers = {"Accept-Ranges": "bytes", "Cache-Control": "private, no-store"}
    range_value = request.headers.get("range")
    status = 200
    if range_value:
        match = RANGE.fullmatch(range_value.strip())
        if match:
            first, last = match.groups()
            if first:
                start = int(first)
                end = min(end, int(last)) if last else end
            elif last:
                start = max(0, length - int(last))
        if not match or not (first or last) or start > end:
            source.close()
            return Response(status_code=416, headers={**headers, "Content-Range": f"bytes */{length}"})
        status = 206
        headers["Content-Range"] = f"bytes {start}-{end}/{length}"
    size = end - start + 1
    headers["Content-Length"] = str(size)
    if request.method == "HEAD":
        source.close()
        return Response(status_code=status, headers=headers, media_type=content_type)

    def chunks():
        with source:
            source.seek(start)
            remaining = size
            while remaining and (chunk := source.read(min(remaining, CHUNK_BYTES))):
                yield chunk
                remaining -= len(chunk)

    return StreamingResponse(chunks(), status_code=status, headers=headers, media_type=content_type,
                             background=BackgroundTask(source.close))


class MediaService:
    def __init__(self, store):
        self.store = store
        self.cache = store.directory / "media-cache" / CACHE_VERSION
        self.managed = store.directory / "audio-sources"
        self._lock = Lock()
        self._artwork_lock = Lock()
        self._jobs = set()
        self._failures = {}
        self._stop = Event()
        self._worker = ThreadPoolExecutor(max_workers=2, thread_name_prefix="djai-media")

    def close(self):
        with self._lock:
            self._stop.set()
        self._worker.shutdown(wait=True, cancel_futures=True)

    def _find(self, track_id):
        with self.store.connection() as connection:
            row = connection.execute("""
                SELECT tracks.fingerprint, tracks.data, media_sources.path,
                       media_sources.signature, media_sources.managed
                FROM tracks LEFT JOIN media_sources ON tracks.id = media_sources.track_id
                WHERE tracks.id = ?
            """, (track_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Track not found.")
        expected, track, path, file_signature, managed = row
        source = Source(Path(path), expected, tuple(json.loads(file_signature)), bool(managed)) if path else None
        return expected, json.loads(track), source

    def source_and_track(self, track_id):
        expected, track, source = self._find(track_id)
        if source is None:
            raise SourceError("No source audio is linked to this track. Relink the original audio.")
        try:
            source.check()
        except SourceError as error:
            if error.status != "changed":
                raise
            # A moved volume or a metadata-only update can give identical bytes a new signature.
            try:
                if source.path.resolve(strict=True) != source.path:
                    raise error
                actual, file_signature = fingerprint_file(source.path)
            except (OSError, RuntimeError):
                raise error from None
            if actual != expected:
                raise error
            with self.store.connection(write=True) as connection:
                connection.execute("""
                    UPDATE media_sources SET signature = ?
                    WHERE track_id = ? AND path = ? AND signature = ?
                """, (json.dumps(file_signature), track_id, str(source.path), json.dumps(source.signature)))
            source = Source(source.path, actual, file_signature, source.managed)
        return source, track

    def _record(self, track_id, path, fingerprint, file_signature, managed):
        with self.store.connection(write=True) as connection:
            connection.execute("""
                INSERT INTO media_sources (track_id, path, fingerprint, signature, managed)
                SELECT id, ?, ?, ?, ? FROM tracks WHERE id = ?
                ON CONFLICT(track_id) DO UPDATE SET path=excluded.path, fingerprint=excluded.fingerprint,
                signature=excluded.signature, managed=excluded.managed
            """, (str(path), fingerprint, json.dumps(file_signature), int(managed), track_id))
        with self._lock:
            for name in (f"{fingerprint}.wav", f"{fingerprint}-overview.json", f"{fingerprint}-detail.json"):
                self._failures.pop(self.cache / name, None)

    def register_source(self, track_id: str, path: Path, managed: bool = False):
        expected, _, previous = self._find(track_id)
        path = Path(path).resolve(strict=True)
        if path.suffix.lower() not in AUDIO_FORMATS:
            raise SourceError("Select an MP3, WAV, AIFF or FLAC file.")
        if managed:
            destination = (self.managed / f"{expected}{path.suffix.lower()}").resolve()
            if previous and previous.managed and previous.path == destination:
                try:
                    previous.check()
                except SourceError:
                    pass
                else:
                    actual, _ = fingerprint_file(path)
                    if actual != expected:
                        raise SourceError("The file does not match the track's original audio.", "changed")
                    return
            if path != destination:
                with pending_file(destination) as pending:
                    with pending.open("wb") as output:
                        actual, _ = fingerprint_file(path, output)
                    if actual != expected:
                        raise SourceError("The file does not match the track's original audio.", "changed")
                    pending.replace(destination)
            path = destination
        actual, file_signature = fingerprint_file(path)
        if actual != expected:
            raise SourceError("The file does not match the track's original audio.", "changed")
        if previous and previous.managed and not managed:
            try:
                previous.check()
                return
            except SourceError:
                pass
        self._record(track_id, path, actual, file_signature, managed)

    def relink(self, path: Path, track_id: str | None):
        try:
            path = path.expanduser().resolve(strict=True)
            if not path.is_dir() and (not path.is_file() or path.suffix.lower() not in AUDIO_FORMATS):
                raise HTTPException(422, "Select a local folder or an MP3, WAV, AIFF or FLAC file.")
        except (OSError, RuntimeError, ValueError) as exc:
            raise HTTPException(422, "The selected local path is unavailable.") from exc
        if track_id:
            expected, _, _ = self._find(track_id)
            tracks = {expected: track_id}
        else:
            with self.store.connection() as connection:
                tracks = dict(connection.execute("SELECT fingerprint, id FROM tracks"))
        is_folder = path.is_dir()
        candidates = _scan(path) if is_folder else (path,)
        matched = set()
        scanned = skipped = 0
        truncated = False
        try:
            for entry in candidates:
                if scanned >= MAX_SCAN_FILES:
                    truncated = True
                    break
                scanned += 1
                try:
                    actual, file_signature = fingerprint_file(entry)
                except (AudioError, OSError):
                    if not is_folder:
                        raise HTTPException(422, "The selected audio could not be read.") from None
                    skipped += 1
                    continue
                matching_id = tracks.get(actual)
                if matching_id and matching_id not in matched:
                    candidate = Source(entry, actual, file_signature, False)
                    try:
                        candidate.check()
                    except SourceError:
                        if not is_folder:
                            raise
                        skipped += 1
                        continue
                    _, _, previous = self._find(matching_id)
                    if previous and previous.managed:
                        try:
                            previous.check()
                        except SourceError:
                            previous = None
                    if previous is None or not previous.managed:
                        self._record(matching_id, entry, actual, file_signature, False)
                    matched.add(matching_id)
        except (OSError, SourceError) as exc:
            raise HTTPException(422, "The selected path changed or could not be scanned.") from exc
        if not matched and not is_folder:
            raise HTTPException(422, "The selected file does not match any requested track fingerprint.")
        return {"matched": sorted(matched), "scanned": scanned, "skipped": skipped, "truncated": truncated}

    def _prepare(self, destination, source, build):
        with self._lock:
            if destination.is_file():
                return "ready", None
            if self._stop.is_set():
                return "failed", "DJAI stopped preparing audio."
            if destination in self._jobs:
                return "pending", None
            failure = self._failures.get(destination)
            if failure is not None:
                failed_source, retry_time, reason = failure
                if failed_source == source and monotonic() < retry_time:
                    return "failed", reason
                del self._failures[destination]
            if len(self._jobs) >= MAX_ACTIVE_JOBS:
                return "pending", None
            self._jobs.add(destination)
            self._worker.submit(self._build, destination, source, build)
            return "pending", None

    def _build(self, destination, source, build):
        try:
            build(source, destination)
        except AudioError as exc:
            error = str(exc)
        except (OSError, ValueError):
            error = "DJAI could not prepare audio from the linked file."
        else:
            error = None
        with self._lock:
            self._jobs.remove(destination)
            if error:
                if len(self._failures) >= MAX_FAILED_JOBS:
                    del self._failures[next(iter(self._failures))]
                self._failures[destination] = source, monotonic() + RETRY_DELAY, error

    @staticmethod
    def _native_type(path):
        if path.suffix.lower() == ".mp3":
            return "audio/mpeg"
        if path.suffix.lower() == ".wav":
            try:
                with open_source(path) as handle, wave.open(handle, "rb") as wav:
                    if wav.getnchannels() <= 2 and wav.getsampwidth() in (1, 2):
                        return "audio/wav"
            except (OSError, EOFError, wave.Error):
                pass
        return None

    def _transcode(self, source, destination):
        with pending_file(destination) as pending:
            _run_audio_tool(
                ["ffmpeg", "-nostdin", "-v", "error", *source.input_options(), "-map", "0:a:0", "-vn",
                 "-t", str(MAX_DURATION), "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", "-y", str(pending)],
                timeout=120, cancel=self._stop,
            )
            source.check()
            pending.replace(destination)

    def playback(self, source):
        native_type = self._native_type(source.path)
        if native_type:
            return "ready", None, source.path, native_type, source.signature
        destination = self.cache / f"{source.fingerprint}.wav"
        state, error = self._prepare(destination, source, self._transcode)
        return state, error, destination, "audio/wav", None

    def _build_waveform(self, source, destination):
        raw = _run_audio_tool(
            ["ffmpeg", "-nostdin", "-v", "error", *source.input_options(), "-map", "0:a:0", "-vn",
             "-t", str(MAX_DURATION), "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "pipe:1"],
            timeout=90, cancel=self._stop,
        )
        source.check()
        samples = np.frombuffer(raw, dtype="<i2")
        if not len(samples):
            raise AudioError("The audio file has no playable samples.")
        if destination.name.endswith("-detail.json"):
            samples_per_peak = max(160, (len(samples) + 23_999) // 24_000)
        else:
            samples_per_peak = max(800, (len(samples) + 1199) // 1200)
        starts = np.arange(0, len(samples), samples_per_peak)
        peaks = np.column_stack((np.minimum.reduceat(samples, starts), np.maximum.reduceat(samples, starts)))
        result = {"status": "ready", "duration": len(samples) / SAMPLE_RATE,
                  "seconds_per_peak": samples_per_peak / SAMPLE_RATE,
                  "peaks": np.round(peaks / 32768, 4).tolist()}
        with pending_file(destination) as pending:
            pending.write_text(json.dumps(result, separators=(",", ":")), encoding="utf-8")
            pending.replace(destination)

    def waveform(self, source, level):
        destination = self.cache / f"{source.fingerprint}-{level}.json"
        state, error = self._prepare(destination, source, self._build_waveform)
        if state == "ready":
            try:
                return json.loads(destination.read_text(encoding="utf-8"))
            except FileNotFoundError:
                return {"status": "pending", "error": None}
            except ValueError:
                destination.unlink(missing_ok=True)
                return {"status": "pending", "error": None}
        return {"status": state, "error": error}

    def artwork(self, source):
        destination = self.cache / f"{source.fingerprint}-artwork.png"
        with self._artwork_lock:
            source.check()
            if not destination.is_file():
                options = source.input_options()
                streams = json.loads(_run_audio_tool(
                    ["ffprobe", "-v", "error", *options, "-select_streams", "v",
                     "-show_entries", "stream_disposition=attached_pic", "-of", "json"],
                    timeout=8, cancel=self._stop,
                )).get("streams", [])
                image = b""
                if any(stream.get("disposition", {}).get("attached_pic") == 1 for stream in streams):
                    image = _run_audio_tool(
                        ["ffmpeg", "-nostdin", "-v", "error", *options,
                         "-map", "0:v:disp:attached_pic:0", "-frames:v", "1",
                         "-vf", "scale=320:320:force_original_aspect_ratio=decrease",
                         "-threads", "1", "-c:v", "png", "-f", "image2pipe", "pipe:1"],
                        timeout=8, cancel=self._stop,
                    )
                source.check()
                with pending_file(destination) as pending:
                    pending.write_bytes(image)
                    pending.replace(destination)
            return destination.read_bytes()


class RelinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    path: Annotated[str, Field(min_length=1, max_length=4096)]
    track_id: Annotated[str, Field(max_length=128)] | None = None


def require_source(service, track_id):
    try:
        return service.source_and_track(track_id)
    except SourceError as exc:
        raise HTTPException(409, str(exc)) from exc


def media_router(service: MediaService, allow_local_paths: bool = True):
    router = APIRouter(prefix="/api/media")

    @router.get("/inventory")
    def inventory():
        with service.store.connection() as connection:
            rows = connection.execute(
                "SELECT tracks.id, media_sources.path, media_sources.fingerprint, media_sources.signature, "
                "media_sources.managed FROM tracks LEFT JOIN media_sources ON tracks.id=media_sources.track_id"
            ).fetchall()
        items = []
        for track_id, path, fingerprint, file_signature, managed in rows:
            state = "missing"
            if path:
                try:
                    Source(Path(path), fingerprint, tuple(json.loads(file_signature)), bool(managed)).check()
                    state = "available"
                except SourceError as error:
                    state = error.status
            items.append({"track_id": track_id, "available": state == "available", "status": state})
        return {"items": items}

    @router.post("/relink")
    def relink(body: RelinkRequest):
        if not allow_local_paths:
            raise HTTPException(403, "Audio relinking is available only on this computer.")
        return service.relink(Path(body.path), body.track_id)

    @router.get("/{track_id}/status")
    def status(track_id: str):
        result = {"track_id": track_id, "audio_url": f"/api/media/{track_id}/audio"}
        try:
            source, _ = service.source_and_track(track_id)
        except SourceError as exc:
            return {**result, "status": exc.status, "available": False, "playback_status": "failed", "error": str(exc)}
        state, error, _, _, _ = service.playback(source)
        return {**result, "status": "available", "available": True, "playback_status": state, "error": error}

    @router.get("/{track_id}/audio")
    @router.head("/{track_id}/audio", include_in_schema=False)
    def audio(track_id: str, request: Request):
        source, _ = require_source(service, track_id)
        state, error, path, content_type, expected = service.playback(source)
        if state != "ready":
            raise HTTPException(503, error or "Playback audio is being prepared.", headers={"Retry-After": "1"})
        return stream_file(path, request, content_type, expected)

    @router.get("/{track_id}/waveform")
    def waveform(track_id: str, level: Literal["overview", "detail"] = "overview"):
        source, _ = require_source(service, track_id)
        return service.waveform(source, level)

    @router.get("/{track_id}/artwork")
    def artwork(track_id: str):
        try:
            source, _ = service.source_and_track(track_id)
            image = service.artwork(source)
        except (AudioError, OSError, ValueError):
            image = b""
        if not image:
            return Response(status_code=404, headers={"Cache-Control": "no-store"})
        return Response(image, media_type="image/png", headers={"Cache-Control": "private, max-age=300"})

    return router
