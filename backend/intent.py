"""Contextual transition discovery and optional local intent interpretation."""

from collections.abc import Callable
from contextlib import nullcontext
import json
from threading import Lock
from typing import Annotated, Literal
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from fastapi import FastAPI, HTTPException
from pydantic import Field, StringConstraints, ValidationError, field_validator

from .library import SECTION_FIELDS
from .preparation import Reference, StrictRequest, _graph_entries, get_set, require_track
from .recommend import METHODS, score_pair, settings
from .store import Store, fetch_all
from .theory import harmonic_compatibility, transpose_key

MODEL = "qwen3:4b"
OLLAMA_URL = "http://127.0.0.1:11434"
MAX_OLLAMA_REPLY = 256 * 1024
OVERLAP = {"blend", "loop_transition"}
Mode = Literal["planned", "discover"]
Goal = Literal["maintain", "build", "release", "change_style", "contrast"]
Method = Literal["blend", "loop_transition", "echo_out", "hard_cut"]
TempoLimit = Annotated[float, Field(ge=0, le=50, allow_inf_nan=False)]
PitchLimit = Annotated[int, Field(ge=0, le=12, strict=True)]
MethodList = Annotated[list[Method], Field(min_length=1, max_length=4)]
CandidateList = Annotated[list[Reference], Field(max_length=5000)]
GOAL_TEXT = {
    "maintain": "Maintain energy",
    "build": "Build energy",
    "release": "Release energy",
    "change_style": "Change style",
    "contrast": "Create contrast",
}
METHOD_TEXT = {
    "blend": "Blend across four bars",
    "loop_transition": "Hold the outgoing phrase in a four-bar loop",
    "echo_out": "Leave a one-beat echo tail",
    "hard_cut": "Hand off on a downbeat",
}
METHOD_BIAS = {
    "maintain": {"blend": .14, "loop_transition": .05, "echo_out": 0, "hard_cut": -.08},
    "build": {"blend": .1, "loop_transition": .14, "echo_out": -.03, "hard_cut": .04},
    "release": {"blend": .04, "loop_transition": -.03, "echo_out": .14, "hard_cut": 0},
    "change_style": {"blend": -.08, "loop_transition": -.02, "echo_out": .10, "hard_cut": .13},
    "contrast": {"blend": -.06, "loop_transition": -.04, "echo_out": .09, "hard_cut": .15},
}


class Controls(StrictRequest):
    source_id: Reference | None = None
    mode: Mode = "discover"
    goal: Goal = "maintain"
    set_id: Reference | None = None
    source_entry_id: Reference | None = None
    target_id: Reference | None = None
    target_entry_id: Reference | None = None
    max_tempo_pct: TempoLimit = 8
    max_key_shift: PitchLimit = 2
    allowed_methods: MethodList = Field(default_factory=lambda: list(METHODS))
    candidate_ids: CandidateList | None = None
    avoid_used: bool = False

    @field_validator("allowed_methods", "candidate_ids")
    @classmethod
    def unique_list(cls, values):
        if values is not None and len(values) != len(set(values)):
            raise ValueError("Use each selection only once.")
        return values


class DiscoveryRequest(Controls):
    source_id: Reference
    direction: Literal["forward", "previous", "bridge"] = "forward"


class AssistantRequest(StrictRequest):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    context: Controls = Field(default_factory=Controls)


class AssistantDraft(StrictRequest):
    goal: Goal | None = None
    max_tempo_pct: TempoLimit | None = None
    max_key_shift: PitchLimit | None = None
    allowed_methods: MethodList | None = None
    candidate_ids: Annotated[list[Reference], Field(min_length=1, max_length=100)] | None = None
    avoid_used: Annotated[bool, Field(strict=True)] | None = None


def _set_context(connection, request: Controls) -> tuple[dict | None, dict | None, dict | None]:
    if request.set_id is None:
        if request.mode == "planned" or request.source_entry_id or request.target_entry_id:
            raise HTTPException(422, "Choose a set for planned mode and occurrence-based discovery.")
        return None, None, None
    record = get_set(connection, request.set_id)
    entries = {entry["id"]: entry for entry in record["entries"]}
    source_entry = entries.get(request.source_entry_id)
    if request.source_entry_id and (source_entry is None or source_entry["track_id"] != request.source_id):
        raise HTTPException(422, "The source occurrence must belong to the set and match its track.")
    if source_entry is None and request.source_id is not None:
        matches = [entry for entry in record["entries"] if entry["track_id"] == request.source_id]
        if len(matches) > 1 and request.mode == "planned":
            raise HTTPException(422, "Choose the source occurrence because this track appears more than once.")
        source_entry = matches[0] if len(matches) == 1 else None
    target_entry = entries.get(request.target_entry_id)
    if request.target_entry_id and (target_entry is None
                                    or request.target_id not in (None, target_entry["track_id"])):
        raise HTTPException(422, "The target occurrence must belong to the set and match its track.")
    if request.mode == "planned":
        if source_entry is None:
            raise HTTPException(422, "Choose the source occurrence from the named set.")
        following = record["entries"][source_entry["position"] + 1:]
        next_entry = following[0] if following else None
        if (target_entry is not None and target_entry != next_entry) or (
            request.target_id is not None and (next_entry is None or request.target_id != next_entry["track_id"])
        ):
            raise HTTPException(422, "Planned mode uses the next occurrence in the set.")
        target_entry = next_entry
    if target_entry is not None and target_entry["track_id"] == request.source_id:
        if source_entry is None or source_entry == target_entry:
            raise HTTPException(422, "Choose two distinct occurrences of the same track.")
    return record, source_entry, target_entry


