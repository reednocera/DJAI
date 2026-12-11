# Requirements matrix

Each requirement is listed below. The specification supplies the full acceptance criteria. Rows link to evidence for the supported subset. Compound requirements stay open while any mandatory subcheck remains outstanding. The baseline, metrics and verifier sources are in [the release report](RELEASE_REPORT.md).

| Requirement | Capability | Status | Implementation and evidence |
| --- | --- | --- | --- |
| VISION-01 | Product | IN_PROGRESS | Preparation workflow, occurrence graph and editable rendered automation ship in the development package. |
| VISION-02 | Priority | IN_PROGRESS | Automation prioritized and tested. Remaining criteria are tracked below. |
| VISION-03 | Simplicity | IN_PROGRESS | Active tree, collection and persistent deck workspace; advanced panels open on demand. |
| VISION-04 | Data separation | IN_PROGRESS | Track data, graph edges and automation revisions are stored separately. Draft/preview requests leave the graph untouched. |
| VISION-05 | Local operation | IMPLEMENTED_UNVERIFIED | Local Linux CLI/browser startup, manual offline path and managed sources exercised. Native existing-library operation awaits a Mac. |
| UI-01 | Main layout | IN_PROGRESS | Persistent stacked waveform decks, active graph, contextual detail/editor and collection. Existing set/analysis screens remain for their workflows. |
| UI-02 | Professional appearance | IN_PROGRESS | Compact deck strips with measured waveform data, cue markers, and BPM/key readouts. Chromium exercised 1280 px and 400 px. Additional keyboard customization/layout controls remain. |
| UI-03 | Three levels of disclosure | IN_PROGRESS | Track/edge context, automation editor, analysis evidence and route tools. Remaining disclosure refinements open. |
| UI-04 | Visibility | IN_PROGRESS | Advanced content appears on request. Diagnostics and model-management coverage is partial. |
| UI-05 | Context continuity | IN_PROGRESS | Explicit deck loads, exact editor pair and persistent transport. Track and graph state maintained through editing flows. |
| UI-06 | Minimal graph labels | IN_PROGRESS | Compact node and edge labels, selected detail and textual readiness status. Large-route review pending. |
| UI-07 | Automation disclosure | IN_PROGRESS | Active lanes, display hide and separate enable controls verified in Chromium; advanced routing incomplete. |
| UI-08 | Spreadsheet disclosure | IN_PROGRESS | Five initial columns, additional column preferences, search, class and smart-playlist filters and direct editing. Chromium defaults and filter passed. |
| UI-09 | AI disclosure | IN_PROGRESS | Existing local assistant and deterministic next, previous and bridge controls. Remaining contextual actions and preference coverage open. |
| UI-10 | Usability gate | IN_PROGRESS | Fixture browser journey includes import, drag, connect implicitly, edit, rehearse, verify and test export. Actual library and native keyboard checks open. |
| DATA-01 | Permanent recording entity | IN_PROGRESS | Stable recordings, source identity, analysis evidence, classifications and cues. Advanced vocal, stem and embedding fields remain optional/unavailable. |
| DATA-02 | Set and occurrence entities | IN_PROGRESS | Repeated occurrences and edge identities with branch/rejoin, order and locks. Named routes preserve occurrence and recipe identity. Full set snapshots remain open. |
| DATA-03 | Contextual edge and recipe entities | IN_PROGRESS | Additive occurrence-scoped executable recipes, revision and verification history and copies as alternatives. Standalone reuse workflows incomplete. |
| DATA-04 | Creation and lifecycle | IN_PROGRESS | Manual/evidence origins, explicit save, matching render and verification, invalidation on audible edits. Complete approval lifecycle pending. |
| DATA-05 | Migration | IMPLEMENTED_UNVERIFIED | Additive schemas, SQLite pre-upgrade backup, restore, two starts and semantic comparison passed on the available empty database and populated fixtures. Real Mac migration remains open. |
| DATA-06 | Versioning and provenance | IN_PROGRESS | Analysis and automation timing versions, provenance and revision history. Full source/beatgrid revision links pending. |
| MEDIA-01 | Durable playable audio | VERIFIED | Durable managed audio, original references and fingerprint-verified relink. tests/test_media.py; clone/startup smoke with two managed WAV fixtures. |
| MEDIA-02 | Access and performance | IN_PROGRESS | Existing secure media range endpoints and waveform caches; mix cache keys and disk limits. Long-period performance pending. |
| AUT-01 | Real audio editor | IN_PROGRESS | Exact pair opens an editor with dual source waveforms, handoff and editable timeline. Variable-tempo waveform projection, phrase and bar overlays incomplete. |
| AUT-02 | Shared timing contract | IN_PROGRESS | Shared source and sample time mapping and evaluator. Beat/phrase-grid integration and projection remain partial. |
| AUT-03 | Tempo and pitch | IN_PROGRESS | Tempo ratio ramps, pitch shift and key lock measured on generated audio. Native and real-recording acceptance pending. |
| AUT-04 | Mixing | IN_PROGRESS | Gain, crossfade, hard cuts, EQ, filters and peak protection tested. Custom mix control refinements remain. |
| AUT-05 | FX | IN_PROGRESS | Echo and reverb affect the rendered mix; basic amount lanes and tail checks. Advanced wet/dry/routing controls remain. |
| AUT-06 | Loops and cues | IN_PROGRESS | Source loops, release, target entry and hard cuts tested. General per-beat trigger editing remains. |
| AUT-07 | Stems | BLOCKED | Stem audio and a supported separation runtime are unavailable. No stem controls are enabled. |
| AUT-08 | Editing tools | IN_PROGRESS | Point drag/edit, four curves, lane visibility/enabling, undo/redo, alternatives and original settings preview. Multiselect, clipboard and beat/phrase snapping open. |
| AUT-09 | Executable playback and preview | IN_PROGRESS | Cancelable cached WAV preview, resource bounds and revision tracking. Native latency and full playback controls unverified. |
| AUT-10 | AI-generated automation | IN_PROGRESS | Explicit evidence-based draft, BPM ramp and manual phrase fallback. Exact lyric analysis and full local-model steering remain. |
| AUT-11 | Templates | IN_PROGRESS | Eight stock templates rendered generated audio. Vocal/drop/stem templates and user library pending. |
| AUT-12 | Audio acceptance | IN_PROGRESS | Objective synthetic audio checks and real browser audio stream. Existing recordings and listening quality gates blocked. |
| LIB-01 | Collection model | IN_PROGRESS | One recording per class row, primary/secondary labels and dynamic playlist membership. Real library benchmark pending. |
| CLS-01 | Exactly 11 default categories | VERIFIED | Exactly eleven named defaults survive restart. tests/test_classification.py. |
| CLS-02 | Actual recording intelligence | IN_PROGRESS | Unknown classification is represented explicitly and edits are manual. Actual audio-based genre/vocal model and benchmark remain open. |
| CLS-03 | Manual authority | IN_PROGRESS | Manual authority, independent secondary labels, lock, override, custom create/rename and transactional undo. Merge/split and automatic reclassification remain. |
| LIB-02 | Columns | IN_PROGRESS | Five default columns plus selected optional fields. Full custom metadata columns pending. |
| LIB-03 | Spreadsheet editing | IN_PROGRESS | Inline primary edits, transactional bulk preview/apply, simple multi-selection and undo. Metadata CSV transfer works. Clipboard and resize/reorder pending. |
| LIB-04 | Search and transfer | IN_PROGRESS | Search, class/playlist filter, graph drag, Load A/B, basic virtualization and fingerprint matching. Metadata CSV transfer works. Arbitrary filters pending. |
| LIB-05 | Smart playlists | IN_PROGRESS | Saved dynamic BPM/energy/classification/search rules and manual members. Natural language and full editor workflows pending. |
| LIB-06 | AI spreadsheet operations | NOT_STARTED | — |
| ANAL-01 | Architecture | IN_PROGRESS | Source-based local DSP, separate local intent interpretation, deterministic recipe timing. Specialized model runtime unverified. |
| ANAL-02 | Candidate technologies (evaluate, not mandatory installs) | IN_PROGRESS | Uses existing NumPy/FFmpeg and optional local model adapters. Candidate model benchmarks and Mac licensing/resource decisions pending. |
| ANAL-03 | Musical analysis | IN_PROGRESS | Estimated window BPM/key and beat phase, corrected sections and unknown fallback. Downbeats, meter, lyrics and stems remain unverified. |
| ANAL-04 | Suggested points, not transitions | IN_PROGRESS | Generic source-time section opportunities with provenance, latest manual correction priority. Vocal/lyric points require evidence. |
| ANAL-05 | Confidence and validation | IN_PROGRESS | Measured/estimated/corrected evidence separated with explicit unknowns. Human reference-set validation pending. |
| ANAL-06 | Background operation | IN_PROGRESS | Existing queue plus single-recording guarded refresh. Mac/model scheduling and full-library measurements pending. |
| WAVE-01 | Rendering | IN_PROGRESS | Existing cached overview/detail and deck waveforms, dual source waveforms with cues in editor. Stretch-aware display remains approximate. |
| WAVE-02 | Color and structure | IN_PROGRESS | Existing song-form and DJ-arrangement controls/corrections retained. Frequency tints and verified beatgrid editing remain. |
| PLAY-01 | Single-track transport | IN_PROGRESS | Browser single playback, range seek and saved cues retained. Mac output validation open. |
| PLAY-02 | Dual decks | IN_PROGRESS | Existing manual two-deck workflow and exact edge render. Native output, cue device and stem/hardware functions open. |
| GRAPH-01 | Active set home | IN_PROGRESS | Active ordered set and branches shown, set preference persisted. Legacy pair decisions retain independent scope. |
| GRAPH-02 | Construction | IN_PROGRESS | Repeated occurrences, drag/add, manual branch/rejoin and cycle/lock rules, tree pan/zoom. Minimap, custom positioning and large-set UX remain. |
| GRAPH-03 | Song selection | IN_PROGRESS | Compact node and contextual track evidence, load and discovery. Targeted node locks and similarity remain. |
| GRAPH-04 | Edge selection | IN_PROGRESS | Unprepared and saved edge states, explicit draft/manual edit, alternatives, rehearsal and revision-scoped verification. Reusable template workflows pending. |
| SET-01 | Named set management | IN_PROGRESS | Named sets, ordered exact occurrences, branch graph and editable route selection. Saved named routes support notes and duration targets. Full set version controls remain open. |
| AI-01 | Context modes | IN_PROGRESS | Next/previous, locked planned order, bridge and context constraints tested. Similarity, longer route search and learned preferences open. |
| AI-02 | Intent constraints | IN_PROGRESS | Method, tempo/key, goal and visible pool constraints. Rich full audio similarity and familiarity constraints pending. |
| AI-03 | Evidence-backed proposals | IN_PROGRESS | Deterministic evidence, uncertainties and bridge continuity. Full frequency/vocal conflict evidence pending. |
| AI-04 | Graph presentation | IN_PROGRESS | Suggestions are read-only and users explicitly add branch or save a draft. Temporary graph overlay and preferences pending. |
| AI-05 | Preferences | NOT_STARTED | — |
| AI-06 | Local assistant | IN_PROGRESS | Existing optional Ollama integration, schema validation and manual controls retained. Local inference benchmark unavailable. |
| SIM-01 | Progression curves | IN_PROGRESS | Selected route energy plot, metadata progression and alternate branch/recipe choice. Drawn constraints and generated routes open. |
| SIM-02 | Set analysis | IN_PROGRESS | Missing, unprepared, repeated, unverified and unsafe boundary warnings. Other progression heuristics remain. |
| SIM-03 | Route compiler and duration | IN_PROGRESS | Shared sample clock and source cues, selected graph route and tested failure for overlapping or conflicting joins. More seamless transition joins remain. |
| SIM-04 | Rehearsal modes | IN_PROGRESS | WAV/MP3 route playback, full and transitions-only, browser seek and markers. Live branch switching/loop comparison pending. |
| SIM-05 | Rendering | IN_PROGRESS | Local cancellable render and WAV byte comparison; MP3 stream/range covered. Native codec and actual track acceptance pending. |
| EXP-01 | Supported import workflow | IMPLEMENTED_UNVERIFIED | Selected-occurrence XML preflight and source references passed fixture tests. Native importer fields await Mac verification. |
| EXP-02 | Companion preparation sheet | IMPLEMENTED_UNVERIFIED | Companion sheet includes selected recipe cues, timing, loops and active lane points. Fixture ZIP inspected. Native context awaits owner review. |
| EXP-03 | Preflight and resolution | IMPLEMENTED_UNVERIFIED | Preflight covered files, cue conflicts/limits, explicit alternative choice and unprepared/unverified warnings. Native format compatibility still pending. |
| EXP-04 | Compatibility gate | BLOCKED | Rekordbox 7 and macOS are unavailable here. Production export remains gated. |
| QOL-01 | Library and analysis management | IN_PROGRESS | Existing fingerprint duplicate and exact relink, analysis queue and selective evidence refresh. Real-library upkeep evidence pending. |
| QOL-02 | Workflow | IN_PROGRESS | Existing history plus versioned recipes, point and bulk class undo, real DB recovery snapshot. Extended global workflow controls pending. |
| PERF-01 | Responsiveness | IN_PROGRESS | Bounded sources/renderer/cache and virtualized collection window. Synthetic runtime measured; actual library and hardware benchmark pending. |
| PERF-02 | Native Mac and privacy | BLOCKED | Linux headless launcher passed. Native packaging, devices and local model resource checks require a Mac. |
| OPT-01 | Future/conditional | NOT_STARTED | Conditional on supported hardware and platform validation. |
| TEST-01 | UI | IN_PROGRESS | Browsable synthetic flow at 1280 px and 400 px; real sets, Mac and accessibility breadth pending. |
| TEST-02 | Data | IN_PROGRESS | Original workspace DB checksum matched, repeat restored startup and fixture preservation passed. Real-library manifest unavailable. |
| TEST-03 | Automation | IN_PROGRESS | DSP/routing synthetic checks and editor smoke. Full timeline controls and by-ear/native acceptance pending. |
| TEST-04 | Classification and spreadsheet | IN_PROGRESS | Exact classes, manual locks and smart filters tested. Actual classification benchmark and advanced spreadsheet features pending. |
| TEST-05 | Analysis and AI | IN_PROGRESS | Directional intent, explicit drafts and source-time evidence tested. Local installed model, stems and complete intent coverage pending. |
| TEST-06 | Route and playback | IN_PROGRESS | Selected-route, repeat, media and WAV parity fixtures passed. Native output and live branch changes pending. |
| TEST-07 | External and final | BLOCKED | Fixture ZIP checks passed. Actual-library and Rekordbox import gates require the Mac and the real library. |

