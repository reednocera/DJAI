"""Score track pairs and build method-specific execution instructions."""

from .theory import camelot, harmonic_compatibility, transpose_key

METHODS = ("blend", "loop_transition", "echo_out", "hard_cut")
WEIGHTS = {"harmony": 20, "tempo": 15, "phrasing": 20, "energy": 15, "vocals": 10, "genre": 10, "execution": 10}


def overlap_seconds(method: str, bars: int, bpm: float | None) -> float:
    if method == "hard_cut":
        return 0
    if method == "echo_out":
        return min(3, 240 / bpm) if bpm else 2
    return bars * 240 / bpm if bars and bpm else 4


def settings(track: dict) -> dict:
    key = transpose_key(track["key"], track["key_shift"]) if track.get("key") else None
    return {
        "bpm": track["performance_bpm"] or track["bpm"],
        "key": key,
        "key_shift": track["key_shift"],
        "camelot": camelot(key) if key else None,
    }


def _timestamp(seconds: float) -> str:
    centiseconds = round(max(0.0, seconds) * 100)
    minutes, remainder = divmod(centiseconds, 6000)
    whole_seconds, fractional = divmod(remainder, 100)
    return f"{minutes:02d}:{whole_seconds:02d}.{fractional:02d}"


def _cue(track: dict, outgoing: bool, bars: int) -> float:
    bpm = track["bpm"] or track["performance_bpm"]
    offset = track["analysis"].get("beat_offset", 0)
    duration = track["duration"]
    if bpm is None:
        return duration * 0.80 if outgoing else 0
    bar = 240 / bpm
    phrase = bar * 4
    required_tail = max(bars * bar, bar / 4)
    room = max(0, duration - required_tail)
    points = [offset + count * phrase for count in range(max(1, int((room - offset) / phrase) + 1))]
    points = [point for point in points if point <= room]
    if not points:
        return offset if offset <= duration else 0
    if outgoing:
        minimum = duration * 0.40
        viable = [point for point in points if point >= minimum]
        if viable:
            candidates = viable
        else:
            candidates = [points[-1]]
    else:
        candidates = [point for point in points if point <= min(30, duration * 0.25)] or [points[0]]
    quiet_points = [
        point for point in candidates
        if any(section["start"] <= point < section["end"] and section["label"] == "Low energy"
               for section in track["analysis"]["segments"])
    ]
    return (max if outgoing else min)(quiet_points or candidates)


def _room_for_bars(source: dict, target: dict, bars: int) -> bool:
    for track in (source, target):
        bpm = track["bpm"] or track["performance_bpm"]
        if not bpm or track["duration"] < bars * 240 / bpm + track["analysis"].get("beat_offset", 0):
            return False
    return True


def _handoff(source: dict, target: dict, method: str, source_bpm: float | None) -> dict:
    bars = next(
        (count for count in (8, 4) if _room_for_bars(source, target, count)),
        0,
    )
    bars = {"loop_transition": min(bars, 4), "echo_out": 1, "hard_cut": 0}.get(method, bars)
    def estimate(track: dict, outgoing: bool) -> dict:
        time = min(_cue(track, outgoing, bars), max(0, track["duration"] - .05))
        return {"time": time, "label": "Estimated phrase cue", "evidence": "timeline_estimate"}
    return {
        "source_cue": estimate(source, True), "target_cue": estimate(target, False),
        "overlap_bars": bars,
        "overlap_bpm": source_bpm if method in {"blend", "loop_transition"} else None,
        "overlap": overlap_seconds(method, bars, source_bpm),
    }


