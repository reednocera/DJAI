"""Refresh source-time evidence for one existing recording."""

from contextlib import nullcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from fastapi import FastAPI, HTTPException

from .audio import AUDIO_FORMATS, AudioCancelled, AudioError, analyze_audio
from .media import MediaService, Source, SourceError, fingerprint_file
from .musical_evidence import EVIDENCE_VERSION, effective_musical_evidence


def _current_evidence(track: dict) -> bool:
    evidence = (track.get("analysis") or {}).get("musical_evidence") or {}
    return evidence.get("version") == EVIDENCE_VERSION and bool(evidence.get("local_windows"))


def _compute_evidence(media: MediaService, source: Source, cancel) -> dict:
    extension = source.path.suffix.lower()
    if extension not in AUDIO_FORMATS:
        raise AudioError("Relink an MP3, WAV, AIFF or FLAC source before analyzing this recording.")
    # Decode private, verified bytes even if the device disconnects or a path changes while FFmpeg runs.
    with TemporaryDirectory(prefix=".evidence-refresh-", dir=media.store.directory) as scratch:
        sample_path = Path(scratch) / f"source{extension}"
        with sample_path.open("wb") as output:
            fingerprint, file_signature = fingerprint_file(source.path, output=output)
        if fingerprint != source.fingerprint or file_signature != source.signature:
            raise SourceError("The audio changed before analysis. Relink the original recording and retry.", "changed")
        return analyze_audio(sample_path, extension, cancel=cancel)["analysis"]["musical_evidence"]


def _save_evidence(media: MediaService, track_id: str, source: Source, evidence: dict) -> dict:
    with media.store.connection(write=True) as connection:
        row = connection.execute(
            """SELECT tracks.fingerprint, tracks.data, media_sources.path, media_sources.fingerprint,
                      media_sources.signature
               FROM tracks LEFT JOIN media_sources ON media_sources.track_id = tracks.id WHERE tracks.id = ?""",
            (track_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(404, "This track was removed while analysis was running.")
        fingerprint, data, path, linked_fingerprint, file_signature = row
        if (fingerprint != source.fingerprint or linked_fingerprint != source.fingerprint
                or path != str(source.path) or tuple(json.loads(file_signature)) != source.signature):
            raise SourceError("The track's linked audio changed during analysis. Retry with its current source.", "changed")
        source.check()
        track = json.loads(data)
        track["analysis"] = {**(track.get("analysis") or {}), "musical_evidence": evidence}
        connection.execute("UPDATE tracks SET data = ? WHERE id = ?", (json.dumps(track), track_id))
        return track


def register_evidence_refresh(app: FastAPI, media: MediaService, library=None) -> None:
    refresh_lock = Lock()

    @app.post("/api/tracks/{track_id}/musical-evidence/refresh")
    def refresh_evidence(track_id: str, force: bool = False):
        try:
            source, track = media.source_and_track(track_id)
            if not force and _current_evidence(track):
                status = "cached"
            else:
                if not refresh_lock.acquire(blocking=False):
                    raise HTTPException(409, "Another recording is being analyzed. Try again when it finishes.")
                try:
                    with library.assistant_slot() if library is not None else nullcontext():
                        # Recheck the link after entering the workload slot.
                        source, track = media.source_and_track(track_id)
                        if not force and _current_evidence(track):
                            status = "cached"
                        else:
                            evidence = _compute_evidence(media, source, library.stop if library is not None else None)
                            track = _save_evidence(media, track_id, source, evidence)
                            status = "refreshed"
                finally:
                    refresh_lock.release()
        except (SourceError, AudioCancelled) as exc:
            raise HTTPException(409, str(exc)) from exc
        except AudioError as exc:
            raise HTTPException(422, str(exc)) from exc
        except OSError as exc:
            raise HTTPException(409, "DJAI could not read the audio or prepare temporary analysis storage.") from exc
        return {"track_id": track_id, "status": status, "musical_evidence": effective_musical_evidence(track)}