## Acceptance checks by requirement

### VISION-01 — Product

- [ ] DJAI is an intelligent DJ preparation platform combining Rekordbox-style collection management, waveform playback and cues; a graph-based set builder with branches; and Logic Pro-inspired editable automation for transitions.
- [ ] It supports preparation and rehearsal, not a mandatory replacement for live Rekordbox performance.

### VISION-02 — Priority

- [ ] Functional transition automation is the highest-priority new feature.
- [ ] A minimal foundation and shared timing/data contracts may precede it.
- [ ] Next priorities are graph-first UX with progressive disclosure, the spreadsheet music library and broad classification, specialized analysis, intentional recommendations, complete set rehearsal, and Rekordbox export.
- [ ] Do not let secondary redesigns or model experiments indefinitely delay executable automation.

### VISION-03 — Simplicity

- [ ] The active transition tree is the dominant workspace.
- [ ] Backend sophistication must remain mostly invisible.
- [ ] Every feature supports building, understanding, evaluating, rehearsing or executing the tree.
- [ ] Advanced information expands into the same workspace where practical, not an unrelated full-screen dashboard.
- [ ] Latest UI decisions override earlier plans that made the inspector persistent or exposed too many default columns.

### VISION-04 — Data separation

- [ ] Songs are analyzed, libraries classified, sets organized, transitions constructed, automation rehearsed.
- [ ] A song does not have a permanent transition recipe.
- [ ] Song analysis can identify suggested musical points, but only manual action or explicit AI requests create actual transition instructions on connections or in reusable recipes.
- [ ] Connecting two songs does not automatically construct a transition.

