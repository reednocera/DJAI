"""Source-time evidence shared by the track view and cue discovery."""

EVIDENCE_VERSION = 1
STRUCTURE_FIELDS = (("edmformer", "dj_sections"), ("songformer", "musical_sections"))

START_KINDS = {
    "intro": ("intro_start", ("entry", "cue")),
    "chorus": ("chorus_start", ("entry", "cue")),
    "inst": ("instrumental_start", ("entry", "cue")),
    "instrumental": ("instrumental_start", ("entry", "cue")),
    "buildup": ("build_start", ("entry", "cue")),
    "build-up": ("build_start", ("entry", "cue")),
    "build": ("build_start", ("entry", "cue")),
    "drop": ("drop_start", ("entry", "cue")),
    "breakdown": ("breakdown_start", ("entry", "cue")),
    "energy lift": ("energy_lift", ("entry", "cue")),
    "low energy": ("low_energy_start", ("entry", "cue")),
    "outro": ("outro_start", ("exit", "cue")),
}
END_KINDS = {"chorus": "chorus_end", "inst": "instrumental_end", "instrumental": "instrumental_end"}


def unknown_beatgrid(reason: str) -> dict:
    return {"provenance": "unknown", "bpm": None, "phase_seconds": None, "confidence": 0.0,
            "downbeat": None, "meter": None, "reason": reason}


def _section_opportunities(sections: list, duration: float, provenance: str, evidence: str) -> list[dict]:
    opportunities = []
    for section in sections:
        if not isinstance(section, dict):
            continue
        start, end, label = (section.get(field) for field in ("start", "end", "label"))
        if (type(start) not in (int, float) or type(end) not in (int, float)
                or not 0 <= start < end <= duration or not isinstance(label, str)):
            continue
        key = label.casefold().strip().replace("_", " ")
        details = {"label": label, "provenance": provenance, "evidence": evidence, "confidence": None}
        if key in START_KINDS:
            kind, uses = START_KINDS[key]
            opportunities.append({"time": start, "kind": kind, "uses": list(uses), **details})
        if key in END_KINDS and end < duration:
            opportunities.append({"time": end, "kind": END_KINDS[key], "uses": ["exit", "cue"], **details})
    return opportunities


def effective_musical_evidence(track: dict) -> dict:
    """Refresh opportunities from current section evidence without updating the library."""
    analysis = track.get("analysis") or {}
    stored = analysis.get("musical_evidence") or {}
    evidence = {
        "version": EVIDENCE_VERSION,
        "timebase": "source_seconds",
        "local_windows": [],
        "beatgrid": unknown_beatgrid("PCM beat evidence is unavailable for this recording."),
        **stored,
    }
    duration = track.get("duration", 0)
    opportunities = []
    if type(duration) in (int, float) and duration > 0 and not track.get("is_demo"):
        corrections = analysis.get("section_feedback") or {}
        has_structure = False
        for model, field in STRUCTURE_FIELDS:
            correction = corrections.get(model)
            sections = correction.get("sections", []) if correction is not None else analysis.get(field, [])
            if sections or correction is not None:
                has_structure = True
                provenance = "user_corrected" if correction is not None else "model"
                opportunities.extend(_section_opportunities(sections or [], duration, provenance, model))
        if not has_structure:
            opportunities = _section_opportunities(analysis.get("segments") or [], duration, "estimated", "loudness")

    # Keep coincident model and corrected boundaries as one point, preferring the correction.
    unique = {}
    for point in opportunities:
        key = (point["time"], point["kind"])
        if key not in unique or point["provenance"] == "user_corrected":
            unique[key] = point
    evidence["opportunities"] = sorted(unique.values(), key=lambda point: (point["time"], point["kind"]))
    return evidence