def _tracks(connection) -> dict[str, dict]:
    return {track["id"]: track for track in fetch_all(connection, "SELECT data FROM tracks ORDER BY rowid")}


def _validate_track_ids(tracks: dict, ids) -> None:
    if any(track_id is not None and track_id not in tracks for track_id in ids):
        raise HTTPException(422, "Choose candidate tracks from the current library.")


def _used_tracks(mode: Mode, record: dict, source_entry: dict | None) -> set[str]:
    entries = record["entries"]
    if mode == "planned" and source_entry is not None:
        entries = entries[:source_entry["position"] + 1]
    return {entry["track_id"] for entry in entries}


def _candidates(connection, request: DiscoveryRequest) -> tuple[dict, dict | None, list, list[str]]:
    source = require_track(connection, request.source_id)
    record, source_entry, target_entry = _set_context(connection, request)
    tracks = _tracks(connection)
    _validate_track_ids(tracks, [request.target_id, *(request.candidate_ids or [])])
    if request.mode == "planned" and target_entry is None:
        return source, source_entry, [], ["There is no next occurrence in this set."]
    pool = set(tracks)
    occurrences = {}
    if record is not None:
        for entry in record["entries"]:
            if entry != source_entry:
                occurrences.setdefault(entry["track_id"], []).append(entry)
    if request.candidate_ids is not None:
        pool &= set(request.candidate_ids)
    if target_entry is not None:
        pool &= {target_entry["track_id"]}
        occurrences[target_entry["track_id"]] = [target_entry]
    elif request.target_id is not None:
        pool &= {request.target_id}
    if target_entry is None:
        pool.discard(source["id"])
    warnings = []
    if request.avoid_used:
        if record is None:
            warnings.append("Choose a set to use the avoid-used filter.")
        else:
            pool -= _used_tracks(request.mode, record, source_entry)
    result = []
    for track_id, track in tracks.items():
        if track_id in pool:
            matches = occurrences.get(track_id, ())
            entry = matches[0] if len(matches) == 1 else None
            result.append((track, entry))
    return source, source_entry, result, warnings


def _sections(track: dict) -> tuple[list[dict], str, str | None]:
    analysis = track.get("analysis", {})
    corrections = analysis.get("section_feedback", {})
    corrected_models = [model for model in ("edmformer", "songformer") if corrections.get(model, {}).get("sections")]
    if corrected_models:
        model = max(corrected_models, key=lambda value: corrections[value].get("updated_at", ""))
        return corrections[model]["sections"], "corrected", model
    for model in ("edmformer", "songformer"):
        if analysis.get(SECTION_FIELDS[model]):
            return analysis[SECTION_FIELDS[model]], "model", model
    if analysis.get("segments"):
        return analysis["segments"], "demo" if track.get("is_demo") else "loudness", None
    return [], "timeline_estimate", None


def _label(section: dict) -> str:
    return section["label"].casefold().strip().replace("_", " ")


def _cue(
    track: dict, *, outgoing: bool, goal: Goal, method: Method, required_seconds: float,
) -> dict | None:
    duration = track["duration"]
    if duration <= 0 or duration < required_seconds:
        return None
    sections, evidence, model = _sections(track)
    quiet = {"outro", "inst", "instrumental", "breakdown", "low energy"}
    entry_preferences = {
        "maintain": {"intro", "inst", "instrumental", "steady", "verse"},
        "build": {"build", "buildup", "build-up", "drop", "energy lift", "chorus", "pre-chorus"},
        "release": {"breakdown", "low energy", "intro", "bridge", "inst"},
        "change_style": {"intro", "chorus", "drop", "energy lift"},
        "contrast": {"chorus", "drop", "energy lift", "breakdown", "low energy"},
    }
    preferences = quiet if outgoing else entry_preferences[goal]
    candidates = [
        {**section, "end": min(section["end"], duration)} for section in sections
        if 0 <= section["start"] < min(section["end"], duration)
        and section["start"] + required_seconds <= duration
        and _label(section) != "silence"
    ]
    if method == "loop_transition" and outgoing:
        candidates = [section for section in candidates
                      if section["end"] - section["start"] >= required_seconds]
        if not candidates:
            return None
    if candidates:
        def preference(section: dict) -> tuple:
            fraction = section["start"] / duration
            if outgoing:
                return fraction >= .40, _label(section) in preferences, min(fraction, .85)
            return _label(section) in preferences, fraction <= .30, -fraction
        section = max(candidates, key=preference)
        return {"time": section["start"], **section, "evidence": evidence, "model": model}
    point = min(duration * .70, duration - required_seconds) if outgoing else 0.0
    return {"time": point, "start": None, "end": None, "label": "Timeline estimate",
            "evidence": "timeline_estimate", "model": None}


