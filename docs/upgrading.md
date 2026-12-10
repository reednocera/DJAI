# Upgrade an existing DJAI library

The app continues to use `~/Library/Application Support/DJAI/djai.sqlite3`. Installing a new build does not require importing the old library again. Existing tracks, manual metadata, performance settings, transition decisions, and graph connections stay in that database.

Quit DJAI before upgrading. The Mac build script creates a timestamped SQLite backup in the library's `backups` directory before building. The new queue schema is additive; it does not replace the tracks or transitions tables. If you deliberately use `DJAI_DATA_DIR`, back up that custom directory using `python3.12 scripts/backup-library.py --data-dir "YOUR_ACTUAL_DATA_DIRECTORY"` before running a new build. Do not substitute an empty database or delete Application Support.

The preparation update adds tables for media, named sets, cues and rehearsal alternatives. On first opening an older database, DJAI takes a SQLite snapshot before adding these tables. The existing model configuration remains in Application Support.

Folder analysis references your original recordings. New direct uploads keep a managed copy for playback. Earlier uploads may have only analysis. Choose **Relink** and select their original file or folder to reconnect matching bytes while keeping the track ID, edits and connections. For section analysis on previously imported tracks, enqueue their folder from Folder analysis.

The new model output is stored alongside the basic waveform/energy analysis. Reanalysis does not replace manually edited title, artist, version, genre, BPM, key, performance BPM or key shift. Section feedback is also separate from original model output and remains available for comparison.

Manual connections can be added between any two imported tracks through Connect tracks. The transition method may be selected explicitly and performance notes saved. Previewing a connection does not save it. Saving an existing pair updates that pair while retaining its identity; inspect the existing notes before replacing them.

For recovery, quit DJAI and preserve a copy of the current database before restoring a chosen backup into `djai.sqlite3`. Backups are never automatically restored or removed by the upgrade scripts.
