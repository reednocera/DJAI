"""Collection classifications, transactional edits and saved playlist filters."""

from collections import defaultdict
import json
import math
from typing import Annotated, Literal
from unicodedata import normalize

from fastapi import FastAPI, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .store import Store, identifier


DEFAULT_CATEGORIES = (
    ("house-less-lyrics", "House (Less Lyrics)"),
    ("house-beat-lyrics", "House Beat (Lyrics)"),
    ("standard-edm", "Standard EDM"),
    ("pop-house-remixes", "Pop House Remixes"),
    ("dance-pop", "Dance Pop"),
    ("party-anthems", "Party Anthems"),
    ("throwbacks", "Throwbacks"),
    ("hip-hop-rap", "Hip-Hop / Rap"),
    ("hip-hop-remixes", "Hip-Hop Remixes"),
    ("disco-groove", "Disco / Groove"),
    ("holiday", "Holiday"),
)


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


_DEFAULT_ROWS = ",\n".join(
    "(" + ", ".join((_sql_literal(key), _sql_literal(name), _sql_literal(name.casefold()), "1")) + ")"
    for key, name in DEFAULT_CATEGORIES
)

CLASSIFICATION_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS classification_categories (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL UNIQUE,
    is_default INTEGER NOT NULL CHECK (is_default IN (0, 1))
);
INSERT INTO classification_categories (id, name, name_key, is_default) VALUES
{_DEFAULT_ROWS}
ON CONFLICT(id) DO NOTHING;
CREATE TABLE IF NOT EXISTS track_classification (
    track_id TEXT PRIMARY KEY REFERENCES tracks(id) ON DELETE CASCADE,
    primary_id TEXT REFERENCES classification_categories(id),
    secondary_ids TEXT NOT NULL,
    locked INTEGER NOT NULL CHECK (locked IN (0, 1)),
    provenance TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0)
);
CREATE TABLE IF NOT EXISTS classification_playlists (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL UNIQUE,
    filters TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK (revision > 0)
);
CREATE TABLE IF NOT EXISTS classification_playlist_members (
    playlist_id TEXT NOT NULL REFERENCES classification_playlists(id) ON DELETE CASCADE,
    track_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    PRIMARY KEY (playlist_id, track_id)
);
CREATE INDEX IF NOT EXISTS classification_playlist_members_track ON classification_playlist_members(track_id);
"""

Reference = Annotated[str, Field(min_length=1, max_length=128)]
Name = Annotated[str, Field(min_length=1, max_length=120)]
Revision = Annotated[int, Field(ge=0, strict=True)]
Tempo = Annotated[float, Field(gt=0, le=1000, allow_inf_nan=False)]
Rating = Annotated[float, Field(ge=1, le=10, allow_inf_nan=False)]


class ClassificationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CategoryRequest(ClassificationRequest):
    name: Name


class TrackChange(ClassificationRequest):
    track_id: Reference
    primary: Reference | None
    secondary: Annotated[list[Reference], Field(max_length=100)]
    locked: bool | None = None
    revision: Revision | None = None


class BatchRequest(ClassificationRequest):
    changes: Annotated[list[TrackChange], Field(min_length=1, max_length=5000)]
    override_locked: bool = False


class PlaylistFilters(ClassificationRequest):
    classification_ids: Annotated[list[Reference], Field(max_length=100)] = Field(default_factory=list)
    classification_match: Literal["any", "all"] = "any"
    bpm_min: Tempo | None = None
    bpm_max: Tempo | None = None
    energy_min: Rating | None = None
    energy_max: Rating | None = None
    familiarity_min: Rating | None = None
    familiarity_max: Rating | None = None
    search: Annotated[str, Field(max_length=300)] | None = None

    @model_validator(mode="after")
    def bounds_and_categories(self):
        for field in ("bpm", "energy", "familiarity"):
            minimum = getattr(self, f"{field}_min")
            maximum = getattr(self, f"{field}_max")
            if minimum is not None and maximum is not None and minimum > maximum:
                raise ValueError(f"The {field} minimum must be at most its maximum.")
        if len(set(self.classification_ids)) != len(self.classification_ids):
            raise ValueError("Choose each classification once.")
        return self

    def active(self) -> bool:
        return bool(self.classification_ids or (self.search or "").strip() or any(
            limit is not None for limit in (
                self.bpm_min, self.bpm_max, self.energy_min, self.energy_max,
                self.familiarity_min, self.familiarity_max,
            )
        ))


class PlaylistRequest(ClassificationRequest):
    name: Name
    filters: PlaylistFilters = Field(default_factory=PlaylistFilters)
    manual_track_ids: Annotated[list[Reference], Field(max_length=5000)] = Field(default_factory=list)
    revision: Revision | None = None


def _name(value: str) -> str:
    name = normalize("NFC", value.strip())
    if not name:
        raise HTTPException(422, "Enter a name.")
    return name


def _categories(connection) -> list[dict]:
    return [
        {"id": key, "name": name, "default": bool(is_default)}
        for key, name, is_default in connection.execute(
            "SELECT id, name, is_default FROM classification_categories ORDER BY is_default DESC, rowid",
        )
    ]


def _category_ids(connection) -> set[str]:
    return {key for (key,) in connection.execute("SELECT id FROM classification_categories")}


def _track_classifications(connection) -> dict:
    return {
        key: {"primary": primary, "secondary": json.loads(secondary) if secondary is not None else [],
              "locked": bool(locked), "provenance": provenance or "unknown", "revision": revision or 0}
        for key, primary, secondary, locked, provenance, revision in connection.execute(
            """SELECT tracks.id, edits.primary_id, edits.secondary_ids, edits.locked, edits.provenance, edits.revision
               FROM tracks LEFT JOIN track_classification AS edits ON edits.track_id = tracks.id ORDER BY tracks.rowid""",
        )
    }


def _classifications_plan(connection, request: BatchRequest) -> list[dict]:
    current = _track_classifications(connection)
    categories = _category_ids(connection)
    ids = {change.track_id for change in request.changes}
    if len(ids) != len(request.changes):
        raise HTTPException(422, "Include each track once in a batch.")
    if not ids <= current.keys():
        raise HTTPException(404, "A selected track is no longer in the library.")

    plan = []
    for change in request.changes:
        before = current[change.track_id]
        secondary = set(change.secondary)
        if len(secondary) != len(change.secondary) or change.primary in secondary:
            raise HTTPException(422, "Choose each classification once per track.")
        selected = secondary | ({change.primary} if change.primary is not None else set())
        if not selected <= categories:
            raise HTTPException(422, "A selected classification does not exist.")
        if change.revision is not None and change.revision != before["revision"]:
            raise HTTPException(409, f"Classification changed for track {change.track_id}. Refresh and retry.")
        locked = before["locked"] if change.locked is None else change.locked
        fields = {"primary": change.primary, "secondary": change.secondary, "locked": locked}
        after = before
        if any(before[field] != value for field, value in fields.items()):
            if before["locked"] and not request.override_locked:
                raise HTTPException(409, f"Classification is locked for track {change.track_id}. Unlock it explicitly.")
            membership_changed = before["primary"] != change.primary or before["secondary"] != change.secondary
            provenance = "manual" if membership_changed else before["provenance"]
            after = {**fields, "provenance": provenance, "revision": before["revision"] + 1}
        plan.append({"track_id": change.track_id, "before": before, "after": after})
    return plan


def _match_ranges(rules: PlaylistFilters, track: dict) -> bool:
    for field in ("bpm", "energy", "familiarity"):
        minimum, maximum = getattr(rules, f"{field}_min"), getattr(rules, f"{field}_max")
        if minimum is None and maximum is None:
            continue
        value = track.get(field)
        if type(value) not in (int, float) or not math.isfinite(value):
            return False
        if (minimum is not None and value < minimum) or (maximum is not None and value > maximum):
            return False
    return True


def _playlist_result(playlist: dict, states: dict, metadata: dict) -> dict:
    rules = PlaylistFilters.model_validate(playlist["filters"])
    matches = dict.fromkeys(playlist["manual_track_ids"])
    if rules.active():
        requested = set(rules.classification_ids)
        words = (rules.search or "").casefold().split()
        for track_id, state in states.items():
            assigned = {*state["secondary"], state["primary"]}
            class_match = requested <= assigned if rules.classification_match == "all" else requested & assigned
            if requested and not class_match:
                continue
            track = metadata.get(track_id, {})
            text = " ".join(str(track.get(field) or "") for field in ("title", "artist", "version", "genre"))
            if all(word in text.casefold() for word in words) and _match_ranges(rules, track):
                matches[track_id] = None
    return {**playlist, "track_ids": list(matches)}


def _playlist_metadata(connection, playlists):
    if not any(PlaylistFilters.model_validate(playlist["filters"]).active() for playlist in playlists):
        return {}
    return {track_id: json.loads(data) for track_id, data in connection.execute("SELECT id, data FROM tracks")}


def _playlists(connection, states: dict) -> list[dict]:
    members = defaultdict(list)
    for playlist_id, track_id in connection.execute(
        "SELECT playlist_id, track_id FROM classification_playlist_members ORDER BY rowid",
    ):
        members[playlist_id].append(track_id)
    records = [
        {"id": key, "name": name, "filters": json.loads(filters), "manual_track_ids": members[key], "revision": revision}
        for key, name, filters, revision in connection.execute(
            "SELECT id, name, filters, revision FROM classification_playlists ORDER BY rowid",
        )
    ]
    metadata = _playlist_metadata(connection, records)
    return [_playlist_result(record, states, metadata) for record in records]


def _playlist_input(connection, request: PlaylistRequest, states: dict) -> dict:
    track_ids = set(request.manual_track_ids)
    if len(track_ids) != len(request.manual_track_ids):
        raise HTTPException(422, "Add each manual member once.")
    if not track_ids <= states.keys():
        raise HTTPException(404, "A selected track is no longer in the library.")
    if not set(request.filters.classification_ids) <= _category_ids(connection):
        raise HTTPException(422, "A selected classification does not exist.")
    return {"name": _name(request.name), "filters": request.filters.model_dump(exclude_defaults=True),
            "manual_track_ids": request.manual_track_ids}


def _check_name_available(connection, table: Literal["classification_categories", "classification_playlists"],
                          name: str, current: str = "") -> None:
    if connection.execute(f"SELECT 1 FROM {table} WHERE name_key = ? AND id <> ?", (name.casefold(), current)).fetchone():
        raise HTTPException(409, "A name like this already exists.")


def _playlist_revision(connection, playlist_id: str, expected: int | None) -> int:
    row = connection.execute("SELECT revision FROM classification_playlists WHERE id = ?", (playlist_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Playlist not found.")
    if expected is not None and expected != row[0]:
        raise HTTPException(409, "Playlist changed. Refresh and retry.")
    return row[0]


def _save_playlist(connection, request: PlaylistRequest, playlist_id: str | None = None) -> dict:
    states = _track_classifications(connection)
    record = _playlist_input(connection, request, states)
    revision = _playlist_revision(connection, playlist_id, request.revision) + 1 if playlist_id is not None else 1
    key = playlist_id or identifier()
    name = record["name"]
    _check_name_available(connection, "classification_playlists", name, key)
    connection.execute(
        """INSERT INTO classification_playlists (id, name, name_key, filters, revision) VALUES (?, ?, ?, ?, ?)
           ON CONFLICT(id) DO UPDATE SET name=excluded.name, name_key=excluded.name_key,
               filters=excluded.filters, revision=excluded.revision""",
        (key, name, name.casefold(), json.dumps(record["filters"]), revision),
    )
    connection.execute("DELETE FROM classification_playlist_members WHERE playlist_id = ?", (key,))
    connection.executemany(
        "INSERT INTO classification_playlist_members (playlist_id, track_id) VALUES (?, ?)",
        ((key, track_id) for track_id in record["manual_track_ids"]),
    )
    return _playlist_result({"id": key, "revision": revision, **record}, states,
                            _playlist_metadata(connection, [record]))


def register_classification(app: FastAPI, store: Store) -> None:
    @app.get("/api/classifications")
    def classifications():
        with store.connection() as connection:
            states = _track_classifications(connection)
            return {"categories": _categories(connection), "tracks": states, "playlists": _playlists(connection, states)}

    @app.post("/api/classifications/tracks/preview")
    def preview_classifications(request: BatchRequest):
        with store.connection() as connection:
            changes = [edit for edit in _classifications_plan(connection, request) if edit["before"] != edit["after"]]
            return {"affected": len(changes), "changes": changes}

    @app.put("/api/classifications/tracks")
    def update_classifications(request: BatchRequest):
        with store.connection(write=True) as connection:
            plan = _classifications_plan(connection, request)
            connection.executemany(
                """INSERT INTO track_classification (track_id, primary_id, secondary_ids, locked, provenance, revision)
                   VALUES (?, ?, ?, ?, ?, ?) ON CONFLICT(track_id) DO UPDATE SET primary_id=excluded.primary_id,
                   secondary_ids=excluded.secondary_ids, locked=excluded.locked, provenance=excluded.provenance,
                   revision=excluded.revision""",
                ((edit["track_id"], state["primary"], json.dumps(state["secondary"]), state["locked"],
                  state["provenance"], state["revision"]) for edit in plan if (state := edit["after"]) != edit["before"]),
            )
            return {"tracks": {edit["track_id"]: edit["after"] for edit in plan}}

    @app.post("/api/classifications/categories", status_code=201)
    def add_category(request: CategoryRequest):
        with store.connection(write=True) as connection:
            name = _name(request.name)
            _check_name_available(connection, "classification_categories", name)
            key = identifier()
            connection.execute(
                "INSERT INTO classification_categories (id, name, name_key, is_default) VALUES (?, ?, ?, 0)",
                (key, name, name.casefold()),
            )
            return {"id": key, "name": name, "default": False}

    @app.patch("/api/classifications/categories/{category_id}")
    def rename_category(category_id: str, request: CategoryRequest):
        with store.connection(write=True) as connection:
            category = connection.execute("SELECT is_default FROM classification_categories WHERE id = ?", (category_id,)).fetchone()
            if category is None:
                raise HTTPException(404, "Classification not found.")
            if category[0]:
                raise HTTPException(409, "Default classifications keep their original names.")
            name = _name(request.name)
            _check_name_available(connection, "classification_categories", name, category_id)
            connection.execute("UPDATE classification_categories SET name = ?, name_key = ? WHERE id = ?",
                               (name, name.casefold(), category_id))
            return {"id": category_id, "name": name, "default": False}

    @app.post("/api/classifications/playlists/preview")
    def preview_playlist(request: PlaylistRequest):
        with store.connection() as connection:
            states = _track_classifications(connection)
            record = _playlist_input(connection, request, states)
            return _playlist_result(record, states, _playlist_metadata(connection, [record]))

    @app.post("/api/classifications/playlists", status_code=201)
    def create_playlist(request: PlaylistRequest):
        with store.connection(write=True) as connection:
            return _save_playlist(connection, request)

    @app.put("/api/classifications/playlists/{playlist_id}")
    def update_playlist(playlist_id: str, request: PlaylistRequest):
        with store.connection(write=True) as connection:
            return _save_playlist(connection, request, playlist_id)

    @app.delete("/api/classifications/playlists/{playlist_id}", status_code=204)
    def delete_playlist(playlist_id: str, revision: Annotated[int | None, Field(ge=0)] = None):
        with store.connection(write=True) as connection:
            _playlist_revision(connection, playlist_id, revision)
            connection.execute("DELETE FROM classification_playlists WHERE id = ?", (playlist_id,))
        return Response(status_code=204)