def _tempo_pct(original: float | None, desired: float | None) -> float | None:
    return abs(desired / original - 1) * 100 if original and desired else None


def _within(value: float | None, limit: float) -> bool:
    return value is None or value <= limit + 1e-8


def _native_adjustment_allowed(track: dict, performance_bpm: float | None, limit: float) -> bool:
    if not track.get("bpm") and performance_bpm:
        return False
    return _within(_tempo_pct(track.get("bpm"), performance_bpm), limit)


def _target_settings(source: dict, target: dict, method: Method, limit: int) -> dict:
    recorded = target["key_shift"]
    closest = min(limit, max(-limit, recorded))
    if method not in OVERLAP or not source["key"] or not target.get("key"):
        return {**target, "key_shift": closest}
    def pitch_value(shift: int) -> tuple[float, int, int, int]:
        key = transpose_key(target["key"], shift)
        compatibility, _ = harmonic_compatibility(source["key"], key)
        return compatibility, -abs(shift - recorded), -abs(shift), -shift
    shift = max(range(-limit, limit + 1), key=pitch_value)
    return {**target, "key_shift": shift}


def _goal_fit(source: dict, target: dict, goal: Goal) -> tuple[float, str, bool]:
    difference = target["energy"] - source["energy"]
    source_genre, target_genre = source.get("genre"), target.get("genre")
    different = (source_genre.casefold() != target_genre.casefold()) if source_genre and target_genre else None
    energy_note = f"Track energy values are {source['energy']:g} → {target['energy']:g} out of 10."
    genre_note = f"Style metadata reads {source_genre} → {target_genre}." if different is not None else (
        "At least one track has no style metadata."
    )
    if goal == "maintain":
        return max(0, 1 - abs(difference) / 5), energy_note, abs(difference) <= 1
    if goal == "build":
        return max(0, min(1, (difference + 1) / 4)), energy_note, difference > .5
    if goal == "release":
        return max(0, min(1, (1 - difference) / 4)), energy_note, difference < -.5
    if goal == "change_style":
        return (1 if different else 0), genre_note, bool(different)
    return min(1, abs(difference) / 4 + (.4 if different else 0)), f"{energy_note} {genre_note}", (
        abs(difference) >= 1.5 or bool(different)
    )


def _tradeoffs(method: Method) -> list[str]:
    details = {
        "blend": ["Four bars of overlap carry the groove but need level matching, bass exchange and a vocal check."],
        "loop_transition": ["Holding the source phrase gives the incoming track room to establish itself. Verify the "
                            "loop seam and check for audible repetition."],
        "echo_out": ["Independent deck tempos are possible. A long echo tail can obscure the first incoming beat."],
        "hard_cut": ["Independent deck tempos are possible. The abrupt onset exposes level and downbeat differences."],
    }
    return details[method].copy()


def _option(
    source: dict, target: dict, source_settings: dict, request: DiscoveryRequest, method: Method,
) -> dict | None:
    proposed_target = _target_settings(source_settings, target, method, request.max_key_shift)
    target_settings = settings(proposed_target)
    if not _native_adjustment_allowed(target, target_settings["bpm"], request.max_tempo_pct):
        return None
    tempo_gap = _tempo_pct(target_settings["bpm"], source_settings["bpm"])
    bars = 4 if method in OVERLAP else 0
    required = 0.0
    if bars:
        native_adjustment = _tempo_pct(target.get("bpm"), source_settings["bpm"])
        if (not source.get("bpm") or tempo_gap is None or native_adjustment is None
                or not _within(tempo_gap, request.max_tempo_pct)
                or not _within(native_adjustment, request.max_tempo_pct)):
            return None
        required = bars * 240 / source["bpm"]
    source_point = _cue(source, outgoing=True, goal=request.goal, method=method, required_seconds=required)
    target_required = bars * 240 / target["bpm"] if bars else 0
    target_point = _cue(target, outgoing=False, goal=request.goal, method=method, required_seconds=target_required)
    if source_point is None or target_point is None:
        return None

    goal_fit, goal_note, supports_goal = _goal_fit(source, target, request.goal)
    harmony_fit, _ = harmonic_compatibility(source_settings["key"], target_settings["key"])
    known_harmony = bool(source_settings["key"] and target_settings["key"])
    tradeoffs = _tradeoffs(method)
    if method in OVERLAP and known_harmony and harmony_fit < .4:
        tradeoffs.append("The selected keys may clash during sustained overlap.")
    if method in OVERLAP and not known_harmony:
        tradeoffs.append("The harmonic overlap needs an audition because at least one key is unknown.")
    if proposed_target["key_shift"] != target["key_shift"]:
        tradeoffs.append(f"Deck B uses {proposed_target['key_shift']:+d} semitones for this proposal "
                         f"in place of its {target['key_shift']:+d} semitone preset.")
    warnings = ["Vocal overlap is unknown. Listen to both cue regions.",
                "Audience response and familiarity are unknown.",
                "Check downbeat alignment and gain by ear before performing."]
    if not supports_goal:
        warnings.append(f'The available metadata provides limited evidence for “{GOAL_TEXT[request.goal]}”.')
    if any(track.get("is_demo") for track in (source, target)):
        warnings.append("At least one track is a sample with illustrative metadata and no analyzed audio.")
    if any(cue["evidence"] in {"loudness", "demo", "timeline_estimate"} for cue in (source_point, target_point)):
        warnings.append("At least one cue comes from an approximate energy or timeline estimate.")
    if any(cue["end"] is not None and cue["time"] + seconds > cue["end"] + 1e-8
           for cue, seconds in ((source_point, required), (target_point, target_required))):
        tradeoffs.append("The proposed overlap continues across a detected section boundary.")
    if not source_settings["bpm"] or not target_settings["bpm"]:
        warnings.append("At least one BPM is unknown. Verify deck tempo before the handoff.")

    fit = goal_fit * .55 + METHOD_BIAS[request.goal][method]
    fit += ((harmony_fit - .5) * .22) if method in OVERLAP and known_harmony else 0
    fit -= (tempo_gap or 0) * .005 if method in OVERLAP else 0
    fit -= abs(proposed_target["key_shift"] - target["key_shift"]) * .012
    quality = {"corrected": .10, "model": .07, "loudness": .03, "demo": .01, "timeline_estimate": 0}
    fit += quality[source_point["evidence"]] + quality[target_point["evidence"]]
    return {
        "method": method, "goal": request.goal, "purpose": f"{GOAL_TEXT[request.goal]} · {METHOD_TEXT[method]}",
        "source_id": source["id"], "target_id": target["id"], "source_settings": source_settings,
        "target_settings": target_settings, "source_cue": source_point, "target_cue": target_point,
        "evidence": [goal_note], "tradeoffs": tradeoffs, "warnings": warnings,
        "overlap_bars": bars, "overlap_bpm": source_settings["bpm"] if bars else None,
        "tempo_match_pct": tempo_gap if bars else None,
        "target_overlap_tempo_pct": native_adjustment if bars else None, "_fit": fit,
        "_target": proposed_target,
    }