def _recipe(source: dict, target: dict, method: str, source_settings: dict, target_settings: dict, handoff: dict) -> list[str]:
    overlap = handoff["overlap_bars"]
    source_cue = _timestamp(handoff["source_cue"]["time"])
    target_cue = _timestamp(handoff["target_cue"]["time"])

    def deck_instruction(deck: str, track: dict, selected: dict) -> str:
        tempo = f"{selected['bpm']:g} BPM" if selected["bpm"] else "a verified deck tempo"
        shift = f"{selected['key_shift']:+d} semitones"
        pitch = f" for {selected['key']}" if selected["key"] else ""
        if track.get("bpm") and selected["bpm"] and abs(track["bpm"] - selected["bpm"]) >= 0.01:
            percent = (selected["bpm"] / track["bpm"] - 1) * 100
            tempo += f" ({percent:+.1f}% from the track BPM)"
        return f"Deck {deck}: set {tempo} and key shift {shift}{pitch}."

    setup = " ".join((
        "Enable Master Tempo or key lock on both decks and use independent key shift.",
        deck_instruction("A", source, source_settings),
        deck_instruction("B", target, target_settings),
    ))
    cue_setup = (
        f"Set an outgoing hot cue on {source['title']} near {source_cue} and an incoming hot cue on "
        f"{target['title']} near {target_cue}. Snap both estimates to the nearest verified phrase start."
    )
    if method == "hard_cut":
        actions = [
            "Cue deck B with its channel ready and keep it out of the mix until the phrase change.",
            "On the next downbeat, close deck A and open deck B together. Check the new groove over the first four bars.",
        ]
    elif method == "echo_out":
        actions = [
            "On the last beat of deck A’s phrase, engage a one-beat echo and close its channel.",
            "Start deck B on the next downbeat. Keep the echo tail short and turn the effect off once it clears.",
        ]
    elif method == "loop_transition" and overlap:
        actions = [
            "Activate a one-bar loop on deck A. Start deck B on the next loop downbeat with bass EQ reduced.",
            "Level-match, then exchange the bass bands over the loop. Fade out deck A and release its loop once silent.",
        ]
    elif overlap:
        actions = [
            f"Start deck B on the cue with bass EQ reduced and raise its fader over the first half of the {overlap}-bar blend.",
            "Swap the bass bands on a downbeat. Lower deck A’s fader through the remainder of the phrase.",
        ]
    else:
        actions = [
            "Set a shared tempo by ear and verify a full overlap phrase on both decks before raising deck B.",
            "Bring in deck B with bass EQ reduced, exchange bass on a downbeat, and close deck A.",
        ]
    if method in {"blend", "loop_transition"} and source_settings["bpm"] and target_settings["bpm"]:
        target_bpm = target_settings["bpm"]
        source_bpm = source_settings["bpm"]
        if abs(source_bpm - target_bpm) >= 0.1:
            delta = (source_bpm / target_bpm - 1) * 100
            actions.insert(0, f"Temporarily match deck B to {source_bpm:g} BPM ({delta:+.1f}%). "
                           f"After the overlap, return it gradually to {target_bpm:g} BPM.")
    return [setup, cue_setup, *actions]


