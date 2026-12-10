"""Local track decoding and audio-derived tempo, key, energy, and sections."""

from collections.abc import Iterator
from pathlib import Path
import json
import math
import subprocess
from threading import Event
from time import monotonic

import numpy as np

from .theory import PITCHES

SAMPLE_RATE = 11_025
MAX_DURATION = 15 * 60
MAX_FILE_BYTES = 100 * 1024 * 1024
AUDIO_FORMATS = {".mp3": "mp3", ".wav": "wav", ".aiff": "aiff", ".aif": "aiff", ".flac": "flac"}
MAJOR_PROFILE = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
MINOR_PROFILE = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])


class AudioError(ValueError):
    pass


class AudioCancelled(AudioError):
    """The user closed the app while local audio analysis was running."""


def _check_cancel(cancel: Event | None):
    if cancel is not None and cancel.is_set():
        raise AudioCancelled("Audio analysis was interrupted; the queued file can be resumed.")


def _run_audio_tool(command: list[str], timeout: int, cancel: Event | None = None) -> bytes:
    _check_cancel(cancel)
    try:
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              stdin=subprocess.DEVNULL) as process:
            deadline = monotonic() + timeout
            try:
                while True:
                    _check_cancel(cancel)
                    remaining = deadline - monotonic()
                    if remaining <= 0:
                        raise AudioError("Audio decoding timed out.")
                    try:
                        stdout, _ = process.communicate(timeout=min(0.1, remaining))
                        break
                    except subprocess.TimeoutExpired:
                        continue
                if process.returncode:
                    raise AudioError("The audio could not be decoded. Check that the file is playable and matches its extension.")
                _check_cancel(cancel)
                return stdout
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.communicate(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.communicate()
    except FileNotFoundError as exc:
        raise AudioError("FFmpeg and FFprobe must be installed to import audio.") from exc


def decode(path: Path, extension: str, cancel: Event | None = None) -> tuple[np.ndarray, dict]:
    audio_format = AUDIO_FORMATS[extension]
    input_options = ["-protocol_whitelist", "file,pipe", "-f", audio_format, "-i", str(path)]
    probe = _run_audio_tool(
        ["ffprobe", "-v", "error", *input_options, "-show_entries", "format=duration:format_tags",
         "-of", "json"],
        timeout=15, cancel=cancel,
    )
    try:
        audio_format_info = json.loads(probe).get("format", {})
        probed_duration = float(audio_format_info.get("duration", "nan"))
    except (ValueError, TypeError, AttributeError):
        audio_format_info, probed_duration = {}, math.nan
    if probed_duration > MAX_DURATION + 0.1:
        raise AudioError("Audio exceeds the 15-minute track limit.")
    decoded = _run_audio_tool(
        ["ffmpeg", "-nostdin", "-v", "error", *input_options, "-map", "0:a:0", "-vn",
         "-ac", "1", "-ar", str(SAMPLE_RATE), "-t", str(MAX_DURATION + 1), "-f", "f32le", "pipe:1"],
        timeout=90, cancel=cancel,
    )
    samples = np.frombuffer(decoded, dtype="<f4")
    if len(samples) > SAMPLE_RATE * MAX_DURATION:
        raise AudioError("Audio exceeds the 15-minute track limit.")
    if len(samples) < SAMPLE_RATE:
        raise AudioError("Audio must be at least one second long.")
    if not np.isfinite(samples).all():
        raise AudioError("Audio contains invalid sample values.")
    tags = audio_format_info.get("tags", {})
    return np.clip(samples, -1, 1), {key.casefold(): value for key, value in tags.items()}


def _spectra(samples: np.ndarray, size: int, hop: int, cancel: Event | None = None) -> Iterator[np.ndarray]:
    frames = np.lib.stride_tricks.sliding_window_view(samples, size)[::hop]
    window = np.hanning(size)
    for start in range(0, len(frames), 512):
        _check_cancel(cancel)
        yield np.abs(np.fft.rfft(frames[start:start + 512] * window, axis=1))


def _autocorrelation(values: np.ndarray) -> np.ndarray:
    """Linear autocorrelation at nonnegative lags, without a SciPy binary dependency."""
    if not len(values):
        return np.empty(0, dtype=float)
    # Zero padding prevents the end of the onset envelope wrapping onto its start.
    fft_size = 1 << (2 * len(values) - 1).bit_length()
    spectrum = np.fft.rfft(values, n=fft_size)
    return np.fft.irfft(spectrum * spectrum.conj(), n=fft_size)[:len(values)]


def _tempo(samples: np.ndarray, cancel: Event | None = None) -> tuple[float | None, float, float]:
    frame_size, hop = 1024, 128
    frame_rate = SAMPLE_RATE / hop
    if len(samples) < 4 * SAMPLE_RATE:
        return None, 0, 0
    envelopes = []
    previous = np.zeros((1, frame_size // 2 + 1))
    for spectra in _spectra(samples, frame_size, hop, cancel):
        magnitude = np.log1p(30 * spectra)
        changes = np.maximum(0, np.diff(magnitude, axis=0, prepend=previous))
        envelopes.append(changes.mean(axis=1))
        previous = magnitude[-1:]
    onset = np.concatenate(envelopes)
    onset[0] = 0
    onset = np.maximum(0, onset - np.percentile(onset, 45))
    centered = onset - onset.mean()
    ac = _autocorrelation(centered)
    if ac[0] <= 1e-5:
        return None, 0, 0
    ac /= ac[0]
    minimum = int(60 * frame_rate / 200)
    maximum = round(60 * frame_rate / 70)
    lags = np.arange(minimum, maximum + 1)
    bpms = 60 * frame_rate / lags
    local_peaks = (ac[lags] >= ac[lags - 1]) & (ac[lags] >= ac[lags + 1])
    support = 0.55 * ac[lags] + 0.30 * ac[2 * lags] + 0.15 * ac[3 * lags]
    preference = np.exp(-0.13 * np.log2(bpms / 122) ** 2)
    lag_index = int(np.argmax(np.where(local_peaks, support * preference, -1)))
    lag = int(lags[lag_index])
    confidence = float(np.clip(support[lag_index], 0, 1))
    if not local_peaks.any() or confidence < 0.09:
        return None, confidence, 0
    curvature = ac[lag - 1] - 2 * ac[lag] + ac[lag + 1]
    offset = float(0.5 * (ac[lag - 1] - ac[lag + 1]) / curvature) if curvature < 0 else 0
    period = lag + offset
    phases = (np.arange(len(onset)) % period) * 2 * np.pi / period
    phase = np.angle(np.sum(onset * np.exp(1j * phases))) % (2 * np.pi)
    beat_offset = (phase * period / (2 * np.pi) + frame_size / (2 * hop)) / frame_rate
    return round(float(60 * frame_rate / period), 2), confidence, round(float(beat_offset % (period / frame_rate)), 3)


def _estimate_key(samples: np.ndarray, cancel: Event | None = None) -> tuple[str | None, float]:
    size, hop = 4096, 2048
    min_bin = math.ceil(55 * size / SAMPLE_RATE)
    max_bin = math.floor(1_600 * size / SAMPLE_RATE)
    chroma = np.zeros(12)
    for spectra in _spectra(samples, size, hop, cancel):
        central = spectra[:, min_bin:max_bin]
        left = spectra[:, min_bin - 1:max_bin - 1]
        right = spectra[:, min_bin + 1:max_bin + 1]
        peaks = (
            (central > left) & (central >= right) &
            (central > 0.07 * spectra.max(axis=1, keepdims=True)) & (central > 0.1)
        )
        rows, columns = np.nonzero(peaks)
        if not len(rows):
            continue
        center = np.log(central[rows, columns])
        lower = np.log(np.maximum(left[rows, columns], 1e-10))
        upper = np.log(np.maximum(right[rows, columns], 1e-10))
        denominator = lower - 2 * center + upper
        offset = np.divide(0.5 * (lower - upper), denominator, out=np.zeros_like(center), where=denominator != 0)
        frequency = (min_bin + columns + offset) * SAMPLE_RATE / size
        midi = 69 + 12 * np.log2(frequency / 440)
        nearest = np.rint(midi).astype(int)
        weights = central[rows, columns] ** 0.8 / np.sqrt(frequency)
        weights *= np.maximum(0.1, 1 - 1.4 * np.abs(midi - nearest))
        chroma += np.bincount(nearest % 12, weights=weights, minlength=12)
    if chroma.sum() == 0 or np.count_nonzero(chroma > chroma.max() * 0.08) < 3:
        return None, 0
    scores = []
    for mode, profile in (("major", MAJOR_PROFILE), ("minor", MINOR_PROFILE)):
        for pitch, name in enumerate(PITCHES):
            score = float(np.corrcoef(chroma, np.roll(profile, pitch))[0, 1])
            scores.append((score, f"{name} {mode}"))
    scores.sort(reverse=True)
    top, key = scores[0]
    confidence = float(np.clip(0.65 * top + 2 * (top - scores[1][0]), 0, 1))
    return (key if top >= 0.28 else None), confidence


def _section_analysis(samples: np.ndarray, duration: float, bpm: float | None) -> list[dict]:
    window_seconds = min(32 * 60 / bpm, max(duration / 6, 1)) if bpm else min(12, max(duration / 3, 1))
    # Prefer eight-bar windows on typical tracks. Short excerpts still get useful relative levels.
    boundaries = np.arange(0, duration, window_seconds).tolist() + [duration]
    if len(boundaries) > 2 and boundaries[-1] - boundaries[-2] < window_seconds / 3:
        boundaries.pop(-2)
    levels = [
        float(np.sqrt(np.mean(np.square(samples[int(start * SAMPLE_RATE):int(end * SAMPLE_RATE)]))))
        for start, end in zip(boundaries, boundaries[1:])
    ]
    typical = float(np.median(levels))
    sections = []
    for index, level in enumerate(levels):
        if level < typical * 0.73:
            label = "Low energy"
        elif index and level > max(typical * 1.22, levels[index - 1] * 1.65):
            label = "Energy lift"
        elif index and index < len(levels) - 1 and levels[index - 1] < level * 0.8 < levels[index + 1] * 0.64:
            label = "Build"
        else:
            label = "Steady"
        start, end = round(boundaries[index], 2), round(boundaries[index + 1], 2)
        if sections and sections[-1]["label"] == label:
            sections[-1]["end"] = end
        else:
            sections.append({"start": start, "end": end, "label": label})
    return sections


def analyze_audio(path: Path, extension: str, cancel: Event | None = None) -> dict:
    samples, tags = decode(path, extension, cancel)
    duration = len(samples) / SAMPLE_RATE
    bpm, tempo_confidence, beat_offset = _tempo(samples, cancel)
    key, key_confidence = _estimate_key(samples, cancel)
    rms = float(np.sqrt(np.mean(np.square(samples))))
    waveform = [float(np.max(np.abs(chunk))) for chunk in np.array_split(samples, 120)]
    waveform_peak = max(waveform) or 1
    warnings = ["Sections are estimated from loudness. Confirm phrase starts and cue points by ear."]
    if bpm is None:
        warnings.append("No reliable tempo estimate. Set BPM manually if known.")
    elif tempo_confidence < 0.32:
        warnings.append("Tempo confidence is low.")
    if bpm is not None:
        warnings.append("Confirm the beat count by ear. Half-time or double-time can fit the same audio.")
    if key is None:
        warnings.append("No reliable global key estimate. Set the key manually if known.")
    elif key_confidence < 0.65:
        warnings.append("Key confidence is low. Confirm the estimate by ear.")
    return {
        "title": str(tags.get("title") or "").strip(),
        "artist": str(tags.get("artist") or "").strip(),
        "version": str(tags.get("version") or tags.get("mix") or "").strip(),
        "genre": str(tags.get("genre") or "").strip(),
        "bpm": bpm,
        "key": key,
        "energy": round(float(np.clip(1 + 4 * np.log10(max(rms, 0.01) / 0.01), 1, 10)), 1),
        "duration": round(duration, 2),
        "analysis": {
            "confidence": round((tempo_confidence + key_confidence) / 2, 2),
            "tempo_confidence": round(tempo_confidence, 2),
            "key_confidence": round(key_confidence, 2),
            "beat_offset": beat_offset,
            "warnings": warnings,
            "segments": _section_analysis(samples, duration, bpm),
            "waveform": [round(value / waveform_peak, 3) for value in waveform],
        },
    }
