# **DJ AI — Product criteria**

The tool should function as an **AI-powered transition discovery, verification and set-planning engine**. Rather than simply recommending similar songs, it should determine how songs can actually connect during a live DJ performance.

## **1. Transition evaluation criteria**

Every potential transition should receive a score based on multiple musical and practical factors.

### **Proposed transition scoring model**

Harmonic compatibility

**20%**

Tempo compatibility

**15%**

Phrasing and cue alignment

**20%**

Energy progression

**15%**

Vocal and instrumental compatibility

**10%**

Genre and audience compatibility

**10%**

Execution difficulty

**10%**

Initial proposed weights, adjustable based on DJ style and transition type.

| Criterion         | What AI evaluates                                                     |
| ----------------- | --------------------------------------------------------------------- |
| Key               | Original key, Camelot compatibility and semitone adjustments          |
| BPM               | Tempo difference, pitch range and tempo ramp opportunities            |
| Phrasing          | 4, 8, 16 and 32-bar musical structures                                |
| Energy            | Whether the transition builds, maintains or releases energy           |
| Vocals            | Overlapping lyrics, vocal clashes and call-and-response opportunities |
| Instrumentation   | Bass clashes, drums, melodies and synth compatibility                 |
| Recognition       | Familiarity of the incoming song to the intended audience             |
| Genre             | Similarity and potential for intentional genre changes                |
| Execution         | Number of simultaneous actions required from the DJ                   |
| Transition method | Whether a blend, loop, hard cut, stem swap or effect works best       |

Importantly, harmonic compatibility should not automatically disqualify a transition. A well-timed hard cut can work better than a technically compatible but uninteresting blend.

## **2. Transition tree generation**

The AI should create a directed network of songs rather than a linear playlist.

Example using your existing DJ set9 tracks · 10 user-identified transitions

The system should support:

- Multiple incoming and outgoing transitions per song.
- Branching points and convergence points.
- AI-generated additions to existing trees.
- Alternative routes based on crowd energy.
- Manual approval or rejection of transitions.
- Adjustable performance keys and BPM for each song.
- Detection of incompatible settings between consecutive transitions.
- Automatic identification of songs with insufficient transition options.

## **3. Audio intelligence**

The AI needs to understand the actual audio, not just publicly available song metadata.

| Audio element | Required capability                                             |
| ------------- | --------------------------------------------------------------- |
| Waveform      | Identify structural and dynamic changes                         |
| Beatgrid      | Detect beats, downbeats and timing                              |
| Vocals        | Identify vocal entry and exit points                            |
| Bass          | Identify potential frequency clashes                            |
| Drops         | Detect significant energy releases                              |
| Breakdowns    | Locate low-energy mixing opportunities                          |
| Build-ups     | Identify tension and anticipation                               |
| Loops         | Find musically seamless looping segments                        |
| Key           | Detect musical key and changes throughout a track               |
| Stems         | Analyze vocals, drums, bass and other instruments independently |

The system must distinguish between original releases, extended mixes, remixes, DJ edits and custom productions. Two versions of the same song may require completely different transitions.

## **4. AI transition generation**

For every compatible pair of songs, AI should generate an actionable transition recipe.

Example transition recipe

# **I Love It → Where You Are**

Transition type

**Active loop**

Performance keys

**B♭m → B♭m**

Key adjustment

**Incoming +1**

Difficulty

**Intermediate**

Execution sequence

1. Activate the designated loop on the outgoing track.
2. Introduce the incoming track at an aligned phrase boundary.
3. Gradually exchange bass frequencies.
4. Release the outgoing loop and complete the transition.

Illustrative recipe based on your existing plan; exact timing requires audio analysis.

The final recipe should include exact timestamps, hot cues, loop lengths, BPM adjustments, key shifts, EQ movements, effects and fader movements.

The AI should also produce an audible preview so the DJ can evaluate the transition before accepting it.

## **5. Transition method library**

The AI should select from a collection of transition techniques, rather than forcing every song into a conventional crossfade.