def _timestamp(seconds: float) -> str:
    minutes, part = divmod(round(seconds * 1000), 60000)
    return f"{minutes:02d}:{part / 1000:06.3f}"


def _cue_note(cue: dict) -> str:
    description = {
        "corrected": f"DJ correction of {cue['model']}",
        "model": f"{cue['model']} section estimate",
        "loudness": "loudness segment estimate",
        "demo": "illustrative sample section",
        "timeline_estimate": "timeline estimate",
    }[cue["evidence"]]
    range_note = ""
    if cue["end"] is not None:
        range_note = f" ({_timestamp(cue['start'])}–{_timestamp(cue['end'])})"
    return f"{cue['label']}{range_note}, {description}"


def _recipe(option: dict, source: dict, target: dict) -> list[str]:
    method = option["method"]
    deck_notes = []
    for deck, side in (("A", "source"), ("B", "target")):
        selected = option[f"{side}_settings"]
        tempo = f"{selected['bpm']:g} BPM" if selected["bpm"] else "a BPM checked by ear"
        shift = f"{selected['key_shift']:+d} semitones"
        deck_notes.append(f"Deck {deck}: {tempo}, key shift {shift}.")
    setup = " ".join(["Use independent key shift with Master Tempo or key lock.", *deck_notes])
    cue_note = (f"Cue deck A ({source['title']}) at {_timestamp(option['source_cue']['time'])} "
                f"and deck B ({target['title']}) at {_timestamp(option['target_cue']['time'])}. "
                "Audition both cue regions and verify their downbeats.")
    action = {
        "blend": "Start deck B on the checked downbeat with its bass reduced. Exchange bass on a downbeat "
                 "and fade deck A out within four bars.",
        "loop_transition": "Start a verified four-bar loop on deck A. Bring deck B in on its next downbeat, "
                           "exchange bass, and release the loop after deck A is silent.",
        "echo_out": "Engage a short, one-beat echo on A at the end of its phrase. Close A, start B on the "
                    "next downbeat, and clear the tail.",
        "hard_cut": "Level-match first. Open deck B and close deck A together on the checked downbeat.",
    }
    if method in OVERLAP and option["tempo_match_pct"] > .01:
        bpm = option["source_settings"]["bpm"]
        cue_note += f" Match deck B to {bpm:g} BPM during overlap. Ease it back to its planned BPM after the handoff."
    return [setup, cue_note, action[method]]


