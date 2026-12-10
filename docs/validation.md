# Phase 1 validation

## Preparation workspace, December 10, 2026

All 100 Python tests passed on Linux. The desktop launcher smoke test also opened its authenticated local service and imported a generated WAV. Upgrade checks compared stored track IDs, manual edits, model sections, queue settings, graph edges and transition notes before and after opening an older database.

Chromium exercised named set editing, proposal approval, cue and connection undo/redo, A–H slot stability, waveform correction, playback across navigation, mobile layout, ZIP download and layout persistence across private sessions. Web Audio produced measurable output for blend, loop, echo out and hard cut. FFmpeg tests checked rendered pitch and duration independently.

Three discovery requests over 300 already-indexed synthetic track records returned proposals in 49–71 ms on the Linux test machine. This measures request processing. A representative library of recordings is needed to evaluate import speed, section and BPM/key accuracy, and musical usefulness.

The Mac app build, WKWebView audio and file dialogs, real local model inference and the installed Rekordbox 7 importer still need checks on the Mac. The source package includes the steps in [the workspace guide](preparation-workspace.md) and [the Rekordbox import guide](rekordbox7.md).

## Earlier checks

Validated in the cloud development environment on 2026-12-09.

- 33 pytest cases passed: deterministic transposition and all 24 Camelot keys, audio import and estimates, invalid input rejection, duplicate file handling, distinct audio versions, weighted recommendations, saved decisions, graph conflicts, and stale recipe detection.
- Generated 120 BPM / C major audio decoded as WAV, MP3, AIFF and FLAC. This is a smoke test, not a representative music accuracy benchmark.
- Chromium desktop (1440px) and mobile (390px): loaded labeled demo metadata, selected tracks, reviewed recipes, approved transitions, inspected graph, edited key settings, refreshed stale approval, preserved decisions across reload, imported generated WAV, and created a second outgoing branch.
- Graph node selection and keyboard edge activation passed. No browser JavaScript errors or horizontal page overflow observed.
- Setup script completed with pinned requirements; server startup and health endpoint verified.

Browser validation used separate temporary storage. The normal app starts with an empty library. Product accuracy and DJ acceptance targets remain unvalidated; users must review audio estimates and recipe timings.

## macOS desktop preparation

Added a native pywebview/Cocoa launcher, per-launch authenticated loopback service, Application Support storage, a PyInstaller app specification, and Apple Silicon/Intel build workflow. The combined suite passes 36 tests. A separate headless launcher smoke test validates bootstrap, static assets, FFmpeg presence, and a real WAV import. Shell and Python packaging files pass syntax checks.

These checks run on Linux and do not validate a macOS `.app`, native WKWebView behavior, signing, or notarization. The Mac build script runs the tests and frozen smoke test before generating its ZIP artifact.

## Mac dependency repair

Removed SciPy after a real Apple Silicon build log showed its `_spropack` Mach-O library rejected during test collection. The only SciPy operation was linear autocorrelation; NumPy's zero-padded real FFT now performs that calculation. Seven regression cases compare it against direct lag products and check boundary wrapping/silence. The combined suite has 43 passing tests with SciPy uninstalled, and the desktop WAV-import smoke test passes. These remain Linux verification results; the repaired macOS build must be rerun on the Mac.

## Local sections and manual connection upgrade

The upgrade uses the existing Mac Application Support database and adds a separate durable analysis queue/cache. A real legacy database generated with the prior source ZIP was upgraded with existing metadata, performance edits, track IDs, approved transition recipe and graph verified unchanged while model sections were added using test subprocesses. The original audio files were unchanged. A pre-upgrade snapshot is taken before adding queue tables.

The integrated Python suite passed 67 tests before the final PCM-preparation checks. Headless Chromium desktop/mobile verified arbitrary-pair manual connection, hard-cut preview, saved notes visible in graph, recursive folder batch, persisted queue after reload, benchmark download and no page errors or horizontal page overflow. Additional browser checks with test model processes exercised retry, separate timelines, correction persistence and restore. These test processes validate integration, not model accuracy.

A deterministic test of the patched upstream C++ window/postprocessing path checked both heads at 360, 420, 500, 840 and 900 seconds and retained frame order/full duration within 0.25 seconds. This uses stub model embeddings/logits; it does not establish real-weight inference accuracy or Mac GPU performance. The installer requires real-head smoke checks on the Mac before saving managed model configuration. Source checkpoint downloads and Metal inference remain unverified in this Linux environment.

Final verification: the integrated suite passed 67 tests and the desktop smoke test passed after PCM preparation and cancellation changes. A subsequent targeted regression also passed for taking a migration snapshot on volumes without hard-link support (68 unique passing tests in total). The adapter's real FFmpeg preparation was additionally exercised for WAV, MP3, FLAC and AIFF, producing a 24 kHz mono temporary WAV and a matching timeline through a test engine. The local model installer could be syntax-checked and its pinned C++ engine compiled on Linux, but real checkpoints were unavailable through this environment's network policy. Both real heads must pass the installer's Mac smoke checks before managed configuration is activated.
