"""Create a separate DJAI test library with verified copies of managed audio."""

import argparse
from contextlib import closing
from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
import sqlite3
from tempfile import TemporaryDirectory


def _sha256(path):
    with path.open("rb") as audio:
        return file_digest(audio, "sha256").hexdigest()


def _signature(path):
    info = path.stat()
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def _copy_audio(source, target):
    if not source.is_dir():
        return
    for entry in source.rglob("*"):
        if entry.is_symlink() or not (entry.is_file() or entry.is_dir()):
            raise ValueError("The managed audio directory contains a link or special file.")
        relative = entry.relative_to(source)
        output = target / relative
        if entry.is_dir():
            output.mkdir(parents=True, exist_ok=True)
        else:
            output.parent.mkdir(parents=True, exist_ok=True)
            before = _signature(entry)
            shutil.copyfile(entry, output)
            if _sha256(entry) != _sha256(output) or _signature(entry) != before:
                raise ValueError("Managed audio changed during the clone. Stop writers and retry.")


def _remap_managed(snapshot, source_audio, prepared_audio, destination_audio):
    if not snapshot.execute("SELECT 1 FROM sqlite_schema WHERE name = 'media_sources'").fetchone():
        return 0
    count = 0
    for track_id, saved, fingerprint in snapshot.execute(
        "SELECT track_id, path, fingerprint FROM media_sources WHERE managed = 1"
    ).fetchall():
        path = Path(saved).resolve(strict=True)
        if not path.is_relative_to(source_audio):
            raise ValueError("A managed recording points outside the managed audio directory.")
        relative = path.relative_to(source_audio)
        candidate = prepared_audio / relative
        if _sha256(candidate) != fingerprint:
            raise ValueError("A managed recording does not match its stored fingerprint.")
        snapshot.execute(
            "UPDATE media_sources SET path = ?, signature = ? WHERE track_id = ?",
            (str(destination_audio / relative), json.dumps(_signature(candidate)), track_id),
        )
        count += 1
    return count


def clone_library(source, destination):
    source = source.resolve(strict=True)
    destination = destination.parent.resolve(strict=True) / destination.name
    if destination.exists() or destination.is_symlink() or destination.is_relative_to(source):
        raise ValueError("Choose a new destination outside the source library.")
    database = source / "djai.sqlite3"
    if not database.is_file():
        raise ValueError("The source directory has no DJAI SQLite database.")
    source_audio = source / "audio-sources"
    if source_audio.is_symlink():
        raise ValueError("The managed audio directory is a symbolic link.")

    with TemporaryDirectory(prefix=".djai-clone-", dir=destination.parent) as staging:
        prepared = Path(staging) / "library"
        prepared.mkdir(mode=0o700)
        prepared_audio = prepared / "audio-sources"
        _copy_audio(source_audio, prepared_audio)
        source_uri = database.as_uri() + "?mode=ro"
        with closing(sqlite3.connect(source_uri, uri=True)) as original:
            db_copy = prepared / database.name
            with closing(sqlite3.connect(db_copy)) as snapshot, snapshot:
                original.backup(snapshot)
                managed = _remap_managed(snapshot, source_audio, prepared_audio, destination / "audio-sources")
                if snapshot.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                    raise ValueError("The cloned SQLite database failed its integrity check.")
                if snapshot.execute("PRAGMA foreign_key_check").fetchone():
                    raise ValueError("The cloned SQLite database contains an invalid reference.")
            db_copy.chmod(0o600)
        # Publish only a complete clone. An existing directory is never reused.
        destination.mkdir(mode=0o700)
        try:
            prepared.rename(destination)
        except BaseException:
            destination.rmdir()
            raise
    return managed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    inputs = parser.parse_args()
    print(f"Verified test library with {clone_library(inputs.source, inputs.destination)} managed recordings.")
