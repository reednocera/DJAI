# DJAI automation upgrade development report

The isolated checkout is `/workspace/DJAI-development` on branch `djai/automation-upgrade`. The original source baseline is commit `7b9cf4c` in that checkout. The original checkout was unborn, so the baseline was captured in a separate local Git repository. This is a development source delivery. Native release acceptance is still open.

## Implemented and exercised

- Occurrence-based active set tree, ordered primary route, detached branches and rejoining, repeated recordings, explicit connections, and contextual track/edge panels.
- Executable automation editor with exact recording pairs, source waveforms, source cues, sample-based handoff, tempo and independent pitch, gain, EQ, filters, echo, reverb, bounded loops and eight templates. Added cancelable audition, protected revision saves and verification that requires a completed matching render.
- Five-column collection, direct and bulk classification editing, all eleven default labels, custom labels, manual locks, dynamic playlists and metadata CSV transfer by recording ID. Classification changes preserve source media and the main track row.
- Source-time BPM, key, estimated beat phase and section opportunities, with a dedicated selected-recording refresh. Track corrections remain authoritative. Explicit cue-based drafting and deterministic forward, reverse and bridge discovery.
- Full and transition-only route rehearsal/export uses the automation renderer. WAV and MP3 generation, branch selection, missing-media checks and conflict reporting run locally. Named routes retain selected occurrence and recipe IDs, notes, and a duration target. Selected-route Rekordbox XML uses original media references, with cue checks and a companion preparation sheet. Production import compatibility remains gated.

## Evidence

| Check | Result |
| --- | --- |
| Baseline before source changes | 100 Python tests passed on Linux with Python 3.12.14 and FFmpeg 7.1.5 |
| Whole Python suite | 156 passed, up from 100 before the upgrade. The existing Starlette/AnyIO deprecation warning remains. |
| Browser | Chromium at 1280×800 and 400×820 verified graph drag, keyboard edge selection, editor save, audio playback through handoff, synthetic verification, classification, smart playlists, metadata CSV download, saving a route, WAV route rehearsal and test-only Rekordbox ZIP |
| Desktop | Authenticated loopback startup and audio import passed the Linux headless launcher smoke test |
| Automation metrics | Hard-cut and tested tempo-ramp marker at expected sample. A half-gain test measured −6.021 dB. Steady pitch case was within 2.5 cents. EQ/filter, loop release, echo/reverb, hidden vs disabled, and cancellation tested |
| Route parity | Tested three-occurrence route rendered 19 seconds full and 7 seconds transitions-only. The full WAV's edge sections matched standalone previews byte for byte. MP3 encoding and byte-range streaming passed |
| Analysis metrics | Generated local tempo examples 112.06 and 136.84 BPM for expected 112 and 137. C-major and G-major test keys resolved. Steady estimated phase error 17 ms. Conflicting tempos and silence retained unknown phase |
| Long synthetic render | One 90-second stereo transition with 89 seconds of overlap and active DSP took about 8.9 seconds with approximately 300,000 KiB peak process RSS in Linux |
| Test export | ZIP opens with XML and performance notes. Selected-alternative regression excludes shortcut/unchosen cue markers. Rekordbox 7 itself was unavailable |
| Classification benchmark | Eleven labels, edits, locks and dynamic playlists exercised. No manually labeled real-library sample or deployed audio classifier was available, so accuracy and recall are unmeasured |

The verification figures above use generated audio. Browser playback was checked programmatically. A listener did not sign off on transition quality. Waveform projection in the automation editor is approximate under tempo changes and loops. The renderer owns the definitive timing in these cases. The full-route renderer rejects joins which would require unsupported continuity across active timing, processing or effect tails. Continuous live branch switching and device cueing remain open.

## Data preservation

The original workspace database contained zero tracks and zero transitions and had no managed audio directory. SQLite backed it up using a read-only connection and restored it to a separate directory. The original database hash and semantic records matched the baseline after testing. The restored copy opened twice and additive table creation left its original records unchanged. Populated generated fixtures covered retained media identity, byte checks, exact relink, track/cue/set/recipe persistence and migration data. A separate fixture library clone reopened both managed WAVs and their sets using updated private media paths.

The local original-workspace backup is `.evidence/backup/djai.sqlite3` in the development checkout. The manifests and test artifacts under `.evidence` are excluded from the source package. A Mac Application Support library, the named representative recordings, and existing personalized sets were unavailable. The empty workspace database cannot establish preservation of those records. The production app and workspace source were preserved.

## Build and dry run on a Mac

Use a separate directory for the extracted source and keep the current installed DJAI app. From the extracted directory on a Mac with Python 3.12, FFmpeg and FFprobe:

```sh
djai_test_data="$HOME/Library/Application Support/DJAI Automation Test"
python3.12 scripts/clone-library.py "$HOME/Library/Application Support/DJAI" "$djai_test_data"
DJAI_DATA_DIR="$djai_test_data" bash scripts/build-mac.sh
DJAI_DATA_DIR="$djai_test_data" dist/DJAI.app/Contents/MacOS/DJAI
```

Use the actual data directory if it is customized. Quit writers while cloning. The destination must be new. For a first launch with no source library, start the test app with an empty test directory. Follow [Mac build instructions](macos.md) for dependency setup and [Rekordbox verification steps](rekordbox7.md) for the dedicated test playlist. Confirm original paths, order, repeat entries, memory cues, hot-cue letters and colors, and loops before using production export. The build script requires macOS and uses existing ad-hoc signing. No Mac bundle was built on Linux.

For Linux development, use an isolated `DJAI_DATA_DIR` and run `python -m uvicorn backend.main:app --host 127.0.0.1 --port 3000` after installing requirements in a virtual environment. Manual editing, classification and rendering require no model download. Existing optional structure models and Ollama have their own setup guide, [Local models](local-models.md). This workspace did not have the local model runtimes required for a real inference benchmark.

## Rollback

For the isolated dry run, quit the test executable and reopen the existing DJAI installation. Preserve the test clone if it contains new work. This leaves the production database and app available at their previous paths.

If a future approved deployment opens the actual library, quit DJAI, rename the newer application and quarantine the newer database and any matching journal/WAL/SHM files together. Restore the previously retained application and a verified, consistent pre-upgrade SQLite backup as `djai.sqlite3` at the real data directory. Keep managed audio at its original paths or restore its matching pre-upgrade copy if needed. Check that no old journal/WAL/SHM file remains next to the restored database. Reopen the previous app and confirm expected tracks, sets and playable sources from the real manifest. Preserve the quarantined files until any post-upgrade work is accounted for.

## Acceptance status

The 86-row requirements matrix records 2 verified, 5 implemented and awaiting acceptance evidence, 72 partially implemented, 4 blocked and 3 not started.

Upgraded functionality has fixture and browser evidence. Native macOS playback and packaging, a populated actual-library migration and listening check, an audio classification evaluation, local model inference, stems and actual Rekordbox 7 import have open gates. The [requirements matrix](REQUIREMENTS_MATRIX.md) also records remaining product work, including verified beat/phrase snapping, advanced spreadsheet editing, deeper automated classification, richer analysis and recommendation controls, and remaining graph/route workflow features. Review used the available Codex agents without assuming the requested Sol model names or effort tiers were exposed.
