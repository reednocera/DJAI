# Rekordbox 7 XML export

From a named set in DJAI, open **Export to Rekordbox** and run preflight. Use **Test export** for an import trial in Rekordbox 7. DJAI enables production export after you record a successful import on your installed Rekordbox 7 version.

## Preflight

DJAI checks the current set order and reads each distinct source to verify its SHA-256 fingerprint against the audio DJAI originally analyzed. Reconnect missing drives or relink the original audio for any file that fails. An older track may need relinking before it can be exported. The build repeats preflight, so a source that becomes unavailable between the two requests blocks the download.

If a track occurs several times with different transition markers, choose the occurrence whose markers should appear in Rekordbox. Its exported markers belong to the Rekordbox collection track and apply to all its playlist entries. DJAI keeps each occurrence and its own transition instructions in the companion notes.

## Import the test

1. Make a short test set that repeats a track and uses local audio with spaces, Unicode, or characters such as `#` and `&` in its file path.
2. Save hot cues A through H, a memory cue, and an explicit memory loop with start and end times. Run preflight and download the test ZIP. The playlist name starts with **DJAI TEST**.
3. Extract the ZIP on the Mac where you run Rekordbox. In Rekordbox 7 Export mode, open Preferences, find the **rekordbox xml** settings and set **Imported Library** to the extracted `rekordbox.xml`. Enable **rekordbox xml** in the layout settings if the browser item is hidden.
4. Use the **rekordbox xml** browser to expand **Playlists** and import the DJAI test playlist. Use a separate library or make a Rekordbox backup before testing. Keep the original audio at the exported file paths.
5. Verify playlist order and repeated entries, playback from the correct paths, all eight hot cue slots and colors, memory cue timing, and the first and last beats of the memory loop. Compare with `performance-notes.html` in the ZIP.
6. Record the exact Rekordbox 7 release and the checks you completed in DJAI. If a check fails, production export stays disabled until the full trial passes. Repeat the trial after updating Rekordbox.

DJAI checks the package structure and source files locally. The compatibility record is your report of what imported successfully in Rekordbox.

## What the package carries

| Item | Export behavior |
| --- | --- |
| Playlist | The saved order, including repeated references to the same collection track. |
| Track and audio | Unicode metadata and absolute, percent-encoded file URIs to the original audio bytes. DJAI references native BPM and key and leaves the files unchanged. Keep drives mounted and preserve the linked paths. |
| Hot cues | Saved slots A–H, times, names, and RGB color values. Each slot stays assigned to its cue when another cue is added or moved earlier. Older cues without a slot are assigned the available letters in time order. Preflight blocks tracks with more than eight hot cues or conflicting assignments. |
| Memory cues and loops | Up to ten saved memory points and explicit loops combined per track, in original-audio seconds. Saved set transitions marked **Tested by ear** add occurrence-specific memory cues when they have anchored cue times. |
| Performance notes | Track order, deck tempo and key changes, cue timings, transition methods, verification status, recipes, and notes. Draft and auditioned transition cue proposals remain in these notes. |
| Beatgrids | Build and check beatgrids in Rekordbox. |
| Device export | Check the imported playlist in Rekordbox, then use its device export workflow. |

The ZIP contains `rekordbox.xml` and `performance-notes.html`. XML collection records use `POSITION_MARK` type `0` for cue points and type `4` for loops. A–H use `Num="0"` through `Num="7"`, and memory marks use `Num="-1"`. The mappings follow the published XML format, with older Rekordbox exports as references for Mac file URIs, playlist structure, and marker types. [XML format reference](https://github.com/dylanljones/pyrekordbox/blob/50b4604d98dfd52740aa9e76d80c3a32dfa451ba/docs/source/formats/xml.md) · [Rekordbox 6 example](https://github.com/dylanljones/pyrekordbox/blob/50b4604d98dfd52740aa9e76d80c3a32dfa451ba/.testdata/rekordbox%206/database.xml) · [Mac file URI example](https://github.com/LePopal/PRACT/blob/7d1f857826b012a87def89ec8ff379361e3e7c98/PRACT_Core/Samples/mac.xml)

DJAI writes hot cue colors using the `Red`, `Green`, and `Blue` attributes found in a Rekordbox 5.6.0 export. The notes list the exact saved color for comparison because the installed Rekordbox 7 release determines how imports display colors. Check its behavior during the test import. [Rekordbox 5.6.0 hot cue and memory loop example](https://github.com/PeRiJeY/rekordbox-to-traktor/blob/c8e7bdb27756364b54ebb353318d841cd398b056/src/main/resources/examples/ExportEnXML_01062019.xml)