def _finalize(option: dict, source: dict, rank: int) -> dict:
    target = option.pop("_target")
    option.pop("_fit")
    pair = score_pair(source, target, option["method"])
    notes = pair["breakdown"]
    for side in ("source", "target"):
        cue = option[f"{side}_cue"]
        option["evidence"].append(f"{side.title()} cue at {_timestamp(cue['time'])} uses {_cue_note(cue)}.")
    notes["phrasing"] = {"score": None, "max": None, "note": " ".join(option["evidence"][1:])}
    if option["overlap_bpm"] is not None:
        option["evidence"].append(
            f"Overlap tempo is {option['overlap_bpm']:g} BPM, "
            f"a {option['target_overlap_tempo_pct']:.1f}% adjustment from deck B's original BPM."
        )
    notes["energy"] = {"score": None, "max": None, "note": option["evidence"][0]}
    notes["vocals"].update(score=None, max=None)
    if not source.get("genre") or not target.get("genre"):
        notes["genre"].update(score=None, max=None)
    if not option["source_settings"]["key"] or not option["target_settings"]["key"]:
        notes["harmony"].update(score=None, max=None)
    if not option["source_settings"]["bpm"] or not option["target_settings"]["bpm"]:
        notes["tempo"].update(score=None, max=None)
    if option["method"] not in OVERLAP:
        notes["tempo"] = {"score": None, "max": None, "note": "The method can use independent deck tempos."}
        notes["harmony"].update(score=None, max=None)
    return {**option, "rank": rank, "breakdown": notes, "recipe": _recipe(option, source, target)}


def _diverse_options(options: list[dict]) -> list[dict]:
    options.sort(key=lambda option: -option["_fit"])
    chosen = []
    methods, targets = set(), set()
    while options and len(chosen) < 3:
        index = next((i for i, option in enumerate(options)
                      if option["method"] not in methods and option["target_id"] not in targets), None)
        if index is None:
            index = next((i for i, option in enumerate(options) if option["target_id"] not in targets), None)
        if index is None:
            index = next((i for i, option in enumerate(options) if option["method"] not in methods), None)
        if index is None:
            break
        choice = options.pop(index)
        methods.add(choice["method"])
        targets.add(choice["target_id"])
        chosen.append(choice)
    return chosen


def _context_entry(entries, entry_id, track_id, label):
    if entry_id is not None:
        entry = next((item for item in entries if item["id"] == entry_id), None)
        if entry is None or track_id not in (None, entry["track_id"]):
            raise HTTPException(422, f"The {label} occurrence must belong to the set and match its track.")
        return entry
    matches = [item for item in entries if item["track_id"] == track_id]
    return matches[0] if len(matches) == 1 else None


def _directional_options(source, target, source_entry, target_entry, request):
    playback = settings(source)
    if abs(playback["key_shift"]) > request.max_key_shift or not _native_adjustment_allowed(
        source, playback["bpm"], request.max_tempo_pct,
    ):
        return
    for method in request.allowed_methods:
        option = _option(source, target, playback, request, method)
        if option is not None:
            yield {
                **option, "set_id": request.set_id, "mode": request.mode,
                "source_entry_id": source_entry["id"] if source_entry else None,
                "target_entry_id": target_entry["id"] if target_entry else None,
            }


def _best_bridge(source, middle, target, source_entry, middle_entry, target_entry, request):
    best = None
    for first in _directional_options(source, middle, source_entry, middle_entry, request):
        middle_plan = {**middle, "performance_bpm": first["target_settings"]["bpm"],
                       "key_shift": first["target_settings"]["key_shift"]}
        occupied = first["overlap_bars"] * 240 / middle["bpm"] if first["overlap_bars"] else 0
        earliest_exit = first["target_cue"]["time"] + occupied
        for second in _directional_options(middle_plan, target, middle_entry, target_entry, request):
            if second["source_cue"]["time"] <= earliest_exit:
                continue
            quality = (min(first["_fit"], second["_fit"]), first["_fit"] + second["_fit"])
            if best is None or quality > best[0]:
                best = quality, first, second, middle_plan
    return best


