"""Import and export editable collection metadata by stable recording ID."""

import csv
from hashlib import sha256
from io import StringIO
import json
from typing import Annotated

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from .preparation import Reference
from .store import Store

FIELDS = ("track_id", "title", "artist", "version", "genre")
MAX_ROWS = 5000
MAX_BYTES = 2 * 1024 * 1024


class CsvSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    track_ids: Annotated[list[Reference], Field(min_length=1, max_length=MAX_ROWS)]


def _protect(value):
    if value.startswith(("'", "\t", "\r", "\n")) or value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def _unprotect(value):
    return value[1:] if value.startswith("'") and _protect(value[1:]) != value[1:] else value


def _tracks(connection):
    return {key: json.loads(data) for key, data in connection.execute("SELECT id, data FROM tracks")}


def _parse(raw):
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "Choose a metadata CSV of up to 2 MB.")
    try:
        rows = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        if tuple(next(rows, [])) != FIELDS:
            raise HTTPException(422, "Use the columns and stable Track IDs from a DJAI metadata export.")
        parsed = {}
        for index, row in enumerate(rows, start=2):
            if index > MAX_ROWS + 1 or len(row) != len(FIELDS):
                raise HTTPException(422, f"Row {index} exceeds the entry limit or has the wrong number of columns.")
            track_id, *fields = map(_unprotect, row)
            if not track_id or track_id in parsed:
                raise HTTPException(422, f"Supply a distinct exported Track ID for row {index}.")
            clean = [field.strip() for field in fields]
            if not clean[0] or any(len(field) > 250 or "\x00" in field for field in clean):
                raise HTTPException(422, f"Row {index} needs a title and text fields of up to 250 characters.")
            parsed[track_id] = dict(zip(FIELDS[1:], clean, strict=True))
        if not parsed:
            raise HTTPException(422, "Add at least one recording row to the metadata CSV.")
        return parsed
    except (UnicodeDecodeError, csv.Error) as exc:
        raise HTTPException(422, "Save the metadata file as a valid UTF-8 CSV.") from exc


def _plan(connection, rows):
    tracks = _tracks(connection)
    if not rows.keys() <= tracks.keys():
        raise HTTPException(422, "At least one Track ID is absent from the current collection.")
    context = []
    changes = []
    for track_id, fields in rows.items():
        track = tracks[track_id]
        before = {key: track.get(key) or "" for key in FIELDS[1:]}
        context.append((track_id, before, fields))
        if fields != before:
            changes.append((track_id, track, fields))
    revision = sha256(json.dumps(context, sort_keys=True).encode()).hexdigest()
    return revision, changes


def register_metadata_csv(app: FastAPI, store: Store) -> None:
    @app.post("/api/library/metadata/export", response_class=Response)
    def export_metadata(selection: CsvSelection):
        with store.connection() as connection:
            tracks = _tracks(connection)
        if len(set(selection.track_ids)) != len(selection.track_ids) or any(
            key not in tracks for key in selection.track_ids
        ):
            raise HTTPException(422, "Choose distinct recordings from the current collection.")
        output = StringIO(newline="")
        writer = csv.writer(output, quoting=csv.QUOTE_ALL)
        writer.writerow(FIELDS)
        for key in selection.track_ids:
            writer.writerow([_protect(key), *(_protect(str(tracks[key].get(field) or "")) for field in FIELDS[1:])])
        return Response(output.getvalue().encode("utf-8-sig"), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="DJAI-collection.csv"',
                                 "Cache-Control": "private, no-store"})

    @app.post("/api/library/metadata/preview")
    def preview_metadata(file: Annotated[UploadFile, File()]):
        rows = _parse(file.file.read(MAX_BYTES + 1))
        with store.connection() as connection:
            revision, changes = _plan(connection, rows)
        return {"revision": revision, "affected": len(changes)}

    @app.post("/api/library/metadata/apply")
    def apply_metadata(file: Annotated[UploadFile, File()], revision: Annotated[str, Form(max_length=64)]):
        rows = _parse(file.file.read(MAX_BYTES + 1))
        with store.connection(write=True) as connection:
            current, changes = _plan(connection, rows)
            if revision != current:
                raise HTTPException(409, "Collection metadata changed. Preview the CSV again before applying.")
            for track_id, track, fields in changes:
                connection.execute("UPDATE tracks SET data = ? WHERE id = ?", (json.dumps({**track, **fields}), track_id))
        return {"affected": len(changes)}
