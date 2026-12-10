import io
import wave

import numpy as np


def make_wav(tonic_midi=60, bpm=120, duration=18, sample_rate=22050):
    """Synthesize a major triad with kick pulses and a three-part energy contour."""
    time = np.arange(round(duration * sample_rate)) / sample_rate
    beat = np.mod(time, 60 / bpm)
    kick = 0.45 * np.sin(2 * np.pi * 70 * beat) * np.exp(-beat * 60)
    chord = np.zeros_like(time)
    for interval, amplitude in ((-12, 0.22), (0, 0.18), (4, 0.11), (7, 0.11)):
        frequency = 440 * 2 ** ((tonic_midi + interval - 69) / 12)
        chord += amplitude * np.sin(2 * np.pi * frequency * time)
    dynamics = np.interp(
        time,
        duration * np.array([0, 0.32, 0.34, 0.65, 0.67, 1]),
        [0.8, 0.8, 0.2, 0.2, 1, 1],
    )
    samples = np.round(np.clip((kick + chord) * dynamics, -1, 1) * 32767).astype("<i2")

    return encode_wav(samples, sample_rate)


def encode_wav(samples, sample_rate):
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(sample_rate)
        audio.writeframes(np.asarray(samples, dtype="<i2").tobytes())
    return buffer.getvalue()
