"""Persist set occurrences, cue points and independent transition variants."""

from collections import defaultdict, deque
import json
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, JsonValue

from .recommend import METHODS
from .store import Store, fetch_one, identifier, now

PREPARATION_SCHEMA = """
CREATE TABLE IF NOT EXISTS named_sets (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    locked INTEGER NOT NULL DEFAULT 0,
    revision INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS set_entries (
    id TEXT PRIMARY KEY,
    set_id TEXT NOT NULL REFERENCES named_sets(id) ON DELETE CASCADE,
    track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    position INTEGER
);
CREATE INDEX IF NOT EXISTS set_entries_order ON set_entries(set_id, position);
CREATE INDEX IF NOT EXISTS set_entries_track ON set_entries(track_id);
CREATE TABLE IF NOT EXISTS detached_occurrences (
    entry_id TEXT PRIMARY KEY REFERENCES set_entries(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS occurrence_edges (
    id TEXT PRIMARY KEY,
    set_id TEXT NOT NULL REFERENCES named_sets(id) ON DELETE CASCADE,
    source_entry_id TEXT NOT NULL REFERENCES set_entries(id) ON DELETE CASCADE,
    target_entry_id TEXT NOT NULL REFERENCES set_entries(id) ON DELETE CASCADE,
    CHECK (source_entry_id <> target_entry_id),
    UNIQUE (set_id, source_entry_id, target_entry_id)
);
CREATE INDEX IF NOT EXISTS occurrence_edges_source ON occurrence_edges(source_entry_id);
CREATE INDEX IF NOT EXISTS occurrence_edges_target ON occurrence_edges(target_entry_id);
CREATE TRIGGER IF NOT EXISTS set_entries_track_removed AFTER DELETE ON set_entries
WHEN OLD.position IS NOT NULL
BEGIN
    UPDATE named_sets
    SET revision = revision + 1, updated_at = strftime('%Y-%m-%dT%H:%M:%fZ', 'now')
    WHERE id = OLD.set_id;
END;
CREATE TABLE IF NOT EXISTS track_cues (
    id TEXT PRIMARY KEY,
    track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    time REAL NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('hot', 'memory', 'loop')),
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS track_cues_order ON track_cues(track_id, time);
CREATE TABLE IF NOT EXISTS transition_variants (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    target_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    set_id TEXT REFERENCES named_sets(id) ON DELETE CASCADE,
    source_entry_id TEXT REFERENCES set_entries(id) ON DELETE CASCADE,
    target_entry_id TEXT REFERENCES set_entries(id) ON DELETE CASCADE,
    legacy_transition_id TEXT REFERENCES transitions(id) ON DELETE SET NULL,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS transition_variants_context
    ON transition_variants(set_id, source_entry_id, target_entry_id);
CREATE INDEX IF NOT EXISTS transition_variants_pair
    ON transition_variants(source_id, target_id);
"""

Name = Annotated[str, Field(min_length=1, max_length=150)]
Reference = Annotated[str, Field(min_length=1, max_length=128)]
Revision = Annotated[int, Field(ge=0, strict=True)]
CueTime = Annotated[float, Field(ge=0, allow_inf_nan=False)]
CueColor = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]
CueKind = Literal["hot", "memory", "loop"]
CueSlot = Annotated[int, Field(ge=0, le=7, strict=True)]
Verification = Literal["draft", "auditioned", "tested_by_ear"]
Notes = Annotated[str, Field(max_length=4000)]


class StrictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WorkspaceLayout(StrictRequest):
    library: float = Field(default=29, ge=18, le=42, allow_inf_nan=False)
    suggestions: float = Field(default=26, ge=18, le=42, allow_inf_nan=False)
    details_open: bool = False


class SetRequest(StrictRequest):
    name: Name


class SetPatch(StrictRequest):
    name: Name | None = None
    locked: bool | None = None
    entry_ids: Annotated[list[Reference], Field(max_length=5000)] | None = None
    revision: Revision | None = None


class EntryRequest(StrictRequest):
    track_id: Reference
    entry_id: Reference | None = None
    revision: Revision | None = None
    detached: bool = False


class EdgeRequest(StrictRequest):
    source_entry_id: Reference
    target_entry_id: Reference
    revision: Revision | None = None


