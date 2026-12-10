"""Durable local audio library analysis queue."""

from contextlib import contextmanager
from itertools import islice
import hashlib
import json
import logging
import os
from pathlib import Path
from threading import Event, Thread
from time import perf_counter

from .audio import AUDIO_FORMATS, MAX_FILE_BYTES, AudioCancelled, AudioError
from .model_engine import ModelEngine, ModelEngineCancelled, ModelEngineError
from .store import fetch_one, identifier, now

MAX_SCAN_FILES = 3000
STATES = ("pending", "running", "succeeded", "cached", "failed")
SECTION_FIELDS = {"songformer": "musical_sections", "edmformer": "dj_sections"}
MODES = {"basic": (), "songformer": ("songformer",), "edmformer": ("edmformer",),
         "both": ("songformer", "edmformer")}
logger = logging.getLogger(__name__)


def _scan(path: Path):
    def report_error(error):
        raise error

    for directory, folders, files in os.walk(path, followlinks=False, onerror=report_error):
        folders[:] = sorted(name for name in folders if not (Path(directory) / name).is_symlink())
        for filename in sorted(files):
            entry = Path(directory) / filename
            if entry.suffix.lower() in AUDIO_FORMATS and not entry.is_symlink() and entry.is_file():
                yield entry


def _lock_worker(file):
    if os.name == "nt":
        import msvcrt

        try:
            msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise BlockingIOError from exc
    else:
        import fcntl

        fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)


def _source_path(root: Path, relative: str) -> Path:
    path = root / relative
    try:
        if path.resolve(strict=True) != path or not path.is_file() or not path.is_relative_to(root):
            raise AudioError("The source has moved or is a symbolic link. Scan its current folder.")
    except (OSError, RuntimeError) as exc:
        raise AudioError("The source is unavailable. Reconnect its drive or scan its current folder.") from exc
    return path


def _signature(stat):
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _fingerprint(path: Path, stop: Event):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    flags |= getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as source:
        initial = _signature(os.fstat(source.fileno()))
        if initial[2] > MAX_FILE_BYTES:
            raise AudioError("File exceeds the 100 MB per-track limit.")
        digest = hashlib.sha256()
        size = 0
        while chunk := source.read(1024 * 1024):
            if stop.is_set():
                raise ModelEngineCancelled("Library worker stopped.")
            size += len(chunk)
            if size > MAX_FILE_BYTES:
                raise AudioError("File exceeds the 100 MB per-track limit.")
            digest.update(chunk)
        if _signature(os.fstat(source.fileno())) != initial:
            raise AudioError("The source changed during analysis. Retry to analyze its current contents.")
    return digest.hexdigest(), initial


def _save(connection, job):
    connection.execute(
        "UPDATE library_jobs SET status = ?, data = ? WHERE id = ?",
        (job["status"], json.dumps(job), job["id"]),
    )


def _error_message(error, job):
    if isinstance(error, OSError) and error.strerror:
        return error.strerror
    source = str(Path(job["root"]) / job["relative_path"])
    return str(error).replace(source, job["relative_path"])


def _public(job):
    return {key: value for key, value in job.items() if key not in {"root", "history"}}