### VISION-05 — Local operation

- [ ] Mac application; local audio processing, no required API key, cloud AI subscription or audio upload.
- [ ] Optional local model downloads and hardware-dependent features must not break the basic manual workflow.
- [ ] Reuse the existing app, database, models and recordings; no required reimport.

### UI-01 — Main layout

- [ ] Use a single persistent workspace: top compact dual decks with colored waveforms and play/pause, cue and loop; center dominant active set tree; bottom spreadsheet collection with search and classification filters; small top navigation with set picker, undo/redo, export and settings.
- [ ] No default permanent inspector or large AI forms.
- [ ] Selecting a song, connection or route opens an appropriately sized dismissible contextual inspector.
- [ ] The automation editor opens from an edge and can temporarily expand over the collection or occupy most of the workspace.
- [ ] Avoid forced unrelated navigation and forced full-screen details.

### UI-02 — Professional appearance

- [ ] Dark graphite, restrained amber/accent colors, compact typographic hierarchy, tabular measurements, consistent borders/spacing and clear selection/focus states.
- [ ] Match the density and organization of professional DJ software without copying branding.
- [ ] Prioritize MacBook-sized viewports and responsive resizing; verify legibility, controls and column access at common widths, including 1280px.
- [ ] Preserve layout preferences, draggable/resizable and collapsible panels, keyboard shortcuts, right-click menus, command palette and full-screen support as an option.

### UI-03 — Three levels of disclosure

- [ ] (1) Essential default: track titles, compact BPM/key/classification, simple method or Unprepared labels, basic transport and collection.
- [ ] (2) Contextual expansion: selected song's artist, sections, suggested cues, playback and discovery; selected connection's technique, cues, basic adjustments and rehearsal/Edit Automation; selected route's duration, progression, simulate and export.
- [ ] (3) Advanced details: beatgrid corrections, local key/tempo, vocal analysis, classification/recommendation confidence/evidence, FX routing, snapping and processing parameters.
- [ ] Provide a consistent More Details/Advanced button; expand only enough to show needed detail, with a clear close/back action and preserved selection.
- [ ] Do not conflate expanded with mandatory full screen.

### UI-04 — Visibility

- [ ] Tree, track names, basic waveforms, transport, compact collection and classification are always accessible in main workspace.
- [ ] Song/edge/route inspector and suggested points appear on selection.
- [ ] Automation, AI assistant, set analysis, energy curves and stems appear on demand.
- [ ] Model settings, download/processing configuration and database management belong in Settings; logs in Diagnostics.
- [ ] No embeddings, raw confidence vectors, internal database/cache structures or processing pipeline details in routine workflow.
- [ ] Relevant errors and uncertainty are summarized without requiring the user to open diagnostics.

### UI-05 — Context continuity

- [ ] A selected song supplies source context; a selected edge supplies both track occurrences, current recipe and cue context; a route supplies its actual sequence.
- [ ] Never require repeated track selection to rehearse or edit an existing edge.
- [ ] Browsing does not unexpectedly replace a playing deck; Load A/B and Rehearse are explicit actions.
- [ ] Preserve selection, playback, graph zoom/pan and current set when panels open/close or views change.
- [ ] Retain persistent transport across the workspace, graph and set views.

### UI-06 — Minimal graph labels

- [ ] Nodes show compact recognizable information (title, essential BPM/classification, key where useful), not full dashboards.
- [ ] The inspector reveals artist, energy, cue/analysis details and actions.
- [ ] Edges display short technique or Unprepared and compact status as appropriate, not a full recipe.
- [ ] Hover/selection provides details; information must not rely on color alone.

### UI-07 — Automation disclosure

- [ ] Provide Overview (method, cues, basic adjustments, Rehearse), Automation (two waveforms, only relevant/active editable lanes, add/hide/remove controls) and Advanced (detailed FX, curve, timing, stem/processing settings).
- [ ] Do not show 20 empty lanes.
- [ ] A lane hidden for display still applies its automation; disabling/deleting a lane is an explicit separate operation.
- [ ] Make effect of each action clear.

### UI-08 — Spreadsheet disclosure

- [ ] Exactly five initial visible columns: Track, Artist, Classification, BPM, Key.
- [ ] Other columns (including Energy, Familiarity and Duration) are available through a Columns menu and persisted preferences.
- [ ] Essential search, playlist filter, selection and editing accessible without opening settings.
- [ ] Advanced filters/options expand on request.

### UI-09 — AI disclosure

- [ ] One on-demand contextual assistant input with quick actions relevant to selection (Find Next/Previous, Bridge, Build Energy, Find Similar, Improve Transition).
- [ ] Constraints button reveals advanced musical rules, limits and weights.
- [ ] Result initially shows candidate, one clear reason, potential cues, audition/rehearse when available and add/dismiss.
- [ ] Why This Works expands musical evidence, confidence and tradeoffs; no raw scores dominating the workspace.
- [ ] Do not hide critical warnings behind a technical panel.

### UI-10 — Usability gate

- [ ] A first-time user can import, browse, filter, drag a track into the graph, connect two songs, manually create or explicitly request a transition, rehearse and export without understanding model configuration.
- [ ] Validate full interaction with the existing collection; screenshot collapsed and expanded views and test keyboard navigation, viewport, focus, accessibility of important controls and back/close behavior.
- [ ] No dead buttons or placeholders.

### DATA-01 — Permanent recording entity

