"""Construct an editable transition draft from user-supplied timing evidence."""

from math import isfinite
import re
from typing import Annotated

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .audio import AudioError
from .automation import LANE_LIMITS, MAX_SECONDS, METHOD, AutomationRecipe, SourceTime
from .automation_service import _occurrence_tracks
from .intent import _sections
from .preparation import Reference, list_cues, require_track
from .store import Store


class DraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source_entry_id: Reference
    target_entry_id: Reference
    method: METHOD = "hard_cut"
    source_cue: SourceTime | None = None
    target_cue: SourceTime | None = None
    target_bpm: Annotated[float, Field(ge=20, le=350, allow_inf_nan=False)] | None = None
    ramp_bars: Annotated[int, Field(ge=1, le=32)] | None = None
    phrase: Annotated[str, Field(max_length=240)] | None = None


ROLE_MARKERS = {
    "outgoing": ("exit", "out cue", "mix out", "handoff", "cut"),
    "incoming": ("entry", "in cue", "mix in", "start", "downbeat", "drop"),
}
ENTRY_SECTIONS = {"intro", "instrumental", "inst", "drop", "verse", "chorus", "breakdown"}
EXIT_SECTIONS = ENTRY_SECTIONS | {"bridge", "outro", "build up", "buildup"}
MIN_PREVIEW = 0.05


def _normalized(label: str) -> str:
    return " ".join(re.findall(r"[^\W_]+", label.casefold()))


def _valid_cue(role: str, duration: float, position: float) -> bool:
    if role == "outgoing":
        return 0 < position <= duration
    return 0 <= position < duration


def _role_marker(role: str, cue: dict) -> bool:
    name = _normalized(cue["name"])
    return any(name == marker or name.startswith(marker + " ") for marker in ROLE_MARKERS[role])


def _cue(role: str, track: dict, saved: list[dict], manual: float | None, phrase: str = "") -> tuple[float, str]:
    duration = track["duration"]
    if manual is not None:
        if not _valid_cue(role, duration, manual):
            raise HTTPException(422, f"Place the {role} cue inside its original recording and leave playable audio.")
        return manual, f"{role.capitalize()} cue at {manual:g} s was supplied manually."

    markers = [cue for cue in saved if cue["kind"] != "loop" and _valid_cue(role, duration, cue["time"])]
    if phrase:
        matches = [cue for cue in markers if _normalized(cue["name"]) == _normalized(phrase)]
        if len(matches) != 1:
            problem = "No saved cue uniquely identifies" if not matches else "Several saved cues are named for"
            raise HTTPException(422, f"{problem} that phrase. Listen and enter its exact outgoing cue in source seconds.")
        chosen = matches[0]
        return chosen["time"], f"Outgoing cue uses the saved marker “{chosen['name']}” at {chosen['time']:g} s."

    matches = [cue for cue in markers if _role_marker(role, cue)]
    if matches:
        chosen = matches[-1] if role == "outgoing" else matches[0]
        return chosen["time"], f"{role.capitalize()} cue uses the saved marker “{chosen['name']}” at {chosen['time']:g} s."

    sections, provenance, _ = _sections(track)
    outgoing = role == "outgoing"
    allowed = EXIT_SECTIONS if outgoing else ENTRY_SECTIONS
    boundary = "end" if outgoing else "start"
    if provenance == "corrected":
        matches = [section for section in sections if _normalized(section["label"]) in allowed
                   and _valid_cue(role, duration, section[boundary])]
        if matches:
            select = max if outgoing else min
            chosen = select(matches, key=lambda part: part[boundary])
            position = chosen[boundary]
            return position, f"{role.capitalize()} cue uses the {boundary} of corrected section “{chosen['label']}” at {position:g} s."

    raise HTTPException(422, f"Enter a {role} cue in original source seconds, or save a named "
                             f"{'exit' if outgoing else 'entry'} marker on that recording.")


def _point(time: float, value: float) -> dict:
    return {"time": time, "value": value}


def _lane(parameter: str, *points: dict) -> dict:
    return {"parameter": parameter, "points": list(points)}


def _tempo_ramp(request: DraftRequest, source: dict, source_cue: float) -> tuple[float, float]:
    bpm = source.get("bpm")
    if not isinstance(bpm, (int, float)) or not isfinite(bpm) or bpm <= 0:
        raise HTTPException(422, "Set the outgoing recording’s original BPM before drafting a tempo ramp.")
    end_bpm = request.target_bpm
    ratio = end_bpm / bpm
    low, high, _ = LANE_LIMITS["tempo_ratio"]
    if not low <= ratio <= high:
        raise HTTPException(422, f"Choose an ending BPM between {low * bpm:g} and {high * bpm:g} for this recording.")
    beats = request.ramp_bars * 4
    source_length = beats * 60 / bpm
    render_length = beats * 60 / ((bpm + end_bpm) / 2)
    if source_cue < source_length:
        raise HTTPException(422, f"An estimated {request.ramp_bars}-bar ramp needs {source_length:.2f} seconds of audio "
                                 "before the outgoing cue. Choose a later cue or fewer bars.")
    if render_length > MAX_SECONDS - MIN_PREVIEW:
        raise HTTPException(422, "This tempo ramp exceeds the 90-second rehearsal window. Choose fewer bars.")
    return render_length, ratio