class Library:
    def __init__(self, store, import_path, *, enabled: bool, engine=None, source_registered=None):
        self.store = store
        self.import_path = import_path
        self.enabled = enabled
        self.engine = engine if engine is not None else ModelEngine(store.directory)
        self.source_registered = source_registered
        self.stop = Event()
        self.wake = Event()
        self.thread = None

    def start(self):
        if not self.enabled or (self.thread is not None and self.thread.is_alive()):
            return
        self.stop.clear()
        # Verify the database and take any upgrade backup before accepting requests.
        with self.store.connection():
            pass
        self.thread = Thread(target=self._work, name="DJAI library analysis", daemon=True)
        self.thread.start()

    def shutdown(self):
        self.stop.set()
        self.wake.set()
        if self.thread is not None:
            self.thread.join(timeout=3)

    @contextmanager
    def assistant_slot(self):
        from fastapi import HTTPException
        self.store.directory.mkdir(parents=True, exist_ok=True)
        with (self.store.directory / "interactive-workload.lock").open("ab") as lock:
            try:
                _lock_worker(lock)
            except BlockingIOError as error:
                raise HTTPException(409, "Music analysis or another assistant request is active. Try again when it finishes.") from error
            yield

    def enqueue(self, path: str, mode: str, limit: int | None):
        root = Path(path).expanduser()
        if not root.is_absolute():
            raise ValueError("Choose a folder using an absolute path.")
        root = root.resolve(strict=True)
        if not root.is_dir():
            raise ValueError("Choose an audio folder.")
        batch_id = identifier()
        created_at = now()
        jobs = []
        entries = list(islice(_scan(root), limit if limit is not None else MAX_SCAN_FILES + 1))
        if len(entries) > MAX_SCAN_FILES:
            raise ValueError(f"The folder contains more than {MAX_SCAN_FILES} supported files. Choose a subfolder or set a file limit.")
        for entry in entries:
            jobs.append({
                "id": identifier(), "batch_id": batch_id, "filename": entry.name,
                "root": str(root), "relative_path": str(entry.relative_to(root)),
                "mode": mode, "status": "pending", "stage": "queued", "attempts": 0,
                "created_at": created_at, "started_at": None, "finished_at": None,
                "track_id": None, "error": None, "timings": {}, "models": {}, "history": [],
            })
        with self.store.connection(write=True) as connection:
            connection.executemany(
                "INSERT INTO library_jobs (id, batch_id, status, created_at, data) VALUES (?, ?, ?, ?, ?)",
                [(job["id"], batch_id, job["status"], created_at, json.dumps(job)) for job in jobs],
            )
        self.wake.set()
        return {"batch_id": batch_id, "queued": len(jobs), "items": [_public(job) for job in jobs]}

    def _paused(self, connection):
        row = connection.execute("SELECT value FROM library_settings WHERE key = 'paused'").fetchone()
        return bool(row and row[0] == "1")

    def pause(self, paused):
        with self.store.connection(write=True) as connection:
            connection.execute(
                "INSERT INTO library_settings (key, value) VALUES ('paused', ?) "
                "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                ("1" if paused else "0",),
            )
        self.wake.set()
        return {"paused": paused}

    @staticmethod
    def _pending(job):
        job.update(status="pending", stage="queued", error=None, started_at=None,
                   finished_at=None, timings={}, models={}, track_id=None)

    def retry(self, job_id):
        with self.store.connection(write=True) as connection:
            rows = connection.execute(
                "SELECT data FROM library_jobs WHERE status = 'failed' AND (? IS NULL OR id = ?)",
                (job_id, job_id),
            ).fetchall()
            for (data,) in rows:
                job = json.loads(data)
                self._pending(job)
                _save(connection, job)
        self.wake.set()
        return {"retried": len(rows)}

    def overview(self, batch_id=None, *, benchmark=False):
        counts = dict.fromkeys(STATES, 0)
        if not self.enabled:
            return {"enabled": False, "paused": False, "counts": counts, "items": [], "engines": {}}
        condition = "WHERE (? IS NULL OR batch_id = ?)"
        arguments = (batch_id, batch_id)
        with self.store.connection() as connection:
            paused = self._paused(connection)
            counts.update(connection.execute(
                f"SELECT status, count(*) FROM library_jobs {condition} GROUP BY status", arguments,
            ))
            rows = connection.execute(
                f"SELECT data FROM library_jobs {condition} ORDER BY created_at DESC, rowid ASC LIMIT ?",
                (*arguments, -1 if benchmark else MAX_SCAN_FILES),
            ).fetchall()
            jobs = [json.loads(row[0]) for row in rows]
            items = [_public(job) for job in jobs]
            track_ids = {row[0] for row in connection.execute("SELECT id FROM tracks")}
            for item in items:
                if item["track_id"] not in track_ids:
                    item["track_id"] = None
            if benchmark:
                for item, job in zip(items, jobs):
                    track = fetch_one(connection, "SELECT data FROM tracks WHERE id = ?", (job["track_id"],))
                    item["track_duration"] = (track or {}).get("duration")
                    item["history"] = job["history"]
                    item["section_feedback"] = (track or {}).get("analysis", {}).get("section_feedback", {})
        result = {"enabled": True, "paused": paused, "counts": counts, "items": items,
                  "engines": self.engine.status()}
        if benchmark:
            result.update(exported_at=now(), batch_id=batch_id)
        return result

    def _claim(self):
        with self.store.connection(write=True) as connection:
            if self._paused(connection):
                return None
            job = fetch_one(connection, "SELECT data FROM library_jobs WHERE status = 'pending' ORDER BY rowid LIMIT 1")
            if job:
                job.update(status="running", stage="fingerprint", started_at=now(), attempts=job["attempts"] + 1)
                _save(connection, job)
            return job

    def _work(self):
        self.store.directory.mkdir(parents=True, exist_ok=True)
        with (self.store.directory / "library-worker.lock").open("ab") as lock:
            while not self.stop.is_set():
                try:
                    _lock_worker(lock)
                    break
                except BlockingIOError:
                    self.stop.wait(1)
            if self.stop.is_set():
                return
            with self.store.connection(write=True) as connection:
                rows = connection.execute("SELECT data FROM library_jobs WHERE status = 'running'")
                for (data,) in rows.fetchall():
                    job = json.loads(data)
                    self._pending(job)
                    _save(connection, job)
            while not self.stop.is_set():
                self.wake.clear()
                try:
                    with (self.store.directory / "interactive-workload.lock").open("ab") as workload:
                        try:
                            _lock_worker(workload)
                        except BlockingIOError:
                            self.stop.wait(0.2)
                            continue
                        job = self._claim()
                        if job:
                            self._run(job)
                            continue
                except Exception:
                    logger.exception("Library worker could not update its queue.")
                self.wake.wait(1)

    def _publish_progress(self, job):
        with self.store.connection(write=True) as connection:
            _save(connection, job)

    @contextmanager
    def _stage(self, job, stage):
        if self.stop.is_set():
            raise ModelEngineCancelled("Library worker stopped.")
        job["stage"] = stage
        self._publish_progress(job)
        start = perf_counter()
        try:
            yield
        finally:
            job["timings"][stage] = round(perf_counter() - start, 4)

    def _run(self, job):
        started = perf_counter()
        failures = []
        try:
            root = Path(job["root"])
            with self._stage(job, "fingerprint"):
                path = _source_path(root, job["relative_path"])
                fingerprint, source_signature = _fingerprint(path, self.stop)

            def confirm_source():
                if self.stop.is_set():
                    raise ModelEngineCancelled("Library worker stopped.")
                _source_path(root, job["relative_path"])
                if _signature(path.stat()) != source_signature:
                    raise AudioError("The source changed during analysis. Retry to analyze its current contents.")

            with self._stage(job, "basic"):
                with self.store.connection() as connection:
                    track = fetch_one(connection, "SELECT data FROM tracks WHERE fingerprint = ?", (fingerprint,))
                cache_hit = track is not None
                if track is None:
                    track = self.import_path(path, job["filename"], fingerprint, confirm_source, self.stop)
                elif self.source_registered is not None:
                    confirm_source()
                    self.source_registered(track["id"], path)
                job["track_id"] = track["id"]

            for model in MODES[job["mode"]]:
                try:
                    with self._stage(job, model):
                        confirm_source()
                        result, cached = self._analyze_model(path, track, fingerprint, model, confirm_source)
                        cache_hit = cache_hit and cached
                        job["models"][model] = {**result, "status": "cached" if cached else "succeeded"}
                except ModelEngineCancelled:
                    raise
                except (ModelEngineError, AudioError, OSError) as exc:
                    message = _error_message(exc, job)
                    failures.append((model, message))
                    job["models"][model] = {"status": "failed", "error": message,
                                             "engine_identity": self.engine.identity(model)}
            if failures:
                job.update(status="failed", stage=failures[0][0],
                           error=" | ".join(f"{model}: {message}" for model, message in failures))
            else:
                job.update(status="cached" if cache_hit else "succeeded", stage="complete")
        except (AudioCancelled, ModelEngineCancelled):
            self._pending(job)
            self._publish_progress(job)
            return
        except (AudioError, OSError) as exc:
            job.update(status="failed", error=_error_message(exc, job))
        except Exception:
            logger.exception("Unexpected library analysis error for job %s", job["id"])
            job.update(status="failed", error="Unexpected analysis error. See the application log.")
        job["finished_at"] = now()
        job["timings"]["total"] = round(perf_counter() - started, 4)
        job["history"].append({key: job[key] for key in (
            "attempts", "status", "stage", "error", "started_at", "finished_at", "timings", "models",
        )})
        self._publish_progress(job)

    def _analyze_model(self, path, track, fingerprint, model, confirm_source):
        identity = self.engine.identity(model)
        with self.store.connection() as connection:
            result = fetch_one(
                connection, "SELECT data FROM library_cache WHERE fingerprint = ? AND model = ? AND identity = ?",
                (fingerprint, model, identity),
            ) if identity else None
        cached = result is not None
        if result is None:
            result = self.engine.analyze(path, model, duration=track["duration"], cancel=self.stop)
        confirm_source()
        provenance = {
            "model": result["model"], "engine_identity": result["engine_identity"],
            "model_version": result.get("model_version"), "confidence": None,
        }
        with self.store.connection(write=True) as connection:
            current = fetch_one(connection, "SELECT data FROM tracks WHERE id = ?", (track["id"],))
            if current is None:
                raise AudioError("The track was removed during analysis. Scan the folder again to reimport.")
            analysis = current["analysis"]
            analysis[SECTION_FIELDS[model]] = result["segments"]
            analysis.setdefault("section_provenance", {})[model] = provenance
            connection.execute("UPDATE tracks SET data = ? WHERE id = ?", (json.dumps(current), track["id"]))
            if not cached:
                connection.execute(
                    "INSERT OR IGNORE INTO library_cache (fingerprint, model, identity, data) VALUES (?, ?, ?, ?)",
                    (fingerprint, model, result["engine_identity"], json.dumps(result)),
                )
        return provenance, cached
