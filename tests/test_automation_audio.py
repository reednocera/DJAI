"""Measure offline timing, pitch and mixing using generated stereo recordings."""

from pathlib import Path
from threading import Event
import wave

import numpy as np
import pytest
from pydantic import ValidationError

from backend.audio import AudioCancelled
from backend.automation import AutomationRecipe, SAMPLE_RATE, render_automation
from backend.media import Source, fingerprint_file

RATE = SAMPLE_RATE


def make_source(path: Path, audio: np.ndarray) -> Source:
    pcm = np.rint(np.column_stack((audio, audio)) * 32767).astype("<i2")
    with wave.open(str(path), "wb") as wav:
        wav.setframerate(RATE)
        wav.setsampwidth(2)
        wav.setnchannels(2)
        wav.writeframes(pcm.tobytes())
    digest, signature = fingerprint_file(path)
    return Source(path, digest, signature, False)


def read_audio(path):
    with wave.open(str(path), "rb") as wav:
        assert wav.getframerate() == RATE
        assert wav.getnchannels() == 2
        return np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").reshape(-1, 2)[:, 0] / 32767


def wave_tone(frequency, seconds=4):
    return np.sin(2 * np.pi * frequency * np.arange(round(RATE * seconds)) / RATE)


def rms(samples):
    return np.sqrt(np.mean(samples ** 2))


def between(audio, start, end):
    return audio[round(start * RATE):round(end * RATE)]


def frequency(samples):
    spectrum = np.abs(np.fft.rfft(samples * np.hanning(len(samples))))
    return np.argmax(spectrum) * RATE / len(samples)


def fit_amplitude(samples, frequency_hz):
    timeline = np.arange(len(samples)) / RATE
    correlation = np.dot(samples, np.exp(-2j * np.pi * frequency_hz * timeline))
    return abs(correlation) * 2 / len(samples)


def lane(parameter, value=None, **fields):
    points = fields.pop("points", [{"time": 0, "value": value}])
    return {"parameter": parameter, "points": points, **fields}


def hard_cut(**changes):
    return AutomationRecipe.model_validate({
        "version": 1, "method": "hard_cut", "duration": 2, "handoff": 1,
        "target_start": 1, "source_cue": 2, "target_cue": 1.25, **changes,
    })


def audition(tmp_path, recipe, outgoing, incoming, output_name="mix.wav"):
    source_bytes, target_bytes = outgoing.path.read_bytes(), incoming.path.read_bytes()
    path = tmp_path / output_name
    metadata = render_automation(outgoing, incoming, recipe, path, Event())
    assert outgoing.path.read_bytes() == source_bytes
    assert incoming.path.read_bytes() == target_bytes
    return read_audio(path), metadata


def test_hard_cut_uses_exact_original_cue_samples_and_output_duration(tmp_path):
    source = make_source(tmp_path / "outgoing.wav", 0.21 * np.ones(4 * RATE))
    incoming_audio = np.zeros(4 * RATE)
    incoming_audio[round(1.25 * RATE):round(1.25 * RATE) + 10] = -0.4
    target = make_source(tmp_path / "incoming.wav", incoming_audio)

    mixed, metadata = audition(tmp_path, hard_cut(), source, target)
    assert metadata["frames"] == len(mixed) == 2 * RATE
    assert metadata["handoff"] == 1
    assert metadata["overlap"] == 0
    assert mixed[RATE - 1] == pytest.approx(0.21, abs=1e-4)
    assert np.flatnonzero(mixed < -0.3)[0] == RATE
    assert mixed[RATE + 10] == 0


def test_hidden_gain_is_audible_and_disabled_gain_is_ignored(tmp_path):
    source = make_source(tmp_path / "outgoing.wav", 0.25 * wave_tone(450))
    target = make_source(tmp_path / "incoming.wav", 0.25 * wave_tone(500))
    hidden = lane("gain", 0.5, hidden=True)
    enabled, _ = audition(tmp_path, hard_cut(source={"lanes": [hidden]}), source, target)
    disabled, _ = audition(tmp_path, hard_cut(source={"lanes": [{**hidden, "enabled": False}]}), source, target)

    delta_db = 20 * np.log10(rms(enabled[:RATE]) / rms(disabled[:RATE]))
    assert delta_db == pytest.approx(-6.0206, abs=0.02)
    np.testing.assert_array_equal(enabled[RATE:], disabled[RATE:])


