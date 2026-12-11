"""Version 1 transition timing and bounded offline stereo automation."""

from pathlib import Path
from threading import Event
from typing import Annotated, Literal
import wave

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .audio import AudioError, MAX_DURATION, _check_cancel, _run_audio_tool
from .media import Source

SAMPLE_RATE = 44_100
MAX_SECONDS = 90
CURVE = Literal["linear", "step", "exponential", "logarithmic"]
METHOD = Literal["hard_cut", "blend", "echo_out", "loop_transition"]
PARAMETER = Literal[
    "gain", "tempo_ratio", "pitch", "low_db", "mid_db", "high_db", "lowpass_hz",
    "highpass_hz", "echo", "reverb",
]
LANE_LIMITS = {
    "gain": (0, 2, 1),
    "tempo_ratio": (0.5, 2, 1),
    "pitch": (-12, 12, 0),
    "low_db": (-24, 12, 0),
    "mid_db": (-24, 12, 0),
    "high_db": (-24, 12, 0),
    "lowpass_hz": (20, 20_000, 20_000),
    "highpass_hz": (20, 20_000, 20),
    "echo": (0, 1, 0),
    "reverb": (0, 1, 0),
}
Timeline = Annotated[float, Field(ge=0, le=MAX_SECONDS, allow_inf_nan=False)]
SourceTime = Annotated[float, Field(ge=0, le=MAX_DURATION, allow_inf_nan=False)]


class AutomationModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class AutomationPoint(AutomationModel):
    time: Timeline
    value: Annotated[float, Field(allow_inf_nan=False)]
    curve: CURVE = "linear"


class AutomationLane(AutomationModel):
    parameter: PARAMETER
    enabled: bool = True
    hidden: bool = False
    points: Annotated[list[AutomationPoint], Field(min_length=1, max_length=256)]

    @model_validator(mode="after")
    def bounded_points(self):
        low, high, _ = LANE_LIMITS[self.parameter]
        if any(not low <= point.value <= high for point in self.points):
            raise ValueError(f"{self.parameter} values must be between {low} and {high}.")
        if any(left.time >= right.time for left, right in zip(self.points, self.points[1:])):
            raise ValueError("Automation points must be sorted at distinct timeline positions.")
        return self


class AutomationLoop(AutomationModel):
    start: SourceTime
    end: SourceTime
    from_time: Timeline
    to_time: Timeline

    @model_validator(mode="after")
    def ordered_positions(self):
        if self.end - self.start < 0.05 or self.end - self.start > MAX_SECONDS:
            raise ValueError("A source loop must last from 50 milliseconds to 90 seconds.")
        if self.from_time >= self.to_time:
            raise ValueError("The loop activation must precede its release.")
        return self


class AutomationDeck(AutomationModel):
    key_lock: bool = True
    lanes: Annotated[list[AutomationLane], Field(max_length=len(LANE_LIMITS))] = Field(default_factory=list)
    loop: AutomationLoop | None = None

    @model_validator(mode="after")
    def unique_lanes(self):
        if len({lane.parameter for lane in self.lanes}) != len(self.lanes):
            raise ValueError("Each parameter can have only one lane per deck.")
        return self


