"""Deterministic pitch spelling, transposition, and Camelot compatibility."""

import re

PITCHES = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
NATURAL_PITCHES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
CAMELOT_PITCHES = {
    "major": (8, 3, 10, 5, 12, 7, 2, 9, 4, 11, 6, 1),
    "minor": (5, 12, 7, 2, 9, 4, 11, 6, 1, 8, 3, 10),
}


def parse_key(key: str) -> tuple[int, str]:
    text = key.strip().replace("♭", "b").replace("♯", "#")
    match = re.fullmatch(r"([A-Ga-g])([b#]?)(?:\s*((?i:major|minor|maj|min)|m|M))?", text)
    if not match:
        raise ValueError("Enter a key such as Db major, Bb minor, or F#m.")
    letter, accidental, scale = match.groups()
    pitch = NATURAL_PITCHES[letter.upper()] + {"": 0, "b": -1, "#": 1}[accidental]
    mode = "minor" if scale and scale != "M" and scale.lower() in {"minor", "min", "m"} else "major"
    return pitch % 12, mode


def transpose_key(key: str, semitones: int) -> str:
    pitch, mode = parse_key(key)
    return f"{PITCHES[(pitch + semitones) % 12]} {mode}"


def camelot(key: str) -> str:
    pitch, mode = parse_key(key)
    suffix = "A" if mode == "minor" else "B"
    return f"{CAMELOT_PITCHES[mode][pitch]}{suffix}"


def harmonic_compatibility(source: str | None, target: str | None) -> tuple[float, str]:
    if source is None or target is None:
        return 0.5, "A performance key is missing. Check both keys by ear."
    source_code, target_code = camelot(source), camelot(target)
    if source_code == target_code:
        return 1.0, f"Both performance keys are {source_code}."
    source_number, target_number = int(source_code[:-1]), int(target_code[:-1])
    if source_number == target_number:
        return 0.95, f"{source_code} and {target_code} are relative keys."
    if source_code[-1] == target_code[-1] and (source_number - target_number) % 12 in {1, 11}:
        return 0.9, f"{source_code} and {target_code} are adjacent on the Camelot wheel."
    return 0.18, f"{source_code} → {target_code} may clash during a sustained blend."