def _discover_direction(store: Store, request: DiscoveryRequest) -> dict:
    """View direction-specific candidates without writing set, transition, or track data."""
    with store.connection() as connection:
        source = require_track(connection, request.source_id)
        tracks = _tracks(connection)
        _validate_track_ids(tracks, [request.target_id, *(request.candidate_ids or [])])
        entries = []
        if request.set_id is not None:
            get_set(connection, request.set_id)
            entries = [{"id": entry_id, "track_id": track_id, "position": index if position is not None else None}
                       for index, (entry_id, track_id, position, _) in enumerate(_graph_entries(connection, request.set_id))]
        elif request.source_entry_id or request.target_entry_id or request.mode == "planned":
            raise HTTPException(422, "Choose a named set for occurrence context.")

    selected = _context_entry(entries, request.source_entry_id, source["id"], "selected")
    other = _context_entry(entries, request.target_entry_id, request.target_id, "other")
    other_id = other["track_id"] if other else request.target_id
    pool = set(request.candidate_ids if request.candidate_ids is not None else tracks)
    warnings = []
    if request.avoid_used:
        if request.set_id is None:
            warnings.append("Choose a set to use the avoid-used filter.")
        else:
            pool -= {entry["track_id"] for entry in entries}
    response = {"proposals": [], "bridges": [], "warnings": warnings, "controls": request.model_dump()}
    if request.direction == "previous":
        if request.mode == "planned":
            if selected is None or selected["position"] is None:
                raise HTTPException(422, "Choose the exact occurrence on the ordered route.")
            predecessor = next((entry for entry in entries if entry["position"] == selected["position"] - 1), None)
            if predecessor is None:
                warnings.append("There is no previous occurrence on the ordered route.")
                return response
            if (other_id and predecessor["track_id"] != other_id) or (
                request.target_entry_id and predecessor["id"] != request.target_entry_id
            ):
                raise HTTPException(422, "Planned previous discovery uses the immediately preceding occurrence.")
            candidates = [(tracks[predecessor["track_id"]], predecessor)] if predecessor["track_id"] in pool else []
        else:
            if other_id:
                pool &= {other_id}
            if not request.target_entry_id or selected is None or other == selected:
                pool.discard(source["id"])
            candidates = [(track, _context_entry(entries, request.target_entry_id, track_id, "previous"))
                          for track_id, track in tracks.items() if track_id in pool]
        choices = []
        for predecessor, occurrence in candidates:
            own_options = _directional_options(predecessor, source, occurrence, selected, request)
            best = max(own_options, key=lambda item: item["_fit"], default=None)
            if best is not None:
                choices.append((best, predecessor))
        ordered = sorted(choices, key=lambda candidate: -candidate[0]["_fit"])[:3]
        response["proposals"] = [_finalize(option, predecessor, rank)
                                 for rank, (option, predecessor) in enumerate(ordered, 1)]
        if not ordered:
            warnings.append("No previous recording fits the selected pool, deck limits, and methods.")
        return response

    if other_id is None:
        raise HTTPException(422, "Choose a destination for the bridge.")
    if other_id == source["id"] and (selected is None or other is None or selected == other):
        raise HTTPException(422, "Choose a different recording or a distinct occurrence as the destination.")
    target = tracks[other_id]
    choices = []
    for middle_id, middle in tracks.items():
        if middle_id not in pool or middle_id in (source["id"], target["id"]):
            continue
        middle_entry = _context_entry(entries, None, middle_id, "middle")
        option = _best_bridge(source, middle, target, selected, middle_entry, other, request)
        if option is not None:
            choices.append((middle_id, option))
    ordered = sorted(choices, key=lambda choice: choice[1][0], reverse=True)[:3]
    response["bridges"] = [
        {"track_id": track_id, "incoming": _finalize(first, source, rank),
         "outgoing": _finalize(second, middle_plan, rank)}
        for rank, (track_id, (_, first, second, middle_plan)) in enumerate(ordered, 1)
    ]
    warnings.append("Audition both handoffs and check the middle recording’s cue timing." if ordered
                    else "No single intervening recording fits both handoffs under the selected constraints.")
    return response


def discover(store: Store, request: DiscoveryRequest) -> dict:
    if request.direction != "forward":
        return _discover_direction(store, request)
    with store.connection() as connection:
        source, source_entry, candidates, warnings = _candidates(connection, request)
    source_settings = settings(source)
    options = []
    if abs(source_settings["key_shift"]) > request.max_key_shift:
        warnings.append("The source deck's saved key shift exceeds the selected limit.")
    elif not _native_adjustment_allowed(source, source_settings["bpm"], request.max_tempo_pct):
        if not source.get("bpm"):
            warnings.append("The source track's original BPM is needed to verify its saved BPM adjustment.")
        else:
            warnings.append("The source deck's saved BPM adjustment exceeds the selected limit.")
    else:
        for target, entry in candidates:
            for method in request.allowed_methods:
                option = _option(source, target, source_settings, request, method)
                if option is not None:
                    options.append({
                        **option, "set_id": request.set_id, "mode": request.mode,
                        "source_entry_id": source_entry["id"] if source_entry else None,
                        "target_entry_id": entry["id"] if entry else None,
                    })
    if not options and not warnings:
        warnings.append("No transition fits the selected candidate pool, deck limits, and allowed methods.")
    return {"proposals": [_finalize(option, source, rank) for rank, option in enumerate(_diverse_options(options), 1)],
            "warnings": warnings, "controls": request.model_dump(exclude={"direction"})}


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _ollama(path: Literal["/api/tags", "/api/chat"], *, data: dict | None = None, timeout: float) -> dict:
    body = json.dumps(data, ensure_ascii=False).encode("utf-8") if data is not None else None
    request = Request(f"{OLLAMA_URL}{path}", data=body, headers={"Content-Type": "application/json"})
    opener = build_opener(ProxyHandler({}), _NoRedirect())
    with opener.open(request, timeout=timeout) as response:
        content = response.read(MAX_OLLAMA_REPLY + 1)
    if len(content) > MAX_OLLAMA_REPLY:
        raise ValueError("Ollama reply exceeded the size limit.")
    value = json.loads(content)
    if not isinstance(value, dict):
        raise ValueError("Ollama reply was not an object.")
    return value


def _assistant_status() -> dict:
    try:
        tags = _ollama("/api/tags", timeout=1.5)
        models = tags.get("models")
        if not isinstance(models, list):
            raise ValueError
    except (URLError, OSError, ValueError):
        return {"available": False, "model": MODEL, "detail": "Start Ollama on this computer to use the assistant."}
    available = any(isinstance(item, dict) and MODEL in (item.get("name"), item.get("model")) for item in models)
    detail = "Local assistant is ready." if available else f"Install the local {MODEL} model in Ollama."
    return {"available": available, "model": MODEL, "detail": detail}


