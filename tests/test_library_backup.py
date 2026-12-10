from importlib.util import spec_from_file_location, module_from_spec
from pathlib import Path
import sqlite3

spec = spec_from_file_location('backup_library_script', Path(__file__).parents[1] / 'scripts' / 'backup-library.py')
module = module_from_spec(spec)
spec.loader.exec_module(module)


def test_backup_preserves_existing_database_and_custom_data(tmp_path):
    db = tmp_path / 'djai.sqlite3'
    with sqlite3.connect(db) as connection:
        connection.execute('CREATE TABLE custom_user_data (note TEXT)')
        connection.execute('INSERT INTO custom_user_data VALUES (?)', ('keep this set',))
    first = module.backup_library(tmp_path)
    second = module.backup_library(tmp_path)
    assert first != second
    for path in (db, first, second):
        with sqlite3.connect(path) as connection:
            assert connection.execute('SELECT note FROM custom_user_data').fetchone()[0] == 'keep this set'
    assert module.backup_library(tmp_path / 'missing') is None


def test_first_schema_upgrade_can_snapshot_without_filesystem_hardlinks(tmp_path, monkeypatch):
    import errno
    from backend.store import Store
    db = tmp_path / 'djai.sqlite3'
    with sqlite3.connect(db) as connection:
        connection.execute('CREATE TABLE tracks (id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL, data TEXT NOT NULL)')
        connection.execute('INSERT INTO tracks VALUES (?, ?, ?)', ('old-id', 'old-fingerprint', '{"title":"my library"}'))

    def unsupported(*args, **kwargs):
        raise OSError(errno.ENOTSUP, 'no hard links on this volume')

    monkeypatch.setattr(Path, 'hardlink_to', unsupported)
    with Store(tmp_path).connection() as connection:
        assert connection.execute('SELECT id FROM tracks').fetchone()[0] == 'old-id'
    backups = list(tmp_path.glob('djai.pre-library-queue-*.sqlite3'))
    assert len(backups) == 1
    with sqlite3.connect(backups[0]) as connection:
        assert connection.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert connection.execute('SELECT id FROM tracks').fetchone()[0] == 'old-id'
        assert connection.execute("SELECT count(*) FROM sqlite_master WHERE name='library_jobs'").fetchone()[0] == 0
