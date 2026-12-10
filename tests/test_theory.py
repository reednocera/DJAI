import pytest

from backend.theory import camelot, transpose_key


@pytest.mark.parametrize(
    ("key", "semitones", "transposed"),
    [
        ("Db major", 1, "D major"),
        ("B major", 1, "C major"),
        ("C minor", -1, "B minor"),
        ("D major", 12, "D major"),
        ("D major", -13, "Db major"),
    ],
)
def test_transpose_key_preserves_mode_and_wraps_octaves(key, semitones, transposed):
    assert transpose_key(key, semitones) == transposed


def test_camelot_reports_key_after_transposition():
    assert camelot(transpose_key("Db major", 1)) == "10B"


@pytest.mark.parametrize(
    ("pitch", "major_code", "minor_code"),
    [
        ("C", "8B", "5A"),
        ("Db", "3B", "12A"),
        ("D", "10B", "7A"),
        ("Eb", "5B", "2A"),
        ("E", "12B", "9A"),
        ("F", "7B", "4A"),
        ("Gb", "2B", "11A"),
        ("G", "9B", "6A"),
        ("Ab", "4B", "1A"),
        ("A", "11B", "8A"),
        ("Bb", "6B", "3A"),
        ("B", "1B", "10A"),
    ],
)
def test_camelot_wheel_matches_standard_key_assignments(pitch, major_code, minor_code):
    assert camelot(f"{pitch} major") == major_code
    assert camelot(f"{pitch} minor") == minor_code