class AutomationRecipe(AutomationModel):
    version: Annotated[int, Field(ge=1, le=1)] = 1
    method: METHOD = "blend"
    duration: Annotated[float, Field(ge=0.05, le=MAX_SECONDS, allow_inf_nan=False)]
    handoff: Timeline
    source_cue: SourceTime
    target_cue: SourceTime
    target_start: Timeline
    source: AutomationDeck = Field(default_factory=AutomationDeck)
    target: AutomationDeck = Field(default_factory=AutomationDeck)

    @model_validator(mode="after")
    def validate_timeline(self):
        if not self.target_start <= self.handoff < self.duration or _frame(self.handoff) >= _frame(self.duration):
            raise ValueError("Incoming start must be at or before the handoff, before the timeline ends.")
        if self.method == "hard_cut" and self.target_start != self.handoff:
            raise ValueError("A hard cut starts the incoming deck at the handoff.")
        if self.method == "loop_transition" and not (self.source.loop or self.target.loop):
            raise ValueError("An active loop transition needs a loop on one of its decks.")
        for name, deck, start, end in (
            ("outgoing", self.source, 0, self.handoff),
            ("incoming", self.target, self.target_start, self.duration),
        ):
            if any(lane.points[-1].time > self.duration for lane in deck.lanes):
                raise ValueError(f"The {name} deck has automation beyond the timeline.")
            if deck.loop and not start <= deck.loop.from_time < deck.loop.to_time <= end:
                raise ValueError(f"The {name} loop must fall within the deck's playback window.")
        if (self.target.loop and self.target.loop.from_time == self.target_start
                and self.target.loop.start != self.target_cue):
            raise ValueError("A loop starting at the incoming cue must use the same source position.")
        return self

    def validate_durations(self, source_duration: float, target_duration: float) -> None:
        if self.source_cue > source_duration or self.target_cue >= target_duration:
            raise AudioError("A transition cue is outside its original recording.")
        for deck, duration in ((self.source, source_duration), (self.target, target_duration)):
            if deck.loop and deck.loop.end > duration:
                raise AudioError("A loop extends beyond its original recording.")


def control(deck: AutomationDeck, parameter: PARAMETER, times: np.ndarray, default=None) -> np.ndarray:
    """Evaluate time-based controls. A segment uses the curve of its left point."""
    lane = next((lane for lane in deck.lanes if lane.enabled and lane.parameter == parameter), None)
    if lane is None:
        return np.full(times.shape, LANE_LIMITS[parameter][2] if default is None else default, dtype=np.float32)
    points = lane.points
    breaks = np.array([point.time for point in points])
    values = np.array([point.value for point in points])
    result = np.interp(times, breaks, values)
    for left, right in zip(points, points[1:]):
        if left.curve == "linear":
            continue
        start, end = np.searchsorted(times, [left.time, right.time])
        positions = (times[start:end] - left.time) / (right.time - left.time)
        if left.curve == "step":
            positions = 0
        elif left.curve == "exponential":
            positions = positions ** 2
        else:
            positions = np.log1p(9 * positions) / np.log(10)
        result[start:end] = left.value + (right.value - left.value) * positions
    return result.astype(np.float32, copy=False)


def _frame(seconds: float) -> int:
    return round(seconds * SAMPLE_RATE)


def source_trajectory(deck: AutomationDeck, times: np.ndarray, anchor: int, cue: float):
    """Integrate instantaneous source seconds per render second on the sample grid."""
    ratio = control(deck, "tempo_ratio", times)
    integrated = np.empty(times.size + 1, dtype=np.float64)
    integrated[0] = 0
    np.cumsum(ratio, dtype=np.float64, out=integrated[1:])
    positions = integrated[:-1] + (_frame(cue) - integrated[anchor])
    return positions, integrated[:-1], ratio


def _decode(source: Source, lower: int, upper: int, cancel: Event) -> tuple[np.ndarray, int]:
    if upper <= 0:
        return np.empty((0, 2), dtype=np.float32), 0
    lower = max(0, lower)
    upper = min(upper, _frame(MAX_DURATION) + 1)
    if upper <= lower:
        return np.empty((0, 2), dtype=np.float32), lower
    decoded = _run_audio_tool(
        ["ffmpeg", "-nostdin", "-v", "error", "-ss", f"{lower / SAMPLE_RATE:.9f}",
         *source.input_options(), "-map", "0:a:0", "-vn", "-ac", "2", "-ar", str(SAMPLE_RATE),
         "-t", f"{(upper - lower) / SAMPLE_RATE:.9f}", "-f", "f32le", "pipe:1"],
        timeout=90, cancel=cancel,
    )
    source.check()
    samples = np.frombuffer(decoded, dtype="<f4").reshape(-1, 2)
    if not np.isfinite(samples).all():
        raise AudioError("The recording contains invalid samples.")
    return samples, lower


