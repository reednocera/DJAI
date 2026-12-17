# Cuebranch for macOS

Download Cuebranch.zip from the newest **Cuebranch** release at https://github.com/reednocera/DJAI/releases. Unzip it and open Cuebranch.app. Close any earlier Cuebranch before opening the new copy. The app installs in your home Applications folder without admin privileges. Launch that copy from Finder, Spotlight or the Dock. The universal build requires macOS 13 or newer and is ad hoc signed. Apple notarization is not configured. If macOS blocks first launch, verify the source and use Apple's Privacy & Security controls.

## Automatic updates

The first launch offers GitHub connection through the bundled official GitHub CLI. Sign into an account with read access to reednocera/DJAI. This uses the standard GitHub CLI authorization and credential store. Choose Later to work offline. Use Cuebranch → Connect GitHub or Check for Updates to retry. The app checks at startup and every five minutes. The title changes when an update is ready. Close the last window or quit, then reopen. A staged update is applied before the map opens. A new release published while the app is closed will first download during the next online session.

GitHub Actions tests each main-branch change under Cuebranch/ or its workflow and builds a universal release tagged cuebranch-N. Existing DJAI tags and default release selection are independent. The updater only accepts a newer Cuebranch release from that private repository. It compares the ZIP against the SHA-256 digest supplied by the GitHub API, then checks the macOS signature, identifier and build number. Trust depends on the repository's release writers and GitHub account security. The signature is not Apple Developer ID. To roll back code, revert it on main to publish a higher numbered build.

## Data and use

Songs come from manual entry or the files you explicitly choose. The sidebar holds the full library. The master graph shows songs with saved transitions and songs you explicitly place on it. Selecting a library song alone never adds a card. Select a card to emphasize its links. Arrowheads point to the next song. Click a line or its note to edit that transition. Click a sidebar result to locate a song on a large map. The app stores your map in ~/Library/Application Support/Cuebranch/map.json. Updates never upload the map or read another app's database. Back up the file with Cuebranch closed. The optional standalone HTML edition uses separate browser storage.

## Arrange the live map

Drag a song from the sidebar onto open space to place it without creating a link. It stays on the graph across restarts. Click × on an unconnected card to remove it from the graph while keeping the library entry. Songs added only through a transition disappear from the graph when their last link is deleted. Drop it on another card to branch from that song. **After** places the dragged song after the target, and **Before** places it before the target. The drag label previews the order, key relationship and tempo adjustment. Drag a card’s **+** handle to another card to link songs already on the map. Changing the new link direction leaves the graph visible.

Drag a card to move it, or the background to pan. Use the zoom buttons and click the percentage to fit the map. The master layout is shared across all selections. Old per-song arrangements remain stored separately. **Arrange** groups connected songs, folds long routes into rows and fits the graph to the window. Use **Undo arrange** to restore the previous layout before making another edit. Close the sidebar with × beside search or Escape while searching. **Show songs** restores it. Escape cancels an active drag. **Undo drag** reverses the latest map edit before the next edit. The button reads **Undo import** when the edit included a file import.

Drop one audio file on open space to import and place it. Drop one audio file on a song to import it and review the exact connection. Uncheck **Connect** to import only. Multiple files and Rekordbox collections go to the library without creating transitions.

## Print and PDF

Choose **Print / PDF** or press **⌘P** in the Mac app. Select the master graph, alphabetical live cues, or both. Choose **Save as PDF** to save a local copy and open it in your default reader. **Print** opens the Mac print dialog. In the browser, select **Save as PDF** in the print dialog.

The landscape Letter overview includes all placed and connected songs at the current layout, regardless of zoom. Long names may be shortened on the overview. For larger libraries, keep the live cues pages for full titles, artists, BPM, key, notes, Rekordbox comments and outgoing transitions at reading size. Review personal notes before sharing.

## Song colors

Right-click a song in the sidebar or a card on the graph, select a swatch and save. Choose **None** to remove the color. You can also set the color while adding or editing a song. **Edit four song colors** changes the palette for all songs using those swatches. Songs and arrows have independent palettes. Coloring a library song leaves it off the graph until you place it or save a transition.

## Arrow colors

Click a line or transition note to choose one of four swatches. **None** returns the arrow to neutral gray. Each direction has its own choice. Colors carry no automatic meaning. Use **Edit four colors** to change the palette, then save. Changing a swatch updates all transitions using that swatch. Cancel discards the changes.

## Import songs

For a collection already analyzed in Rekordbox, use its **Export Collection in xml format** command, then **Import** in Cuebranch and select the XML. Use a fresh collection export after editing tags. The XML reader imports titles, artists, average BPM, Tonality and Comments. It uses the first tempo marker if the average is unavailable, and flags changes over 0.5 BPM. It ignores playlist references and never opens the recording paths in the XML. There is no live connection to a Rekordbox database.

Alternatively choose or drop audio files. Decoding uses the local Web Audio codecs and depends on macOS or browser support. Each file must be under 150 MiB. Cuebranch reads supported MP3 ID3v2.3/2.4 title, artist, tempo and key tags. Untagged titles use the file name, with an optional Artist - Title convention. Files are processed one at a time. Cancel before confirming to leave the map unchanged. The app stores metadata, identifiers and notes, never the audio itself.

The review screen shows values from the selected files. Existing manual corrections take precedence, followed by Rekordbox, file tags and audio estimates. Cuebranch identifies reimports by audio SHA-256 or exact XML Location, falling back to TrackID with title for XML without a path. It joins an audio file to an XML entry by unique matching filename and title. Unmatched records stay separate, including existing hand-entered songs. Keep the map backed up before bulk changes.

## Notes and compatibility

Use **Edit song** for song notes and manual BPM or key corrections. Rekordbox comments stay separate. Click a branch note to edit only that transition. **Compare** checks any two songs without creating a connection. **Before** reverses the comparison direction. Compatibility on adjacent cards refers to the highlighted transition. For two-way links click the individual arrows for each direction.

Camelot codes and major/minor key names are supported. Same key, relative major/minor and adjacent numbers on the same side of the wheel are marked green. Other pairs can still work. Tempo is the incoming deck's percentage change to match the outgoing beat, using the closest of normal, half and double counting. Green is within 3%, amber within 8%, orange beyond 8%. Missing values stay unknown. This is a musical reference, not an assessment of vocals, phrasing or crowd response.

Local analysis uses up to three 30-second sections, spectral onset autocorrelation, pulse fitting, chroma and major/minor key templates. Steady and consistent describe agreement between sections, not a probability of correctness. A review label flags ambiguity or limited evidence. A changing key, tempo drift, unusual tuning, very short intros or half-time beats can mislead it. Prefer verified Rekordbox values, check by ear and use the half/double controls where needed.

## Development

Edit template.html, canvas.js, music.js, print.js and import.js, then run python3 assemble.py to refresh the offline index.html. Run node graph-test.cjs, node canvas-test.cjs, node import-test.cjs and node test.cjs with Playwright and CHROME set to a Chromium executable. Run bash test-update.sh for isolated deployment fixtures on Linux. On a Mac with Xcode Command Line Tools, bash build.sh 2 builds and checks a local app and produces dist/Cuebranch.zip. Release builds get their number from GitHub Actions. See ../.github/workflows/cuebranch.yml.