class CueRequest(StrictRequest):
    name: Name
    time: CueTime
    color: CueColor = "#4F8CFF"
    kind: CueKind = "hot"
    end_time: CueTime | None = None
    slot: CueSlot | None = None


class CuePatch(StrictRequest):
    name: Name | None = None
    time: CueTime | None = None
    color: CueColor | None = None
    kind: CueKind | None = None
    end_time: CueTime | None = None
    slot: CueSlot | None = None


class VariantRequest(StrictRequest):
    source_id: Reference
    target_id: Reference
    set_id: Reference | None = None
    source_entry_id: Reference | None = None
    target_entry_id: Reference | None = None
    legacy_transition_id: Reference | None = None
    proposal: dict[str, JsonValue] | None = None
    name: Name | None = None
    notes: Notes = ""


class VariantPatch(StrictRequest):
    status: Verification | None = None
    notes: Notes | None = None
    name: Name | None = None


def require_track(connection, track_id: str) -> dict:
    track = fetch_one(connection, "SELECT data FROM tracks WHERE id = ?", (track_id,))
    if track is None:
        raise HTTPException(404, "Track not found.")
    return track


def _name(value: str) -> str:
    name = value.strip()
    if not name:
        raise HTTPException(422, "Enter a name.")
    return name


def _changes(patch: BaseModel, *, nullable: tuple[str, ...] = ()) -> dict:
    changes = patch.model_dump(exclude_unset=True)
    if any(value is None and field not in nullable for field, value in changes.items()):
        raise HTTPException(422, "Set each changed field to a valid value.")
    if "name" in changes:
        changes["name"] = _name(changes["name"])
    return changes


def list_sets(connection, set_id: str | None = None) -> list[dict]:
    clause = "WHERE id = ?" if set_id is not None else ""
    args = (set_id,) if set_id is not None else ()
    rows = connection.execute(
        f"SELECT id, name, locked, revision, created_at, updated_at FROM named_sets {clause} ORDER BY rowid", args,
    ).fetchall()
    clause = "AND set_id = ?" if set_id is not None else ""
    entries = defaultdict(list)
    for entry_id, owner_id, track_id in connection.execute(
        f"SELECT id, set_id, track_id FROM set_entries WHERE position IS NOT NULL {clause} "
        "ORDER BY set_id, position, rowid", args,
    ):
        owner_entries = entries[owner_id]
        owner_entries.append({"id": entry_id, "track_id": track_id, "position": len(owner_entries)})
    return [
        {"id": owner_id, "name": name, "locked": bool(locked), "revision": revision,
         "created_at": created_at, "updated_at": updated_at, "entries": entries[owner_id]}
        for owner_id, name, locked, revision, created_at, updated_at in rows
    ]


def get_set(connection, set_id: str) -> dict:
    sets = list_sets(connection, set_id)
    if not sets:
        raise HTTPException(404, "Set not found.")
    return sets[0]


def _check_revision(record: dict, revision: int | None) -> None:
    if revision is not None and revision != record["revision"]:
        raise HTTPException(409, "The set changed. Refresh it before editing.")


def _check_lock(record: dict) -> None:
    if record["locked"]:
        raise HTTPException(409, "Unlock the set before changing its track order.")


def _touch_set(connection, record: dict) -> None:
    connection.execute(
        "UPDATE named_sets SET name = ?, locked = ?, revision = revision + 1, updated_at = ? WHERE id = ?",
        (record["name"], record["locked"], now(), record["id"]),
    )


def _reorder(connection, set_id: str, entry_ids: list[str]) -> None:
    connection.executemany(
        "UPDATE set_entries SET position = ? WHERE set_id = ? AND id = ?",
        [(position, set_id, entry_id) for position, entry_id in enumerate(entry_ids)],
    )


def list_cues(connection, track_id: str, *, persist_legacy_slots: bool = False) -> list[dict]:
    cues = [
        json.loads(row[0]) for row in connection.execute(
            "SELECT data FROM track_cues WHERE track_id = ? ORDER BY time, rowid", (track_id,),
        )
    ]
    # Give older cues their original chronological letters before a write changes that order.
    used = {cue.get("slot") for cue in cues if cue["kind"] == "hot"}
    free = iter(slot for slot in range(8) if slot not in used)
    for cue in cues:
        if cue.get("slot") is not None:
            continue
        cue["slot"] = next(free, None) if cue["kind"] == "hot" else None
        if cue["slot"] is not None and persist_legacy_slots:
            connection.execute("UPDATE track_cues SET data = ? WHERE id = ?", (json.dumps(cue), cue["id"]))
    return cues