| Method          | Application                                    |
| --------------- | ---------------------------------------------- |
| Phrase blend    | Gradual, conventional mixing                   |
| Hard cut        | Immediate high-impact switch                   |
| Echo out        | Clean exit from incompatible songs             |
| Active loop     | Extended transition opportunities              |
| Loop shortening | Building tension                               |
| Bass swap       | Maintaining continuous dance energy            |
| Vocal swap      | Replacing vocals over an instrumental          |
| Stem transition | Isolating musical components                   |
| Drop swap       | Replacing an expected drop                     |
| Tempo ramp      | Connecting different BPM ranges                |
| Key shift       | Improving harmonic compatibility               |
| Wordplay        | Connecting related lyrics or vocal concepts    |
| Fake-out        | Subverting the audience's musical expectations |

## **6. Natural-language AI interface**

The DJ should be able to interact conversationally with their music library and transition network.

Find five songs that transition well into Shots.

Find a more mainstream alternative to Where You Are.

Connect these songs without changing their keys.

Create a 30-minute set with three branching points.

Find a Christmas remix that transitions into I Love It.

Make this transition executable on a DDJ-400.

Find the weakest transition in my current set.

Give me an alternate route if the crowd stops dancing.

## **7. Personalized AI model**

The system should progressively learn the DJ's preferences from accepted transitions, rejected suggestions, existing sets and performance history.

It should understand preferred genres, typical BPM ranges, favored effects, technical ability, equipment limitations, audience demographics and tolerance for unconventional transitions.

Eventually, two DJs with identical music libraries should receive substantially different recommendations.

## **8. Hardware and software integration**

The product should operate independently of the DJ's primary performance software, while supporting integrations where technically available.

| Integration                             | Priority  |
| --------------------------------------- | --------- |
| Rekordbox                               | Essential |
| Local MP3, WAV, AIFF and FLAC libraries | Essential |
| Serato                                  | High      |
| Ableton Live                            | Medium    |
| Logic Pro                               | Medium    |
| djay Pro                                | Medium    |
| VirtualDJ                               | Medium    |
| Engine DJ                               | Medium    |

Export functionality should eventually include playlists, hot cues, memory cues, loops, performance notes, beatgrids and supported transition metadata.

## **9. Minimum viable product**

The initial product should be narrow enough to build and test without developing an entire DJ software platform.

### **Phase 1 — Transition discovery**

Core MVP

Import a local music library

Analyze BPM, key and track structure

Generate compatible song recommendations

Build interactive transition trees

Support manual BPM and key adjustments

Generate transition instructions

Save approved transitions

### **Phase 2 — Transition verification**

Audio previews, automatic cue identification, vocal clash detection, personalized recommendations and Rekordbox export.

### **Phase 3 — Performance intelligence**

Live song recommendations, crowd-responsive routing, performance analysis and a community transition marketplace.

## **10. Product success criteria**

| Metric                                      | Proposed target |
| ------------------------------------------- | --------------- |
| Top-five recommendations accepted by DJs    | 70%+            |
| Reduction in set preparation time           | 60%             |
| BPM detection accuracy                      | 98%+            |
| Key detection accuracy                      | 90%+            |
| Recommendation response time after indexing | Under 3 seconds |
| Time to create a usable 30-minute set       | Under 5 minutes |
| Hardware-executable transition recipes      | 95%+            |

These are proposed engineering and product targets, not validated performance benchmarks.

One important requirement is that the system must accurately calculate pitch changes rather than relying on language-model reasoning alone. For example, D♭ major pitched up one semitone becomes D major, not A♭ major. A deterministic music-theory engine should handle these calculations.

## **Core competitive differentiation**

Most music recommendation systems evaluate individual songs. This product should evaluate **the relationship between songs**.

The fundamental unit of data should not be a song, playlist or mix. It should be a transition containing:

**Song A + Song B + performance settings + cue points + execution method + verified audio result + DJ feedback.**

Over time, that proprietary transition dataset could become the company's most valuable asset.