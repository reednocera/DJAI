from copy import deepcopy
import io
import wave

import numpy as np
import pytest

from backend.audio import SAMPLE_RATE, analyze_audio
from backend.musical_evidence import effective_musical_evidence
from tests.audio_factory import encode_wav, make_wav


def _samples(tonic, bpm, duration):
    with wave.open(io.BytesIO(make_wav(tonic, bpm, duration, SAMPLE_RATE)), "rb") as recording:
        return np.frombuffer(recording.readframes(recording.getnframes()), dtype="<i2")


def _analyze(tmp_path, samples):
    source = tmp_path / "source.wav"
    recorded_bytes = encode_wav(samples, SAMPLE_RATE)
    source.write_bytes(recorded_bytes)
    result = analyze_audio(source, ".wav")
    assert source.read_bytes() == recorded_bytes
    return result


def test_local_evidence_finds_tempo_and_key_changes_without_a_false_global_grid(tmp_path):
    recording = np.concatenate((_samples(60, 112, 12), _samples(67, 137, 12)))
    track = _analyze(tmp_path, recording)
    evidence = track["analysis"]["musical_evidence"]
    assert evidence["version"] == 1 and evidence["timebase"] == "source_seconds"
    first, second = evidence["local_windows"]
    assert (first["start"], first["end"], second["start"], second["end"]) == (0, 12, 12, 24)
    assert first["bpm"]["value"] == pytest.approx(112, abs=0.6)
    assert second["bpm"]["value"] == pytest.approx(137, abs=0.6)
    assert [window["key"]["value"] for window in (first, second)] == ["C major", "G major"]
    assert all(window[field]["provenance"] == "estimated" for window in (first, second) for field in ("bpm", "key"))
    assert evidence["beatgrid"]["provenance"] == "unknown"
    assert evidence["beatgrid"]["phase_seconds"] is None


def test_stable_click_phase_is_approximate_and_leaves_meter_and_downbeat_unknown(tmp_path):
    track = _analyze(tmp_path, _samples(60, 120, 24))
    evidence = track["analysis"]["musical_evidence"]
    grid = evidence["beatgrid"]
    assert track["bpm"] == pytest.approx(120, abs=0.6)
    assert grid["provenance"] == "estimated"
    period = 60 / grid["bpm"]
    assert min(grid["phase_seconds"], period - grid["phase_seconds"]) <= 0.035
    assert grid["downbeat"] is None and grid["meter"] is None
    assert {point["kind"] for point in evidence["opportunities"]} == {"low_energy_start", "energy_lift"}
    assert all(0 <= point["time"] < track["duration"] and point["evidence"] == "loudness"
               for point in evidence["opportunities"])


def test_silence_keeps_tempo_key_and_opportunities_unknown(tmp_path):
    track = _analyze(tmp_path, np.zeros(7 * SAMPLE_RATE, dtype="<i2"))
    evidence = track["analysis"]["musical_evidence"]
    window, = evidence["local_windows"]
    for field in ("bpm", "key"):
        assert window[field] == {"value": None, "confidence": 0, "provenance": "unknown"}
    assert track["bpm"] is None and track["key"] is None
    assert evidence["beatgrid"]["provenance"] == "unknown"
    assert evidence["opportunities"] == []


def test_current_manual_sections_take_precedence_without_mutating_legacy_evidence():
    track = {"duration": 22, "analysis": {
        "segments": [{"start": 2, "end": 4, "label": "Low energy"}],
        "dj_sections": [{"start": 7, "end": 15, "label": "drop"}],
        "musical_sections": [{"start": 8, "end": 14, "label": "chorus"}],
        "section_feedback": {"edmformer": {"sections": [{"start": 9, "end": 16, "label": "drop"}]}},
    }}
    before = deepcopy(track)
    evidence = effective_musical_evidence(track)
    assert track == before
    assert evidence["beatgrid"]["provenance"] == "unknown"
    assert [(point["time"], point["kind"], point["provenance"]) for point in evidence["opportunities"]] == [
        (8, "chorus_start", "model"), (9, "drop_start", "user_corrected"), (14, "chorus_end", "model"),
    ]
    assert effective_musical_evidence({**track, "is_demo": True})["opportunities"] == []
