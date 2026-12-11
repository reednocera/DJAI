# DJAI contracts

## Recording, occurrence and connection

Recording IDs point to stable library rows and source references. Each set entry has its own occurrence ID, so the same recording can appear more than once. A connection names two occurrences within one set. An ordered set is readable as a primary route. Adjacent occurrences are shown with an implicit unprepared connection until an explicit recipe is applied. Saved legacy decisions retain their original IDs and pair scope.

## Automation v1

The automation document uses seconds. Cue values are original recording time. Duration, handoff, target start and lane points are mix timeline seconds. The source cue anchors the outgoing timeline at handoff. The incoming timeline starts at its target cue at target start. Overlap is handoff minus target start. A hard cut has zero overlap. Values between points use the curve on the first point of the interval. Tempo ratio is relative to the source recording. Pitch uses semitones and gain is linear. Lane visibility is a display setting and disabled lanes use neutral processing.

Source fingerprint and recipe content identify preview cache entries. Previewing is a read-only operation on the library. Saving checks the expected recipe revision, persists a new version and resets its verification when audio-affecting values change. Auditioning and tested-by-ear confirmation bind to a specific saved revision.