- [ ] One independent recording identity with stable ID, title/artist/version, file reference, audio fingerprint, duration, original BPM/key, local tempo/key, beatgrid, waveform, sections, vocal activity/density, energy progression, genre/playlist memberships, suggested entry/exit/loop/cue opportunities, saved user-approved track cues, optional stems, similarity embeddings, analysis version/provenance/confidence and manual corrections.
- [ ] General notes may describe the song itself; never store transition instructions or pair-specific recipes as permanent song attributes.
- [ ] Derived transition counts in library are read-only aggregates, not song-level recipes.

### DATA-02 — Set and occurrence entities

- [ ] Named set has independent graph nodes (occurrences referencing recording IDs), edges, primary and alternative routes, locks, order, notes, duration target, layout and snapshots.
- [ ] Same recording can occur multiple times, even in the same set; occurrences have independent placement and transitions.
- [ ] Deleting an occurrence/set never deletes the underlying recording.
- [ ] Graph edges refer to specific occurrence IDs, not ambiguous title strings.

### DATA-03 — Contextual edge and recipe entities

- [ ] Edge may have no recipe.
- [ ] An explicitly created recipe stores outgoing/incoming occurrence and recording references, selected cues in original source time, transition method/duration/overlap, planned tempo/pitch, volume/crossfade, EQ, filters, effects, loops, triggers, stem lanes, manual or AI contextual notes, difficulty, versions, origin/approval/rehearsal/verification and alternatives.
- [ ] Reusable recipes are separate, explicitly saved and copied into another connection without mutating the original.
- [ ] Same pair in another set may have entirely different automation.
- [ ] Deleting a transition changes neither song's permanent data nor other recipes.

### DATA-04 — Creation and lifecycle

- [ ] Unprepared edge means no chosen transition.
- [ ] Manual Draft or AI Draft created only by corresponding user action; AI draft must be explicitly applied.
- [ ] Auditioned/Rehearsed records playback of the current version; user confirmation of tested-by-ear creates Verified.
- [ ] Approval/keep-in-route is distinct from hearing/verification.
- [ ] Editing audio-affecting settings or cues invalidates the current version's rehearsal/verification (retain history); previewing does not mutate a saved recipe.
- [ ] Distinguish alternatives and versions; no silent substitutions.

### DATA-05 — Migration

- [ ] Verified consistent backup and restore before changes.
- [ ] Prefer additive, versioned, idempotent migrations and preserve IDs, existing source links, sets, occurrences, connections, user corrections, BPM/key, corrected sections/beatgrids, classifications, saved cues, existing transition recipes, notes, settings, model configuration and unrelated data.
- [ ] Convert legacy song-level transition notes to identifiable edges or explicitly saved recipes using reliable association.
- [ ] Preserve ambiguous notes in a separate archive for review, not permanent song fields; do not delete or fabricate associations.
- [ ] Record migration mapping and exceptions.
- [ ] Reanalysis honors user overrides/locks.
- [ ] Verify before/after semantic manifests and restart behavior on an isolated database copy.

### DATA-06 — Versioning and provenance

- [ ] Version stored analysis, schemas, cue/automation data, model outputs and verification.
- [ ] Keep source references, media caches, waveform data, cue points, set occurrences, edge recipes and verification history independently managed.
- [ ] Store analysis provenance (measured, estimated, metadata, user verified, unknown), confidence, model/version and timestamp when relevant.
- [ ] No invented data; retain manual values separately from model outputs.

### MEDIA-01 — Durable playable audio

- [x] Folder imports reference original source files; new direct uploads retain a durable managed copy where needed.
- [x] Existing metadata without playable media gets Locate Audio/Relink Folder; match exact fingerprints, distinguish verified vs unresolved matches and never attach a wrong recording based on title alone.
- [x] Preserve IDs, metadata, edits and connections.
- [x] Disconnected storage/missing files must show clear state without data loss; playback and exports fail gracefully.
- [x] Never modify original recordings during analysis, rehearsal, export or rendering.
- [x] Managed copies, caches, stems and renders are separate.
- [x] Provide duplicate detection and explicit relink workflow, not automatic destructive consolidation.

### MEDIA-02 — Access and performance

- [ ] Stream single tracks with seek; avoid full-library decoding or unbounded buffers.
- [ ] Use secure local media endpoints/references if architecture requires them, validate paths and prevent unintended file exposure.
- [ ] Cache waveform tiles and rendered previews by source fingerprint and analysis/recipe version; invalidate on relevant change.
- [ ] Existing endpoints remain backward compatible where feasible, or provide migration adapters; avoid breaking unrelated workflows.

### AUT-01 — Real audio editor

- [ ] Each prepared edge has a miniature non-destructive DAW project.
- [ ] Select connection → Edit Automation opens the correct pair without reselecting.
- [ ] Two aligned waveforms for outgoing A and incoming B, independent original source positions, a shared timeline, bar/beat markers, phrase boundaries, cues, playhead, overlap, loop regions and handoff marker.
- [ ] Show original and planned settings for each deck; independent audition modes.
- [ ] Keep editable automation structured and persist it across restarts.

### AUT-02 — Shared timing contract

- [ ] Master/Medium lead approves a single versioned mapping from original source timestamps to musical beats/bars to actual render/playback time.
- [ ] Define tempo ramp interpolation, variable tempo integration, pitch independent of tempo, deck-local offsets, loops, jumps, transport, beatgrid revisions, event ordering, overlap and source-time cue mapping.
- [ ] Approximate BPM-derived grid is visibly estimated until verified.
- [ ] Avoid cumulative drift, mismatched preview/render semantics and invalid cue movement.
- [ ] Handle half/double BPM, irregular grid, unknown beat positions and out-of-range automation gracefully.
- [ ] Document units, rounding and interpolation; use one evaluator for editor, playback, render and simulation.

### AUT-03 — Tempo and pitch

- [ ] Gradual tempo ramps (including accelerating outgoing track before cut), instantaneous tempo changes, per-deck BPM adjustments, independent semitone changes and key lock/time-stretch to preserve pitch when desired.
- [ ] Planned setting changes should not overwrite original BPM/key.
- [ ] Support original vs planned playback independently.
- [ ] Validate measured timing, BPM, pitch and cue alignment across variable tempo.

### AUT-04 — Mixing

- [ ] Independent volume automation for A/B, custom crossfader curves, gain matching, hard cuts, solo/mute and overlap.
- [ ] Three-band low/mid/high EQ (including bass swaps), high-pass and low-pass filter with resonance, smooth/stepped control; prevent unintended clipping and handle silence.
- [ ] Every editable parameter must produce audio changes, not a UI-only graph.

### AUT-05 — FX

- [ ] Echo and reverb with activation, timing, intensity/wet-dry, decay, tail behavior and relevant advanced parameters.
- [ ] FX state should follow playback/seek/restart semantics; preserve realistic timing and tails.
- [ ] No claim of exact DDJ/Rekordbox hardware FX emulation unless actually validated.

### AUT-06 — Loops and cues

- [ ] Activate, resize and release loops on specified beats or time positions; active loop handoffs; start, stop, pause, cue/jump triggers and hard cuts.
- [ ] Accurate quantized and free-time events.
- [ ] Display loop region and trigger markers.
- [ ] Validate no unintended clicks, drift or missed triggers; document intentional cut behavior.
- [ ] Provide overlap and handoff controls appropriate to blend, hard cut, active loop, echo out and extended methods.

