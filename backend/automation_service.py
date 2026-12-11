"""Save occurrence automation and render private rehearsal mixes."""

from hashlib import sha256
import json
from typing import Annotated, Literal

from fastapi import APIRouter, FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field

from .audio import AudioError
from .automation import AutomationRecipe, render_automation
from .media import require_source, stream_file
from .preparation import Reference, _get_variant, _graph, get_set, require_track
from .rehearsal import RehearsalService
from .store import identifier, now

AUTOMATION_SCHEMA = """
CREATE TABLE IF NOT EXISTS automation_revisions (
    variant_id TEXT NOT NULL REFERENCES transition_variants(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL,
    recipe TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (variant_id, revision)
);
CREATE TABLE IF NOT EXISTS automation_verifications (
    variant_id TEXT NOT NULL,
    revision INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('auditioned', 'tested_by_ear')),
    created_at TEXT NOT NULL,
    PRIMARY KEY (variant_id, revision, status),
    FOREIGN KEY (variant_id, revision) REFERENCES automation_revisions(variant_id, revision) ON DELETE CASCADE
);
"""


class StrictBody(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PreviewRequest(StrictBody):
    source_id: Reference
    target_id: Reference
    recipe: AutomationRecipe


Revision = Annotated[int, Field(ge=1, strict=True)]


class SaveRequest(StrictBody):
    source_entry_id: Reference
    target_entry_id: Reference
    variant_id: Reference | None = None
    revision: Revision | None = None
    recipe: AutomationRecipe
    origin: Literal["manual", "evidence_draft"] | None = None


class VerifyRequest(StrictBody):
    revision: Revision
    status: Literal["auditioned", "tested_by_ear"]
    rehearsal_id: Reference | None = None


def _check_cues(recipe, source, target):
    try:
        recipe.validate_durations(source["duration"], target["duration"])
    except AudioError as exc:
        raise HTTPException(422, str(exc)) from exc


def audible_recipe(recipe):
    return {
        **recipe,
        **{
            side: {
                **recipe[side],
                "lanes": sorted(
                    ({key: value for key, value in lane.items() if key != "hidden"}
                     for lane in recipe[side]["lanes"] if lane["enabled"]),
                    key=lambda lane: lane["parameter"],
                ),
            }
            for side in ("source", "target")
        },
    }


class AutomationRehearsal(RehearsalService):
    artifacts = ("mix.wav",)
    cache_name = "automation-cache"
    render_version = "v1"
    cache_budget_bytes = 256 * 1024**2

    def job_id(self, source, target, recipe):
        key = json.dumps([self.render_version, source.fingerprint, target.fingerprint, audible_recipe(recipe)],
                         sort_keys=True)
        return sha256(key.encode()).hexdigest()

    def create(self, request: PreviewRequest):
        source, source_track = require_source(self.media, request.source_id)
        target, target_track = require_source(self.media, request.target_id)
        _check_cues(request.recipe, source_track, target_track)
        recipe = request.recipe.model_dump(mode="json")
        job_id = self.job_id(source, target, recipe)
        return self.submit({
            "id": job_id, "status": "pending", "error": None, "recipe": recipe,
            "audio_url": f"/api/automation/rehearsals/{job_id}/audio",
        }, source, target)

    def render_artifacts(self, job, source, target, pending):
        recipe = AutomationRecipe.model_validate(job.data["recipe"])
        return {"render": render_automation(source, target, recipe, pending / "mix.wav", job.cancel)}


def _saved(connection, variant_id):
    row = connection.execute(
        "SELECT revision, recipe, created_at FROM automation_revisions WHERE variant_id = ? "
        "ORDER BY revision DESC LIMIT 1", (variant_id,),
    ).fetchone()
    if row is None:
        return {"variantId": variant_id, "revision": None, "recipe": None}
    return {"variantId": variant_id, "revision": row[0], "recipe": json.loads(row[1]), "created_at": row[2]}


def _revision_conflict():
    raise HTTPException(409, "The automation changed. Reopen the editor to load its current revision.")


def _occurrence_tracks(connection, set_id, source, target):
    graph = _graph(connection, get_set(connection, set_id))
    nodes = {entry["id"]: entry["track_id"] for entry in graph["nodes"]}
    if source == target or not any(
        edge["source_entry_id"] == source and edge["target_entry_id"] == target
        for edge in graph["edges"]
    ):
        raise HTTPException(422, "Choose a connection between two occurrences in this set.")
    return nodes[source], nodes[target]


def _store_recipe(connection, set_id, body):
    source_id, target_id = _occurrence_tracks(connection, set_id, body.source_entry_id, body.target_entry_id)
    source, target = (require_track(connection, track_id) for track_id in (source_id, target_id))
    _check_cues(body.recipe, source, target)
    recipe = body.recipe.model_dump(mode="json")
    variant_id = body.variant_id
    stamp = now()
    preserve_verification = False
    if variant_id:
        variant = _get_variant(connection, variant_id)
        expected = (set_id, body.source_entry_id, body.target_entry_id)
        if tuple(variant[field] for field in ("set_id", "source_entry_id", "target_entry_id")) != expected:
            raise HTTPException(422, "This recipe belongs to a different connection.")
        saved = _saved(connection, variant_id)
        if body.revision != saved["revision"]:
            _revision_conflict()
        if recipe == saved["recipe"]:
            return saved
        preserve_verification = saved["recipe"] is not None and audible_recipe(recipe) == audible_recipe(saved["recipe"])
        revision = (body.revision or 0) + 1
        if body.revision and variant["status"] in ("auditioned", "tested_by_ear"):
            connection.execute(
                "INSERT OR IGNORE INTO automation_verifications VALUES (?, ?, ?, ?)",
                (variant_id, body.revision, variant["status"], variant["verification_updated_at"] or stamp),
            )
    else:
        if body.revision:
            _revision_conflict()
        variant_id = identifier()
        revision = 1
        variant = {
            "id": variant_id, "source_id": source_id, "target_id": target_id, "set_id": set_id,
            "source_entry_id": body.source_entry_id, "target_entry_id": body.target_entry_id,
            "legacy_transition_id": None, "name": "Manual automation", "notes": "", "created_at": stamp,
        }
        connection.execute(
            "INSERT INTO transition_variants (id, source_id, target_id, set_id, source_entry_id, "
            "target_entry_id, legacy_transition_id, data) VALUES (?, ?, ?, ?, ?, ?, NULL, ?)",
            (variant_id, source_id, target_id, set_id, body.source_entry_id, body.target_entry_id, "{}"),
        )
    proposal = {**(variant.get("proposal") or {}), "method": body.recipe.method}
    for side, cue in (("source", body.recipe.source_cue), ("target", body.recipe.target_cue)):
        proposal[f"{side}_cue"] = {**(proposal.get(f"{side}_cue") or {}), "time": cue}
    if not preserve_verification:
        variant.update(status="draft", verification_updated_at=None)
    variant.update(proposal=proposal, updated_at=stamp, automation_revision=revision,
                   origin=body.origin or variant.get("origin") or "manual")
    connection.execute("UPDATE transition_variants SET data = ? WHERE id = ?", (json.dumps(variant), variant_id))
    connection.execute(
        "INSERT INTO automation_revisions VALUES (?, ?, ?, ?)", (variant_id, revision, json.dumps(recipe), stamp)
    )
    if preserve_verification:
        connection.execute(
            "INSERT INTO automation_verifications SELECT variant_id, ?, status, created_at "
            "FROM automation_verifications WHERE variant_id = ? AND revision = ?",
            (revision, variant_id, body.revision),
        )
    return _saved(connection, variant_id)


def register_automation(app: FastAPI, service: AutomationRehearsal):
    store = service.media.store
    router = APIRouter(prefix="/api")

    @router.post("/automation/rehearsals")
    def create(body: PreviewRequest):
        return service.create(body)

    @router.get("/automation/rehearsals/{job_id}")
    def status(job_id: str):
        return service.status(job_id)

    @router.delete("/automation/rehearsals/{job_id}")
    def cancel(job_id: str):
        return service.cancel(job_id)

    @router.get("/automation/rehearsals/{job_id}/audio")
    @router.head("/automation/rehearsals/{job_id}/audio", include_in_schema=False)
    def audio(job_id: str, request: Request):
        if service.status(job_id)["status"] != "ready":
            raise HTTPException(409, "This rehearsal audio is still being prepared.")
        return stream_file(service.cache / job_id / "mix.wav", request, "audio/wav")

    @router.get("/transition-variants/{variant_id}/automation")
    def read(variant_id: str):
        with store.connection() as connection:
            _get_variant(connection, variant_id)
            return _saved(connection, variant_id)

    @router.get("/transition-variants/{variant_id}/automation/history")
    def history(variant_id: str):
        with store.connection() as connection:
            _get_variant(connection, variant_id)
            return [
                {"revision": revision, "recipe": json.loads(recipe), "created_at": created_at,
                 "verification": [dict(zip(("status", "time"), item)) for item in connection.execute(
                     "SELECT status, created_at FROM automation_verifications "
                     "WHERE variant_id = ? AND revision = ? ORDER BY created_at", (variant_id, revision),
                 )]}
                for revision, recipe, created_at in connection.execute(
                    "SELECT revision, recipe, created_at FROM automation_revisions "
                    "WHERE variant_id = ? ORDER BY revision DESC", (variant_id,),
                )
            ]

    @router.put("/sets/{set_id}/automation")
    def save(set_id: str, body: SaveRequest):
        with store.connection(write=True) as connection:
            return _store_recipe(connection, set_id, body)

    @router.post("/transition-variants/{variant_id}/automation/verification")
    def verify(variant_id: str, body: VerifyRequest):
        with store.connection(write=True) as connection:
            variant = _get_variant(connection, variant_id)
            saved = _saved(connection, variant_id)
            if saved["revision"] != body.revision:
                _revision_conflict()
            if body.status == "tested_by_ear" and variant["status"] == "draft":
                raise HTTPException(409, "Rehearse this saved revision before marking it tested by ear.")
            if variant["status"] == "tested_by_ear" or variant["status"] == body.status:
                return variant
            if body.status == "auditioned":
                source, _ = require_source(service.media, variant["source_id"])
                target, _ = require_source(service.media, variant["target_id"])
                expected = service.job_id(source, target, saved["recipe"])
                if body.rehearsal_id != expected or service.status(expected)["status"] != "ready":
                    raise HTTPException(409, "Play a completed rehearsal for this saved revision first.")
            stamp = now()
            connection.execute(
                "INSERT OR IGNORE INTO automation_verifications VALUES (?, ?, ?, ?)",
                (variant_id, body.revision, body.status, stamp),
            )
            variant.update(status=body.status, verification_updated_at=stamp, updated_at=stamp)
            connection.execute("UPDATE transition_variants SET data = ? WHERE id = ?", (json.dumps(variant), variant_id))
            return variant

    app.include_router(router)
