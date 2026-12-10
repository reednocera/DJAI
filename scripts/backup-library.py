"""Create a consistent, non-destructive snapshot of an existing DJAI library."""
from argparse import ArgumentParser
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import os


def backup_library(directory: Path) -> Path | None:
    source = directory / 'djai.sqlite3'
    if not source.is_file():
        return None
    target_dir = directory / 'backups'
    target_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S.%fZ')
    target = target_dir / f'djai-before-upgrade-{stamp}.sqlite3'
    with sqlite3.connect(source.as_uri() + '?mode=ro', uri=True) as original:
        with sqlite3.connect(target) as snapshot:
            original.backup(snapshot)
            if snapshot.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise RuntimeError('Backup integrity check failed; source database is unchanged.')
    return target


if __name__ == '__main__':
    parser = ArgumentParser()
    parser.add_argument('--data-dir', type=Path, default=Path(os.environ.get('DJAI_DATA_DIR') or Path.home() / 'Library' / 'Application Support' / 'DJAI'))
    args = parser.parse_args()
    path = backup_library(args.data_dir.expanduser().resolve())
    print(f'Library backup saved: {path}' if path else 'No existing library at this location; nothing changed.')