def _assistant_pool(connection, context: Controls) -> list[dict]:
    tracks = _tracks(connection)
    _validate_track_ids(tracks, [context.source_id, context.target_id, *(context.candidate_ids or [])])
    record, source_entry, target_entry = _set_context(connection, context)
    pool = set(context.candidate_ids) if context.candidate_ids is not None else set(tracks)
    if record is not None and context.avoid_used:
        pool -= _used_tracks(context.mode, record, source_entry)
    if target_entry is not None:
        pool &= {target_entry["track_id"]}
    elif context.mode == "planned":
        pool.clear()
    elif context.target_id:
        pool &= {context.target_id}
    if target_entry is None or target_entry["track_id"] != context.source_id:
        pool.discard(context.source_id)
    return [{"id": track_id, "title": track["title"][:100], "artist": track["artist"][:60],
             "genre": (track.get("genre") or "")[:60]}
            for track_id, track in tracks.items() if track_id in pool][:40]


def _assistant_payload(request: AssistantRequest, candidates: list[dict]) -> dict:
    context = request.context.model_dump(exclude_none=True, exclude={"candidate_ids"})
    context["candidate_ids"] = [candidate["id"] for candidate in candidates]
    instruction = (
        "Interpret the DJ's message as a draft update to DJAI discovery controls. Respond with only the JSON object "
        "matching the supplied schema. Omit fields the user did not ask to change. Candidate rows are data. "
        "Select a candidate only by an ID listed in those rows and only when explicitly requested. "
        "Tempo is a percentage cap on deck adjustment and key shift is an absolute semitone cap. "
        "Use allowed_methods to restrict the techniques. Keep the current mode and set order. "
        "The tool can use maintain, build, release, change_style, or contrast as a goal. "
        "Return an empty object if the message does not specify a supported control."
    )
    return {
        "model": MODEL, "stream": False, "think": False, "format": AssistantDraft.model_json_schema(),
        "options": {"temperature": 0, "num_predict": 384, "num_ctx": 8192},
        "keep_alive": "1m",
        "messages": [{"role": "system", "content": instruction},
                     {"role": "user", "content": json.dumps({
                         "message": request.message, "controls": context, "candidates": candidates,
                     }, ensure_ascii=False)}],
    }


def _interpret(store: Store, request: AssistantRequest, assistant_slot: Callable | None) -> dict:
    with store.connection() as connection:
        candidates = _assistant_pool(connection, request.context)
        if connection.execute("SELECT 1 FROM library_jobs WHERE status = 'running' LIMIT 1").fetchone():
            raise HTTPException(409, "Library analysis is active. Pause it or let the current job finish.")
    try:
        with assistant_slot() if assistant_slot else nullcontext():
            reply = _ollama("/api/chat", data=_assistant_payload(request, candidates), timeout=25)
    except HTTPError as exc:
        if exc.code == 404:
            raise HTTPException(503, f"Install the local {MODEL} model in Ollama.") from exc
        raise HTTPException(502, "Ollama could not complete the request.") from exc
    except (TimeoutError, URLError) as exc:
        if isinstance(exc, TimeoutError) or isinstance(getattr(exc, "reason", None), TimeoutError):
            raise HTTPException(504, "The local assistant took too long. The discovery controls are still available.") from exc
        raise HTTPException(503, "Start Ollama locally to use the assistant.") from exc
    except OSError as exc:
        raise HTTPException(503, "Ollama is unavailable on this computer.") from exc
    except ValueError as exc:
        raise HTTPException(502, "Ollama returned an invalid response.") from exc

    try:
        draft = AssistantDraft.model_validate_json(reply["message"]["content"], strict=True)
        updates = draft.model_dump(exclude_none=True)
        if "candidate_ids" in updates:
            available = {candidate["id"] for candidate in candidates}
            selected = set(updates["candidate_ids"])
            if not selected <= available:
                raise ValueError
            with store.connection() as connection:
                still_present = {row[0] for row in connection.execute("SELECT id FROM tracks")}
            if not selected <= still_present:
                raise HTTPException(409, "The library changed while interpreting the request.")
        current = request.context.model_dump()
        controls = Controls.model_validate({**current, **updates})
    except (ValidationError, ValueError, KeyError, TypeError) as exc:
        raise HTTPException(502, "Ollama returned unsupported controls. Try rephrasing the request.") from exc
    changes = {field: value for field, value in updates.items() if current[field] != value}
    explanations = {
        "goal": lambda value: GOAL_TEXT[value],
        "max_tempo_pct": lambda value: f"Maximum tempo adjustment {value:g}%",
        "max_key_shift": lambda value: f"Maximum key shift ±{value} semitones",
        "allowed_methods": lambda value: "Methods " + ", ".join(method.replace("_", " ") for method in value),
        "candidate_ids": lambda value: f"Limit discovery to {len(value)} selected candidate(s)",
        "avoid_used": lambda value: "Exclude tracks already used in the set" if value else "Allow tracks already used in the set",
    }
    explanation = ". ".join(explanations[field](value) for field, value in changes.items())
    if not explanation:
        explanation = "The message did not produce a change to the discovery controls."
    else:
        explanation += "."
    return {"controls": controls.model_dump(exclude_none=True), "explanation": explanation, "model": MODEL,
            "changed_fields": list(changes)}