def _sample(samples, positions, first, lower, upper):
    if not len(samples):
        return np.zeros((*positions.shape, 2), dtype=np.float32)
    relative = positions - first
    index = np.floor(relative).astype(np.int64)
    nearest = np.clip(index, 0, len(samples) - 1)
    next_sample = np.minimum(nearest + 1, len(samples) - 1)
    fraction = (relative - index).astype(np.float32)[..., None]
    values = samples[nearest] * (1 - fraction) + samples[next_sample] * fraction
    valid = (index >= 0) & (index < len(samples)) & (positions >= lower) & (positions < upper)
    values[~valid] = 0
    return values


def _stretch(samples, first, positions, pitch, lower, upper, cancel):
    """Pitch-controlled overlap-add with a bounded correlation search.

    The transport follows positions, while each overlapping grain follows the
    requested pitch. Correlation stays within six milliseconds of the intended
    source center, and never crosses the source interval of a cue or loop.
    """
    size, hop = 1536, 768
    half = size // 2
    offsets = np.arange(-half, half)
    window = (np.sin(np.pi * (np.arange(size) + 0.5) / size) ** 2).astype(np.float32)
    search = np.arange(-240, 241, 8)
    stride = 4
    output = np.zeros((len(positions), 2), dtype=np.float32)
    previous = None
    for center in range(0, len(positions) + hop, hop):
        _check_cancel(cancel)
        index = min(center, len(positions) - 1)
        center_source = positions[index] + (center - index) * pitch[index]
        base = center_source + offsets * pitch[index]
        shift = 0
        if previous is not None and index == center:
            reference = previous[hop::stride]
            candidates = _sample(samples, base[:half:stride] + search[:, None], first, lower, upper)[..., 0]
            reference_level = np.sum(reference * reference)
            candidate_level = np.sum(candidates * candidates, axis=1)
            scores = np.sum(candidates * reference, axis=1) / np.sqrt(candidate_level * reference_level + 1e-12)
            shift = search[int(np.argmax(scores - 0.015 * np.abs(search) / 240))]
        grain = _sample(samples, base + shift, first, lower, upper)
        previous = grain[:, 0]
        left, right = max(0, center - half), min(len(output), center + half)
        valid = slice(left - center + half, right - center + half)
        # Adjacent sine-squared windows sum to one at this hop size.
        output[left:right] += grain[valid] * window[valid, None]
    return output


def _render_span(samples, first, positions, ratio, pitch, lower, upper, cancel):
    if not len(positions):
        return np.empty((0, 2), dtype=np.float32)
    if np.all(np.abs(ratio - pitch) < 1e-6):
        audio = np.empty((len(positions), 2), dtype=np.float32)
        block = 262_144
        for start in range(0, len(positions), block):
            _check_cancel(cancel)
            section = slice(start, start + block)
            audio[section] = _sample(samples, positions[section], first, lower, upper)
        return audio
    return _stretch(samples, first, positions, pitch, lower, upper, cancel)


def _cue_span(source, positions, ratio, pitch, cancel, *, minimum=None, maximum=None):
    if not len(positions):
        return np.empty((0, 2), dtype=np.float32)
    lower, upper = np.floor(positions[0]) - 1, np.ceil(positions[-1]) + 4
    if minimum is not None:
        lower = max(lower, minimum)
    if maximum is not None:
        upper = min(upper, maximum)
    samples, first = _decode(source, int(lower), int(upper), cancel)
    return _render_span(samples, first, positions, ratio, pitch, lower, upper, cancel)