### AUT-07 — Stems

- [ ] Independent vocal, drum, bass and instrumental volume automation where separated stems are available.
- [ ] Support local on-demand stem separation, caching and visible availability; do not pretend separation exists when unavailable.
- [ ] Advanced stem routing/performance may follow base automation, but stem controls must be wired to real audio before claiming support.
- [ ] Benchmark quality and timing alignment; expose artifact limitations.

### AUT-08 — Editing tools

- [ ] Add/delete/drag points; linear, exponential/logarithmic, stepped and custom curves; beat, bar and phrase snapping or free-time; zoom, scroll, multi-select points, copy/paste, duplicate regions, enable/disable lane, hide/show lane, add/remove lane, solo tracks/stems, loop an audition selection, undo/redo, alternate versions, original-vs-automated comparison.
- [ ] Numeric control/keyboard precision where useful.
- [ ] Keep playhead, waveforms, cues and lanes aligned through all edits; preserve contextual graph selection.
- [ ] Do not conflate hidden and disabled lanes.

### AUT-09 — Executable playback and preview

- [ ] All active automation affects actual audio.
- [ ] Prefer responsive real-time processing where practical; faithful local offline audition renders are acceptable for expensive DSP.
- [ ] Indicate preparing/processing/error states, allow cancellation, invalidate stale cached previews after source/cue/tempo/pitch/automation/method changes.
- [ ] Prepare short clips where appropriate, stream original audio rather than decode entire library, use a single accurate audio clock or native equivalent.
- [ ] Preview must not change saved transitions without explicit apply.
- [ ] Maintain consistent playback/render semantics and document tolerances; test seeking, looping, repeated audition, saved/reloaded recipes and resource usage.

### AUT-10 — AI-generated automation

- [ ] On explicit request, use available analysis and user-defined constraints to construct editable automation draft, with actual selected cue times, effect curves, tempo and key operations and precise handoff.
- [ ] Example: ramp Party Rock Anthem to 134 BPM over eight bars, cut after the user-specified vocal phrase and start I Love It on its downbeat.
- [ ] Identify the event from actual analysis (not fabricated timestamp), ask for a manual cue if uncertain, calculate ramp and timing deterministically, align source cues, validate recipe, audition, edit, then apply/save on user action.
- [ ] The model never directly invents musical measurements or bypasses validation.
- [ ] Invalid/unavailable operations produce actionable uncertainty instead of fake automation.

### AUT-11 — Templates

- [ ] Include Hard Cut, Tempo Ramp, Bass Swap, Filter Blend, Echo Out, Active Loop, Vocal Handoff, Drop Swap, Extended Blend, Stem Blend (when stems available) and Custom.
- [ ] Templates parameterize timing, gain/FX/cue/loop behavior, generate independent editable copies on application, and support saving user-defined templates.
- [ ] Validate each supported template with actual audio; do not display unsupported template as executable.
- [ ] Reusable recipes for a specific pair are distinct from generic templates.

### AUT-12 — Audio acceptance

- [ ] Test synthetic timing/pitch/volume/frequency/effects/loops, actual sample recordings, existing saved connections, original vs planned comparison, curve editing, draft application, versioning/restart, and output rendering.
- [ ] Audio correctness and stable native playback are the priority, not the number of lanes implemented cosmetically.
- [ ] A visual-only lane is not complete.

### LIB-01 — Collection model

- [ ] One row per exact recording/version, no duplicate audio files for playlists.
- [ ] Each song has one primary classification (or explicit unclassified/uncertain state while awaiting review) plus independently editable additional classifications.
- [ ] Smart playlists are saved filters or membership views, not separate files.
- [ ] Source recordings/analysis remain unchanged when classification changes.

### CLS-01 — Exactly 11 default categories

- [x] Use the exact labels below.
- [x] No automatically created default Festival EDM, Progressive EDM, Melodic EDM, Chill House or Mashups.
- [x] Do not reintroduce them under aliases.
- [x] Fine-grained genre/style can exist in hidden metadata.
- [x] Lower-energy house is available via filtering; mashup is recording-type metadata, not a default playlist.
- [x] Custom user-created playlists remain supported.

### CLS-02 — Actual recording intelligence

- [ ] Classify production style, vocal density/presence of lyrics, beat consistency, energy/drop intensity, rhythmic features, remix characteristics, release year and available recognition/popularity metadata or manual familiarity.
- [ ] House with vocals vs minimal lyrics must use actual audio evidence.
- [ ] Distinguish a pop/rap remix from the original track's metadata.
- [ ] Party Anthems, Throwbacks and Holiday are use/context labels, not strict mutually exclusive genres.
- [ ] Familiarity cannot be reliably inferred from audio alone; if unsupported keep unknown or manual.
- [ ] Use an explicit, configurable mapping from specialized model evidence to the 11 broad categories, allow ambiguity/multi-labels, do not force high confidence.
- [ ] Validate with actual library examples; no unsupported claims of genre accuracy.

### CLS-03 — Manual authority

- [ ] Manual edit, confirmed class and locked cell persist across analysis, AI reclassification and model upgrade.
- [ ] Let user unlock/override explicitly.
- [ ] Store proposed vs applied classifications, confidence/provenance in details.
- [ ] Correcting a song should not silently rewrite other tracks.
- [ ] Permit rename/merge/split/create custom classifications, manually assign tracks, and recover via undo; retain exactly 11 default definitions even if user customizes views.
- [ ] Ensure upgrade preserves existing custom user categories without automatically generating removed defaults.

### LIB-02 — Columns

- [ ] Five default visible columns per UI-08.
- [ ] Optional columns: secondary classifications, energy (1–10 or documented consistent scale), familiarity (1–10 or unknown), duration, vocal density, release year, recording type (Original, Remix, Mashup, Edit), explicit lyrics (metadata/manual/unknown), analysis confidence, classification confidence, transition count, verified transition count, audio availability, analysis status, verified classification, custom tags, general song notes, source/version where useful.
- [ ] Technical evidence remains in details.
- [ ] Do not put permanent transition instructions in library cells.

### LIB-03 — Spreadsheet editing

- [ ] Direct cell editing, single/multiple dropdown classifications, multi-row/cell selection, bulk edit, keyboard navigation, Excel-style copy/paste, range handling and validated data types.
- [ ] Sort/filter every applicable column, resize/reorder/hide/show columns, custom columns and tags, persistent views/preferences.
- [ ] Derived audio measurements and locked fields require appropriate explicit correction workflows; do not let invalid paste corrupt IDs or overwrite locked values.
- [ ] Undo/redo transactionally for individual and bulk changes.
- [ ] Validate keyboard/clipboard behavior on Mac and prevent spreadsheet formula-like text from executing during CSV export/import.

### LIB-04 — Search and transfer

- [ ] Search across metadata, filter by classification and arbitrary columns, saved filters, duplicate fingerprint detection, CSV import/export of metadata, and drag tracks directly into the active graph.
- [ ] Support explicit Load A/Load B.
- [ ] Efficient virtualized rendering for hundreds/thousands of rows, stable selection and sorting without changing underlying order of sets.
- [ ] Allow bulk import/folder relink and selective analysis without duplicate recordings.

### LIB-05 — Smart playlists

