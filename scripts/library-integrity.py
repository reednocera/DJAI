"""Capture a private semantic manifest and compare existing records after an upgrade."""

import argparse
from contextlib import closing
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import sqlite3


def read_database(database):
    return sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def normalize(value):
    if isinstance(value, bytes):
        return {"blob_sha256": sha256(value).hexdigest()}
    if isinstance(value, str) and value.lstrip().startswith(("{", "[")):
        try:
            return json.loads(value)
        except ValueError:
            pass
    return value


def media_manifest(connection, tables, database):
    if "tracks" not in tables:
        return {}
    sources = {}
    if "media_sources" in tables:
        sources = {
            row["track_id"]: dict(row)
            for row in connection.execute("SELECT * FROM media_sources")
        }
    recordings = {}
    for row in connection.execute("SELECT * FROM tracks"):
        track = json.loads(row["data"])
        source = sources.get(row["id"], {})
        linked = source.get("path") or track.get("source_path")
        path = Path(linked).expanduser() if linked else None
        if path is not None and not path.is_absolute():
            path = database.parent / path
        recording = {
            "reference": linked,
            "fingerprint": row["fingerprint"],
            "managed": bool(source.get("managed")),
            "availability": "unlinked" if path is None else "unavailable",
        }
        if path is not None:
            try:
                if path.is_file():
                    before = path.stat()
                    with path.open("rb") as audio:
                        digest = file_digest(audio, "sha256").hexdigest()
                    after = path.stat()
                    if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
                        raise OSError("Recording changed during hashing")
                    recording.update(availability="available", size=after.st_size, sha256=digest)
            except OSError:
                pass
        recordings[row["id"]] = recording
    return recordings


def manifest(database):
    with closing(read_database(database)) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("BEGIN")
        if [row[0] for row in connection.execute("PRAGMA integrity_check")] != ["ok"]:
            raise ValueError("SQLite integrity check failed")
        tables = {
            row[0]: row[1]
            for row in connection.execute(
                "SELECT name, sql FROM sqlite_schema WHERE type='table' AND name NOT LIKE 'sqlite_%'"
            )
        }
        records = {}
        for table in sorted(tables):
            name = '"' + table.replace('"', '""') + '"'
            columns = [row[1] for row in connection.execute(f"PRAGMA table_info({name})") if row[5]]
            rows = connection.execute(f"SELECT * FROM {name}")
            if columns:
                records[table] = {
                    canonical([normalize(row[column]) for column in columns]):
                        {key: normalize(row[key]) for key in row.keys()}
                    for row in rows
                }
            else:
                records[table] = sorted(
                    ({key: normalize(row[key]) for key in row.keys()} for row in rows), key=canonical
                )
        return {"tables": records, "recordings": media_manifest(connection, tables, database)}


def compare(before, after):
    differences = {}
    for table, originals in before["tables"].items():
        current = after["tables"].get(table)
        if current is None:
            differences[table] = {"missing_table": True, "prior_rows": len(originals)}
        elif isinstance(originals, dict) and isinstance(current, dict):
            missing = originals.keys() - current.keys()
            changed = sum(
                any(current[key].get(field) != value for field, value in originals[key].items())
                for key in originals.keys() & current.keys()
            )
            if missing or changed:
                differences[table] = {"missing": len(missing), "changed": changed}
        elif originals != current:
            differences[table] = {"unkeyed_table_changed": True}
    media_changed = sum(after["recordings"].get(key) != value for key, value in before["recordings"].items())
    return differences, media_changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="mode", required=True)
    capture = subparsers.add_parser("capture")
    capture.add_argument("database", type=Path)
    capture.add_argument("output", type=Path)
    check = subparsers.add_parser("compare")
    check.add_argument("baseline", type=Path)
    check.add_argument("current", type=Path)
    args = parser.parse_args()
    if args.mode == "capture":
        result = manifest(args.database)
        with open(args.output, "x", opener=lambda path, flags: os.open(path, flags, 0o600)) as output:
            json.dump(result, output, indent=2, ensure_ascii=False)
        print(json.dumps({
            "tables": {key: len(value) for key, value in result["tables"].items()},
            "audio": {status: sum(row["availability"] == status for row in result["recordings"].values())
                      for status in ("available", "unlinked", "unavailable")},
        }))
        return 0
    differences, media_changed = compare(json.loads(args.baseline.read_text()), json.loads(args.current.read_text()))
    print(json.dumps({"existing_table_differences": differences, "original_audio_differences": media_changed}))
    return int(bool(differences or media_changed))


if __name__ == "__main__":
    raise SystemExit(main())
