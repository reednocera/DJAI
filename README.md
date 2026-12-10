# DJ AI

A local DJ preparation workbench with linked audio playback, section-colored waveforms, intentional transition discovery, named sets, two-deck rehearsal and a branching transition graph. See [the preparation workspace guide](docs/preparation-workspace.md).

## Local library analysis and manual sets

The upgrade adds a persistent folder-analysis queue, separate SongFormer song-form and EDMFormer DJ-arrangement timelines, saved section corrections, benchmark export, and manual connections between any two tracks. Start with 20 songs before indexing your full library. See [local model setup](docs/local-models.md), [first benchmark](docs/local-benchmark.md), and [preserving an existing library](docs/upgrading.md). Existing Mac app data continues in Application Support.

## Mac app

A native macOS desktop launcher and `.app` packaging are available. See [Mac build and installation](docs/macos.md). The app bundle must be built on a Mac; no macOS binary was produced in the Linux workspace.

## Run

Requires Python 3.12+ and FFmpeg on PATH. No API key or external model service is required.

```bash
cd /workspace/DJAI
./scripts/setup.sh
./scripts/start.sh
```

The server listens on port 3000 (override with `PORT`). Use the cloud environment's supported preview connection when configured. API documentation is available at `/docs`.

For another local checkout, create a virtual environment, install `requirements.txt`, then run `python -m uvicorn backend.main:app --host 127.0.0.1 --port 3000`.

## Workflow

1. Import local MP3, WAV, AIFF or FLAC files, or explicitly load the sample metadata library to explore the interface.
2. Select a track and review its estimated musical properties; correct them when needed.
3. Set performance BPM and semitone shift. Pitch-class transposition is deterministic; for example, D♭ major +1 becomes D major.
4. Review outgoing recommendations, their score breakdown and transition recipe. Approve useful connections or reject suggestions.
5. Explore branches in the transition graph. Revisit approvals flagged after performance settings change.

Audio-derived estimates and suggested phrase timings require listening and manual checking. The sample library contains illustrative metadata, not analyzed commercial recordings.

## Scope and limitations

Audio analysis and transition selection use deterministic music rules, stored cues and optional local structure models. An optional local Ollama assistant translates requests into visible, validated control drafts; it does not supply audio measurements. BPM/key and structure estimates require listening and correction. The product accuracy targets in [the brief](docs/product-criteria.md) have not been benchmarked.

Single-track playback and bounded rehearsal previews are implemented. Rehearsals hold one tempo per deck rather than rendering a continuous tempo ramp. Vocal/stem clash detection, learned personalization, verified beatgrid export, controller emulation and direct USB export remain outside this update. Rekordbox 7 XML export has preflight, test packages and a user-reported import gate; the actual importer remains unverified in the Linux workspace.

Mac data persists in Application Support; the web development default is `.data/`. Set `DJAI_DATA_DIR` for a custom location. New direct uploads retain managed audio, and folder imports reference originals. Older tracks can be relinked by exact file fingerprint. Imports are limited to 100 MB and 15 minutes per track. This remains a personal local application, not a publicly hosted multi-user service.

## Validate

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

Tests use temporary databases and generated audio. They validate import, music theory, scoring, and stored transition behavior without requiring personal music files.
