# First local library benchmark

Use 10–20 songs before indexing the full library. Include original releases and exact extended mixes/remixes you perform with; mix pop and electronic tracks and include one long track, one quiet intro, and one track whose tempo is ambiguous.

1. Build the updated app and run `bash scripts/setup-local-models.sh` once on your Mac. The installer fetches model weights; analysis runs locally afterward. See `docs/local-models.md` for dependencies and model provenance.
2. Open DJAI, select Library analysis, choose the folder, keep the test limit at 20, and select both structure models.
3. Start the queue. Keep the Mac plugged in. Pause prevents starting another track; the current track may need to finish. Reopen the app to resume interrupted work using its queue controls.
4. Inspect each track's Song form and DJ arrangement timelines. Review boundaries by listening in your player. Record corrections for labels or times in the section review editor. Keep chorus and drop distinct: they can occupy the same region.
5. Export the benchmark JSON after completion. It contains model identity, duration, elapsed processing times, outcomes and your saved section feedback. It is a diagnostic report, not an automatically measured accuracy score.

For each track, check the following manually:

- Does each verse/chorus/bridge label match the music?
- Are boundaries within one beat or one bar of the audible phrase change?
- Does the electronic arrangement identify buildups, drops and breakdowns usefully?
- Are intro/outro regions long enough to mix with?
- Did the app preserve the exact edit/version and any BPM/key corrections?

The new specialist analysis covers section structure. Native BPM and key remain the editable lightweight estimates from the existing analyzer; the structure models do not turn those estimates into validated beatgrids or accurate key changes. Dedicated beat/key upgrades remain separate work. No transcript or lyrics model runs.

Keep the source files accessible while jobs are queued: this workflow references your selected folder rather than copying hundreds of recordings into the application. Cached results remain available after analysis. Move/rename operations can require selecting the folder again.
