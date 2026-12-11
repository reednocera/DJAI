"""Bounded cue previews with independent tempo and semitone settings."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
import hashlib
import json
from pathlib import Path
import re
from shutil import rmtree
from tempfile import TemporaryDirectory
from threading import Event, Lock
from typing import Annotated, Literal, NamedTuple
import wave

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .audio import AudioError, _run_audio_tool
from .media import MediaService, Source, require_source, stream_file

PRE_ROLL = 8
POST_ROLL = 8
MAX_CLIP_SECONDS = 90
SAMPLE_RATE = 44_100
MAX_ACTIVE_JOBS = 16
MAX_FINISHED_JOBS = 64
RENDER_VERSION = "v1"
REHEARSAL_ID = re.compile(r"[a-f0-9]{64}")
Mode = Literal["original", "planned"]
Method = Literal["blend", "hard_cut", "echo_out", "loop_transition"]
TrackId = Annotated[str, Field(min_length=1, max_length=128)]
CueTime = Annotated[float, Field(ge=0, allow_inf_nan=False)]
Tempo = Annotated[float, Field(ge=20, le=350, allow_inf_nan=False)]
KeyShift = Annotated[int, Field(ge=-12, le=12)]


class RehearsalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: TrackId
    target_id: TrackId
    source_cue: CueTime
    target_cue: CueTime
    overlap: Annotated[float, Field(ge=0, le=MAX_CLIP_SECONDS, allow_inf_nan=False)] = 8
    method: Method = "blend"
    source_mode: Mode = "original"
    target_mode: Mode = "original"
    source_bpm: Tempo | None = None
    target_bpm: Tempo | None = None
    source_key_shift: KeyShift | None = None
    target_key_shift: KeyShift | None = None


@dataclass
class RehearsalJob:
    data: dict
    cancel: Event = field(default_factory=Event)


def timing(track, mode, requested_bpm, requested_shift):
    native_bpm = track.get("bpm")
    if mode == "original":
        return native_bpm, 0, 1.0
    bpm = requested_bpm if requested_bpm is not None else track.get("performance_bpm") or native_bpm
    shift = requested_shift if requested_shift is not None else track.get("key_shift", 0)
    if bpm and not native_bpm:
        raise HTTPException(422, "Set the track's original BPM before rehearsing a planned tempo.")
    return bpm, shift or 0, bpm / native_bpm if bpm and native_bpm else 1.0


class CueSettings(NamedTuple):
    track_id: str
    cue: float
    duration: float
    mode: Mode
    bpm: float | None
    shift: int
    ratio: float

    @property
    def remaining(self):
        return (self.duration - self.cue) / self.ratio

    def clip(self, start, end):
        return {
            "track_id": self.track_id, "source_start": start, "source_end": end,
            "cue_offset": (self.cue - start) / self.ratio, "duration": (end - start) / self.ratio,
            "mode": self.mode, "bpm": self.bpm, "key_shift": self.shift, "tempo_ratio": self.ratio,
        }


def atempo_filters(ratio):
    # Staying within 0.5–2x per stage avoids FFmpeg's sample-skipping fast path.
    filters = []
    while ratio < 0.5:
        filters.append("atempo=0.5")
        ratio *= 2
    while ratio > 2:
        filters.append("atempo=2")
        ratio /= 2
    if abs(ratio - 1) > 1e-9:
        filters.append(f"atempo={ratio:.12f}")
    return filters


def render_clip(source: Source, clip: dict, output: Path, cancel: Event):
    seconds = clip["source_end"] - clip["source_start"]
    # Give the overlap windows context beyond this clip's end, then cap the
    # rendered timeline at the requested duration. At the track end that
    # context is silence, capped before it can lengthen the clip.
    filters = [f"atrim=duration={seconds + 0.12:.9f}", "asetpts=PTS-STARTPTS", "apad=pad_dur=0.16"]
    ratio = clip["tempo_ratio"]
    if shift := clip["key_shift"]:
        sample_rate = round(SAMPLE_RATE * 2 ** (shift / 12))
        filters += [f"aresample={SAMPLE_RATE}", f"asetrate={sample_rate}", f"aresample={SAMPLE_RATE}"]
        ratio *= SAMPLE_RATE / sample_rate
    filters.extend(atempo_filters(ratio))
    filters.append("apad=pad_dur=0.12")
    input_options = source.input_options()
    _run_audio_tool(
        ["ffmpeg", "-nostdin", "-v", "error", "-ss", f'{clip["source_start"]:.9f}', *input_options,
         "-map", "0:a:0", "-vn", "-af", ",".join(filters), "-ac", "2", "-ar", str(SAMPLE_RATE),
         "-t", f'{clip["duration"]:.9f}', "-c:a", "pcm_s16le", "-y", str(output)],
        timeout=90, cancel=cancel,
    )
    source.check()
    with wave.open(str(output), "rb") as wav:
        actual = wav.getnframes() / wav.getframerate()
    if not actual or actual < clip["duration"] - 0.15:
        raise AudioError("The rendered cue clip ended before its expected position.")
    return {**clip, "duration": actual, "cue_offset": min(actual, clip["cue_offset"])}


class RehearsalService:
    artifacts = ("a.wav", "b.wav")
    cache_name = "rehearsal-cache"
    render_version = RENDER_VERSION
    cache_budget_bytes = None

    def __init__(self, media: MediaService):
        self.media = media
        self.cache = media.store.directory / self.cache_name / self.render_version
        self._jobs = {}
        self._lock = Lock()
        self._worker = ThreadPoolExecutor(max_workers=2, thread_name_prefix="djai-rehearsal")
        self._closed = False

    def close(self):
        with self._lock:
            self._closed = True
            for job in self._jobs.values():
                job.cancel.set()
        self._worker.shutdown(wait=True, cancel_futures=True)

    def _cached(self, job_id):
        folder = self.cache / job_id
        if not all((folder / filename).is_file() for filename in self.artifacts):
            return None
        try:
            return json.loads((folder / "rehearsal.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def _mapping(self, request, source_track, target_track):
        specs = []
        for side, track in (("source", source_track), ("target", target_track)):
            mode = getattr(request, f"{side}_mode")
            bpm, shift, ratio = timing(track, mode, getattr(request, f"{side}_bpm"),
                                       getattr(request, f"{side}_key_shift"))
            cue = getattr(request, f"{side}_cue")
            duration = track["duration"]
            if cue > duration or (side == "target" and (duration - cue) / ratio < 0.01):
                raise HTTPException(422, f"The {side} cue must leave playable audio within the track.")
            specs.append(CueSettings(track["id"], cue, duration, mode, bpm, shift, ratio))
        source, target = specs
        overlap = 0 if request.method == "hard_cut" else min(
            request.overlap, source.remaining, target.remaining, MAX_CLIP_SECONDS - PRE_ROLL,
        )
        source_lead = min(PRE_ROLL, source.cue / source.ratio)
        source_after = min(max(overlap, 0.04 - source_lead), source.remaining)
        source_start = max(0, source.cue - source_lead * source.ratio)
        source_end = min(source.duration, source.cue + source_after * source.ratio)
        target_end = min(target.duration, target.cue + (overlap + POST_ROLL) * target.ratio)
        return {
            "method": request.method,
            "overlap": overlap,
            "requested_overlap": request.overlap,
            "source_cue": request.source_cue,
            "target_cue": request.target_cue,
            "source": source.clip(source_start, source_end),
            "target": target.clip(target.cue, target_end),
        }

    def create(self, request: RehearsalRequest):
        source, source_track = require_source(self.media, request.source_id)
        target, target_track = require_source(self.media, request.target_id)
        data = self._mapping(request, source_track, target_track)
        cache_key = json.dumps([RENDER_VERSION, source.fingerprint, target.fingerprint, data], sort_keys=True)
        job_id = hashlib.sha256(cache_key.encode()).hexdigest()
        for side, label in (("source", "a"), ("target", "b")):
            data[side]["audio_url"] = f"/api/rehearsals/{job_id}/audio/{label}"
        data.update(id=job_id, status="pending", error=None)
        return self.submit(data, source, target)

    def submit(self, data, source, target):
        job_id = data["id"]
        with self._lock:
            if cached := self._cached(job_id):
                return cached
            if previous := self._jobs.get(job_id):
                if previous.data["status"] in ("pending", "rendering"):
                    return previous.data.copy()
            active = sum(job.data["status"] in ("pending", "rendering") for job in self._jobs.values())
            if self._closed or active >= MAX_ACTIVE_JOBS:
                raise HTTPException(503, "DJAI is busy preparing rehearsal audio. Try again shortly.")
            finished = [key for key, job in self._jobs.items() if job.data["status"] in ("cancelled", "failed")]
            for key in finished[:-MAX_FINISHED_JOBS + 1]:
                del self._jobs[key]
            job = RehearsalJob(data)
            self._jobs[job_id] = job
            self._worker.submit(self._render, job, source, target)
            return data.copy()

    def render_artifacts(self, job, source, target, pending):
        return {
            "source": render_clip(source, job.data["source"], pending / "a.wav", job.cancel),
            "target": render_clip(target, job.data["target"], pending / "b.wav", job.cancel),
        }

    def prune_cache(self, keep):
        if self.cache_budget_bytes is None:
            return
        cached = []
        for folder in self.cache.iterdir():
            if not REHEARSAL_ID.fullmatch(folder.name) or folder.is_symlink():
                continue
            try:
                manifest = (folder / "rehearsal.json").stat()
                size = sum((folder / name).stat().st_size for name in self.artifacts)
                cached.append((manifest.st_mtime_ns, size, folder))
            except OSError:
                continue
        remaining = sum(size for _, size, _ in cached)
        for _, size, folder in sorted(cached):
            if remaining <= self.cache_budget_bytes:
                break
            if folder.name == keep:
                continue
            try:
                rmtree(folder)
                remaining -= size
            except OSError:
                continue

    def _render(self, job, source, target):
        with self._lock:
            if job.cancel.is_set():
                return
            job.data["status"] = "rendering"
        job_id = job.data["id"]
        try:
            self.cache.mkdir(parents=True, exist_ok=True)
            with TemporaryDirectory(prefix=".pending-", dir=self.cache) as directory:
                pending = Path(directory)
                rendered = self.render_artifacts(job, source, target, pending)
                ready = {**job.data, **rendered, "status": "ready"}
                (pending / "rehearsal.json").write_text(json.dumps(ready), encoding="utf-8")
                with self._lock:
                    if job.cancel.is_set():
                        return
                    destination = self.cache / job_id
                    destination.mkdir(exist_ok=True)
                    for filename in (*self.artifacts, "rehearsal.json"):
                        (pending / filename).replace(destination / filename)
                    self._jobs.pop(job_id, None)
                    self.prune_cache(job_id)
        except (AudioError, OSError, ValueError, EOFError, wave.Error) as exc:
            with self._lock:
                if not job.cancel.is_set():
                    job.data["status"] = "failed"
                    job.data["error"] = str(exc) if isinstance(exc, AudioError) else "DJAI could not render these cue clips."

    def status(self, job_id):
        if not REHEARSAL_ID.fullmatch(job_id):
            raise HTTPException(404, "Rehearsal not found.")
        with self._lock:
            if job := self._jobs.get(job_id):
                return job.data.copy()
            if data := self._cached(job_id):
                return data
        raise HTTPException(404, "Rehearsal not found.")

    def cancel(self, job_id):
        data = self.status(job_id)
        with self._lock:
            if job := self._jobs.get(job_id):
                if job.data["status"] in ("pending", "rendering"):
                    job.cancel.set()
                    job.data.update(status="cancelled", error=None)
                return job.data.copy()
            return self._cached(job_id) or data


def rehearsal_router(service: RehearsalService):
    router = APIRouter(prefix="/api/rehearsals")

    @router.post("")
    def create(body: RehearsalRequest):
        return service.create(body)

    @router.get("/{job_id}")
    def status(job_id: str):
        return service.status(job_id)

    @router.delete("/{job_id}")
    def cancel(job_id: str):
        return service.cancel(job_id)

    @router.get("/{job_id}/audio/{side}")
    @router.head("/{job_id}/audio/{side}", include_in_schema=False)
    def audio(job_id: str, side: Literal["a", "b"], request: Request):
        data = service.status(job_id)
        if data["status"] != "ready":
            raise HTTPException(409, "This rehearsal audio is not ready.")
        return stream_file(service.cache / job_id / f"{side}.wav", request, "audio/wav")

    return router