- [ ] Create custom playlists, rename/merge/split classifications, combine filters, assign tracks manually, natural-language rule creation, automatic update on new or edited matches, manual membership where appropriate.
- [ ] No duplication of audio.
- [ ] Current collection filter may constrain AI discovery when selected/requested; make active restriction visible and clearable.
- [ ] Preview rule-generated changes, show uncertainty and support undo.
- [ ] Example: vocal house 125–135 BPM; recognizable party songs energy >=8; separate standard EDM from pop house remixes.

### LIB-06 — AI spreadsheet operations

- [ ] Apply to one cell, row, column, selected rows, filtered selection, newly imported tracks or whole library.
- [ ] Classify/reclassify, identify inconsistent assignments, suggest missing metadata, revise energy, find similar recordings, generate playlists, identify possible duplicates.
- [ ] Show proposed diff and affected counts, request approval for bulk application, preserve manual/locked cells without explicit permission and allow undo.
- [ ] Persist results and caches; do not automatically run expensive full-library reanalysis for every command.

### ANAL-01 — Architecture

- [ ] Specialized models listen to actual audio; language model interprets requests and coordinates evidence; deterministic engine handles BPM/key calculations, candidate constraints, timing and validated executable automation.
- [ ] Keep interfaces and category mapping independent from model choice.
- [ ] Reuse existing models and pipeline when sufficient.
- [ ] Optional local conversational assistant must work without an API key; earlier plan used Ollama `qwen3:4b` with thinking disabled/schema-constrained responses, but verify actual installed configuration and benchmark before changing.
- [ ] Conversation and manual controls share visible constraints; structured responses validated before use.

### ANAL-02 — Candidate technologies (evaluate, not mandatory installs)

- [ ] Essentia Discogs519 for genres/production; Discogs EffNet embeddings for acoustic similarity; MTG-Jamendo for mood/music characteristics; Whisper for vocal transcription/phrase cues; Demucs for stems; Qwen3 via Ollama for local conversational assistant; FFmpeg for audio processing/preview; Web Audio or native audio engine for mixing.
- [ ] Assess actual capability, licensing/model weights redistribution, Apple Silicon/Mac compatibility, runtime, memory, battery/CPU/GPU use and accuracy on existing recordings.
- [ ] Prefer simplest adequate approach; no unnecessary dependencies or paid cloud models.
- [ ] Gate optional downloads, do not force all models to install or run automatically.

### ANAL-03 — Musical analysis

- [ ] Global/local BPM, global/local key and harmonic change, beatgrid/downbeats, phrase detection (4/8/16/32-bar where supported), intro, verse, chorus, buildup, drop, breakdown, bridge, instrumental and outro; vocal activity, density and phrase positions; frequency distribution, rhythmic characteristics, local/section energy, loudness, similarity and genre; optional separated stems.
- [ ] Corrected sections take precedence over model estimates; loudness-only regions are weaker fallback evidence.
- [ ] Distinguish song form from DJ arrangement with two labeled lanes, and distinguish estimated beats from verified beatgrid.
- [ ] Support manual corrections and undo, without losing corrections on reanalysis.

### ANAL-04 — Suggested points, not transitions

- [ ] Identify source-time opportunities on the waveform: instrumental intro/chorus start, end of vocal phrase, drop start, chorus end, instrumental phrase suitable for looping, breakdown start, isolated vocal phrase, last beat before drop, instrumental phrase end and other evidenced musical events.
- [ ] Annotate potential entry/exit/loop/cue/cut uses and confidence.
- [ ] These are generic opportunities, never a statement that a specific other song should enter here or a permanent transition recipe.
- [ ] User can choose any suggested/manual cue when constructing an edge.
- [ ] Show uncertainty and allow corrections; don't invent lyric timestamps or sections.

### ANAL-05 — Confidence and validation

- [ ] Measured, estimated, metadata-derived, manually verified and unknown are distinct.
- [ ] Do not turn unknown vocal conflicts, familiarity or key into positive compatibility evidence.
- [ ] Distinguish recommendation strength from confidence in input analysis.
- [ ] Retain provenance and confidence internally; show compact uncertainty warnings and details on demand.
- [ ] Benchmark with representative and expanded reference sets, measure mistakes and resource costs; mark human judgments unverified unless reviewed.
- [ ] Corrected fields are authoritative.

### ANAL-06 — Background operation

- [ ] Optional model download status, local processing, incremental/selected analysis, cached outputs keyed by exact source fingerprint and relevant model versions/settings, analysis queue, progress/retry/cancel, configurable quality.
- [ ] Schedule conversational inference and heavy analysis to avoid competing with playback (including Mac GPU).
- [ ] Keep all manual functions working if model unavailable; explicit unavailable/degraded features, not fabricated results.
- [ ] Ensure no raw audio sent to cloud.

### WAVE-01 — Rendering

- [ ] High-resolution cached multiresolution min/max waveform data (Canvas or efficient equivalent), whole-track overview and zoomable detail, synchronized dual waveforms, click-to-seek, playhead, elapsed/remaining time, beat/bar grid, downbeats and phrase markers, hot/memory cues, suggested points, loop regions, vocal and energy overlays.
- [ ] Waveforms must align with original recording time and planned/rehearsal playback.
- [ ] Efficient rendering and no unbounded memory use.

### WAVE-02 — Color and structure

- [ ] Toggle frequency-based coloring, song-form coloring or DJ arrangement coloring.
- [ ] Fixed semantic colors across tracks: gray intro/outro/unknown; blue verse; amber chorus; gold buildup; coral drop; cyan breakdown; purple bridge; teal instrumental.
- [ ] Provide labeled lanes and legend, not color-only identification.
- [ ] Clearly distinguish manual corrections from estimates.
- [ ] Clicking a section auditions its start, dragging a boundary edits it with undo.
- [ ] Beatgrid correction editor available in advanced details; don't present approximate BPM lines as verified.

### PLAY-01 — Single-track transport

- [ ] Play/pause, seek, cue audition, section jumps, manual looping, volume and keyboard transport through selected Mac audio output; explicit Load A/B and selection behavior.
- [ ] Original audio remains unchanged; browsing does not unexpectedly interrupt audio.

### PLAY-02 — Dual decks

- [ ] Simultaneous playback with sync, pitch/tempo adjustments, pitch lock, cue, loop, solo/mute, independent deck gain, master volume, crossfader, EQ, filters and supported FX/stems.
- [ ] Choose original/planned settings separately for each deck.
- [ ] Manual two-track rehearsal, overlap and handoff controls; one-click edge rehearsal.
- [ ] Configurable audio device output; independent headphone cue where supported by OS/hardware.
- [ ] Verify native behavior, do not claim hardware support based only on browser testing.

### GRAPH-01 — Active set home

- [ ] Show the active named set, not the entire imported collection.
- [ ] Existing ordered sets appear immediately as a left-to-right primary route with unprepared edges where recipes absent.
- [ ] Alternate branches can appear below and rejoin.
- [ ] Existing approved connections remain reusable recipes for matching occurrences.
- [ ] Provide set picker and persistence of set/layout.

### GRAPH-02 — Construction