def _declick(audio, *, start=False, end=False):
    count = min(_frame(0.004), len(audio) // 2)
    if count:
        ramp = np.linspace(0, 1, count, dtype=np.float32)
        if start:
            audio[:count] *= ramp[:, None]
        if end:
            audio[-count:] *= ramp[::-1, None]


def _deck_audio(source, deck, times, start, end, anchor, cue, cancel):
    if start == end:
        return np.empty((0, 2), dtype=np.float32)
    # The interpolator never needs to evaluate controls outside this deck.
    section = times[start:end]
    positions, integrated, ratio = source_trajectory(deck, section, anchor - start, cue)
    pitch = np.exp2(control(deck, "pitch", section) / 12)
    if not deck.key_lock:
        pitch *= ratio
    minimum = _frame(cue) if start == anchor else None
    if not deck.loop:
        del integrated
        return _cue_span(source, positions, ratio, pitch, cancel, minimum=minimum)
    loop = deck.loop
    activation, release = _frame(loop.from_time) - start, _frame(loop.to_time) - start
    loop_start, loop_end = _frame(loop.start), _frame(loop.end)
    if activation == release:
        return _cue_span(source, positions, ratio, pitch, cancel, minimum=minimum)
    phase = integrated[activation:release] - integrated[activation]
    wraps, relative = np.divmod(phase, loop_end - loop_start)
    boundaries = np.r_[0, np.flatnonzero(np.diff(wraps)) + 1, len(relative)]
    samples, first = _decode(source, loop_start, loop_end, cancel)
    audio = np.empty((len(positions), 2), dtype=np.float32)
    audio[:activation] = _cue_span(source, positions[:activation], ratio[:activation], pitch[:activation], cancel,
                                   minimum=minimum)
    _declick(audio[:activation], end=True)
    for left, right in zip(boundaries, boundaries[1:]):
        _check_cancel(cancel)
        segment = slice(activation + left, activation + right)
        grain = _render_span(samples, first, relative[left:right] + loop_start, ratio[segment],
                             pitch[segment], loop_start, loop_end, cancel)
        _declick(grain, start=True, end=True)
        audio[segment] = grain
    audio[release:] = _cue_span(source, positions[release:], ratio[release:], pitch[release:], cancel)
    _declick(audio[release:], start=True)
    return audio


def _tone_controls(audio, deck, times, cancel):
    """Apply time-varying three-band EQ and zero-phase filters in overlap-add windows."""
    parameters = {"low_db", "mid_db", "high_db", "lowpass_hz", "highpass_hz"}
    if not len(audio) or not any(lane.parameter in parameters and lane.enabled for lane in deck.lanes):
        return audio
    size, hop = 2048, 1024
    centers = np.arange(0, len(audio) + hop, hop)
    centers_time = times[np.minimum(centers, len(audio) - 1)]
    values = {parameter: control(deck, parameter, centers_time) for parameter in parameters}
    bins = np.fft.rfftfreq(size, 1 / SAMPLE_RATE)
    low = 1 / (1 + (bins / 250) ** 4)
    high = 1 - 1 / (1 + (bins / 4000) ** 4)
    mid = 1 - low - high
    window = np.sin(np.pi * (np.arange(size) + 0.5) / size).astype(np.float32)
    output = np.zeros_like(audio)
    frame = np.zeros((size, 2), dtype=np.float32)
    for index, center in enumerate(centers):
        if index % 64 == 0:
            _check_cancel(cancel)
        low_db, mid_db, high_db = (values[param][index] for param in ("low_db", "mid_db", "high_db"))
        response = 10 ** ((low_db * low + mid_db * mid + high_db * high) / 20)
        lowpass, highpass = (values[param][index] for param in ("lowpass_hz", "highpass_hz"))
        if lowpass < 20_000:
            response /= np.sqrt(1 + (bins / lowpass) ** 8)
        if highpass > 20:
            response *= np.sqrt(1 - 1 / (1 + (bins / highpass) ** 8))
        left, right = max(0, center - hop), min(len(audio), center + hop)
        valid = slice(left - center + hop, right - center + hop)
        frame.fill(0)
        frame[valid] = audio[left:right] * window[valid, None]
        spectrum = np.fft.rfft(frame, axis=0)
        filtered = np.fft.irfft(spectrum * response[:, None], n=size, axis=0)
        output[left:right] += filtered[valid] * window[valid, None]
    return output


def _effects(mix, audio, deck, start, times, default_echo, cancel):
    if not len(audio):
        return
    # A send automation controls newly injected audio. Previously injected taps
    # complete their decay even when the lane subsequently goes back to zero.
    taps = (
        ("echo", default_echo, [(0.375 * n, 0.44 ** n) for n in range(1, 7)]),
        ("reverb", 0, [(delay, gain) for delay, gain in (
            (0.029, 0.34), (0.041, 0.27), (0.053, 0.21), (0.071, 0.16), (0.097, 0.13),
            (0.131, 0.10), (0.179, 0.075), (0.233, 0.056), (0.311, 0.041), (0.407, 0.03),
            (0.521, 0.022), (0.661, 0.016), (0.829, 0.012), (1.013, 0.008),
        )]),
    )
    for parameter, default, delays in taps:
        amount = control(deck, parameter, times, default)
        if not np.any(amount):
            continue
        send = audio * amount[:, None]
        for index, (delay, feedback) in enumerate(delays):
            _check_cancel(cancel)
            offset = start + _frame(delay)
            count = min(len(send), len(mix) - offset)
            if count > 0:
                signal = send[:count, ::-1] if parameter == "reverb" and index % 2 else send[:count]
                mix[offset:offset + count] += feedback * signal


def render_automation(source: Source, target: Source, recipe: AutomationRecipe, output: Path, cancel: Event) -> dict:
    """Render one versioned transition into a WAV inside the caller's scratch location."""
    count = _frame(recipe.duration)
    handoff, incoming = _frame(recipe.handoff), _frame(recipe.target_start)
    times = np.arange(count, dtype=np.float64) / SAMPLE_RATE
    mix = np.zeros((count, 2), dtype=np.float32)
    for side, media, deck, start, end, anchor, cue in (
        ("source", source, recipe.source, 0, handoff, handoff, recipe.source_cue),
        ("target", target, recipe.target, incoming, count, incoming, recipe.target_cue),
    ):
        _check_cancel(cancel)
        deck_times = times[start:end]
        audio = _deck_audio(media, deck, times, start, end, anchor, cue, cancel)
        audio = _tone_controls(audio, deck, deck_times, cancel)
        gain = control(deck, "gain", deck_times)
        if incoming < handoff and not any(lane.parameter == "gain" and lane.enabled for lane in deck.lanes):
            fade = np.clip((deck_times * SAMPLE_RATE - incoming) / (handoff - incoming), 0, 1)
            gain *= np.sqrt(1 - fade if side == "source" else fade)
        audio *= gain[:, None]
        mix[start:end] += audio
        echo_amount = 0.65 if side == "source" and recipe.method == "echo_out" else 0
        _effects(mix, audio, deck, start, deck_times, echo_amount, cancel)
        del audio, gain
    _check_cancel(cancel)
    peak = float(np.max(np.abs(mix)))
    gain = min(1, 0.999 / peak) if peak else 1
    mix *= gain * 32767
    np.rint(mix, out=mix)
    pcm = mix.astype("<i2")
    _check_cancel(cancel)
    with wave.open(str(output), "wb") as wav:
        wav.setnchannels(2)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(pcm.tobytes())
    return {
        "duration": count / SAMPLE_RATE,
        "sample_rate": SAMPLE_RATE,
        "frames": count,
        "handoff": handoff / SAMPLE_RATE,
        "target_start": incoming / SAMPLE_RATE,
        "overlap": (handoff - incoming) / SAMPLE_RATE,
        "peak_before_protection": peak,
        "master_gain": gain,
    }