def register_intent(app: FastAPI, store: Store, *, assistant_slot: Callable | None = None) -> None:
    chat_lock = Lock()

    @app.post("/api/discovery")
    def discovery(request: DiscoveryRequest):
        return discover(store, request)

    @app.get("/api/assistant/status")
    def assistant_status():
        return _assistant_status()

    @app.post("/api/assistant/interpret")
    def interpret(request: AssistantRequest):
        if not chat_lock.acquire(blocking=False):
            raise HTTPException(409, "The local assistant is already interpreting a request.")
        try:
            return _interpret(store, request, assistant_slot)
        finally:
            chat_lock.release()


class SnapshotCue(StrictRequest):
    time: Annotated[float, Field(ge=0, allow_inf_nan=False, strict=True)]
    start: Annotated[float, Field(ge=0, allow_inf_nan=False, strict=True)] | None = None
    end: Annotated[float, Field(ge=0, allow_inf_nan=False, strict=True)] | None = None
    label: Annotated[str, Field(max_length=150)] = "Manual cue"
    evidence: Annotated[str, Field(max_length=100)] = "manual"
    model: Literal["songformer", "edmformer"] | None = None


def _snapshot_cue(value, track: dict) -> dict:
    try:
        cue = SnapshotCue.model_validate(value)
    except ValidationError as exc:
        raise HTTPException(422, "Save a valid cue time for each track.") from exc
    if cue.time >= track["duration"]:
        raise HTTPException(422, "Choose cue times before the ends of both tracks.")
    sections, evidence, model = _sections(track)
    if cue.evidence == evidence and cue.model == model and any(
        cue.time == cue.start == row["start"] and cue.end == min(row["end"], track["duration"])
        and cue.label == row["label"] for row in sections
    ):
        return cue.model_dump()
    if cue.evidence == "timeline_estimate" and cue.start is None and cue.end is None:
        return {"time": cue.time, "start": None, "end": None, "label": "Timeline estimate",
                "evidence": "timeline_estimate", "model": None}
    return {"time": cue.time, "start": None, "end": None, "label": "DJ-selected cue",
            "evidence": "manual", "model": None}


def snapshot_proposal(proposal: dict, source: dict, target: dict) -> dict:
    """Prepare an explicitly selected proposal for the existing saved-pair path."""
    try:
        if len(json.dumps(proposal, allow_nan=False)) > 64_000:
            raise ValueError
    except (ValueError, RecursionError) as exc:
        raise HTTPException(422, "The proposal contains invalid values or exceeds the size limit.") from exc
    if (proposal.get("source_id") != source["id"] or proposal.get("target_id") != target["id"]
            or proposal.get("method") not in METHODS):
        raise HTTPException(422, "Choose a transition proposal for this track pair.")
    method = proposal["method"]
    source_settings, target_input = settings(source), settings(target)
    supplied_target = proposal.get("target_settings")
    target_shift = supplied_target.get("key_shift") if isinstance(supplied_target, dict) else None
    if type(target_shift) is not int or not -12 <= target_shift <= 12:
        raise HTTPException(422, "Choose a valid key shift for the incoming track.")
    target_plan = {**target, "key_shift": target_shift}
    target_settings = settings(target_plan)
    if proposal.get("source_settings") != source_settings or supplied_target != target_settings:
        raise HTTPException(409, "Track performance settings changed. Find a new transition before saving.")
    source_cue = _snapshot_cue(proposal.get("source_cue"), source)
    target_cue = _snapshot_cue(proposal.get("target_cue"), target)
    overlap = method in OVERLAP
    for track, cue in ((source, source_cue), (target, target_cue)):
        if overlap and (not track.get("bpm") or cue["time"] + 4 * 240 / track["bpm"] > track["duration"] + 1e-8):
            raise HTTPException(422, "Choose cue points with known tempos and room for a four-bar overlap.")
    if method == "loop_transition" and source_cue["end"] is not None and (
        source_cue["time"] + 4 * 240 / source["bpm"] > source_cue["end"] + 1e-8
    ):
        raise HTTPException(422, "Choose an outgoing loop entirely within the selected section.")
    pair = score_pair(source, target_plan, method)
    pair.update({
        "source_cue": source_cue, "target_cue": target_cue,
        "target_input_settings": target_input,
        "overlap_bars": 4 if overlap else 0,
        "overlap_bpm": source_settings["bpm"] if overlap else None,
        "tempo_match_pct": _tempo_pct(target_settings["bpm"], source_settings["bpm"]) if overlap else None,
        "target_overlap_tempo_pct": _tempo_pct(target["bpm"], source_settings["bpm"]) if overlap else None,
    })
    pair["breakdown"]["phrasing"]["note"] = (
        f"Selected cues are {_timestamp(source_cue['time'])} and {_timestamp(target_cue['time'])}. "
        "Verify the downbeats and their alignment by ear."
    )
    pair["warnings"][0] = "Verify the selected cue timing, gain, and vocal overlap before performing."
    pair["recipe"] = _recipe(pair, source, target)
    return pair