- [ ] Drag/drop tracks from collection, manual connections, unprepared edges, alternatives and rejoining, multiple transition recipes for a pair, repeated song occurrences, manual placement and automatic layout preventing overlap/unnecessary crossings.
- [ ] Pan, zoom, minimap, node search, collapse groups/branches, duplicate branches, copy connections across sets.
- [ ] Optional color by classification/energy with text/legend.
- [ ] Respect locked nodes/positions/edges/routes; do not auto-replace user decisions.
- [ ] Ensure graph display supports large sets and remains responsive.

### GRAPH-03 — Song selection

- [ ] Compact title, classification, BPM, key where useful; contextual inspector for artist, energy, sections, waveform, suggested points, saved cues, analysis and classification editing.
- [ ] Actions: Find Next, Find Previous, Find Bridge (when target chosen), Extend Route, Find Similar, Load Deck and Lock.
- [ ] Current library filter and graph context flow into suggestions.
- [ ] Selecting does not generate a permanent recipe automatically.

### GRAPH-04 — Edge selection

- [ ] Show method or Unprepared, concise status, selected cues/settings, tempo/pitch adjustments, duration, notes and difficulty in inspector when available.
- [ ] Rehearse, Edit Automation, manually create, explicitly generate, apply template, save alternative/reusable recipe and verify.
- [ ] One-click Rehearse loads both exact occurrences directly.
- [ ] If no recipe, offer create or audition manually, not pretend prepared.
- [ ] Separate user approval/kept branch from tested-by-ear.
- [ ] Edits invalidate current verification (retain history).
- [ ] Multiple independent alternatives supported.

### SET-01 — Named set management

- [ ] Multiple saved sets, primary route, alternate/backup routes, locked sequence and repeated recordings, set notes, duration targets, set duplication, reusable subsequences, snapshots/version history and route comparison.
- [ ] Preserve alternatives without silently changing order.
- [ ] Route selection determines rehearsal and export; handle incomplete/disconnected routes explicitly.

### AI-01 — Context modes

- [ ] Planned Set helps with chosen songs/order; suggest techniques/cues for adjacent tracks and identify weak connections, offering alternatives without changing locked order.
- [ ] Discover Next finds possible successors from selected song and goal (maintain, build, release, style change, contrasting/reset/surprise).
- [ ] Support forward/reverse (Find Next/Previous), bridge between two selected songs, extend route 3–5 tracks or requested depth, alternative branch (can rejoin), Improve Transition, Find Similar, playlist-restricted, energy build/release and surprising but evidence-supported options.

### AI-02 — Intent constraints

- [ ] Visible compact controls and contextual conversation set source/edge/route, previous/future songs, allowed method(s), max tempo change, allowed key shifts, energy direction, genre/classification, playlist/crate, avoid already-used tracks, desired duration, familiarity, difficulty, locks and preferences.
- [ ] Consider section/phrase alignment, local/global key, tempo, rhythmic and acoustic similarity, vocals/frequency conflicts, actual energy and route context.
- [ ] Distinguish hard constraints from ranking weights.
- [ ] Manual/locked decisions take precedence.
- [ ] Conversation translates goals into same editable controls; no hidden automatic constraints.
- [ ] Example requests: continue Standard EDM for three songs; find vocal house with similar beat; bridge A/B; avoid overlapping vocals; ramp BPM before next drop; restrict to Party Anthems.

### AI-03 — Evidence-backed proposals

- [ ] Return up to three meaningfully different candidates where appropriate (smooth continuation, energy lift, deliberate reset) rather than generic score-sorted list.
- [ ] Show intended musical effect, reason for pair, outgoing/incoming musical sections and potential cue positions, tempo/key changes, recommended method, vocal/frequency/phrase conflicts, practical difficulty, principal tradeoff, missing evidence and confidence.
- [ ] Use corrected data first; don't award positive points to unknowns.
- [ ] Deterministic engine chooses and validates candidates/automation; LLM explains only supplied evidence.
- [ ] Show fewer/no candidates with reason if constraints cannot be met.
- [ ] No fake certainty or made-up analysis.
- [ ] Only generate executable recipe draft on explicit request; a potential candidate/point is not a permanent transition.

### AI-04 — Graph presentation

- [ ] Temporary branches attached to selected node/edge.
- [ ] Audition, edit, keep as alternate, accept/dismiss or reject; users decide what becomes permanent.
- [ ] Keep/draft/verified distinct.
- [ ] No automatic replacement/reordering of locked choices, no saved transition from mere import/classification.
- [ ] Provide why-this-works detail and direct Rehearse/Edit Automation for explicitly generated valid draft.
- [ ] User can accept song order while leaving edge unprepared.

### AI-05 — Preferences

- [ ] Record explicit preferred classifications/techniques, BPM/energy ranges, accepted/rejected suggestions, rejection reasons, manual automation edits, classification corrections, commonly selected songs.
- [ ] Editable preference profile; distinguish inferred patterns from explicit instructions.
- [ ] Suppress unsuitable proposals in relevant context without pretending a personalized model was trained.
- [ ] Do not silently generalize one rejection across all contexts.
- [ ] Preserve settings across sessions and manual overrides.

### AI-06 — Local assistant

- [ ] Optional local model via installed runtime, no API key/cloud upload.
- [ ] Schema-constrained requests/draft results, validated against supplied analysis and permissions.
- [ ] Show unavailable state and maintain manual controls; do not let the model run arbitrary commands or modify production data.
- [ ] Explicitly apply generated changes (especially graph and bulk spreadsheet edits) with preview and undo.
- [ ] Coordinate scheduling with audio processing.

### SIM-01 — Progression curves

- [ ] On route selection/request, show interactive energy, BPM, familiarity, vocal intensity, difficulty and classification progression.
- [ ] Allow desired curves drawn or specified, generate routes approximately matching them while respecting locked songs/connections and playlist constraints.
- [ ] Clearly label estimated values and unknowns.
- [ ] Compare alternate sequences by duration, energy, difficulty and relevant constraints; no automatic overwrites.

### SIM-02 — Set analysis

- [ ] Flag abrupt energy changes, stagnation, excessive tempo movement, repetitive arrangements, repeated recordings, excessive vocal overlap, unprepared/difficult/unverified transitions, incompatible adjacent automation, missing media and duration mismatch.
- [ ] Explain issues and offer optional solutions rather than auto-editing the graph.
- [ ] Warnings distinguish unverified analysis from actual measured failures.

### SIM-03 — Route compiler and duration

- [ ] Use shared automation semantics and a selected ordered route.
- [ ] Calculate effective duration from actual source entry/exit times, local/variable tempo, loops, overlaps, cuts, repeated occurrences, effect tails as relevant; do not sum complete file durations.
- [ ] Detect conflicting state/cues between adjacent transitions, gaps, impossible ordering and unavailable recipes/media; define documented behavior for unprepared edges, with clear warning or stop, not an invented saved recipe.
- [ ] Support route branches/rejoining while avoiding accidental cycles or infinite playback.

### SIM-04 — Rehearsal modes

- [ ] Single edge, consecutive handoffs, entire selected route, transition-only preview skipping middle sections, alternative recipe/route comparison.
- [ ] Pause, seek, repeat/loop, switch branch at supported boundary, preserve playback context and clearly signal any interruption.
- [ ] Play verified automation with the same timing engine.
- [ ] Allow user audition and explicit tested-by-ear verification; do not automatically mark as verified just because preview rendered.

### SIM-05 — Rendering