def test_tempo_ramp_places_source_markers_on_integrated_timeline(tmp_path):
    source = make_source(tmp_path / "outgoing.wav", np.zeros(4 * RATE))
    input_audio = np.zeros(4 * RATE)
    # r(t) = 1 + t before t=1, so source time 0.625s is reached at t=0.5.
    input_audio[round(0.625 * RATE):round(0.625 * RATE) + 20] = 0.5
    target = make_source(tmp_path / "incoming.wav", input_audio)
    ramp = lane("tempo_ratio", points=[{"time": 0, "value": 1}, {"time": 1, "value": 2}])
    recipe = hard_cut(handoff=0, target_start=0, target_cue=0, target={"key_lock": False, "lanes": [ramp]})
    mixed, _ = audition(tmp_path, recipe, source, target)

    assert np.flatnonzero(mixed > 0.3)[0] / RATE == pytest.approx(0.5, abs=1 / RATE)


def test_tempo_and_pitch_are_independent_with_key_lock(tmp_path):
    source = make_source(tmp_path / "outgoing.wav", 0.25 * wave_tone(400))
    target = make_source(tmp_path / "incoming.wav", 0.25 * wave_tone(500))
    lanes = [lane("tempo_ratio", 1.25), lane("pitch", 3)]
    locked, _ = audition(tmp_path, hard_cut(source={"lanes": lanes}), source, target)
    unlocked, _ = audition(tmp_path, hard_cut(source={"key_lock": False, "lanes": lanes}), source, target)
    expected = 400 * 2 ** (3 / 12)
    assert frequency(between(locked, 0.1, 0.9)) == pytest.approx(expected, rel=0.003)
    assert frequency(between(unlocked, 0.1, 0.9)) == pytest.approx(expected * 1.25, rel=0.003)
    assert rms(between(locked, 0.1, 0.9)) > 0.15


def test_mix_headroom_protects_two_independent_gain_lanes(tmp_path):
    source = make_source(tmp_path / "outgoing.wav", 0.75 * np.ones(4 * RATE))
    target = make_source(tmp_path / "incoming.wav", 0.75 * np.ones(4 * RATE))
    deck = {"lanes": [lane("gain", 1)]}
    recipe = hard_cut(method="blend", target_start=0.5, source=deck, target=deck)
    mixed, metadata = audition(tmp_path, recipe, source, target)

    assert metadata["peak_before_protection"] == pytest.approx(1.5, abs=1e-4)
    assert metadata["master_gain"] < 0.7
    assert np.max(np.abs(mixed)) == pytest.approx(0.999, abs=1e-4)


def test_eq_and_lowpass_change_their_target_frequency_ranges(tmp_path):
    source = make_source(tmp_path / "outgoing.wav", 0.12 * (wave_tone(100) + wave_tone(1000) + wave_tone(8000)))
    target = make_source(tmp_path / "incoming.wav", np.zeros(4 * RATE))
    recipe = hard_cut(source={"lanes": [lane("low_db", -18), lane("lowpass_hz", 2500)]})
    mixed, _ = audition(tmp_path, recipe, source, target)
    interior = between(mixed, 0.2, 0.8)

    assert fit_amplitude(interior, 100) < 0.025
    assert fit_amplitude(interior, 1000) > 0.1
    assert fit_amplitude(interior, 8000) < 0.005


