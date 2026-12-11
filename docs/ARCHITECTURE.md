# DJAI architecture

FastAPI serves the local API and ES-module frontend. `desktop/runtime.py` starts the same app through its authenticated loopback listener and opens a pywebview window. The browser workspace can be exercised on Linux independently of native macOS packaging.

- `backend/store.py` owns SQLite initialization and transactions. `backend/preparation.py` owns named sets, occurrences, cues and transition variants. Legacy library-wide transitions are separate.
- `backend/media.py` owns fingerprinted source references, managed copies, secure streaming and waveform caches. `backend/library.py` and `backend/model_engine.py` own the background queue and local model adapters.
- `backend/rehearsal.py` owns the existing bounded FFmpeg audition job lifecycle. The automation evaluator renders a mixed WAV from exact source references and caches by fingerprints and recipe.
- `backend/intent.py`, `backend/recommend.py` and `backend/theory.py` supply structured request interpretation, musical ranking and deterministic theory calculations.
- `frontend/app.js` coordinates the workspace and selection. `frontend/player.js` owns persistent playback. Preparation, export and automation have their own frontend modules.
- `backend/rekordbox.py` builds ordered XML and companion notes. Production export remains subject to explicit importer compatibility validation.