def make_draft(request: DraftRequest, source: dict, target: dict, source_marks: list[dict], target_marks: list[dict]) -> dict:
    """Build a schema-validated recipe with source-time anchors and no saved side effects."""
    has_ramp = request.target_bpm is not None
    if has_ramp != (request.ramp_bars is not None):
        raise HTTPException(422, "Provide both the ending BPM and the number of bars for a tempo ramp.")
    phrase = (request.phrase or "").strip()
    if phrase and request.source_cue is None and not _normalized(phrase):
        raise HTTPException(422, "Enter the name of a saved phrase marker, or supply an exact outgoing cue.")

    exit_time, exit_evidence = _cue("outgoing", source, source_marks, request.source_cue, phrase)
    entrance, entrance_evidence = _cue("incoming", target, target_marks, request.target_cue)
    remaining = target["duration"] - entrance
    if remaining < MIN_PREVIEW:
        raise HTTPException(422, "Place the incoming cue at least 50 ms before the recording ends.")

    evidence = [exit_evidence, entrance_evidence]
    warnings = ["Listen to the draft to check alignment and the handoff before applying it."]
    source_lanes, target_lanes = [], []
    handoff = min(8.0, exit_time)
    if has_ramp:
        handoff, ratio = _tempo_ramp(request, source, exit_time)
        source_lanes.append(_lane("tempo_ratio", _point(0.0, 1.0), _point(handoff, ratio)))
        evidence.append(f"The outgoing tempo ramps from {source['bpm']:g} to {request.target_bpm:g} BPM "
                        f"over {handoff:.3f} seconds and finishes at the outgoing cue.")
        warnings.append("Bar length assumes four beats per bar and uses the stored original BPM. "
                        "Beat and bar alignment are estimates. The incoming deck keeps its original tempo.")

    method = request.method
    overlap = min(4.0, handoff / 2, remaining / 3) if method in ("blend", "loop_transition") else 0.0
    incoming = handoff - overlap
    duration = min(handoff + 8, incoming + remaining, MAX_SECONDS)
    source_loop = None
    if method == "loop_transition":
        loops = [cue for cue in source_marks if cue["kind"] == "loop" and cue.get("end_time") is not None
                 and 0 <= cue["time"] <= cue["end_time"] <= exit_time
                 and MIN_PREVIEW <= cue["end_time"] - cue["time"] <= MAX_SECONDS]
        if not loops or overlap < MIN_PREVIEW:
            raise HTTPException(422, "Save a loop cue before the outgoing exit and leave room for overlap on both recordings.")
        chosen = max(loops, key=lambda cue: cue["end_time"])
        source_loop = {"start": chosen["time"], "end": chosen["end_time"], "from_time": incoming, "to_time": handoff}
        evidence.append(f"The outgoing deck repeats saved loop “{chosen['name']}” through the overlap.")
        warnings.append("The loop interrupts normal source playback before the handoff. Check the audible exit against the chosen cue.")

    if overlap:
        source_lanes.append(_lane("gain", _point(incoming, 1.0), _point(handoff, 0.0)))
        target_lanes.append(_lane("gain", _point(incoming, 0.0), _point(handoff, 1.0)))
    if method == "echo_out":
        source_lanes.append(_lane("echo", _point(max(0, handoff - 2), 0.0), _point(handoff, 0.55)))

    try:
        recipe = AutomationRecipe(
            method=method, duration=duration, source_cue=exit_time, target_cue=entrance,
            handoff=handoff, target_start=incoming,
            source={"lanes": source_lanes, "loop": source_loop},
            target={"lanes": target_lanes},
        )
        recipe.validate_durations(source["duration"], target["duration"])
    except ValidationError as exc:
        raise HTTPException(422, f"The draft timing is outside the rehearsal limits. {exc.errors()[0]['msg']}") from exc
    except AudioError as exc:
        raise HTTPException(422, str(exc)) from exc
    if source.get("is_demo") or target.get("is_demo"):
        warnings.append("A selected recording has demo metadata. Rehearsal needs linked source audio.")
    return {"recipe": recipe, "evidence": evidence, "warnings": warnings}


def register_automation_drafts(app: FastAPI, store: Store) -> None:
    @app.post("/api/sets/{set_id}/automation/draft")
    def draft_automation(set_id: str, request: DraftRequest):
        with store.connection() as connection:
            source_id, target_id = _occurrence_tracks(connection, set_id, request.source_entry_id, request.target_entry_id)
            return make_draft(
                request, require_track(connection, source_id), require_track(connection, target_id),
                list_cues(connection, source_id), list_cues(connection, target_id),
            )