def score_pair(source: dict, target: dict, method: str | None = None) -> dict:
    source_settings, target_settings = settings(source), settings(target)
    source_bpm, target_bpm = source_settings["bpm"], target_settings["bpm"]
    harmony, harmony_note = harmonic_compatibility(source_settings["key"], target_settings["key"])
    known_harmony = bool(source_settings["key"] and target_settings["key"])
    if source_bpm and target_bpm:
        tempo_gap = 100 * abs(source_bpm - target_bpm) / target_bpm
        tempo = max(0.1, 1 - tempo_gap / 19)
        tempo_note = f"Performance tempos differ by {tempo_gap:.1f}%."
    else:
        tempo_gap = None
        tempo, tempo_note = 0, "A performance BPM is missing."
    has_phrase_room = _room_for_bars(source, target, 4)
    quiet_exit = any(segment["label"] == "Low energy" and segment["end"] >= source["duration"] / 2
                     for segment in source["analysis"]["segments"])
    quiet_entry = any(segment["label"] == "Low energy" and segment["start"] <= min(30, target["duration"] / 4)
                      for segment in target["analysis"]["segments"])
    phrasing = (0.65 if has_phrase_room else 0.36) + (quiet_exit + quiet_entry) * 0.12
    phrase_note = "Estimated four-bar cue alignment using track tempo and section timing." if has_phrase_room else (
        "At least one track lacks enough audio or tempo evidence for a four-bar overlap."
    )
    if quiet_exit or quiet_entry:
        phrase_note += " A low-energy section may give the transition room."
    difference = target["energy"] - source["energy"]
    energy = max(0.25, 1 - abs(difference - 0.4) / 9)
    movement = "lifts" if difference > 0.75 else "releases" if difference < -0.75 else "maintains"
    energy_note = f"Incoming track {movement} energy ({source['energy']:g} → {target['energy']:g} out of 10)."
    if source["genre"] and target["genre"]:
        same = source["genre"].casefold() == target["genre"].casefold()
        genre = 0.85 if same else 0.55
        genre_note = f"{source['genre']} → {target['genre']}. Audience familiarity is unknown."
    else:
        genre, genre_note = 0, "Genre information is incomplete. Audience familiarity is unknown."

    unknown = {"vocals"}
    if not known_harmony:
        unknown.add("harmony")
    if tempo_gap is None:
        unknown.update(("tempo", "phrasing"))
    if not (source["genre"] and target["genre"]):
        unknown.add("genre")

    def for_method(choice: str) -> dict:
        factors = {
            "harmony": (harmony, harmony_note),
            "tempo": (tempo, tempo_note),
            "phrasing": (phrasing, phrase_note),
            "energy": (energy, energy_note),
            "vocals": (0, "Vocal and instrumental overlap is unknown. Listen to both cue regions before use."),
            "genre": (genre, genre_note),
            "execution": (0.86, "Two-deck phrase blend with gain and bass control."),
        }
        if choice in {"hard_cut", "echo_out"}:
            factors["harmony"] = (max(harmony, 0.73), harmony_note + " The method limits tonal overlap.")
            factors["tempo"] = (max(tempo, 0.73), tempo_note + " Each track can keep its own tempo.")
            factors["phrasing"] = (
                max(0.62, phrasing - 0.13) if has_phrase_room else 0.48,
                "The handoff needs one verified downbeat on each deck.",
            )
            if choice == "hard_cut":
                factors["execution"] = (0.91, "Immediate two-fader exchange on the downbeat.")
            else:
                factors["execution"] = (0.81, "Requires a beat-synced echo and a clean fader handoff.")
                if quiet_exit:
                    factors["phrasing"] = (max(0.69, phrasing - 0.05), "A quieter exit leaves room for the echo tail.")
        elif choice == "loop_transition":
            loop_benefit = 0.2 if quiet_exit and not quiet_entry and has_phrase_room else 0
            factors["phrasing"] = (min(1, phrasing + loop_benefit), phrase_note + " The outgoing loop holds the phrase.")
            factors["execution"] = (
                0.73 if has_phrase_room else 0.45,
                "Requires a verified loop, gain matching, and bass control.",
            )
        breakdown = {
            criterion: {"score": 0 if criterion in unknown else round(factors[criterion][0] * maximum, 1),
                        "max": maximum, "known": criterion not in unknown, "note": factors[criterion][1]}
            for criterion, maximum in WEIGHTS.items()
        }
        return {"method": choice, "score": round(sum(item["score"] for item in breakdown.values()), 1),
                "breakdown": breakdown}

    best = for_method(method) if method else max(map(for_method, METHODS), key=lambda candidate: candidate["score"])
    warnings = ["Cue times are approximate. Verify timing, gain and vocal overlap before performing."]
    if best["method"] in {"blend", "loop_transition"}:
        if known_harmony and harmony < 0.4:
            warnings.append("The performance keys may clash during sustained overlap.")
        if tempo_gap is not None and tempo_gap > 8:
            warnings.append("This overlap needs a tempo adjustment beyond 8%. Confirm deck range and audio quality.")
        if not has_phrase_room:
            warnings.append("There is insufficient evidence for a full four-bar overlap.")
    if source["is_demo"] or target["is_demo"]:
        warnings.append("This pair includes sample metadata without source audio.")
    handoff = _handoff(source, target, best["method"], source_bpm)
    return {
        "source_id": source["id"],
        "target_id": target["id"],
        "source_settings": source_settings,
        "target_settings": target_settings,
        **best,
        **handoff,
        "recipe": _recipe(source, target, best["method"], source_settings, target_settings, handoff),
        "warnings": warnings,
    }
