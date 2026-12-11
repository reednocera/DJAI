"""Save alternate route selections independently of their set's primary order."""

import json
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query, Response
from pydantic import Field, model_validator

from .preparation import Name, Notes, Reference, Revision, StrictRequest, _graph, _name, get_set
from .routes import MAX_OCCURRENCES
from .store import Store, identifier


ROUTE_PRESETS_SCHEMA = """
CREATE TABLE IF NOT EXISTS route_presets (
    id TEXT PRIMARY KEY,
    set_id TEXT NOT NULL REFERENCES named_sets(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL CHECK (revision > 0),
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS route_presets_set ON route_presets(set_id);
"""


class RoutePresetRequest(StrictRequest):
    name: Name
    entry_ids: Annotated[list[Reference], Field(min_length=1, max_length=MAX_OCCURRENCES)]
    variant_ids: Annotated[list[Reference | None], Field(max_length=MAX_OCCURRENCES - 1)] | None = None
    notes: Notes = ""
    duration_target: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None = None

    @model_validator(mode="after")
    def matching_handoffs(self):
        if len(set(self.entry_ids)) != len(self.entry_ids):
            raise ValueError("Choose each occurrence once. Add a distinct occurrence to repeat a recording.")
        if self.variant_ids is not None and len(self.variant_ids) != len(self.entry_ids) - 1:
            raise ValueError("Provide one variant ID or null for each handoff.")
        return self


class RoutePresetUpdate(RoutePresetRequest):
    revision: Revision


def _route_issues(graph: dict, route: dict) -> list[dict]:
    node_ids = {node["id"] for node in graph["nodes"]}
    edges = {(edge["source_entry_id"], edge["target_entry_id"]): edge for edge in graph["edges"]}
    issues = [
        {"code": "missing_occurrence", "entry_id": entry_id, "message": "A saved occurrence is absent from this set."}
        for entry_id in route["entry_ids"] if entry_id not in node_ids
    ]
    entries = route["entry_ids"]
    for source, target, variant in zip(entries, entries[1:], route["variant_ids"]):
        if source not in node_ids or target not in node_ids:
            continue
        edge = edges.get((source, target))
        context = {"source_entry_id": source, "target_entry_id": target}
        if edge is None:
            issues.append({**context, "code": "missing_connection", "message": "Connect the saved occurrences again."})
        elif variant is not None and not any(item["id"] == variant for item in edge["variants"]):
            issues.append({**context, "variant_id": variant, "code": "missing_variant",
                           "message": "The saved recipe is unavailable for this connection."})
    return issues


def _payload(request: RoutePresetRequest, graph: dict) -> dict:
    payload = request.model_dump(exclude={"revision"})
    payload["name"] = _name(request.name)
    payload["notes"] = request.notes.strip()
    if payload["variant_ids"] is None:
        payload["variant_ids"] = [None] * (len(request.entry_ids) - 1)
    issues = _route_issues(graph, payload)
    if issues:
        raise HTTPException(422, issues[0]["message"])
    return payload


def _check_revision(connection, set_id: str, preset_id: str, revision: int) -> None:
    row = connection.execute(
        "SELECT revision FROM route_presets WHERE set_id = ? AND id = ?", (set_id, preset_id),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Saved route not found.")
    if row[0] != revision:
        raise HTTPException(409, "The saved route changed. Reload it before editing.")


def register_route_presets(app: FastAPI, store: Store) -> None:
    @app.get("/api/sets/{set_id}/route/presets")
    def route_presets(set_id: str):
        with store.connection() as connection:
            record = get_set(connection, set_id)
            rows = connection.execute(
                "SELECT id, revision, data FROM route_presets WHERE set_id = ? ORDER BY rowid", (set_id,),
            ).fetchall()
            if not rows:
                return []
            graph = _graph(connection, record)
            presets = []
            for preset_id, revision, data in rows:
                payload = json.loads(data)
                issues = _route_issues(graph, payload)
                presets.append({**payload, "id": preset_id, "revision": revision,
                                "outdated": bool(issues), "issues": issues})
            return presets

    @app.post("/api/sets/{set_id}/route/presets", status_code=201)
    def create_route_preset(set_id: str, request: RoutePresetRequest):
        with store.connection(write=True) as connection:
            graph = _graph(connection, get_set(connection, set_id))
            payload = _payload(request, graph)
            preset_id = identifier()
            connection.execute(
                "INSERT INTO route_presets (id, set_id, revision, data) VALUES (?, ?, ?, ?)",
                (preset_id, set_id, 1, json.dumps(payload)),
            )
            return {**payload, "id": preset_id, "revision": 1, "outdated": False, "issues": []}

    @app.put("/api/sets/{set_id}/route/presets/{preset_id}")
    def update_route_preset(set_id: str, preset_id: str, request: RoutePresetUpdate):
        with store.connection(write=True) as connection:
            _check_revision(connection, set_id, preset_id, request.revision)
            graph = _graph(connection, get_set(connection, set_id))
            payload = _payload(request, graph)
            revision = request.revision + 1
            connection.execute(
                "UPDATE route_presets SET revision = ?, data = ? WHERE set_id = ? AND id = ?",
                (revision, json.dumps(payload), set_id, preset_id),
            )
            return {**payload, "id": preset_id, "revision": revision, "outdated": False, "issues": []}

    @app.delete("/api/sets/{set_id}/route/presets/{preset_id}", status_code=204)
    def delete_route_preset(set_id: str, preset_id: str, revision: Annotated[int, Query(ge=1)]):
        with store.connection(write=True) as connection:
            _check_revision(connection, set_id, preset_id, revision)
            connection.execute("DELETE FROM route_presets WHERE set_id = ? AND id = ?", (set_id, preset_id))
        return Response(status_code=204)
