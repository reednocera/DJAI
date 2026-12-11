# DJAI design

DJAI is a compact set-preparation workspace. Its visual language follows production software, with quiet graphite surfaces, an amber active state, direct labels, and tabular numbers for track measurements.

## Color

| Token | Value | Use |
| --- | --- | --- |
| Background | `#111214` | App canvas |
| Surface | `#18191c` | Library, inspection panels, and raised controls |
| Border | `#303136` | Structural rules and outlines |
| Text | `#f1eee8` | Headings and foreground |
| Muted | `#a5a39e` | Labels, explanations, and secondary metadata |
| Amber | `#f2b96b` | Primary actions, selection, and approved graph edges |
| Green | `#a2c7a7` | Positive status |
| Red | `#f1a396` | Errors and destructive actions |

## Typography and layout

Use a system sans for interface text and system monospace for time, tempo, and key measurements. Stack the rehearsal decks across the top of the set workspace, with the set tree and collection below. Use amber for deck A, cyan for deck B, and fine dividers to group each track, waveform, and transport. At narrow widths, let each waveform span the deck, and wrap controls under it.

Use waveforms and diagrams to show actual data. Give selected tracks and directed transitions distinctive states without relying on color alone. Keep the active pane and edit affordances in view during review.

In the preparation workspace, column dividers are keyboard accessible and their widths are saved with the library. Keep the whole-track overview above the zoomed waveform. Label every section lane and pair each color with a section name. Keep track selection independent of loading a deck so browsing a set preserves the current audition.
