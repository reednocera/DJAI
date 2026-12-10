"""Run the installed SongFormer/EDMFormer structure models on local audio."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from time import monotonic
import json
import os
import shutil
import signal
import subprocess
import sys

from .audio import AUDIO_FORMATS, MAX_DURATION

MODEL_FILES = {
    "songformer": "songformer-f32.gguf",
    "edmformer": "edmformer-f32.gguf",
}
MODEL_LABELS = {
    "songformer": frozenset(("intro", "verse", "chorus", "bridge", "inst", "outro", "silence", "pre-chorus")),
    "edmformer": frozenset(("intro", "buildup", "drop", "breakdown", "outro", "silence")),
}
SHARED_FILES = ("musicfm-f16.gguf", "muq-f16.gguf")
END_TOLERANCE = 0.30


class ModelEngineError(RuntimeError):
    """The requested structure model is unavailable or did not return usable output."""


class ModelEngineCancelled(ModelEngineError):
    """The model run was cancelled."""


@dataclass(frozen=True)
class ModelConfig:
    executable: Path
    models_dir: Path
    cpu_only: bool
    prepare_pcm: bool
    timeout_seconds: float
    version: str


def _positive_number(value: object) -> bool:
    return type(value) in (int, float) and 0 < value <= sys.float_info.max


def _normalize_segments(payload: object, model: str, duration: float | None) -> tuple[list[dict], float]:
    invalid = f"{model} returned invalid structure segments."
    if not isinstance(payload, list) or not payload:
        raise ModelEngineError(invalid)
    segments = []
    boundary = 0.0
    for row in payload:
        if not isinstance(row, dict):
            raise ModelEngineError(invalid)
        start, end, label = row.get("start"), row.get("end"), row.get("label")
        if (
            type(start) not in (int, float) or start != boundary
            or not _positive_number(end) or end <= start
            or not isinstance(label, str) or label not in MODEL_LABELS[model]
        ):
            raise ModelEngineError(invalid)
        segments.append({"start": float(start), "end": float(end), "label": label})
        boundary = end
    if duration is None:
        return segments, float(boundary)
    if not _positive_number(duration) or abs(boundary - duration) > END_TOLERANCE:
        raise ModelEngineError(f"{model} returned an invalid timeline for this track's duration.")
    while segments and segments[-1]["start"] >= duration:
        segments.pop()
    segments[-1]["end"] = float(duration)
    return segments, float(duration)


def _stop(process: subprocess.Popen) -> None:
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        pass
    try:
        process.wait(timeout=0.5)
    except subprocess.TimeoutExpired:
        pass
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    process.wait()


class ModelEngine:
    def __init__(self, data_dir: Path):
        self.config_path = Path(data_dir).expanduser().resolve() / "local-models.json"

    def _config(self) -> ModelConfig:
        try:
            data = json.loads(self.config_path.read_text(encoding="utf-8"))
            executable = self.config_path.parent / Path(data["executable"]).expanduser()
            models_dir = self.config_path.parent / Path(data["models_dir"]).expanduser()
            timeout = data.get("timeout_seconds", 900)
            cpu_only = data.get("cpu_only", False)
            prepare_pcm = data.get("prepare_pcm", False)
            version = data.get("version", "")
            if (
                not _positive_number(timeout) or not isinstance(cpu_only, bool)
                or not isinstance(prepare_pcm, bool) or not isinstance(version, str)
            ):
                raise ValueError
            return ModelConfig(executable.resolve(), models_dir.resolve(), cpu_only, prepare_pcm, timeout, version)
        except FileNotFoundError as error:
            raise ModelEngineError("Local models are not installed. Run scripts/setup-local-models.sh.") from error
        except (OSError, RuntimeError, TypeError, KeyError, ValueError, OverflowError) as error:
            raise ModelEngineError("Local model settings are invalid. Check local-models.json.") from error

    @staticmethod
    def _identity(config: ModelConfig, model: str) -> str:
        if model not in MODEL_FILES:
            raise ModelEngineError(f"Unknown structure model: {model}.")
        if not os.access(config.executable, os.X_OK) or not config.executable.is_file():
            raise ModelEngineError("The local model executable is missing or is not executable.")
        signature = ["djai-local-model-v1", model, config.version, config.cpu_only, "EDMFORMER_CPU" in os.environ]
        files = [config.executable, *(config.models_dir / name for name in (*SHARED_FILES, MODEL_FILES[model]))]
        if config.prepare_pcm:
            ffmpeg = shutil.which("ffmpeg")
            if ffmpeg is None:
                raise ModelEngineError("FFmpeg is required to prepare audio for the local models.")
            files.append(Path(ffmpeg).resolve())
        for path in files:
            try:
                info = path.stat()
                if not path.is_file() or not info.st_size or not os.access(path, os.R_OK):
                    raise OSError
            except OSError as error:
                raise ModelEngineError(f"Required local model file is missing or unreadable: {path.name}.") from error
            signature.append((str(path), info.st_size, info.st_ino, info.st_mtime_ns, info.st_ctime_ns))
        return sha256(json.dumps(signature).encode()).hexdigest()

    def identity(self, mode: str) -> str | None:
        try:
            return self._identity(self._config(), mode)
        except ModelEngineError:
            return None

    def status(self) -> dict[str, dict]:
        status = {}
        for mode in MODEL_FILES:
            try:
                config = self._config()
                identity = self._identity(config, mode)
            except ModelEngineError as error:
                status[mode] = {"available": False, "detail": str(error), "identity": None}
            else:
                status[mode] = {
                    "available": True, "detail": "Ready for local structure analysis.",
                    "identity": identity, "version": config.version or None,
                }
        return status

    def analyze(
        self, path: Path, mode: str, *, duration: float | None = None, cancel: Event | None = None
    ) -> dict:
        if cancel is not None and cancel.is_set():
            raise ModelEngineCancelled("Local structure analysis was cancelled.")
        config = self._config()
        identity = self._identity(config, mode)
        deadline = monotonic() + config.timeout_seconds
        audio_path = Path(path).absolute()
        with TemporaryDirectory(prefix="djai-model-") as temporary:
            directory = Path(temporary)
            prefix = directory / "structure"
            if config.prepare_pcm:
                audio_path = self._prepare_audio(audio_path, directory, deadline, cancel)
            command = [str(config.executable), "-m", str(config.models_dir), "-V", mode, "-o", str(prefix), "-q"]
            if config.cpu_only:
                command.append("-c")
            command.append(str(audio_path))
            try:
                with (directory / "engine.log").open("w+b") as log:
                    code = self._run(command, deadline, cancel, log)
                    log.seek(max(0, log.tell() - 4096))
                    diagnostics = log.read().decode("utf-8", errors="replace").splitlines()
                if code:
                    detail = diagnostics[-1][:300] if diagnostics else f"Exit status {code}."
                    raise ModelEngineError(f"{mode} failed. {detail}")
                if any("weights are the other head's" in line for line in diagnostics):
                    raise ModelEngineError(f"{mode} ran with weights for a different model.")
                payload = json.loads(prefix.with_suffix(".json").read_text(encoding="utf-8"))
            except (OSError, ValueError) as error:
                raise ModelEngineError(f"{mode} could not produce readable structure output.") from error
            if self._identity(config, mode) != identity:
                raise ModelEngineError(f"{mode} model files changed during analysis. Retry the track.")
        segments, duration = _normalize_segments(payload, mode, duration)
        return {
            "segments": segments, "duration": duration, "model": mode,
            "engine_identity": identity, "model_version": config.version or None,
        }

    def _prepare_audio(self, source: Path, directory: Path, deadline: float, cancel: Event | None) -> Path:
        destination = directory / "audio.wav"
        audio_format = AUDIO_FORMATS.get(source.suffix.lower())
        if audio_format is None:
            raise ModelEngineError("Supported audio formats are MP3, WAV, AIFF and FLAC.")
        command = [
            "ffmpeg", "-nostdin", "-v", "error", "-protocol_whitelist", "file,pipe",
            "-f", audio_format, "-i", str(source),
            "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "24000", "-t", str(MAX_DURATION + 1),
            "-c:a", "pcm_f32le", str(destination),
        ]
        try:
            with (directory / "decode.log").open("wb") as log:
                code = self._run(command, deadline, cancel, log)
            if code:
                raise ModelEngineError("FFmpeg could not decode the local track for structure analysis.")
        except OSError as error:
            raise ModelEngineError("FFmpeg could not prepare audio for structure analysis.") from error
        return destination

    @staticmethod
    def _run(command: list[str], deadline: float, cancel: Event | None, log) -> int:
        if cancel is not None and cancel.is_set():
            raise ModelEngineCancelled("Local structure analysis was cancelled.")
        if deadline <= monotonic():
            raise ModelEngineError("Local structure analysis timed out.")
        with subprocess.Popen(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=log, start_new_session=True
        ) as process:
            try:
                while process.poll() is None:
                    if cancel is not None and cancel.is_set():
                        raise ModelEngineCancelled("Local structure analysis was cancelled.")
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        raise ModelEngineError("Local structure analysis timed out.")
                    try:
                        process.wait(timeout=min(0.25, remaining))
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if process.poll() is None:
                    _stop(process)
            return process.returncode
