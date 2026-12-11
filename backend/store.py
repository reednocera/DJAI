"""SQLite storage for imported track analysis and transition decisions."""

from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock
import json
import errno
import sqlite3
from uuid import uuid4

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracks (
    id TEXT PRIMARY KEY,
    fingerprint TEXT UNIQUE NOT NULL,
    data TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS transitions (
    id TEXT PRIMARY KEY,
    source_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    target_id TEXT NOT NULL REFERENCES tracks(id) ON DELETE CASCADE,
    data TEXT NOT NULL,
    UNIQUE (source_id, target_id)
);
CREATE INDEX IF NOT EXISTS transitions_target ON transitions(target_id);
CREATE TABLE IF NOT EXISTS library_jobs (
    id TEXT PRIMARY KEY,
    batch_id TEXT NOT NULL,
    status TEXT NOT NULL,
    created_at TEXT NOT NULL,
    data TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS library_jobs_status ON library_jobs(status);
CREATE INDEX IF NOT EXISTS library_jobs_batch ON library_jobs(batch_id);
CREATE TABLE IF NOT EXISTS library_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS library_cache (
    fingerprint TEXT NOT NULL,
    model TEXT NOT NULL,
    identity TEXT NOT NULL,
    data TEXT NOT NULL,
    PRIMARY KEY (fingerprint, model, identity)
);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def identifier() -> str:
    return uuid4().hex


class Store:
    def __init__(self, directory: Path):
        self.directory = directory
        self.path = directory / "djai.sqlite3"
        self._schema_lock = Lock()
        self._initialized = False

    def _initialize(self, connection):
        with self._schema_lock:
            if self._initialized:
                return
            tables = set(connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'"))
            if ("tracks",) in tables and ("library_jobs",) not in tables:
                self._backup_legacy(connection)
            if ("tracks",) in tables and (("named_sets",) not in tables or ("media_sources",) not in tables):
                self._backup_legacy(connection, "djai.before-preparation-v1.sqlite3")
            elif ("tracks",) in tables and ("library_jobs",) in tables and not {
                ("occurrence_edges",), ("automation_revisions",), ("track_classification",),
            } <= tables:
                self._backup_legacy(connection, "djai.before-automation-v1.sqlite3")
            from .automation_service import AUTOMATION_SCHEMA
            from .classification import CLASSIFICATION_SCHEMA
            from .media import MEDIA_SCHEMA
            from .preparation import PREPARATION_SCHEMA
            from .route_presets import ROUTE_PRESETS_SCHEMA
            connection.executescript(
                f"BEGIN IMMEDIATE;\n{SCHEMA}\n{MEDIA_SCHEMA}\n{PREPARATION_SCHEMA}\n"
                f"{AUTOMATION_SCHEMA}\n{CLASSIFICATION_SCHEMA}\n{ROUTE_PRESETS_SCHEMA}\nCOMMIT;"
            )
            self._initialized = True

    def _backup_legacy(self, connection, name="djai.pre-library-queue.sqlite3"):
        backup = self.directory / name
        if backup.exists():
            return
        with TemporaryDirectory(prefix=".library-backup-", dir=self.directory) as directory:
            pending = Path(directory) / backup.name
            with closing(sqlite3.connect(pending)) as destination:
                connection.backup(destination)
            pending.chmod(0o600)
            try:
                backup.hardlink_to(pending)
            except FileExistsError:
                pass
            except OSError as error:
                if error.errno not in {errno.EPERM, errno.ENOTSUP, errno.EXDEV}:
                    raise
                # Removable filesystems may not support links. Publish a unique,
                # complete snapshot atomically without replacing any prior backup.
                fallback = self.directory / f"{backup.stem}-{uuid4().hex}.sqlite3"
                pending.replace(fallback)

    @contextmanager
    def connection(self, *, write: bool = False):
        self.directory.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=15)
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            self._initialize(connection)
            connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield connection
            connection.commit()
        except BaseException:
            connection.rollback()
            raise
        finally:
            connection.close()


def fetch_one(connection, statement: str, arguments=()) -> dict | None:
    row = connection.execute(statement, arguments).fetchone()
    return json.loads(row[0]) if row else None


def fetch_all(connection, statement: str, arguments=()) -> list[dict]:
    return [json.loads(row[0]) for row in connection.execute(statement, arguments)]


def insert_track(connection, fingerprint: str, data: dict) -> dict:
    connection.execute(
        "INSERT OR IGNORE INTO tracks (id, fingerprint, data) VALUES (?, ?, ?)",
        (data["id"], fingerprint, json.dumps(data)),
    )
    return fetch_one(connection, "SELECT data FROM tracks WHERE fingerprint = ?", (fingerprint,))
