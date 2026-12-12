# Preparation workspace update

DJAI keeps its library / analysis / transition-planning layout, with resizable columns, a searchable and sortable track table, saved panel sizes, collapsible analysis details, and explicit Load A / Load B controls. Selecting another track does not replace playing audio. Workspace, Sets, Folder analysis, Transition graph and Approved remain separate navigation views.

The workspace opens with **In sets or graph** selected. This shows songs from your saved sets and either side of an approved transition. Use **All tracks** to browse your collection. Transition discovery still searches the full collection by default.

## Upgrade without losing your library

Quit DJAI and build the new source using `bash scripts/build-mac.sh`. The Mac application continues using `~/Library/Application Support/DJAI`. Existing metadata, model configuration, track IDs, graph edges, performance settings and notes are retained. The build makes a timestamped backup, and first access also snapshots the existing database before adding preparation/media tables. No backup is automatically restored over your library.

An older uploaded track may have no retained recording. Use its Relink action to choose its original file or a folder; only an exact SHA-256 match attaches it to the old ID. New direct uploads retain a managed recording in Application Support. Folder imports reference existing recordings. Moving a drive or changing the file can require relinking. Derived waveforms and rehearsal clips are cached locally and can be regenerated; do not delete the original recordings or the app's managed `audio-sources` directory.

## Listen and prepare

Play a linked track, seek in the whole-track or detailed waveform, zoom, jump to a section, and save named cues. Section colors are stable across tracks, with separate Musical and DJ lanes; corrected sections take precedence over model output. Colors indicate section meaning rather than frequency bands. Model timing and any BPM-based timing remain estimates unless you have checked them.

Track, deck, and transition previews use embedded artwork from linked recordings when available. The thumbnails are prepared locally on demand. Tracks without embedded art display a record icon.

Choose **Stage both decks** on a suggestion, saved graph edge, or manual connection preview. In a named set, **Stage →** prepares the next handoff in the sequence. Staging sets up both decks and their planned cues. **Play handoff** starts the audition. Change either cue in seconds, switch between Original and Planned settings, or adjust the method and overlap. These transport edits apply to the rehearsal. To save revised suggestion cues, use **Edit** on the proposal before approving it.

Planned rendering applies tempo and key shift independently using local FFmpeg. Web Audio schedules both clips from the same clock. Blend and loop previews exchange bass during the fade. A loop rehearsal repeats one bar from the outgoing cue when enough audio is available. Echo out and hard cut use independent deck tempos. A planned blend can hold the incoming track at the shared tempo throughout the preview.

## Popularity curve

Open **Sets** to see energy and popularity in running order. Use **Popularity** in a set row or **Edit track** to rate how familiar you expect the song to be to your crowd, from 0 to 100. Each appearance of the song uses that rating. Blank ratings leave visible gaps in the curve.

Audio uses the Mac's selected system output. The persistent transport and loaded decks survive navigation. Space operates the focused transport, and Shift+Space controls both decks when applicable; shortcuts do not consume typing in editable fields.

## More intentional suggestions

Choose Discover a track or Next in a set. Pick a goal, tempo/key limits, allowed methods and candidate pool. Planned mode uses the next occurrence in the named set, including repeated tracks; discovery can use the wider library. Proposal cards explain the intention, cue evidence, tradeoffs, uncertainty and exact planned settings. Corrected/model sections inform cue selection before basic loudness fallback. Unknown vocals or audience familiarity earn no compatibility credit.

A proposal can be staged for audition, edited, saved as an independent alternative or explicitly approved. Draft, Auditioned and Tested by ear are separate statuses; approval does not claim that you listened. Reordering sets, editing cues/sections and editing connections support session undo/redo. Locked sets prevent accidental order changes. The energy curve uses the stored per-track energy estimates and does not claim a live crowd model.

## Optional local conversation

Visible controls work without a language model. For conversational drafts, install Ollama on the Mac, start it locally and run:

```sh
ollama pull qwen3:4b
```

DJAI connects only to Ollama on `127.0.0.1:11434`, with no API key. It sends the request and selected library metadata, not recordings. Structured model responses are validated and shown as a control draft; Apply is explicit. Deterministic code still calculates keys and chooses/validates cues. Unavailable, busy or timed-out AI leaves the controls usable. Background music analysis and assistant inference share a local workload lock to avoid simultaneous computation. A real Ollama installation has not been exercised in the Linux validation environment.

## Rekordbox 7

From a named set, open Export to Rekordbox, resolve preflight errors and download a Test ZIP. Test the XML in a separate Rekordbox library or after making its own backup. Production export is enabled only after you record the actual Rekordbox 7 import checks. Read [the export and verification guide](rekordbox7.md). The archive carries XML and preparation notes, not copies of music. It references original linked recordings; it does not directly write Rekordbox's database or a USB device.

## Validation boundaries

Python tests cover upgrade preservation, exact relinking, range playback, waveform caching, real FFmpeg pitch/timing, sets/cues, intentional proposals, structured assistant failures and export preflight/XML. Chromium checks cover playback across views, audible output through four rehearsal methods, corrections/undo, desktop/mobile layout and export downloads. Actual Mac WKWebView playback, local Ollama inference and the Rekordbox 7 importer require verification on the Mac before those platform-specific behaviors are considered confirmed.