def _get_cue(cues: list[dict], cue_id: str) -> dict:
    cue = next((cue for cue in cues if cue["id"] == cue_id), None)
    if cue is None:
        raise HTTPException(404, "Cue not found.")
    return cue


def _write_cue(connection, track: dict, cue: dict, existing: list[dict]) -> dict:
    if cue["time"] >= track["duration"]:
        raise HTTPException(422, "Choose a cue time before the end of the track.")
    end_time = cue.get("end_time")
    if cue["kind"] == "loop":
        if end_time is None or not cue["time"] < end_time <= track["duration"]:
            raise HTTPException(422, "Choose a loop end after its start and within the track.")
    elif end_time is not None:
        raise HTTPException(422, "Only a loop cue can have an end time.")
    if cue["kind"] == "hot":
        others = [other for other in existing if other["kind"] == "hot" and other["id"] != cue["id"]]
        if len(others) >= 8:
            raise HTTPException(409, "This track already has eight hot cues. Save a memory cue or remove a hot cue.")
        used = {other["slot"] for other in others}
        if cue.get("slot") in used:
            raise HTTPException(409, "That hot cue slot is in use.")
        if cue.get("slot") is None:
            cue["slot"] = next(slot for slot in range(8) if slot not in used)
    elif cue.get("slot") is not None:
        raise HTTPException(422, "Choose a slot only for a hot cue.")
    cue.update(name=_name(cue["name"]), color=cue["color"].upper(), updated_at=now())
    connection.execute(
        """INSERT INTO track_cues (id, track_id, time, kind, data) VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET time = excluded.time, kind = excluded.kind, data = excluded.data""",
        (cue["id"], track["id"], cue["time"], cue["kind"], json.dumps(cue)),
    )
    return cue


def _variant_row(row) -> dict:
    variant = json.loads(row[0])
    variant["legacy_transition_id"] = row[1]
    return variant


def list_variants(
    connection, set_id: str | None = None, source_entry_id: str | None = None, target_entry_id: str | None = None,
) -> list[dict]:
    filters = {
        "set_id": set_id, "source_entry_id": source_entry_id, "target_entry_id": target_entry_id,
    }
    supplied = {field: value for field, value in filters.items() if value is not None}
    where = "WHERE " + " AND ".join(f"{field} = ?" for field in supplied) if supplied else ""
    return [_variant_row(row) for row in connection.execute(
        f"SELECT data, legacy_transition_id FROM transition_variants {where} ORDER BY rowid",
        tuple(supplied.values()),
    )]