- [ ] Locally render individual transition, subsequence or complete rehearsal mix to WAV and MP3 (supported encoders), optional record/export rehearsal mix where appropriate.
- [ ] Original audio read-only, output to chosen/scratch destination.
- [ ] Consistent render and preview semantics within documented tolerances; account for MP3 delay.
- [ ] Progress, cancellation, resource bounds, clear errors and no hidden overwrite.
- [ ] Test with synthetic and real-library routes.

### EXP-01 — Supported import workflow

- [ ] Target installed Rekordbox 7 on Mac.
- [ ] Use supported import format (XML candidate; verify actual current specification and installed behavior), never direct modification of Rekordbox internal DB.
- [ ] Export chosen route in correct order with original audio references.
- [ ] Preserve exact recording identity and source timestamps.
- [ ] Support named memory cues, stable A–H hot-cue assignments where supported, cue names/colors, loops and comments only where verified.
- [ ] Do not export guessed beatgrids as verified or alter original detected key to reflect a planned shift.

### EXP-02 — Companion preparation sheet

- [ ] Include ordered outgoing/incoming tracks, method, entry/exit cues, starting/ending BPM, pitch shift, loop, EQ/filter/effects, contextual notes and relevant automation instructions.
- [ ] Advanced automation is not assumed executable natively by Rekordbox; unsupported parameters must be clearly represented in preparation sheet.
- [ ] Preserve original audio; no hidden destructive conversion.

### EXP-03 — Preflight and resolution

- [ ] Check missing files, duplicate/ambiguous references, cue conflicts and limits, unsupported fields/mappings/colors/loops, unprepared and unverified edges.
- [ ] Identify exact issue and actionable resolution; incompatible cue/export data requires resolution, not silently dropping fields.
- [ ] Provide test-export package/wizard and explicit warnings.
- [ ] Route chosen is the route exported, including repeats if format supports them; unsupported occurrence-specific mapping must be disclosed.

### EXP-04 — Compatibility gate

- [ ] Actually import dedicated test playlist into installed Rekordbox 7 and check order, resolved paths, cue timestamps/names/colors, stable letters and supported loops.
- [ ] Distinguish tested fields from unavailable mappings.
- [ ] Preserve existing test-import mode and production-export gate where present.
- [ ] Production export claims/availability require confirmation of real import checks.
- [ ] If installation inaccessible, leave compatibility unverified and gate unsupported production paths, provide exact manual verification steps and package; no claim browser/fixture test proves native import.

### QOL-01 — Library and analysis management

- [ ] Audio fingerprint duplicate detection, missing-file detection and safe relink/folder matching, import progress, batch queue, cancel/retry, selective reanalysis, manual override preservation.
- [ ] No destructive file operations by default.
- [ ] Distinguish same file from different mixes/edits.

### QOL-02 — Workflow

- [ ] Global undo/redo and version history, custom keyboard shortcuts, command palette, contextual menus, recently opened sets/tracks, favorites and preferred templates, saved layout and column settings, autosave, snapshots/version comparison, backup/restore, recover unsaved edits where feasible.
- [ ] Maintain coherent transaction boundaries between graph, library and automation.
- [ ] Undoing a recipe edit cannot rewrite original audio.
- [ ] Confirm destructive user-data deletion and offer recovery where supported.

### PERF-01 — Responsiveness

- [ ] Fast startup, graph pan/zoom and spreadsheet virtualization with hundreds/thousands of rows, cached waveform/audio previews/model outputs/stems, bounded buffers and workers, incremental analysis, priority to playback, graceful disconnected storage and recoverable failures.
- [ ] Measure actual baseline and final runtime/memory/latency; schedule heavy work so audio remains reliable.
- [ ] No hardcoded hardware claims without testing.

### PERF-02 — Native Mac and privacy

- [ ] Build and package with existing supported workflow, actual Mac device playback, local inference, resource scheduling, optional model downloads, no unnecessary cloud use or API keys.
- [ ] Keep private audio and DB local.
- [ ] Preserve configuration and all manual workflows offline.

### OPT-01 — Future/conditional

- [ ] Evaluate MIDI controller integration, expanded hardware support, full-screen performance mode and further advanced stem routing/real-time performance.
- [ ] These were proposed future or conditional capabilities, not permission to delay core preparation work.
- [ ] Document compatibility, technical feasibility and user benefit; implement only where justified and supported, or explicitly mark optional/deferred with reasons.
- [ ] Independent headphone monitoring is hardware/OS conditional.
- [ ] Do not advertise unsupported hardware or modes.

### TEST-01 — UI

- [ ] Graph default, five default columns, inspector/AI/details/editor hidden until requested, visible essential controls, active lanes only, drag/drop, selection retention, keyboard navigation, MacBook viewport, native launch.
- [ ] A new user journey must work without configuring local models.

### TEST-02 — Data

- [ ] Compare stable IDs, audio hashes, recording counts, source refs, all sets/occurrences/edges/cues/recipes, manual corrections, preferences, settings and legacy notes archive.
- [ ] Verify backup restore, idempotent migration, no reimport, no unexplained losses or overwrites, original audio unchanged.
- [ ] Use isolated database copy and real existing collection.
- [ ] Missing audio keeps metadata; safe relink exact recording.
- [ ] Restart verifies persistence.

### TEST-03 — Automation

- [ ] Controlled audio measurements for dynamic tempo, key lock and pitch, precise cue/cut, crossfade/gain/EQ/filter response, echo/reverb decay, loops and stem controls where enabled.
- [ ] Timeline edit, undo/redo, snapping, curve, templates, original/planned comparison, version persistence, stale cache invalidation, draft apply, verification invalidation and actual audio playback.
- [ ] Rehearsal/render parity.
- [ ] Test sample tracks and existing transitions; listening quality is separately verified by ear.

### TEST-04 — Classification and spreadsheet

- [ ] Exactly 11 defaults; excluded categories not auto-recreated.
- [ ] Correct broad classes with uncertain/unknown handling; actual audio rather than original metadata; manually reviewed sample and evaluation metrics; multi-membership; smart filters and automatic updates; bulk/cell edits, copy/paste, column preferences, custom columns, locks, undo, import/export and graph drag.
- [ ] Test classification manual corrections after reanalysis.

### TEST-05 — Analysis and AI

- [ ] Real source-based beat/key/section/vocal opportunities; confidence/provenance and manual corrections; optional models unavailable without breaking manual flow.
- [ ] Verify constraints materially change candidates, recommendations distinguish unknown, alternate branches are temporary, locked choices respected, no silent recipe creation, explicit draft generation audibly executable.
- [ ] Test forward/reverse/bridge/route modes, manual preferences, uncertainty and valid evidence.

### TEST-06 — Route and playback

- [ ] Persistent transport, single/dual deck, waveform alignment, selected route duration and branch choice, repeated occurrences, transition-only and full-route rehearsal, conflict handling, local rendering, original audio untouched, bounded resources and actual native behavior.
- [ ] Verify optional device/stem support only if tested.

### TEST-07 — External and final

- [ ] Rekordbox 7 actual import gate; supported cues/loops/names/letters and paths/order, clear unsupported automation.
- [ ] Full suite, native Mac, local model, classification sample, real-file integration, original-library integrity, backups, build/package and rollback.
- [ ] Clearly report untested native/human/external checks and gate claims; no placeholder functions, silent omissions or fake success.