@pytest.mark.parametrize(("curve", "middle"), [
    ("linear", 0.5),
    ("step", 0),
    ("exponential", 0.25),
    ("logarithmic", np.log10(5.5)),
])
def test_gain_renders_selected_curve_between_points(tmp_path, curve, middle):
    source = make_source(tmp_path / "outgoing.wav", 0.4 * np.ones(4 * RATE))
    target = make_source(tmp_path / "incoming.wav", np.zeros(4 * RATE))
    points = [{"time": 0, "value": 0, "curve": curve}, {"time": 1, "value": 1}]
    recipe = hard_cut(source={"lanes": [lane("gain", points=points)]})
    mixed, _ = audition(tmp_path, recipe, source, target)
    assert mixed[RATE // 2] == pytest.approx(0.4 * middle, abs=1e-4)


def test_loop_wraps_repeatedly_and_rejoins_exact_source_timing(tmp_path):
    source = make_source(tmp_path / "outgoing.wav", np.zeros(4 * RATE))
    target = make_source(tmp_path / "incoming.wav", np.r_[
        np.zeros(RATE), 0.4 * np.ones(RATE // 8), np.zeros(4 * RATE - RATE - RATE // 8),
    ])
    recipe = hard_cut(
        method="loop_transition", handoff=0, target_start=0, target_cue=0,
        target={"loop": {"start": 1, "end": 1.25, "from_time": 0.25, "to_time": 0.75}},
    )
    mixed, _ = audition(tmp_path, recipe, source, target)

    assert mixed[round(0.3 * RATE)] == pytest.approx(0.4, abs=1e-4)
    assert mixed[round(0.45 * RATE)] == 0
    assert mixed[round(0.55 * RATE)] == pytest.approx(0.4, abs=1e-4)
    assert mixed[round(0.7 * RATE)] == 0
    assert np.flatnonzero(mixed[round(0.8 * RATE):] > 0.35)[0] / RATE == pytest.approx(0.2, abs=1 / RATE)


def test_echo_continues_after_dry_handoff_and_reverb_starts_at_first_reflection(tmp_path):
    audio = np.zeros(4 * RATE)
    audio[round(1.9 * RATE)] = 0.6
    source = make_source(tmp_path / "outgoing.wav", audio)
    target = make_source(tmp_path / "incoming.wav", np.zeros(4 * RATE))
    recipe = hard_cut(source={"lanes": [lane("echo", 1), lane("reverb", 1)]})
    mixed, _ = audition(tmp_path, recipe, source, target)

    assert mixed[round(0.9 * RATE)] == pytest.approx(0.6, abs=1e-4)
    first_echo = round(0.9 * RATE) + round(0.375 * RATE)
    second_echo = round(0.9 * RATE) + round(0.75 * RATE)
    first_reflection = round(0.9 * RATE) + round(0.029 * RATE)
    assert mixed[first_echo] == pytest.approx(0.6 * 0.44, abs=1e-4)
    assert mixed[second_echo] == pytest.approx(0.6 * 0.44 ** 2, abs=1e-4)
    assert mixed[first_reflection] == pytest.approx(0.6 * 0.34, abs=1e-4)


@pytest.mark.parametrize("changes", [
    {"target_start": 0.5},
    {"duration": 91},
    {"version": 2},
    {"version": True},
    {"source": {"lanes": [lane("gain", 3)]}},
    {"source": {"lanes": [lane("gain", 1), lane("gain", 1)]}},
    {"source": {"lanes": [lane("gain", points=[{"time": 1, "value": 0}, {"time": 1, "value": 1}])]}},
    {"target": {"loop": {"start": 1, "end": 2, "from_time": 0.5, "to_time": 1.5}}},
])
def test_invalid_automation_is_rejected(changes):
    with pytest.raises(ValidationError):
        hard_cut(**changes)


def test_cancelled_render_does_not_publish_partial_audio(tmp_path):
    source = make_source(tmp_path / "outgoing.wav", 0.25 * wave_tone(400))
    target = make_source(tmp_path / "incoming.wav", 0.25 * wave_tone(500))
    cancel = Event()
    cancel.set()
    output = tmp_path / "cancelled.wav"
    with pytest.raises(AudioCancelled):
        render_automation(source, target, hard_cut(), output, cancel)
    assert not output.exists()