def _get_variant(connection, variant_id: str) -> dict:
    row = connection.execute(
        "SELECT data, legacy_transition_id FROM transition_variants WHERE id = ?", (variant_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(404, "Transition variant not found.")
    return _variant_row(row)


def _graph_entries(connection, set_id: str) -> list[tuple]:
    return connection.execute(
        """SELECT entry.id, entry.track_id, entry.position, tracks.data
           FROM set_entries AS entry JOIN tracks ON tracks.id = entry.track_id
           WHERE entry.set_id = ? AND (entry.position IS NOT NULL OR
               EXISTS (SELECT 1 FROM detached_occurrences WHERE entry_id = entry.id))
           ORDER BY entry.position IS NULL, entry.position, entry.rowid""",
        (set_id,),
    ).fetchall()


def _graph(connection, record: dict) -> dict:
    set_id = record["id"]
    nodes = []
    for entry_id, track_id, position, data in _graph_entries(connection, set_id):
        track = json.loads(data)
        nodes.append({"id": entry_id, "track_id": track_id,
                      "position": len(nodes) if position is not None else None,
                      "title": track.get("title", ""), "artist": track.get("artist", "")})
    node_ids = {node["id"] for node in nodes}
    primary = [entry["id"] for entry in record["entries"]]
    implicit_pairs = dict.fromkeys(zip(primary, primary[1:]))
    variants_by_pair = defaultdict(list)
    for variant in list_variants(connection, set_id):
        source, target = variant.get("source_entry_id"), variant.get("target_entry_id")
        if source in node_ids and target in node_ids:
            variants_by_pair[source, target].append(variant)
    explicit_ids = {
        (source, target): edge_id for edge_id, source, target in connection.execute(
            "SELECT id, source_entry_id, target_entry_id FROM occurrence_edges WHERE set_id = ? ORDER BY rowid",
            (set_id,),
        ) if source in node_ids and target in node_ids
    }
    edges = []
    for source, target in dict.fromkeys((*implicit_pairs, *explicit_ids, *variants_by_pair)):
        explicit_id = explicit_ids.get((source, target))
        edges.append({"id": explicit_id or f"implicit:{source}:{target}",
                      "source_entry_id": source, "target_entry_id": target,
                      "implicit": explicit_id is None, "variants": variants_by_pair.get((source, target), [])})
    return {"set_id": set_id, "revision": record["revision"], "nodes": nodes, "edges": edges}


def _graph_edge(graph: dict, source: str, target: str) -> dict | None:
    return next((edge for edge in graph["edges"] if
                 edge["source_entry_id"] == source and edge["target_entry_id"] == target), None)


def _check_graph_cycle(graph: dict) -> None:
    incoming = dict.fromkeys((node["id"] for node in graph["nodes"]), 0)
    outgoing = defaultdict(list)
    for edge in graph["edges"]:
        source, target = edge["source_entry_id"], edge["target_entry_id"]
        outgoing[source].append(target)
        incoming[target] += 1
    available = deque(node for node, degree in incoming.items() if degree == 0)
    visited = 0
    while available:
        source = available.popleft()
        visited += 1
        for target in outgoing[source]:
            incoming[target] -= 1
            if not incoming[target]:
                available.append(target)
    if visited != len(incoming):
        raise HTTPException(409, "This change would create a cycle in the set graph.")


def _validate_context(connection, request: VariantRequest) -> dict | None:
    if request.set_id is None:
        if request.source_entry_id is not None or request.target_entry_id is not None:
            raise HTTPException(422, "Choose the set for these occurrences.")
        return
    record = get_set(connection, request.set_id)
    entries = {entry_id: track_id for entry_id, track_id, *_ in _graph_entries(connection, request.set_id)}
    for entry_id, track_id in (
        (request.source_entry_id, request.source_id), (request.target_entry_id, request.target_id),
    ):
        if entry_id is not None and entries.get(entry_id) != track_id:
            raise HTTPException(422, "The selected occurrence must belong to the set and match its track.")
    return record


def _validate_proposal(request: VariantRequest, source: dict, target: dict) -> None:
    proposal = request.proposal
    if proposal is None:
        return
    try:
        if len(json.dumps(proposal, allow_nan=False)) > 64_000:
            raise ValueError
    except (ValueError, RecursionError) as exc:
        raise HTTPException(422, "The proposal contains invalid values or exceeds the size limit.") from exc
    if proposal.get("method") not in METHODS:
        raise HTTPException(422, "Choose a recognized transition method.")
    for side, track in (("source", source), ("target", target)):
        for field, expected in (("id", track["id"]), ("entry_id", getattr(request, f"{side}_entry_id"))):
            key = f"{side}_{field}"
            if key in proposal and proposal[key] != expected:
                raise HTTPException(422, "The proposal does not match the selected tracks and occurrences.")
        cue = proposal.get(f"{side}_cue")
        if cue is not None and (
            not isinstance(cue, dict) or type(cue.get("time")) not in (float, int)
            or not 0 <= cue["time"] < track["duration"]
        ):
            raise HTTPException(422, "A proposed cue lies outside its track.")


def register_preparation(app: FastAPI, store: Store) -> None:
    @app.get("/api/workspace/layout")
    def workspace_layout():
        with store.connection() as connection:
            row = connection.execute("SELECT value FROM library_settings WHERE key='workspace_layout'").fetchone()
        return WorkspaceLayout.model_validate_json(row[0]) if row else WorkspaceLayout()

    @app.put("/api/workspace/layout")
    def save_workspace_layout(layout: WorkspaceLayout):
        if layout.library + layout.suggestions > 72.00001:
            raise HTTPException(422, "Leave at least 28 percent of the workspace for the center panel.")
        with store.connection(write=True) as connection:
            connection.execute(
                "INSERT INTO library_settings (key, value) VALUES ('workspace_layout', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (layout.model_dump_json(),)
            )
        return layout

    @app.get("/api/sets")
    def sets():
        with store.connection() as connection:
            return list_sets(connection)

    @app.post("/api/sets", status_code=201)
    def create_set(request: SetRequest):
        with store.connection(write=True) as connection:
            set_id, time = identifier(), now()
            connection.execute(
                "INSERT INTO named_sets (id, name, created_at, updated_at) VALUES (?, ?, ?, ?)",
                (set_id, _name(request.name), time, time),
            )
            return get_set(connection, set_id)

    @app.get("/api/sets/{set_id}")
    def read_set(set_id: str):
        with store.connection() as connection:
            return get_set(connection, set_id)

    @app.get("/api/sets/{set_id}/graph")
    def read_graph(set_id: str):
        with store.connection() as connection:
            return _graph(connection, get_set(connection, set_id))

    @app.post("/api/sets/{set_id}/edges", status_code=201)
    def connect_occurrences(set_id: str, request: EdgeRequest):
        with store.connection(write=True) as connection:
            record = get_set(connection, set_id)
            graph = _graph(connection, record)
            source, target = request.source_entry_id, request.target_entry_id
            nodes = {node["id"] for node in graph["nodes"]}
            if source == target or not {source, target} <= nodes:
                raise HTTPException(422, "Choose two distinct occurrences in this set.")
            existing = _graph_edge(graph, source, target)
            if existing and not existing["implicit"]:
                return graph
            _check_revision(record, request.revision)
            _check_lock(record)
            connection.execute(
                "INSERT INTO occurrence_edges (id, set_id, source_entry_id, target_entry_id) VALUES (?, ?, ?, ?)",
                (identifier(), set_id, source, target),
            )
            graph = _graph(connection, record)
            if existing is None:
                _check_graph_cycle(graph)
            _touch_set(connection, record)
            graph["revision"] = record["revision"] + 1
            return graph

    @app.delete("/api/sets/{set_id}/edges/{edge_id}")
    def disconnect_occurrences(set_id: str, edge_id: str, revision: int | None = None):
        with store.connection(write=True) as connection:
            record = get_set(connection, set_id)
            _check_revision(record, revision)
            _check_lock(record)
            edge = connection.execute(
                "SELECT source_entry_id, target_entry_id FROM occurrence_edges WHERE set_id = ? AND id = ?",
                (set_id, edge_id),
            ).fetchone()
            if edge is None:
                raise HTTPException(404, "Explicit connection not found.")
            if list_variants(connection, set_id, *edge):
                raise HTTPException(409, "This connection has saved transition recipes.")
            connection.execute("DELETE FROM occurrence_edges WHERE id = ?", (edge_id,))
            _touch_set(connection, record)
            return _graph(connection, get_set(connection, set_id))

    @app.patch("/api/sets/{set_id}")
    def update_set(set_id: str, patch: SetPatch):
        changes = _changes(patch)
        with store.connection(write=True) as connection:
            record = get_set(connection, set_id)
            _check_revision(record, changes.pop("revision", None))
            if "entry_ids" in changes:
                entry_ids = changes.pop("entry_ids")
                current = [entry["id"] for entry in record["entries"]]
                if len(current) != len(entry_ids) or set(current) != set(entry_ids):
                    raise HTTPException(422, "Provide every current set occurrence exactly once.")
                if current != entry_ids:
                    if changes.get("locked") is not False:
                        _check_lock(record)
                    _reorder(connection, set_id, entry_ids)
                    _check_graph_cycle(_graph(connection, get_set(connection, set_id)))
                    _touch_set(connection, {**record, **changes})
                    return get_set(connection, set_id)
            if any(record[field] != value for field, value in changes.items()):
                _touch_set(connection, {**record, **changes})
                return get_set(connection, set_id)
            return record

    @app.delete("/api/sets/{set_id}", status_code=204)
    def delete_set(set_id: str):
        with store.connection(write=True) as connection:
            get_set(connection, set_id)
            connection.execute("DELETE FROM named_sets WHERE id = ?", (set_id,))
        return Response(status_code=204)

    @app.post("/api/sets/{set_id}/entries", status_code=201)
    def add_entry(set_id: str, request: EntryRequest):
        with store.connection(write=True) as connection:
            record = get_set(connection, set_id)
            _check_revision(record, request.revision)
            _check_lock(record)
            active_count = connection.execute(
                """SELECT count(*) FROM set_entries AS entry WHERE set_id = ? AND
                   (position IS NOT NULL OR EXISTS (SELECT 1 FROM detached_occurrences WHERE entry_id = entry.id))""",
                (set_id,),
            ).fetchone()[0]
            if active_count >= 5000:
                raise HTTPException(409, "This set already contains 5000 track occurrences.")
            require_track(connection, request.track_id)
            position = None if request.detached else connection.execute(
                "SELECT coalesce(max(position) + 1, 0) FROM set_entries WHERE set_id = ?", (set_id,),
            ).fetchone()[0]
            entry_id = request.entry_id or identifier()
            if request.entry_id is None:
                connection.execute(
                    "INSERT INTO set_entries (id, set_id, track_id, position) VALUES (?, ?, ?, ?)",
                    (entry_id, set_id, request.track_id, position),
                )
            else:
                restored = connection.execute(
                    """UPDATE set_entries SET position = ?
                       WHERE id = ? AND set_id = ? AND track_id = ? AND position IS NULL""",
                    (position, entry_id, set_id, request.track_id),
                ).rowcount
                if not restored:
                    raise HTTPException(422, "The occurrence cannot be restored to this set.")
            if request.detached:
                connection.execute("INSERT OR IGNORE INTO detached_occurrences (entry_id) VALUES (?)", (entry_id,))
            elif request.entry_id is not None:
                connection.execute("DELETE FROM detached_occurrences WHERE entry_id = ?", (entry_id,))
            if request.entry_id is not None:
                _check_graph_cycle(_graph(connection, get_set(connection, set_id)))
            _touch_set(connection, record)
            return get_set(connection, set_id)

    @app.delete("/api/sets/{set_id}/entries/{entry_id}")
    def remove_entry(set_id: str, entry_id: str, revision: int | None = None):
        with store.connection(write=True) as connection:
            record = get_set(connection, set_id)
            _check_revision(record, revision)
            _check_lock(record)
            removed = connection.execute(
                "UPDATE set_entries SET position = NULL WHERE set_id = ? AND id = ? AND position IS NOT NULL",
                (set_id, entry_id),
            ).rowcount
            if not removed:
                removed = connection.execute(
                    "DELETE FROM detached_occurrences WHERE entry_id = ? AND entry_id IN "
                    "(SELECT id FROM set_entries WHERE set_id = ?)", (entry_id, set_id),
                ).rowcount
            if not removed:
                raise HTTPException(404, "Set occurrence not found.")
            _touch_set(connection, record)
            return get_set(connection, set_id)

    @app.get("/api/tracks/{track_id}/cues")
    def read_cues(track_id: str):
        with store.connection() as connection:
            require_track(connection, track_id)
            return list_cues(connection, track_id)

    @app.post("/api/tracks/{track_id}/cues", status_code=201)
    def create_cue(track_id: str, request: CueRequest):
        with store.connection(write=True) as connection:
            track = require_track(connection, track_id)
            cues = list_cues(connection, track_id, persist_legacy_slots=True)
            return _write_cue(connection, track, {
                **request.model_dump(), "id": identifier(), "track_id": track_id, "created_at": now(),
            }, cues)

    @app.patch("/api/tracks/{track_id}/cues/{cue_id}")
    def update_cue(track_id: str, cue_id: str, patch: CuePatch):
        with store.connection(write=True) as connection:
            track = require_track(connection, track_id)
            cues = list_cues(connection, track_id, persist_legacy_slots=True)
            cue = _get_cue(cues, cue_id)
            changes = _changes(patch, nullable=("end_time", "slot"))
            if changes.get("slot") is None:
                changes.pop("slot", None)
            if "kind" in changes and changes["kind"] != "loop" and "end_time" not in changes:
                changes["end_time"] = None
            if "kind" in changes and changes["kind"] != "hot" and "slot" not in changes:
                changes["slot"] = None
            return _write_cue(connection, track, {**cue, **changes}, cues)

    @app.delete("/api/tracks/{track_id}/cues/{cue_id}", status_code=204)
    def delete_cue(track_id: str, cue_id: str):
        with store.connection(write=True) as connection:
            cues = list_cues(connection, track_id, persist_legacy_slots=True)
            _get_cue(cues, cue_id)
            connection.execute("DELETE FROM track_cues WHERE id = ?", (cue_id,))
        return Response(status_code=204)

    @app.get("/api/transition-variants")
    def read_variants(set_id: str | None = None, source_entry_id: str | None = None, target_entry_id: str | None = None):
        with store.connection() as connection:
            return list_variants(connection, set_id, source_entry_id, target_entry_id)

    @app.post("/api/transition-variants", status_code=201)
    def save_variant(request: VariantRequest):
        with store.connection(write=True) as connection:
            source, target = (require_track(connection, track_id)
                              for track_id in (request.source_id, request.target_id))
            record = _validate_context(connection, request)
            if source["id"] == target["id"] and (
                not request.source_entry_id or not request.target_entry_id
                or request.source_entry_id == request.target_entry_id
            ):
                raise HTTPException(422, "Select two tracks or two distinct occurrences of the same track.")
            if request.legacy_transition_id is not None:
                match = connection.execute(
                    "SELECT 1 FROM transitions WHERE id = ? AND source_id = ? AND target_id = ?",
                    (request.legacy_transition_id, source["id"], target["id"]),
                ).fetchone()
                if not match:
                    raise HTTPException(422, "The saved transition does not match the selected tracks.")
            _validate_proposal(request, source, target)
            creates_edge = bool(record and request.source_entry_id and request.target_entry_id and not _graph_edge(
                _graph(connection, record), request.source_entry_id, request.target_entry_id,
            ))
            if creates_edge:
                _check_lock(record)
            stamp = now()
            variant = {
                **request.model_dump(), "id": identifier(), "status": "draft", "created_at": stamp,
                "updated_at": stamp, "verification_updated_at": None,
                "name": _name(request.name) if request.name is not None else "Transition draft",
                "notes": request.notes.strip(),
            }
            connection.execute(
                """INSERT INTO transition_variants
                   (id, source_id, target_id, set_id, source_entry_id, target_entry_id, legacy_transition_id, data)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (variant["id"], source["id"], target["id"], request.set_id, request.source_entry_id,
                 request.target_entry_id, request.legacy_transition_id, json.dumps(variant)),
            )
            if creates_edge:
                _check_graph_cycle(_graph(connection, record))
                _touch_set(connection, record)
            return variant

    @app.patch("/api/transition-variants/{variant_id}")
    def update_variant(variant_id: str, patch: VariantPatch):
        changes = _changes(patch)
        if "notes" in changes:
            changes["notes"] = changes["notes"].strip()
        with store.connection(write=True) as connection:
            variant = _get_variant(connection, variant_id)
            if variant.get("automation_revision") and "status" in changes:
                raise HTTPException(409, "Rehearse the current automation revision to change verification.")
            stamp = now()
            if "status" in changes and changes["status"] != variant["status"]:
                changes["verification_updated_at"] = stamp
            variant.update(changes, updated_at=stamp)
            connection.execute("UPDATE transition_variants SET data = ? WHERE id = ?", (json.dumps(variant), variant_id))
            return variant

    @app.delete("/api/transition-variants/{variant_id}", status_code=204)
    def delete_variant(variant_id: str):
        with store.connection(write=True) as connection:
            variant = _get_variant(connection, variant_id)
            set_id = variant["set_id"]
            source, target = variant["source_entry_id"], variant["target_entry_id"]
            record = get_set(connection, set_id) if set_id and source and target else None
            edge = _graph_edge(_graph(connection, record), source, target) if record else None
            connection.execute("DELETE FROM transition_variants WHERE id = ?", (variant_id,))
            if edge and not _graph_edge(_graph(connection, record), source, target):
                _check_lock(record)
                _touch_set(connection, record)
        return Response(status_code=204)
