# Meeting Notetaker — Plan

A personal, local-first meeting notetaker for macOS. It's a CLI that records my mic and the
other side of a call, transcribes locally after the meeting, summarizes with a local model,
and writes an Obsidian-friendly markdown note.

Status: **M8 shipped**. M9 and M10 implementations are present; manual Obsidian
acceptance was reported complete for M10. V7 meets its frozen single-run quality criteria;
V9 completes 13/13 cases with no timeouts and retains the release agreement, but still fails
quality on a missed cross-source price conflict. The three reproduced PR review bugs are fixed.
The approved one-repetition V10 run finds the shared-number conflict but produces only 17/22
proposed summaries and invents an action from a factual price statement. V10 fails quality.
The approved V11 run publishes 34/40 proposed outputs, blocks six and invents one
unit-conversion conflict; it also fails quality. Current review-workflow manual acceptance
remains pending, so M10 remains unbuilt. Further model runs require separately agreed scope.
On 2026-11-13 the owner confirmed that a useful draft requiring review is valuable.
The next first-release target is the reviewable draft contract below; the current runtime
still implements V11. Automatic reconciliation is deferred for that successor.
Phase 0 (Handy) set up.

**Fresh-session handoff (2026-11-26):** [NEXT_SESSION.md](NEXT_SESSION.md) and the
[offline passage prototype](prototypes/reviewable_draft/WORK_REVIEW.md) record the
implemented reference-group/result/renderer contract and separate authored exporter.
The owner accepted focused passages with manual task resolution, then authorized this
isolated offline implementation. Source `175cde2` passes independent review without
findings/repair rounds; all 1621 offline tests pass, six integration tests excluded.
Seven normal/empty examples and two explicitly incomplete/unavailable demonstrations
reproduce as thirteen artifacts. No model requests, live metadata or production changes
ran. Source fidelity does not establish selection quality, context coverage or saved effort.
The earlier [work-retention run](evaluation/m10/reviewable-draft/retention-probe-1-analysis/report.md)
keeps its failed/incomplete grades; the app remains V11 and M10 unbuilt. Actual model
evaluation needs separate scope/criteria/budget/freeze; full-draft/persistence/usefulness
and owner shipit gates remain.

---

## Decisions so far

| Topic | Decision | Notes |
|---|---|---|
| Glue language | **Python** (uv, pytest, Pydantic, pyright) | Best local-ML libraries and fastest iteration. Go and Rust were considered; see "Glue language" |
| Native macOS code | **Swift** helper binary | Core Audio taps + EventKit (calendar) |
| Glue ↔ Swift | **Subprocess**, JSON lines on stdout | No FFI |
| System audio | **Core Audio process taps** | Narrowest permission; no change to audio routing |
| Which audio to tap | **All system output** (global tap) | Simplest option, and it avoids the Chrome helper-process problem. Cost: notification sounds and anything else playing get recorded too. An exclude list can come later |
| Speaker separation | Mic = "me", tap = "them" | I always wear headphones, so the mic won't pick up the other side; no echo cancellation needed |
| Transcription | **Parakeet Unified EN 0.6B** (Apr 2026, English only, what Handy now lists first), via `parakeet-mlx` if it supports it | Not verified yet: whether `parakeet-mlx` supports Unified (an RNN-T model, not TDT) and whether it returns timestamps. Fallbacks: Parakeet TDT 0.6B v2/v3 via `parakeet-mlx`, then Whisper |
| Summary model | **Ollama** (or `mlx-lm` in-process), ~30B-class model, 4-bit | 1 hour max ≈ 10–15k tokens, so a single pass is enough and no chunking is needed |
| Meeting title | **Calendar** (EventKit), with `--title` override | Fallback: `untitled-HHMM` |
| Notes output | `~/development/notes/meetings/` (Obsidian vault; folder created, vault README updated) | Named `YYYY-MM-DD_<title>_<HHMM>.md`, following the vault's `granola-notes/` convention. YAML frontmatter, attendees, tags. The tool writes only inside this folder |
| Transcripts | Separate files in `meetings/transcripts/`, named `…_transcript.md`, linked from the note | The `_transcript` suffix keeps Obsidian wikilink names unique |
| Browser | Chrome | |
| Audio retention | **Keep everything** | So each stage can be re-run while iterating |
| Terminal | Ghostty | Permissions will likely be granted to Ghostty |
| Meeting length | Mostly 30 min, max 1 hour | |

---

## Glue language: Go vs Rust vs Python (decided: Python)

All three options keep the macOS-specific work (Core Audio, EventKit) in a small Swift
binary, and the glue language runs it as a subprocess. So this choice only affects
orchestration, transcription, the LLM call, and text/markdown output.

| | Go | Rust | Python |
|---|---|---|---|
| New typed language to show off | ✅ New to me, typed | ✅✅ New to me; the strongest type system | ❌ Familiar territory; types are optional hints (pyright/mypy) |
| Learning curve | Gentle: productive within days | Steep: borrow checker, lifetimes, error types | Minimal |
| Type safety where it matters (pipeline state, LLM JSON) | OK: structs, but nil, no sum types | Excellent: `enum` states, `serde` validates the LLM's JSON at the boundary | Good *in practice* with Pydantic, but only checked at runtime |
| Local Parakeet/Whisper | Shell out to `whisper-cli` (cgo bindings exist but are painful) | `transcribe-cpp` (Handy uses it) or `whisper-rs`; C++ builds when you install | ✅✅ `parakeet-mlx`: prebuilt, fastest on Apple Silicon |
| Local LLM | Ollama over HTTP (trivial) | Ollama over HTTP (trivial) | Ollama *or* `mlx-lm` in-process |
| Subprocesses + signals (start/stop capture) | ✅✅ Excellent and simple | ✅ Good | ✅ Fine |
| Testing / TDD | Built-in `go test`, table tests; interfaces make fakes easy | Built-in `cargo test`; fakes need traits (more boilerplate) | ✅✅ pytest + fixtures: the best of the three |
| Prompt iteration speed | Fast compiles | Slowest (compile times) | ✅✅ Fastest |
| Distribution | Single binary | Single binary | `uv tool install`: fine for a personal tool |
| Reference code | — | Handy is Rust | Most open-source notetakers are Python |
| Biggest risk | Ending up shelling out for every interesting step, so the Go is mostly plumbing | Time spent fighting the language/build instead of the problem | Nothing new to learn, so less fun |

**How to choose:**
- **If learning a typed language is a main goal → Rust.** Its type system pays off for
  pipeline state and LLM output validation, and Handy gives you working reference code
  for transcription. Budget extra time for M1.
- **If you want an easier new language and the most finished tool for the effort → Go.**
  This tool is mostly "run processes, move files, make one HTTP call", which is Go's sweet
  spot. Transcription would shell out to `whisper-cli`.
- **If you want the best ML and the fastest iteration → Python.** But it doesn't meet the
  "new language" goal.

**Decision: Python.** To get some of the typed-language benefits anyway: type-check with
pyright in strict mode, validate the LLM's JSON with Pydantic models, and represent
pipeline state with enums and dataclasses.

---

## Architecture

**Implemented workflow (M10 quality/manual acceptance pending):**

```
notes start / record
  ├─ create and open handwritten note in Obsidian
  └─ record me.wav + them.wav and capture offsets
notes stop / foreground completion / recovery / transcribe
  ├─ transcribe usable channels → segments.*.json
  ├─ clear saved generation and evidence
  └─ render transcript and ready-to-enhance status (preserve edited vault files)
notes enhance <id> / summarize <id> / enhance --choose
  ├─ claim meeting; reject incomplete, no-speech or busy meetings
  ├─ snapshot handwritten bytes, effective text, segment transcript and context
  ├─ compare note claims against speech (bounded correction; skip empty notes)
  ├─ generate with fixed comparison → code-assembled conflicts/review + number checks
  ├─ atomically replace versioned summary.json (summary + evidence)
  └─ render; Spotlight notifies and opens a newly published summary in a new tab
notes render <id>
  └─ use saved generation/evidence; never reread original handwritten file
```

A nonblocking per-meeting lock serializes processing; short global claims coordinate
session ownership. An `enhancing` crash requires explicit `notes enhance <id>` retry.
Legacy flat summaries and meetings with no handwritten-path metadata remain supported.

**Each stage reads the previous stage's files and writes its own**, so any stage can be
re-run on its own:

```
~/Library/Application Support/meeting-notes/meetings/2026-10-17-1400-weekly-sync/
  meeting.json        # times, calendar event, attendees
  me.wav  them.wav    # ~115 MB/hour each at 16 kHz/16-bit; FLAC later if disk matters
  segments.me.json  segments.them.json
  capture.json        # channel start offsets and capture results
  summary.json
```

Audio and intermediate JSON stay **out of the Obsidian vault**, which keeps sync and search
fast. Only the note and its transcript go into the vault, as separate files: the note links
to the transcript with a wikilink, and the transcript links back to the note. The tool
writes vault files only inside `~/development/notes/meetings/`; audio and intermediate
files live in the application-support folder above.

Current CLI usage (see [README.md](README.md) for setup and Spotlight shortcuts):

```
notes start [--title T]
notes stop
notes status
notes record [--title T]        # foreground capture; Ctrl-C ends the meeting
notes transcribe <meeting-id>   # re-transcribe; ready to enhance
notes enhance   <meeting-id>   # explicit generation
notes enhance --choose         # chooser and detached worker
notes summarize  <meeting-id>
notes render     <meeting-id>
```

Configuration uses the environment variables documented in [README.md](README.md).
Keep the shipped models and settings: Parakeet TDT 0.6B v2, Ollama `qwen3:30b`,
`num_ctx=32768` and thinking enabled. All processing stays local.

Handwritten notes remain separate files. Successful enhancement saves exact source inputs
alongside its summary. Later rendering uses that evidence even if the handwritten file
changes or disappears. A missing associated handwritten file prevents new inference.
Summary/Decisions/Action items remain grounded in speech; optional From your notes and
Conflicts sections separate written-only material and unresolved accounts.

### Core generated Obsidian note shape (optional M10 sections follow Action items)

```markdown
---
date: 2026-10-17
time: "14:00"
title: Weekly Sync
attendees: [Alex, Sam]
tags: [meeting]
source: meeting-notes
---
## Summary
Overview, followed by key-point bullets.
## Decisions
## Action items
- [ ] Owner — task (due if mentioned)

Transcript: [[2026-10-17_Weekly Sync_1400_transcript]]
```

---

## Riskiest piece: system audio from a CLI → Spike first

**The risk:** if a Core Audio tap's permission is missing, every API call still succeeds
but the buffers are all zeros. The permission is tied to an `NSAudioCaptureUsageDescription`
Info.plist key. A bare CLI needs that plist embedded with
`-sectcreate __TEXT __info_plist`. The grant probably lands on Ghostty, the responsible
process, rather than on the binary.

**Why the global tap makes this easier:** tapping *all* system output avoids having to find
Chrome's audio helper processes. The tap doesn't include mic input, so my voice isn't
recorded twice. The global tap should exclude `notes-capture` itself.

**Spike (throwaway, about half a day):** a Swift CLI of roughly 150 lines that:
1. Starts the mic (AVAudioEngine), then creates a global tap on all system output (excluding
   itself) behind a private aggregate device.
2. Writes `me.wav` and `them.wav` for 30 seconds.
3. Prints the loudness (RMS) of each channel every second, so zeros are obvious right away.

**It passes when:** run from Ghostty, it shows signal on both channels for (a) a Zoom test
meeting and (b) a YouTube or Meet tab in Chrome; the permission prompt appears; and I know
which app the grant attached to (Ghostty or the binary).

References to read before writing it: Apple's "Capturing system audio with Core Audio taps"
sample, and open-source tap tools on GitHub (e.g. AudioCap, audiotee).

### Spike results (2026-10-20, `spike/` on branch `spike/system-audio-tap`)

**Passed:** recorded mic + global tap from Ghostty with real signal on both channels
(98.5% non-zero samples on the tap), at the correct rate (47,805 frames per second measured
against 48,000 expected).

What I learned:
1. **When launched from a terminal, macOS attributes permission checks to the terminal
   app.** The mic prompt named Ghostty and worked. The system-audio request was denied
   silently, with **no prompt and no error, only zeros**, because Ghostty doesn't declare
   `NSAudioCaptureUsageDescription`. The `Info.plist` embedded in the binary was ignored.
2. **Fix: relaunch with responsibility disclaimed.** The binary re-runs itself via
   `posix_spawn` + `responsibility_spawnattrs_setdisclaim` (private API, also used by
   Chromium, Qt and LLDB). macOS then treats `tapspike` as the requesting app, uses its
   embedded `Info.plist`, and shows prompts that name it. CLI behavior (stdout, Ctrl-C)
   is unchanged. Fallback if this API ever breaks: a minimal `.app` bundle launched with
   `open`.
3. **The audio must be timed from the built-in output, not the default device.** With
   Bluetooth headphones whose mic is in use, they switch to call mode (24 kHz) while the
   tap still reports 48 kHz. The first run, timed from the headphones, delivered about
   22.5k frames per second instead of 48k. Timing from `BuiltInSpeakerDevice` fixed it.
4. **Formats differ per channel:** mic = 1 ch, 24 kHz (Bluetooth call mode); tap = 2 ch,
   48 kHz interleaved float. `notes-capture` should resample both to 16 kHz mono for
   transcription.
5. **Timing:** no startup delay when audio is already playing. The tap delivers from the
   first second, and **keeps delivering zero-filled buffers through silence** (paused the
   video for 6 s: `SILENT`, not `no data`), so `them.wav` stays on real time (19.95 s for a
   20 s run). Unverified: in runs where nothing was playing at start, the tap sent *no
   buffers* until audio began, so it may only start once something plays. `notes-capture`
   should still record each channel's first-sample host time (`AudioTimeStamp.mHostTime` /
   `AVAudioTime.hostTime`) and align the merge on it, padding the later channel's start
   with silence.
6. **The Bluetooth mic delivers silence for about 1 s at the start** (likely while it
   switches into call mode). Harmless, but start the mic before the meeting begins.

7. **A bare binary with an ad-hoc signature is too fragile an identity for macOS's
   system-audio permission.** After a code change (new build hash) it was silently
   refused again: a fresh prompt and grant still gave zeros, it never appeared in System
   Settings, and `tccutil` couldn't reset it (not registered with Launch Services).
8. **Fix: a minimal signed `.app`.** `spike/build.sh` builds `TapSpike.app` (with
   `CFBundleExecutable`, `LSUIElement`), signs it with a self-signed certificate
   (`scripts/create-signing-cert.sh`, no Apple developer account or Xcode needed), and
   registers it with `lsregister`. Its signing requirement is then "this identifier + this
   certificate" rather than one build's hash. A `spike/tapspike` wrapper `exec`s the
   binary inside the bundle, so CLI use is unchanged. Result: after a real code change
   and rebuild, system audio worked; the grant took effect in the same run; `tccutil
   reset AudioCapture com.mattmsumner.tapspike` works.
9. **Channel start offset:** the first samples were 26.7 ms apart on the host clock
   (tap after mic), measured with `AVAudioTime.hostTime` and `AudioTimeStamp.mHostTime`.

10. **Zoom (real call, 30 s, taking turns): passed.** While I talked, "them" sat at about
    -88 dB (Zoom's noise floor; no echo of my voice). While she talked, "me" dropped to
    about -60 dB. Zoom sends a faint background noise through silence (99.9% non-zero),
    so the tap timeline stays continuous. Start offset was 22.2 ms. Zoom and the spike
    shared the mic without problems.

11. **With the signed `.app`, the first run after any rebuild records zeros, then every
    run works.** Tested by rebuilding with unchanged source and a new build hash: no
    prompt, the permission still shown as on in System Settings, first run 0.0% non-zero,
    second run 99.2% non-zero. The earlier "prompt after rebuild" run fits the same
    pattern (its output wasn't checked; the next run worked). Without the signed `.app`,
    rebuilds were silently denied every time (finding 7).

**Design consequences for `notes-capture`:**
- Ship it as a signed `.app` (stable identity) with the relaunch-with-responsibility-
  disclaimed trick.
- Add a `notes-capture check` command: start the tap, play a short quiet sound from a
  *separate* process (the tap excludes its own process), and confirm the samples aren't
  zero. Retry once, since the first run after a rebuild records zeros. Any prompt also
  happens here, not in a meeting.
- The install/build script runs `notes-capture check` straight after every rebuild, so
  that throwaway first run never happens during a meeting.
- While recording, warn loudly if the tap channel is all zeros for more than a few
  seconds.

---

## Milestones

Every milestone ends with something I can run and tests that pass.

**M0 — Spike** (above). Throw it away afterwards, but keep the notes on what worked.

**M1 — Mic-only, end to end.** `notes record` (Ctrl-C to stop) records the mic,
then transcribes and writes `transcript.md` to the notes folder.
- Set up the project: uv, pytest, pyright (strict), and a `notes` entry point.
- Transcription: Parakeet Unified EN 0.6B if `parakeet-mlx` (or another MLX/Core ML
  runtime) can run it with timestamps, otherwise Parakeet TDT 0.6B v2. Put it behind a
  `Transcriber` protocol so other models can be swapped in for comparison.
- Tests: fixture WAVs generated with `say -o fixture.wav --data-format=LEI16@16000 "..."`.
  Assert the transcript contains the key words. Unit-test the filename/slug logic.
- **Done (2026-10-20).** What I learned:
  - **Parakeet Unified has no MLX conversion** (Hugging Face only has NeMo, GGUF for
    transcribe.cpp, ONNX/sherpa-onnx and Core ML versions). Using **TDT 0.6B v2** via
    `parakeet-mlx`. Unified via sherpa-onnx is a possible later experiment behind
    `Transcriber`.
  - **Speed:** 72 s of audio transcribed in 1.3 s, model load 0.4 s once cached.
  - **Accuracy on my voice:** very good. Errors are mostly product/proper names
    ("Claude" → "Word", "Antique" for a product name), an occasional dropped or misheard
    word ("rate" → "race"), British spellings, and numbers written as words. Names point
    to the vocabulary prompt on the M12 list.
  - **Fully offline:** loading by repo id contacted Hugging Face on every run. It now
    loads from the local cache and only downloads if the model is missing (verified with
    network access blocked).
  - **Stopping:** Claude Code's `!` mode kills the command rather than sending Ctrl-C,
    which left a WAV with a zero-length header and no transcript. Now SIGINT, SIGTERM
    and SIGHUP all stop cleanly; `--duration` stops on its own; the WAV header is
    flushed every 5 s, so a killed recording is still valid.
  - **`say` fixtures need a named voice** (`-v Samantha`): the default voice can be a Siri
    voice, which renders an empty file.
  - **The Bluetooth mic records at 24 kHz** here too. Fine: ffmpeg resamples to 16 kHz for
    the model.

**M2 — Two channels.** Build `notes-capture` in Swift, properly this time (it reuses what
the spike learned), plus the glue code's subprocess wrapper and the time-merge into Me/Them.
- Tests: the merge is a pure function with lots of unit tests (overlapping, interleaved,
  and empty channels). Integration test: run capture while `afplay`ing a fixture, then assert `them.wav` isn't silent.
- Spike findings → tests. Build `notes-capture` test-first against these:

  | Finding | How it's tested |
  |---|---|
  | Clock from the built-in output, not the default (Bluetooth) device | **Unit:** device selection as a pure function over a fake device list (Bluetooth default + built-in speakers) |
  | Channels start ~25 ms apart; align on first-sample host time | **Unit:** alignment and silence padding with exact timestamps |
  | Mic is 24 kHz mono, tap is 48 kHz stereo; both go to 16 kHz mono | **Unit:** resample a known tone and check its length and pitch |
  | The tap can be silently all zeros | **Unit:** zero detector. **Integration:** `notes-capture check` (play a sound from a separate process, assert it's captured) |
  | The first run after a rebuild records zeros | **Build script:** runs `notes-capture check` after every rebuild, retrying once |
  | Responsibility disclaim, signed `.app`, real Zoom call | **Manual release checklist** (depends on macOS permissions, real devices and a real call) |

  Integration tests and the manual checklist run only on my Mac, never in CI: CI runners
  have neither the permissions nor the audio hardware. Mark them so CI skips them.
- **Built (2026-10-20).** `capture/` Swift package (`CaptureCore` + `notes-capture record|check`),
  `capture/install.sh` (signed `NotesCapture.app` + check), Python `CaptureRecorder`, `merge`,
  `notes check`. What I learned:
  - **Idle AirPods break the tap.** Opening an idle Bluetooth headset's mic switches it into
    call mode (output 48 → 24 kHz, a few seconds of garbled playback). A tap that exists
    during the switch goes to **exact zeros** while playback carries on: in tests, after
    1–4 s and for the rest of the recording. Not every step is visible as a device event,
    and starting the mic before the tap did *not* fix it (I wrongly thought it had,
    because the bug only shows after the headset has been idle for a few minutes;
    back-to-back runs pass). **Fix:** rebuild the tap (a) 1.5 s after output-device changes
    settle and (b) whenever it has delivered exact zeros for 1 s (at most every 3 s;
    harmless when nothing is playing). `TapRebuildScheduler`, unit-tested. Result: one gap
    of about 1.25 s near the start, then continuous audio.
  - **An auto-started tap blocks other apps' Bluetooth mic (found 2026-10-21).** Joining
    Zoom after starting a recording hung Zoom: Core Audio timed out (`0x3C`, 14 s a try)
    starting its AirPods mic, over and over, until the recording stopped. Joining first
    worked. Tested with a stand-in for Zoom (a program opening the default input directly)
    against notes-capture variants: the tap alone, without our mic, blocks it; so do taps
    without drift compensation or without a clock device; a tap of no processes, or with
    `kAudioAggregateDeviceTapAutoStartKey` off, doesn't. **Fix:** auto-start off (our
    `AudioDeviceStart` runs the tap anyway). Checked both join orders with AirPods: the
    stand-in gets the mic at once and a test sound is recorded. AVAudioEngine's mic was a
    red herring: it does wrap the AirPods in an aggregate device, but two direct opens of
    the mic share it fine and the tap alone reproduces the hang.
  - **Gaps are filled by timestamp.** `ChannelWriter` places audio by host time and writes
    silence for gaps of 0.1 s or more, after draining the converter (which holds about
    75 ms back). It also accepts a format change mid-recording.
  - **Permission is checked asynchronously.** On a new build, the tap delivered real audio
    for about 2 s, then zeros until the (late-appearing) permission prompt was answered.
    `check` now lets the tap run 3 s before playing its test sound; before that it could
    pass inside the first window.
  - **The live warning covers zeros at any point**, not just from the start: 10 s of
    continuous exact zeros warns, and it says when audio comes back.
  - **The tap delivers nothing until something plays** (confirmed): a video started 7 s in
    gave `them` an offset of 7.17 s, and the transcript placed it correctly.
  - **Swift Testing works with only the Command Line Tools,** but the macro plugin isn't on
    the default search path: `capture/test.sh` passes `-plugin-path`.
  - **Manual checklist** (not automatable): first recording after the headset has been idle
    for 3 or more minutes; a real Zoom/Meet call; a rebuild followed by `notes check`.
  - **First real meeting (2026-10-20, 27 min Zoom): worked.** Both sides captured; the
    conversation interleaves correctly start to end (no drift). `them.wav` ended 7.8 s
    before `me.wav` only because nothing played after the call ended (the tap delivers
    nothing then); no audio was lost. Recognition errors were mostly company and product
    names, plus jargon like "eng" heard as "Edge", which supports the vocabulary prompt.
    **Real meetings are confidential: never commit them, excerpts, or details from them
    (including names in examples) to this public repo.** Committed fixtures stay synthetic.

**M3 — Summary.** Ollama call with an explicit `num_ctx` (32k; the default silently
truncates), prompt loaded from a file, JSON output validated against a struct, rendered to
markdown.
- Tests: a fake `Summarizer` for the pipeline tests; a test that parses the JSON (including
  malformed output → one retry → a readable error); one ignored-by-default test against a
  real model on a golden transcript.
- **Built (2026-10-20).** `notes summarize`, `OllamaSummarizer` (stdlib HTTP, Ollama's
  JSON-schema `format`, Pydantic validation, one retry), the note rendered beside its
  transcript with links both ways. What I learned:
  - **Model: `qwen3:30b`** (MoE, ~3B active, 18 GB) via Homebrew Ollama, on a 48 GB Mac.
    A 30-minute meeting summarizes in ~35–40 s; 32k context is plenty.
  - **Thinking mode is worth it.** Without it (4 s) the model invented decisions and left a
    named person's action item as "Them"; with it (16 s on the golden transcript) both were
    right. On by default, `MEETING_NOTES_SUMMARY_THINK=0` for models that can't think.
  - **Ollama truncates silently, and its counts don't show it:** with a 4k context, a 7.4k
    token transcript was cut to 2k and reported as 2k. So the size is estimated before
    sending (3 characters per token; measured ~3.5) plus 4k for the reply, and the summary
    fails with the `num_ctx` needed rather than summarizing part of the meeting.
  - **Edits in the vault are kept.** Each meeting folder records a hash of the files it
    wrote (`written.json`); re-running a stage leaves a file alone if it changed since.
    Files written before M3 have no hash, so they count as edited (move them away once).
  - **A failed summary still writes the note,** with a callout giving the retry command.
  - **Tell the model who "Me" is.** Labelled only "Me", the model guessed who that was:
    it sometimes credited what I said or agreed to do to another participant, or described
    me by a role instead of by name. My lines are now labelled with my name
    (`MEETING_NOTES_MY_NAME`, default the macOS account's first name) and the prompt says
    to always use it, which fixed both. Owners are named when the transcript says who the
    other person is ("Hey Alex"); "Them" otherwise.
  - **Quality on real meetings:** facts and numbers accurate and specific; misheard names
    pass straight through (vocabulary prompt, M12). But it **over-reads stance**: tentative
    remarks can come out as firm positions, even with a prompt rule against it. Asking for
    first person ("I") made things worse (it mixed "I" with third person), so it was
    dropped. Follow-up (M11): build a few synthetic transcripts with known-correct notes and
    compare prompts and models against them (e.g. a larger dense model), rather than tuning
    on real meetings by eye.
  - **Numbers it was never told (2026-10-22).** A real summary merged a total and one part of
    it into one range. On a synthetic version (`numbers_transcript.txt`) the model, every
    time, worked out a number nobody said (the rest of a total) and turned "definitely
    doable" into "the maximum". A prompt rule helped only 1 run in 3 and made it leave my
    name out of the overview; qwen3:32b (dense, 24 GB loaded, ~4× slower) was no better.
    So code checks instead: `figures.py` finds every number in the summary, in digits or
    words, and looks for it in what was said. Ollama gets one retry naming the unsaid
    numbers (it dropped them 3/3), and any left are flagged in the note. Stance
    ("doable" vs "maximum") and dropped figures are still open: a quoted list of figures
    in the schema, before the overview, was the original M9 proposal. That approach
    later failed acceptance and is parked (see the history below).

**M4 — Start/stop from Spotlight.** No terminal needed to record a meeting.
- `notes start [--title T]`: starts recording in the background and returns at once. It
  runs the existing record → transcribe → summarize → render flow detached, logging to the
  meeting folder, and records the running meeting in a state file.
- `notes stop`: tells the recording to stop; transcription and the summary then run in the
  background (about a minute for 30 minutes of audio).
- `notes status`: whether a meeting is recording, its title and how long it's been going.
- **Feedback:** macOS notifications when recording starts, when it stops, and when the
  note is ready (or failed, with the retry command). No auto-opening Obsidian. The
  system's orange (mic) and purple (system audio) menu bar indicators show it's live.
- **Triggers: Shortcuts, run from Spotlight.** "Start meeting notes" (asks for a title in a
  text box; empty means Untitled, and M5 will pre-fill it from the calendar) and "Stop
  meeting notes", each a "Run Shell Script" step calling the CLI. Found by typing their
  names in Spotlight, or a Quick Key. No global hotkey (nothing to clash with Ghostty or
  Handy) and no Raycast. A script installs them if Shortcuts can be scripted; otherwise
  written setup steps.
- **Check first (riskiest):** that a recording started from a shortcut survives the
  shortcut finishing, and that mic and system audio permission still go to
  NotesCapture.app (via the disclaim relaunch), not to Shortcuts.
- Crash safety: `notes status` reports, and `notes stop` recovers, a recording orphaned by a crash or
  reboot, using the WAV repair from M2.
- Not doing: a native Spotlight action (App Intents) in NotesCapture.app. Neater, but
  App Intents metadata needs a full Xcode build.
- Tests: state transitions (start while already recording, stop when nothing is
  recording, a stale state file after a crash, recovering an orphaned recording).
- **Built (2026-10-21).** `notes start` / `stop` / `status`, background `record` and
  `transcribe` jobs, `scripts/install-shortcuts.py`. What I learned:
  - **Shortcuts work as a launcher.** A "Run Shell Script" step runs under
    `ShortcutsMacHelper`; a process started with its own session outlives the shortcut,
    and notes-capture's disclaim relaunch keeps permissions with NotesCapture.app (no new
    prompts). Each shortcut asks once for permission to run scripts.
  - **Shortcuts can be generated:** a plist workflow signed with `shortcuts sign --mode
    anyone` imports with one click. No Xcode needed.
  - **Shortcut scripts get a bare environment,** so they run `notes` through `zsh -lic` to
    pick up Homebrew's PATH (ffmpeg) and `MEETING_NOTES_MY_NAME` from my shell config.
  - **State lives with each meeting** (`session.json`: pid, process start time, phase), so
    a meeting can be summarized while the next one records, and a crash leaves its marker
    next to the audio. The process start time guards against pid reuse after a reboot.
  - **Recovery tested for real:** after `kill -9` of the background job, notes-capture kept
    recording with nothing in charge; `notes stop` stopped it cleanly and wrote the note.
  - **The title dialog is the CLI's own** (`osascript display dialog`), not a Shortcuts
    step, so M5 can pre-fill it from the calendar.

- **Safeguard extraction (2026-11-12; PR pending):** extracted independently from the
  enhancement branch. Foreground/background capture gets a positive finite one-hour default
  cap; explicit duration can shorten but not exceed it. Automatic stop reports its reason and
  continues main's existing transcription and summary flow. Start/Stop shortcuts use a plain
  shell with installation-time settings and PATH, avoiding interactive startup errors.
  Recovery holds a durable stopping claim until helper exit is confirmed, including after
  forced shutdown; failures remain retryable. Stable corrupt-session identity, session-based
  discovery and fallback titles permit shutdown with damaged or missing metadata. Global
  locking covers only short claims, not shutdown waits. All 276 offline unit tests, formatting,
  lint and strict types pass. No capture or model changes, inference, recording or shortcut
  installation performed for this extraction. M10 remains separate and is not marked built.

- **Safeguard review fixes (2026-11-12; PR pending):** repeated Stop waits for a live
  stopping owner without sending another signal or stop request. Start rechecks all unfinished
  recording/stopping sessions under its final creation lock, including an orphan restored by
  interrupted competing recovery. Foreground recording uses the same unfinished-capture guard.
  Six synthetic regressions cover concurrent Stops during shutdown and before processing handoff,
  lost recovery claims, and foreground refusal. All 282 offline unit tests, formatting, lint
  and strict types pass. No capture/model changes or real recording used for verification.

- **Safeguard handoff review fixes (2026-11-12; PR pending):** ordinary recordings publish
  stopping state under the Stop signalling lock before restoring normal signal handlers.
  Repeated Stop therefore waits through the foreground processing handoff without another
  SIGINT. Stop rechecks unresolved orphan state after its recovery pass and after recovering
  an owner that died during the wait; a lost claim cannot imply success. Five new regression
  cases fail on the prior CLI and pass with the fixes. All 287 offline unit tests, formatting,
  lint and strict types pass. Synthetic fakes only; no capture or model changes.

- **Stop snapshot review fix (2026-11-12; PR pending):** Stop uses one unfinished-session
  snapshot for its orphan check and wait targets under the global lock. A recovery owner that
  dies after the liveness observation remains a wait target, so shutdown/handoff is attempted
  rather than reporting success from a second empty scan. Both new synthetic regression cases
  fail on the prior CLI and pass with the fix, covering successful recovery and retryable
  shutdown failure. All 289 offline unit tests, formatting, lint and strict types pass.
  The separate preexisting transcription-spawn failure gap remains outside this extraction.

**M5 — Calendar titles.**
- **Calendar source: Google Calendar, synced by macOS.** I use Google Calendar (personal
  Gmail) in the browser, not Apple's Calendar app. macOS can still keep a local copy:
  System Settings → Internet Accounts → Google, with only Calendars on. EventKit then reads
  it with no Google sign-in in our code, and works offline once synced. (Considered: the
  calendar's private iCal address, which needs recurring-event expansion and a secret URL
  kept safe; the Google Calendar API, which needs a Cloud project and OAuth. Fallbacks if
  sync doesn't work.)
- **Check first:** after adding the account, `notes-capture calendar` (EventKit, with
  Calendars permission going to NotesCapture.app via the disclaim relaunch) lists today's
  Google events with titles, times and attendees.
- `notes-capture calendar --from T --to T` prints events in a window as JSON (title,
  start, end, all-day, attendees, my response). Swift stays a thin reader; choosing the
  event is Python, so it's unit-tested.
- **Picking the meeting:** events happening now or starting within the next ~5 minutes;
  ignore all-day events and ones I've declined; prefer the one whose start is closest to
  now. Nothing found → no suggestion.
- **Using it:** the Start dialog is pre-filled with the event's title (still editable; an
  empty answer is Untitled). Attendees go into the note's frontmatter, and their names go
  to the summary prompt, which should help it name owners and spell names correctly.
- Tests: picking an event from fixture lists (overlapping events, back-to-back meetings,
  early start, no event, all-day and declined events ignored); the dialog default; the
  frontmatter.
- **Built (2026-10-21).** What I learned:
  - **Internet Accounts sync works for a personal Gmail calendar.** EventKit sees its
    events (and a shared family calendar) with titles, times and attendees, and marks
    which attendee is me (`isCurrentUser`), so declined meetings can be skipped. The
    Calendars permission prompt went to NotesCapture.app, as planned.
  - **Missing fields are left out, not null:** Swift's JSONEncoder omits nil optionals
    (an attendee without an email), so the Python side reads every field with a default.
  - **Back-to-back meetings:** "nearest start wins" means at 10:58 the 11:00 meeting is
    suggested over the 10:00 one that hasn't ended yet.
  - **An edited title keeps the attendees:** retitling in the dialog is still that
    meeting. Clearing it drops them: it's an unplanned call, not the calendar's meeting.
  - **Only people are attendees:** Google lists booked rooms and equipment as attendees.
  - **Reading the calendar is never allowed to block recording:** it times out after
    5 s (a permission prompt can hide behind other windows) and happens outside the
    start/stop lock.

**M6 — Turn order.** Found in the second real meeting. Parakeet's sentence segments can
run across long pauses (one 9 s segment held two words) and sometimes come back as a
single unpunctuated, lowercase block of 1½–2 minutes. A segment that starts before the
other speaker's question and continues after it sorts ahead of the question, so answers
appeared before the questions they answered, and merging same-speaker segments folded
interjections into one early-stamped block. The summary model reads the same order, so
this also muddles who said what. Fix: split segments wherever the gap between token
timestamps is ≥ ~1 s (each sentence carries per-token timings), before merging. Also try
a shorter `CHUNK_SECONDS` to see whether it brings back punctuation in the long blocks.
- **Built (2026-10-27).** `ParakeetTranscriber` splits each sentence wherever a word
  starts after a pause of 1 s or more (`PAUSE_SECONDS`), and ends each segment at its last
  word. What I learned, re-transcribing two real meetings (counts only):
  - parakeet-mlx's own `SentenceConfig(silence_gap=…)` splits between word pieces, so it
    can cut a word in two. It also leaves punctuation timed at the end of a pause (about
    a quarter of pauses) at the start of the next segment: 30 segments started with "."
    or "," and 14 were nothing else. Punctuation stays with the words before it instead,
    and a segment's end is its last word, not that late punctuation.
  - Segments over 20 s went from 11 to 2 and from 3 to 0; the longest from 60 s to 23 s.
  - Segments that run through the other side's turn went from 132 to 87 and 22 to 13
    (`silence_gap`: 108 and 19). The rest are mostly overlapping speech with no pause (a
    "yeah" mid-sentence), which splitting can't fix; M8 is for those.
  - 60 s chunks didn't help: the longest segment got longer in both meetings and
    punctuation was no better. Kept 120 s. Neither meeting had an unpunctuated 1½–2
    minute block, so that case is covered only by a synthetic test (`say` with a pause).
  - Only new transcriptions change. Older meetings keep their segments until
    `notes transcribe <id>` is run again.

**M7 — Paragraphs.** Found in the first real meeting: one turn was 2½ minutes in a single
block. Split long turns into paragraphs every 30–60 s, at sentence boundaries.
- **Built (2026-10-28).** `merge` starts a new line for the same speaker at the first
  sentence end once a paragraph has run 30 s, or before a segment that would take it past
  60 s. The transcript shows a continuing paragraph with its timestamp but not the
  speaker's name again. The summary model gets the turn as one line, so a long monologue
  doesn't read as several interjections. On
  three real meetings' stored segments (counts only): turns over a minute went from 4
  and 2 to none, and the longest from 142 s to 51 s. Paragraphs break only between
  segments, so one long unpunctuated segment (from before M6) still makes a 240-word
  paragraph; new transcriptions split at pauses first.

**M8 — Fold backchannels.** Found in the first real meeting: 155 turns in 27 minutes,
many of them one word. Fold short backchannels ("Yeah.", "Okay.") inline instead of giving
each its own turn.
- **Built (2026-10-28).** Short acknowledgment-only runs (at most 2 s and 3 words) fold
  inline when they fit entirely inside the preceding segment from the other speaker.
  Each aside keeps its words, speaker and timestamp, after the containing segment;
  questions, standalone replies and substantive interruptions stay separate. What I learned:
  - **Check whole runs before paragraphing:** a short acknowledgment at the start of a
    longer response must stay with that response. A fixed phrase list and full overlap
    favor leaving uncertain cases alone.
  - **Display and summary need separate views.** Only the readable transcript folds;
    the summary input and number checks retain the original turns. Paragraph breaks
    still depend on the main speaker's text and timing, not the asides.
  - **Read-only replay of 18 stored meetings (counts only):** 133 runs folded; displayed
    speaker changes 1,742 → 1,476 and paragraphs 1,989 → 1,747. No word, attribution or
    insertion-position failures; summary input unchanged byte-for-byte for all 18.
  - **No retranscription needed:** `notes render <id>` uses the saved segments and keeps
    existing summaries. Edited vault files are still left alone. Synthetic tests cover
    overlap boundaries, channel offsets, phrase matching, paragraphs and rerendering.

**Parked experiment (2026-11-03).** The former M9 quoted-figures approach failed
acceptance and remains unbuilt and unadopted. See the pushed
[experiment summary at `00b44a8`](https://github.com/MattMSumner/meeting-notes/commit/00b44a8).
Its implementation stays on the experiment branch; do not merge or cherry-pick it into
these milestones. M8 remains the shipped behavior.

**M9 — Take meeting notes in Obsidian.** Starting a meeting creates and opens a
handwritten note with the meeting title, links to the generated summary and transcript,
and an otherwise empty writing area. Plain bullets and prose need no special syntax.
Stopping still transcribes and automatically summarizes the transcript. Handwritten
notes are not model input in this stage.

- Create the handwritten file beside the summary with a `_handwritten.md` suffix. Keep
  existing summary and transcript filenames, and link the summary back to the writing.
  Create files exclusively and resolve filename collisions without overwriting. Persist
  the actual handwritten-note path with the meeting so later stages use the same file.
- Extend the desktop adapter in `macos.py` to open Obsidian's built-in open URI with an
  encoded absolute path. Use no Obsidian plugin or custom editor.
- Apply the same behavior to background `start` and foreground `record`, creating only
  one handwritten note per meeting. Failure to create or open it reports a clear warning
  without preventing audio capture.
- Never rewrite the handwritten file during stop, recovery, transcription, summarization
  or rendering. Preserve it even if capture fails or produces no speech. Historical
  meetings stay unchanged; absent handwritten-note metadata is valid for older meetings.
  Automatic discovery of renamed or moved handwritten files is outside this stage.
- **Validation:** unit-test creation, filename collisions, URI encoding, opening failures,
  background and foreground starts, recovery and preservation across reruns. Manually
  verify the Obsidian workflow with a synthetic meeting.
- **Acceptance:** the owner can start, type in Obsidian, stop, and find both their unchanged
  writing and the normal generated summary. Re-running existing stages cannot erase the
  writing. This is a planned milestone, not a Built note.

**M10 — Enhance notes with the transcript.** Make notes-guided enhancement explicit.
The 2026-11-13 reviewable draft contract below governs the next first-release design.
It prospectively replaces automatic conflict classification and all-or-nothing semantic
analysis publication. V1–V11 freezes, expectations and failed results remain unchanged;
the existing implementation has not yet adopted this contract.
Stop (including the end of foreground recording) ends capture and transcribes, then reports
that the meeting is ready to enhance; it no longer automatically generates a summary.
Re-running transcription also leaves generation to the explicit enhancement action.

- Add an **Enhance meeting notes** Spotlight shortcut with a chooser of completed,
  transcribed meetings identified by title and time. Selection resolves to a stable
  meeting ID; cancellation does nothing. Add `notes enhance <meeting-id>` and retain
  `notes summarize <meeting-id>` as a compatible entry point to the same generation behavior.
- Snapshot the saved handwritten text when enhancement starts and store that exact input
  alongside the generated result. Later rendering uses the same evidence. Pass handwritten
  notes and transcript as separately labelled inputs; count both in context-size checks.
- Plan a draft Summary and Key points, suggested decisions/actions with evidence, and
  separately attributed handwritten context. Present relevant source passages for review
  instead of automatically declaring conflicts. The draft contract below defines the
  prospective output and partial-failure policy; current V11 output remains unchanged.
  Notes guide emphasis, but omissions do not instruct the model to discard other important
  commitments. Do not silently turn personal observations into spoken agreements or choose
  between conflicting sources.
- Update number checking to distinguish written from spoken evidence. A handwritten number
  is neither automatically invented nor automatically supported by the transcript.
- Preserve the original handwritten file and existing protection for user-edited generated
  summaries. Empty notes permit transcript-only enhancement. A missing or unreadable
  previously associated note is an error, not permission to silently drop that input.
  Older meetings without note metadata remain readable and renderable without migration.
- **Validation:** test chooser cancellation and stable selection, exact input snapshots,
  empty versus missing or unreadable notes, source separation, context limits, number
  checks, preservation and backward compatibility. Manually verify enhancement with a
  synthetic meeting.
- **Quality acceptance:** before inference, freeze a bounded comparison covering sparse
  notes, empty notes, additional written context, conflicting facts and ambiguous dates.
  A successor needs prospective draft-specific criteria before inference, preserving all
  forty existing regression inputs and the original historical verdicts. Passing that
  evaluation and current manual usefulness acceptance remain prerequisites for Built.
  Implementing the workflow alone is insufficient; this update authorizes no model calls.

- **Implementation (2026-11-03; not Built):** explicit enhancement, saved input wrappers,
  source-aware number checks, chooser, per-meeting serialization and unit coverage are
  implemented. Five synthetic comparison pairs, baseline source at `199dd62`, proposed
  prompt/schema/settings, guarded runner and manual rubric are frozen in `evaluation/m10/`.
  No model runs, quality scores or real-meeting evaluation were performed. Decide inference
  budget/repetitions separately. Quality evaluation and manual acceptance remain required.

- **Evaluation (2026-11-03; not Built):** user reported manual Obsidian acceptance
  complete. The approved five-case comparison ran three repetitions per arm (30 summaries,
  30 requests, no corrections/errors). Rubric review found critical conflict qualification
  failures in all three proposed conflict outputs; spoken commitments were preserved.
  Both arms weakened conditional due wording. Full synthetic evidence and per-repetition
  scores: [evaluation report](evaluation/m10/results/report.md). Quality acceptance failed;
  fixes require a new freeze and agreed rerun. No Built note or merge yet.

- **Revision (2026-11-04; not Built):** revised prompt and schema descriptions require
  unresolved conflict references in core sections and complete conditional due phrases.
  Added request-contract and saved-render regression checks. The original scored freeze
  is unchanged; `evaluation/m10/v2/` freezes the candidate with the same five pairs,
  baseline, settings and rubric. Versioned runner selection is available. No v2 inference
  has run; its rerun budget requires separate agreement. Quality acceptance remains failed
  for v1 and pending for v2; manual workflow acceptance was previously reported complete.

- **V2 evaluation (2026-11-04; not Built):** approved rerun produced 30 summaries
  using 32 requests, with no execution errors. Conditional due phrasing passed in 3/3
  proposed cases, but conflict qualification failed in 3/3 and unsupported task deadlines
  appeared in 2/3 empty-note outputs. Five proposed outputs have critical failures; M10
  remains unbuilt. [V2 scores and evidence](evaluation/m10/v2/results/report.md) preserve
  the run, corrections/observability limits and per-repetition assessment. No further
  prompt changes or inference were performed; any next candidate needs a new freeze.

- **Evidence-backed candidate (2026-11-04; not Built):** shared claim IDs and exact source
  spans replace freely repeated model prose. Code controls known-conflict placement,
  checks task-local timing and spoken owner evidence, and retains uncertain timing in
  review warnings. Blocking failures get one shared correction attempt, then preserve
  the prior result. Requests, replies, validation findings and selection are saved with
  successful generation or separately for failures; legacy wrappers still load.
  V3 freezes 13 synthetic cases (five unchanged, eight new) with the same baseline,
  model/settings and six-dimension rubric. Unit tests cover structural checks and saved
  audit rendering; they do not establish entailment or completeness. No v3 model runs
  have occurred. Choose a new inference budget before evaluation and check the new
  failure/review-warning behavior manually. V1/v2 failures remain recorded and unmodified.

- **V3 stage-one evaluation (2026-11-04; not Built):** approved three repetitions with
  a 234-request cap and first-pass quality gate. One repetition across 13 cases and both
  arms used 38 requests (13 baseline, 25 proposed). Baseline published 13/13; proposed
  published 5/13 and blocked 8/13 after correction, regressing commitment completeness.
  Stopped at the agreed gate; no remaining repetitions or candidate tuning. Task/timing
  text coupling and full-line note citations repeatedly prevent valid output; shared-number
  and status-conflict handling succeed in their single published cases. All attempts and
  [scores](evaluation/m10/v3/results/report.md) are preserved; freezes remain unchanged.
  A revised candidate needs a new freeze/budget and new failure/review-warning manual
  acceptance. M10 remains unbuilt.

- **V4 implementation (2026-11-05; not Built):** direct source IDs replace generated claim
  IDs. Code assembles tasks, conservative owners, complete trailing timing and inline review
  evidence. Task prose is suppressed elsewhere; handwritten facts receive sentence IDs.
  Wrapper version 3 preserves original validation for legacy saves. Offline replay of 25
  V3 attempts compiles 23, rejects two and produces review evidence in seven; these are
  not quality scores. A revised-date selection still loses the original commitment and
  leaves obsolete timing in prose. V4 freezes the same 13 cases and baseline/settings.
  No new inference; agree a separate budget and test the new manual review workflow.
  [Replay details](evaluation/m10/v4/replay/README.md) preserve limitations. M10 remains unbuilt.

- **V4 evaluation (2026-11-05; not Built):** approved one repetition across 13 cases and
  both arms, capped at 78 requests. Completed with 36 requests (13 baseline, 23 proposed).
  Baseline produced 13 summaries; V4 produced nine and blocked four. Later timing loses
  its answer; sparse notes omit a spoken cost; unnecessary review obscures simple deadlines.
  The original conflict case retains both accounts correctly in this single pass. Quality
  acceptance failed. [Full scores and attempts](evaluation/m10/v4/results/report.md) are
  preserved, with no tuning or extra inference. Frozen inputs and earlier results remain
  unchanged. Source-ID confusion, context misuse and timing loss need a new revision;
  agree its freeze/budget separately. M10 remains unbuilt, manual V4 acceptance pending.

- **V5 reference repair (2026-11-05; not Built):** explicit commitment IDs and source-bearing
  timing quotes replace overloaded strings; request schemas enumerate available IDs.
  Self-context no longer creates review, later timing evidence survives suppression when
  timing is unassigned, and known conflicts neutralize redundant cross-source prose.
  Unknown/unrelated references still block; valid IDs do not prove semantic selection.
  Wrapper version 4 preserves validation of earlier saves. Offline replay of 23 V4 attempts
  compiles 11, blocks nine and leaves three unmappable; four compiled attempts contain review.
  Revised-date references and missing context remain unresolved. V5 freezes the same inputs,
  baseline, settings and actual per-case schemas. No inference; budget and quality/manual
  acceptance remain separate. [Replay evidence](evaluation/m10/v5/replay/README.md).

- **V5 evaluation (2026-11-05; not Built):** requested one repetition across 13 cases and
  both arms under the same 78-request cap. Completed using 27 requests (13 baseline,
  14 proposed); proposed produced 12 summaries and one block. All proposed references
  conform to the recorded allowed-ID enums. Quality still fails: revised timing selects
  the correction as the task; compiler suppression moves a release decision into unrelated
  review and removes an undisputed price. Sparse also omits a commitment before blocking.
  Conditional timing, later-answer review and written context improve in this single pass.
  [Scores and audit evidence](evaluation/m10/v5/results/report.md) are preserved; no tuning
  or extra inference. Previous freezes/results are unchanged. M10 remains unbuilt; future
  revisions require a new freeze/budget and current review-workflow manual acceptance.

- **V6 compiler preservation (2026-11-05; not Built):** shared prose no longer creates
  timing links. Mixed items preserve unaffected sources as attributed quotes; disputed
  accounts remain unresolved. Original tasks and later timing updates have separate
  references, with backwards links rejected. Model-facing sources omit coordinates;
  saved audits retain them. Numeric correction cannot discard an existing update link.
  Wrapper version 5 preserves original V5/version-4 validation. Offline replay compiles
  11 of 14 saved responses: the release decision and monitoring cost survive, sparse stays
  blocked twice, and reversed timing now blocks instead of becoming a misleading task.
  [V6 freeze and replay](evaluation/m10/v6/README.md) retain the same 13 cases, baseline,
  rubric and settings. All 365 unit tests pass; no inference ran. Budget/repetitions remain
  unset. Semantic selection, completeness, quality and current manual acceptance still
  require evaluation. M10 remains unbuilt.

- **V6 evaluation (2026-11-05; not Built):** requested one repetition of all 13 cases in
  both arms under the same announced 78-request cap. Used 28 requests (13 baseline,
  15 proposed), producing 12 proposed summaries and one block. Release decision, monitoring
  cost, sparse-note completeness and original revised-date task survive in this pass.
  Quality still fails: additional context accompanies an omitted spoken review commitment;
  later timing identifies the correct sources but blocks on cross-statement initial timing
  after a failed correction. Budget conflict also includes an unrelated delivery source.
  [Scores and audit evidence](evaluation/m10/v6/results/report.md) preserve all outputs;
  all prior freezes/results remain unchanged. No tuning or extra inference. All 365 unit
  tests pass. Next design work should examine conservative timing normalization and explicit
  commitment coverage diagnostics offline. M10 remains unbuilt; future revisions need a
  new freeze/budget and current manual review-workflow acceptance.

- **V7 offline repair (2026-11-05; not Built):** exact unique timing quotes from later
  transcript sources become unverified review evidence, never assigned deadlines. A narrow
  first-person task-verb diagnostic flags omitted actions for the existing bounded correction,
  without inventing tasks; negation, uncertainty, quotations and nearby retractions are
  excluded. It does not establish completeness or classify all commitments. Numeric retries
  retain normalized timing links. Wrapper version 6 preserves V6/version-5 validation.
  [V7 freeze and replay](evaluation/m10/v7/README.md) compile 13 of 15 saved attempts:
  both later-timing drafts now review Friday; additional now blocks on the missing task;
  sparse's original invalid draft remains blocked. Same prompt/schema, 13 cases, baseline,
  rubric and model settings. All 395 unit tests pass. No inference; budget/repetitions unset.
  Quality and current manual acceptance remain pending. M10 remains unbuilt.

- **V7 evaluation (2026-11-05; not Built):** requested one repetition of all 13 cases in
  both arms under the announced 78-request cap; used 28 requests (13 baseline, 15 proposed).
  All 13 proposed summaries complete. Omission correction restores the missing review task;
  external Friday timing is preserved in unassigned review. All initial parsed drafts match
  V6; the changed validator/compiler/correction behavior explains the targeted differences.
  [Scores and evidence](evaluation/m10/v7/results/report.md) meet the frozen single-run
  criteria: no observed proposed critical failures or commitment completeness regressions,
  with useful written context. Conflict grouping and polish remain imperfect; conservative
  timing earns partial credit. One repetition and reused synthetic fixtures do not establish
  reliability. All prior artifacts remain unchanged; no tuning or extra inference. Current
  manual review-workflow acceptance remains pending, so M10 stays unbuilt. Broader confidence
  requires separately budgeted repeat/held-out checks. All 395 unit tests pass.

- **Recording safeguard (2026-11-10):** foreground and background recordings now have
  a default one-hour cap, configurable with a positive finite
  `MEETING_NOTES_MAX_RECORDING_SECONDS`. Explicit duration can shorten but not exceed
  the cap. Reaching the limit stops capture cleanly, reports the reason, and transcribes
  without enhancing. Shortcuts inherit the code default and capture configured overrides
  on reinstall. All 410 unit tests pass; no capture code or model contract changed.

- **PR review fixes (2026-11-12; not Built):** orphan capture stays in a durable stopping
  phase until helper exit is confirmed; interrupted or crashed shutdown remains retryable
  and blocks concurrent recording starts. The chooser skips corrupt metadata/transcripts
  individually, warns, and handles corruption during selection. Shared schema enums and
  compact labelled source rows reduce request overhead without dropping source material or
  raising context size. The review's 5,202-word case now fits; a 10,402-word regression
  fixture also fits, but size remains wording/notes/retry dependent. Current transport tests
  cover request limits and malformed responses, separately from legacy compatibility tests.
  All 433 offline unit tests pass. [V8 freeze](evaluation/m10/v8/README.md) preserves the
  output contract and saved validators. No model inference; V7 evidence stays unchanged,
  and V8 quality/manual acceptance remain pending. M10 remains unbuilt.

- **V8 evaluation and independent review (2026-11-12; not Built):** one repetition of 13
  synthetic cases per arm used 29 of the announced 78 requests (13 baseline, 16 proposed).
  Baseline produces 13/13 summaries; V8 produces 11/13, with two initial-request transport
  timeouts. V8 also loses the independent release agreement in the empty-notes case and
  unnecessarily disputes an unrelated task in the status-conflict case. Written-only context
  remains separate in successful cases. [Scores and evidence](evaluation/m10/v8/results/report.md)
  fail completion and no-completeness-regression criteria. All 11 selected summaries replay
  exactly; prior frozen artifacts remain unchanged. No tuning or selective reruns occurred.
  A fresh maximum-effort [review](evaluation/m10/v8/results/pr-review.md) reproduces two P1
  recovery defects involving malformed session/meeting metadata and a P2 partial timing quote
  defect. These remain unfixed and block merging independently of quality. Formatting, lint,
  strict types and all 433 offline unit tests pass. Fixes, separately budgeted evaluation and
  current manual acceptance remain pending; M10 remains unbuilt.

- **Independent review fixes (2026-11-12; not Built):** malformed session recovery uses
  stable file-derived identity rather than a fresh timestamp per read. Session discovery
  includes recordings whose metadata is missing, and title lookup falls back to the meeting
  ID so damaged metadata cannot block capture shutdown. Partial timing quotes leaving temporal
  qualifiers or duration units in the task remain unassigned with the full source for review;
  complete timing quotes retain their qualifiers. New saves use wrapper version 7/grounding-v6,
  while version-6 saves keep the original compiler. Synthetic regressions cover corrupt-session
  claims, concurrent starts, interrupted recovery, damaged metadata with/without audio, timing
  qualifiers and saved-summary compatibility. All 465 unit tests, formatting, lint and strict
  types pass. Frozen evaluation artifacts are unchanged; no inference or new quality claim.
  V8 timeout/omission failures and current manual acceptance remain pending. M10 remains unbuilt.

- **V9 candidate and evaluation (2026-11-12; not Built):** a flat shared source-ID enum
  removes the nested reference union while retaining runtime source-kind checks and complete
  request-size limits. Narrow diagnostics flag uncited explicit agreements and mixed task/fact
  conflicts; prompt guidance clarifies both. No decisions are generated by these diagnostics.
  Wrapper version 8 preserves prior validators, including the qualifier repair in version 7.
  [V9 freeze and offline replay](evaluation/m10/v9/README.md) precede the explicitly approved
  one-repetition, 78-request-cap run. [Results](evaluation/m10/v9/results/report.md) use 26
  requests (13 per arm), with all summaries completing and no corrections/timeouts. The
  independent release agreement and unrelated verification task are retained correctly.
  Quality still fails: a support-price disagreement is not flagged despite both values being
  present. No commitment completeness regression is observed; one repetition cannot establish
  timeout causality or reliability. All 482 offline unit tests, format, lint and strict types
  pass. All prior artifacts remain unchanged. No extra runs or tuning used the unused budget.
  Missed-conflict handling needs a new candidate and separately scoped evaluation. Current
  manual acceptance remains pending; M10 remains unbuilt.

- **V10 offline comparison candidate (2026-11-12; not Built):** a separate pre-summary
  pass partitions note passages into claims, recording subject, quantity/unit, period, scope,
  epistemic status and consistent/additional/conflicting/uncertain outcomes with exact source
  accounts. Code checks text coverage and references, assembles conflicts and retains uncertain
  accounts in visible review. Semantic splitting and classification remain model work; text
  coverage does not prove completeness. Independent tasks/agreements and relative timing retain
  code assembly. Comparison and summary each allow one correction: at most four requests with
  notes, two without; complete request bodies include stage history and selected comparison
  in the unchanged context estimate. New wrapper 9/grounding-v8 atomically saves both stages
  for replay; versions 1–8 retain historical validators. All 539 offline tests, formatting,
  lint and strict types pass; all 340 prior manifest entries remain unchanged. The
  [V10 freeze](evaluation/m10/v10/README.md) records exact source, both prompts, schemas,
  settings, rubric and pre-output expectations for 13 original plus nine new synthetic pairs.
  The new cases are implementer-authored, not independently held out. No inference ran. Added
  cost, case/repetition counts and budgets need separate approval (one full repetition would
  allow 88 baseline + 74 proposed = 162 requests). Quality and current Obsidian acceptance
  remain pending; no Built note or merge.

- **V10 evaluation (2026-11-12; not Built):** the approved one-repetition evaluation of all
  22 pairs per arm used 65 of the 162-request cap (22 baseline, 43 proposed), with no tuning,
  selective reruns or transport errors/timeouts. Baseline publishes 22/22; proposed 17/22.
  The missed support-price conflict now appears with unrelated monitoring and invoice task
  intact; original 13 commitments and the release agreement survive. Quality still fails:
  five new cases block, and unit_disagreement publishes a factual price statement as an
  action. The blocked multi-claim case leaves a spoken invoice commitment unavailable.
  Additional/no-match structure and exact quote separators repeatedly fail; two summary
  cases persistently cite notes in spoken core. Estimate/status uncertainty expectations
  are unmet and no selected comparison uses uncertain. All 17 selected summaries replay
  exactly in wrapper 9; all 340 prior and 42 V10 input manifest entries remain unchanged.
  [Report, scores and attempts](evaluation/m10/v10/results/report.md) preserve stage counts,
  failure evidence and latency (48m44s total). One familiar/implementer-authored repetition
  is not independent reliability evidence. All 539 offline tests, formatting, lint and
  strict types pass. No further inference used the 97 unused requests. Current Obsidian
  acceptance was not advanced because quality failed; M10 remains unbuilt. An offline
  successor needs a fresh contract/freeze and separately scoped evaluation.


### M10 V11 candidate — historical offline sequence, 2026-11-12

Planned 2026-11-12 after V10 failed quality. This is an evaluation candidate within M10,
not milestone M11. Continue on `m10/notes-guided-enhancement` and existing PR #16. This
planning session does not implement or run V11. On resuming, work through the offline
steps below; no further model inference, merge or Built note is authorized. Preserve V1–V10
inputs/results, baseline `199dd62` and the shipped recording safeguards.

1. **Reproduce and specify before changing behavior.** Read V10's report, raw responses and
   expected outcomes. Add regressions from `unit_disagreement`, `multi_claim_notes`,
   `scope_separate`, `periods_separate`, `estimate_approval` and `tentative_confirmed`.
   Record the proposed action-admissibility, claim-span, related-account, uncertainty and
   failure contracts before implementation. Treat the choices below as design direction,
   not a proven algorithm. Keep the two-stage workflow; do not add a model pass to solve
   commitment classification without a separately agreed cost decision.

2. **Reject facts selected as actions first.** Reproduce V10 selecting factual T1 as a task
   before and after summary correction. Specify what source evidence permits a spoken
   commitment and what triggers correction or visible unassigned review. Keep task/owner/
   timing assembly in code; never generate replacement task prose. A model-supplied kind or
   status is not independent proof, and exact quotes/valid IDs alone are insufficient.
   Use a narrowly justified diagnostic or structured commitment evidence with explicit
   limits; do not blacklist fixture strings or require every legitimate promise to start
   with “I will.” Test genuine first/third-person commitments, coordinated and implied
   tasks, factual costs/status, negation, proposals, quotations and retractions. Uncertain
   candidates must not become executable checklist items merely because a source exists.
   Preserve unrelated real tasks and independent agreements during correction.

3. **Move claim span bookkeeping into code.** Prefer exact claim anchors resolved to saved
   source spans, with code retaining separators and original text, over asking the model
   to reproduce an entire punctuation/whitespace partition. Define uniqueness, order,
   overlap, repeated-anchor and uncovered-text rules first. Explicitly define any permitted
   separator/connective gaps and retain them in compiled evidence; never silently discard
   words or treat gaps containing negation, uncertainty or conditions as harmless formatting.
   Test commas, conjunctions, headings, repeated phrases and multiple facts/requests in one
   passage. Coverage must still account for all meaningful note content. A valid span map
   cannot prove atomic semantic splitting or entailment; keep that limitation explicit.

4. **Separate comparison relationships from matching evidence.** Represent related accounts
   with distinct periods/scopes/status without forcing “additional” to erase useful comparison
   context or pretend the accounts agree. Distinguish matching/corroborating, conflicting,
   related-but-distinct and uncertain relations in the contract before choosing fields.
   Written-only material stays notes. Preserve subject, quantity/unit, period, scope and
   epistemic qualifiers; do not infer identity from shared numbers or keywords. Estimate
   versus approval and tentative versus confirmed need visible review where the relation
   is unresolved. Validate blank/literal-null dimensions without inventing absent facts;
   distinguish true absence from missing extraction. Semantic correctness remains an
   evaluation question, even with well-formed dimensions.

5. **Constrain source kinds before summary correction.** Keep conflicts and written context
   code-assembled from comparison evidence. Prefer a simple transcript-only reference
   vocabulary for generated spoken core/actions/timing; remove redundant model-written note
   prose if it serves no purpose. If separate note fields remain, give them their own source
   kind. Avoid rebuilding the nested reference unions previously removed for request size.
   Keep runtime kind/quote/number validation and full-body context accounting on every call.
   Grammar restrictions do not prevent prose from misrepresenting a valid transcript source;
   test that failure too. Preserve source separation through both correction and fallback.

6. **Version, integrate and verify offline.** Preserve wrapper 9 / grounding-v8 and all its
   transitive validation behavior; use new contract/comparison/compiler modules as needed.
   New semantics should use wrapper 10 / grounding-v9, retaining versions 1–9. Do not change
   shared historical model schemas in place. Save selected spans, relations, commitment
   evidence, requests/replies and compilation findings atomically with each new generation.
   Failures preserve the prior successful result; rendering uses saved evidence without
   inference or original-note reads. Keep at most four requests with notes and two without,
   unless a different policy is explicitly agreed before live runs. No transport retries,
   truncation or silent chunking. Exercise context limits on every initial/correction request.
   Update the V10 freeze test that equates frozen source with the current working tree:
   verify manifest/recorded-commit integrity instead, while replaying all 17 historical V10
   results under their original wrapper. Never update a frozen manifest to make tests pass.
   Replays of old replies may compile, block or be unmappable under a new contract; report
   those counts only. Keep authored new-contract fake responses distinct from faithful replay.

7. **Check and freeze a reviewable V11 candidate; stop before inference.** Run formatting,
   lint, strict types and the full offline suite; Swift tests only if capture changes.
   Verify all 396 existing manifest entries unchanged. Freeze source revision, both prompts,
   generic/per-case schemas, settings, fixture hashes, provenance and manual rubric. Retain
   the original 22 pairs and predeclare any additional discriminating cases/expectations.
   Reserve separately authored unseen cases where practical; do not call implementer-authored
   fixtures held out or independent. Freeze expectations before seeing generated outputs.
   Report offline replay limits, maximum calls and context/cost implications. Commit roadmap
   changes separately as `Plan: ...`; keep the handoff current.

8. **Agree and run evaluation separately, then consider manual acceptance.** Choose cases,
   repetitions, per-arm ceilings, total request budget and stopping rules with the user.
   V10's 97 unused requests provide no authorization. Its run took 48m44s, so account for
   latency as well as request count. No tuning/selective reruns inside a scored run. Require
   every agreed output complete, no invented task, no lost spoken commitment/agreement,
   correct source separation, no critical missed/invented conflict and correct uncertainty/
   numeric/date meaning. Inspect both stage evidence and final notes; valid IDs or nonempty
   fields are not success. Replay every selected result and preserve old manifests. Only a
   passing quality gate advances current synthetic Obsidian acceptance; merging still needs
   the owner's authorization and `git shipit`.

For both stages, run formatting, lint, strict types and unit tests before committing;
run Swift tests only if capture code changes. Keep shipped model settings unchanged.
Live transcription, in-place AI editing, custom Obsidian plugins and automatic tracking
of renamed or moved notes are outside this roadmap replacement.

**Offline checkpoint (2026-11-12; M10 remains unbuilt).** V11 source `fb3b130` is
frozen at `e866b10` in [evaluation/m10/v11/](evaluation/m10/v11/README.md). The two-stage
candidate adds source-anchored commitment evidence and narrow retraction/admissibility
diagnostics, code-resolved claim spans/gaps, related-distinct accounts and source-separated
drafts. Wrapper 10 / grounding-v9 binds snapshots, raw attempts, compilation and selection;
runtime/replay share full request accounting and raw failure checks. Independent code
review findings have regression coverage; uncertain partial work stays visible outside
executable checklists. These checks cannot prove semantic correctness or completeness.

Formatting, lint, strict types and 978 offline tests pass; six integration tests excluded.
Capture is unchanged. All 396 historical entries and 17 V10 saved generations verify;
67 new freeze entries include 43 exact runtime/prompt files and 40 per-case schemas.
The original 22 pairs and baseline remain unchanged; 18 authored additions bring V11
to 40 cases. Strict unchanged V10 replies are 0 compiled, 0 blocked, 43 unmappable under
the new wire contract; authored new-contract regressions are separate evidence. No case
is independently held out, and no V11 inference, quality scoring or current manual
Obsidian acceptance ran. Source review and offline success are not a model quality pass.

Next is a separately agreed evaluation: proposed one repetition of all 40 pairs per arm,
with ceilings 160 baseline plus 116 proposed (276 total), unchanged settings, declared
stopping rules and no tuning/selective reruns. This is not approval; account for V10's
48m44s latency and do not reuse its 97 unused requests. Quality, current manual acceptance
and the owner's `shipit` remain required before Built/merge. The current handoff is
[NEXT_SESSION.md](NEXT_SESSION.md).


**Evaluation checkpoint (2026-11-12; M10 remains unbuilt).** The owner approved all forty
frozen synthetic pairs once per arm, capped at 160 baseline + 116 proposed = 276 requests.
The serial run used 40 baseline + 69 proposed = **109 requests** in **98m46s**, with unchanged
model/settings/identity and no tuning or selective reruns. Baseline completed 40/40; V11
published **34/40**, with three comparison blocks and three summary blocks. All eighty slots
and every attempt are retained in [V11 results](evaluation/m10/v11/results/report.md).

Quality failed independently of faithful mechanical replay. One published V11 output calls
12000 cents and 120 dollars conflicting. Three comparison failures make independent invoice
work unavailable in two cases; three summary failures include a partial retraction whose
remaining sending work never reaches publication. The thirty-four published outputs have no
identified invented executable task, but misleading unaccepted-task prose, dimension extraction
and conservative review still have partial findings. Baseline has eight critical semantic
failure cases; a weaker baseline does not relax acceptance.

Two fresh Codex assessors scored shuffled opaque halves against the frozen seven-dimension
rubric; all eighty original scores and packet/key hashes locked before the key join. The Chief
checked source evidence without changing scores. Arm structure can reveal identity and none
of the twenty-two familiar plus eighteen authored cases is independently held out. One run
establishes no reliability. Reporting tools passed separate review after bounded repairs;
these authored checks are separate from fresh model outcomes.

All **396 historical + 67 V11 entries** and seventeen historical wrapper-9 generations verify;
all **34 selected wrapper-10** summaries/audits/warnings roundtrip exactly. Formatting, lint,
strict types and 978 offline tests pass; six integration tests excluded, capture unchanged.
No current manual Obsidian acceptance, Built note or merge ran. The 167 unused requests are
not reused. Next is a separate successor-scope decision based on offline investigation of
unit/relationship semantics, extraction/uncertainty and actual admission/retraction failures,
while preserving genuine work, source meaning, historical evidence and all milestone gates.

### Next: M10 reviewable draft — product reset, 2026-11-13

The owner confirmed: “a draft that saves me time but requires I review it is super useful.”
Optimize the first release for that workflow. Keep local privacy, factual accuracy,
source separation, protected writing and historical evidence. This is a prospective
product decision, not a regrading of V11 or evidence that the simpler design already works.
Current work records the contract and bounded next task; no runtime, prompt, schema,
storage migration, model run, Built note or merge is part of this requirements update.

**First-release output.** Every generated section is visibly an AI draft requiring review.
Summary and key points should be readable without decoding source IDs. Notes can guide
emphasis but remain separately attributed; preserve the original handwritten file and
the exact saved inputs. Source excerpts or links must make meaningful claims easy to check.
Suggested decisions/actions remain ordinary reviewable Markdown, with source/context,
supported owner and full timing qualifiers. A user can promote an action to a checkbox
by editing in Obsidian; this adds no custom plugin, approval database or automatic promotion.
Questions, examples, retractions and unaccepted requests cannot become claimed commitments
merely because the output is a draft. Preserve third-person, implied and conditional work.

Automatic semantic merging and conflict classification are deferred. Relevant written
and spoken passages can be shown together under review, without asserting that they
agree, conflict or resolve each other. For example, 12000 cents versus 120 dollars cannot
be presented as a factual disagreement. Any later arithmetic check needs established
subject, currency/unit, period and scope; lexical overlap alone is insufficient.

**Uncertainty and failure.** All generated content needs user review. A specific
“Needs review” notice identifies known ambiguity; “Unavailable” identifies analysis that
did not finish. Neither ordinary draft text nor absence of a warning means verified truth.
An unavailable optional analysis must not suppress independently usable, source-backed
draft sections or silently hide genuine work. Retain the affected source/context in
focused review, including remaining work after a partial cancellation. Dumping the whole
transcript or saying only “Review needed” does not satisfy useful retention or completion.

Permit an explicitly incomplete draft with section statuses; never present it as complete
analysis. Before integrating this policy, define how each section binds to one saved input
snapshot and generation and how an incomplete draft coexists with prior successful output.
Keep atomic writes and user-edit protection; do not replace protected/previous results
with an unvalidated partial result or silently splice sections from different generations.
Missing/unreadable previously associated notes still stop enhancement; an incomplete input
snapshot is distinct from an optional analysis failure. Empty notes remain supported.

**Quality and usefulness.** A draft label does not excuse invented facts, wrong source
meaning, owners/deadlines, changed quantities, lost conditions or cancelled work presented
as current. Keep these as defects. Require meaningful source-backed access to genuine
undertakings and independent agreements, clear uncertainty and honest section status.
Evaluate readable emphasis and review burden as well as semantic safety. The owner must
find that checking/editing the draft saves work compared with composing the note manually.
Record generation latency and review effort; no numerical latency/review-time target
has been agreed, and no existing case or failed verdict may be dropped to manufacture a pass.

**Bounded next task: offline prototype only.** Build an isolated in-memory/rendering
prototype with authored synthetic responses and no production CLI/pipeline/store changes.
Specify the smallest useful draft contract, source presentation, section states and
prospective partial-result persistence requirements before integrating anything. Avoid
carrying every V11 semantic classification field into the new contract. Demonstrate a
normal draft and graceful, clearly incomplete output; include a failure in one section
that preserves independent valid work without publishing the rejected claim.

Use these ten existing frozen inputs for focused diagnostics: empty, additional,
unit_equivalence, multi_claim_notes, tentative_confirmed, accepted_status_answer,
accepted_request_retracted, cancellation_with_new_task, partial_coordination_retracted
and qualified_external_timing. They are familiar development cases. Retain all forty
unchanged inputs for full regression and map prospective draft criteria explicitly;
do not rewrite their frozen historical expectations. Authored examples, adapting saved
responses and rendering probes are engineering evidence, not fresh model-quality evidence.

Review the prototype and prospective acceptance criteria before any new inference.
Change one capability at a time in a small declared diagnostic experiment, rather than
rerunning two complete arms after each patch. Agree its exact cases, repetitions,
settings, request/time ceilings and stopping rule separately. If an important capability
still fails that bounded test, reassess it before adding more validation machinery.
Reserve fresh independently authored cases where practical for final assessment; keep
their provenance honest. Full regression, passing prospective quality criteria and
current synthetic Obsidian usefulness acceptance still precede Built and owner `shipit`.
Any later private pilot must be separately scoped, keep real data out of this public repo
and report only approved aggregate findings. V11's 167 unused requests authorize no new run.

**Offline prototype checkpoint (2026-11-13; M10 remains unbuilt).** The owner authorized
the bounded prototype. [Ten authored previews](prototypes/reviewable_draft/previews/index.md)
now demonstrate the prospective format on the named unchanged inputs, including a
[normal draft](prototypes/reviewable_draft/previews/additional.md) and an
[unavailable comparison retaining the independent invoice suggestion](prototypes/reviewable_draft/previews/multi_claim_notes.md).
The small immutable model validates snapshot/generation/source bindings; the pure renderer
shows ordinary suggestions, focused review, explicit section states, shared literal
source excerpts and original writing. The demo exporter creates fresh directories only
and records captured-input/fixture/output hashes. No semantic classifier, inference,
production integration or persistence migration is included.

Formatting, lint, strict types and 1016 offline tests pass (38 prototype checks; six
integration tests excluded). All 396 historical + 67 V11 + 23 sealed result entries and
seventeen old wrapper-9 replays remain unchanged. All forty original regression inputs
are retained. Authored responses and rendering tests are engineering evidence, not a
model-quality pass; at this checkpoint the owner had not yet accepted the format or tested
it in Obsidian.

Next, review whether the previews would save editing time, then bound and review the
smallest model-facing contract/isolated generator and declare a separate diagnostic
experiment before any inference. The prototype README records prospective acceptance
and production snapshot/section/prior-output/atomicity/edit-protection requirements;
those integration safeguards have not been implemented by this prototype. No new
request/time budget, numerical review-effort target, Built note or merge is implied.

**Preview feedback and next diagnostic (2026-11-13).** The owner reviewed the normal and
incomplete examples and replied “Yeah these look good!” Record the authored preview
format as approved; generated quality, measured editing effort and current synthetic
Obsidian acceptance remain untested.

The isolated generator preparation uses one response in the small draft contract,
host-bound snapshot/generation identity, code-copied writing and literal source references.
It has no default transport or production integration. Offline fake responses test shape
and failure behavior only; no new semantic compiler or correction pass is added.
The [diagnostic proposal](prototypes/reviewable_draft/EXPERIMENT.md) names six familiar
cases in fixed order: additional, unit_equivalence, accepted_status_answer,
cancellation_with_new_task, partial_coordination_retracted and qualified_external_timing.
Proposed scope is one candidate, one request per case, six total and fifteen minutes,
with unchanged qwen3:30b settings and no baseline, corrections, retries or selective reruns.
Criteria and stopping rules precede outputs. These are proposed limits, not inference
authorization. Review the timed capture driver and freeze exact source/requests/inputs/
identity before seeking execution approval; preparation alone implements no timed run.
Formatting, lint, strict types and 1046 offline tests pass, including 30 new generator
checks. Six integration tests remain excluded; no model request has been sent.
All forty historical inputs and failed verdicts remain unchanged, with the existing
quality, usefulness, persistence and owner `shipit` gates.

**Execution approval (2026-11-13).** The owner replied “I approve” after the Chief specified
at most six local model requests and a fifteen-minute elapsed cap. Finish and independently
review the timed capture driver, freeze the exact source/criteria/inputs/requests/settings
and verified local model identity, then run that declared diagnostic without asking again.
No baseline, corrections, retries, selective reruns or production integration are authorized.
The fifteen-minute clock includes run preflight, metadata, inference and capture; offline
preparation precedes that clock. Preserve all captured failures and unsent slots. No unused
allowance transfers to a second run, and every existing quality/usefulness/shipit gate stays.

**First draft diagnostic checkpoint (2026-11-13; M10 remains unbuilt).** The approved
single-candidate run captured all six cases using six requests in 5m13s, with no retries,
corrections, transport/format errors, unavailable sections, unsent slots or overrun.
Independent source-based assessment and Chief review found four cases meeting criteria,
one critical invented-work case and one noncritical surviving-work criterion failure.
Partial category/source-label/repetition findings remain. All raw replies and exact
findings are retained in the [report](evaluation/m10/reviewable-draft/diagnostic-1/results/report.md).

Source `2934d10` passed independent driver review without formal repairs. The eighteen-entry
freeze was committed/pushed at `1a3aceb` before inference; every selected draft JSON/Markdown
artifact replays exactly. All 486 historical/result entries and forty original regression
inputs remain unchanged. Formatting, lint, strict types and 1109 offline tests pass; six
integration tests excluded, capture unchanged. Engineering completion does not pass quality.

All six requests are used; no inference followed or allowance transferred. Next is an
offline successor-design decision focused on source-faithful action/decision wording and
useful surviving-work extraction. Source-extracted wording or a narrower summary-first
scope are candidates to inspect before adding more semantic validators; no new contract,
implementation or experiment is approved by this checkpoint. Keep the accepted presentation,
old failed verdicts and every persistence/quality/usefulness/owner `shipit` gate. These six
familiar cases and one repetition establish no reliability or measured editing benefit.

**Quoted-selection successor (2026-11-13; offline scope).** The owner said “Great, get it
done!” to the focused faithful-action-extraction recommendation. Implement the small
[quoted contract](prototypes/reviewable_draft/QUOTED.md) while retaining the accepted
presentation. Actions/decisions select literal speech and complete supplied context;
code supplies their display/notices. Reject invented wording, retain independent valid
selections during known-source literal failures and expose incomplete status/focused
evidence. Quotation remains no proof of admissibility, full qualifier coverage or retention.

Use separate modules/capture profile and explicitly authored examples. Leave the first
generator, failed diagnostic, V11 verdict, all forty inputs and sealed evidence unchanged.
Prepare the same six-case diagnostic with a proposed six-request/fifteen-minute cap,
unchanged settings and no retries. Finish implementation, independent review and exact
freeze before requesting new execution approval. This offline authorization grants no
model requests, production integration, current Obsidian acceptance, Built or merge.

**Quoted diagnostic checkpoint (2026-11-13; M10 remains unbuilt).** Implementation and
independent engineering review passed at `9e369ad` without findings/formal repairs. The
nineteen-entry freeze was committed/pushed at `77fd9d3` before the owner approved six
requests / fifteen minutes, no retries. The once-only run stopped after **two requests
in 184.814 seconds (3m05s)**: one compiled draft, one source-reference validation failure
and four unsent cases. No retries, transport/truncation errors, identity drift or overrun.
The four unused slots authorize neither resumption nor another experiment.

The [incomplete report](evaluation/m10/reviewable-draft/diagnostic-2/results/report.md)
preserves both replies, exact failure, all accounting and independent assessment, sealed
by a separate 56-entry result manifest. The completed draft preserves both undertakings
but repeats content heavily. The rejected price response repeats references, selects a
factual price as action/decision and includes writing in a speech-only summary with
speech-only citations. The critical raw source/separation defect was not published in
a compiled draft. No conflict or computed relationship was asserted. Availability,
cancellation/replacement, surviving-work and qualified timing remain untested; no claim
that the original failures are repaired is supported.

All nineteen frozen entries, 486 historical/sealed entries, eighteen first-freeze entries,
157 first-result entries and forty original inputs verify unchanged. All six old drafts,
the one new draft and the new rejection reproduce exactly. Formatting, lint, strict types
and 1234 offline tests pass; six integration tests excluded, capture unchanged. Mechanical
integrity and engineering checks do not pass model quality or establish editing benefit.

Keep the accepted presentation. Before another run, reassess avoidable response-contract
burden and whether work extraction should be evaluated separately from summary generation.
This is a recommendation, not a replacement implementation or new inference permission.
Do not add semantic validators or repeat the same diagnostic by reflex. Any subsequent
candidate needs concrete criteria, review, freeze and fresh request/time approval.
Production integration, full regression, current synthetic Obsidian usefulness, Built
and owner `shipit` remain pending; application behavior still follows V11.

**Actions-alone successor (2026-11-13; authorized offline).** The owner accepted simplifying
the response contract and testing action extraction separately. Implement the
[two-field contract](prototypes/reviewable_draft/ACTIONS.md): literal action selections
and focused review references, without summaries, decisions, model states/notices or
free-form owner/deadline fields. Code supplies status/attribution and canonicalizes benign
known duplicate references only after validating every reference. Preserve the complete
input snapshot and original writing, but exclude writing from this spoken-action request.
Current-work admissibility and useful retention remain capabilities to assess, not code
guarantees. Do not add semantic classifiers or reinterpret historical failed responses.

Prepare/review/freeze the isolated generator, pure action-only inspection, authored
examples and timed capture profile. Proposed diagnostic: the same six familiar cases,
negative controls first, one request each, six requests / fifteen minutes with unchanged
local-model settings and no retries. No new inference budget is granted by this offline
authorization; unused old slots do not transfer. Production integration, summary/decision
quality, full regression, current Obsidian usefulness, Built and owner shipit remain pending.

**Actions-alone preparation checkpoint (2026-11-13; M10 remains unbuilt).** The isolated
generator, pure renderer, capture profile and six authored previews are implemented.
Formatting, lint, strict types and 1335 offline tests pass; six integration tests excluded,
capture unchanged. Independent review passed at `287d85b` after one noncritical accounting
repair: issue-bearing partial results now appear in final incomplete-case accounting.
No findings remain. Ninety-two contract tests, prior hashes/replays/previews, twenty tamper
probes and a read-only in-memory fake capture were independently checked.

The twenty-entry third freeze binds exact reviewed source, original inputs, requests,
snapshots, declaration, settings and verified local identity. Manifest SHA256
`472027ef8be047233a3a8cf75630c922afe28c96b73911b844619c16b33e8bd3`.
All 736 previous entries, all forty inputs, seven old draft replays and the prior rejection
remain exact. Eight historical replies are incompatible with this smaller protocol;
incompatibility and about 58% smaller requests are no semantic, latency or usefulness pass.
No new inference has run and no results directory exists. The complete setup is ready
for a fresh six-request / fifteen-minute execution approval. Record any approval outside
the freeze; do not ask again for an approved run. All prior failed outcomes and production
quality/persistence/usefulness/Built/owner shipit gates remain unchanged.

**Actions-alone evaluation checkpoint (2026-11-13; M10 remains unbuilt).** The owner
replied “yes please!” to the exact frozen six-case / six-request / fifteen-minute run,
no retries. It completed all six captures/decodes/renders using six requests in 247.310
seconds (4m07s), without transport/format/literal failures, mechanically incomplete
results, identity drift, unsent cases or overrun. All six requests are used; no resumption
or further inference followed. Unused time/old allowances authorize no new experiment.

Independent assessment and Chief source checks found five cases meeting prospective
action-only criteria and one **critical retention failure**. Partial cancellation leaves
invoice sending current, but raw actions/review references are empty and the render shows
only a generic notice, without the work or focused context. A complete backend snapshot
does not satisfy useful retention. This differs from the first diagnostic's visibly
retained summary facts; no previous severity or verdict is rewritten. Price/availability
produce no action; replacement sending, full later timing and both independent undertakings
survive in the other cases. Minor attribution/context repetition remains.

The [report](evaluation/m10/reviewable-draft/diagnostic-3/results/report.md) preserves all
six raw replies, exact artifacts/accounting, independent assessment and Chief verification,
sealed by a separate 157-entry result manifest. All twenty current frozen entries and
736 previous entries verify; all forty inputs remain exact. Every new output replays,
including the omission. Formatting, lint, strict types and 1335 offline tests pass; six
integration tests excluded, capture unchanged. Frozen-head Python/Swift CI passed.

One repetition on six familiar inputs and a narrower task establishes no reliability,
summary/decision quality, full-draft improvement, editing-time benefit or current Obsidian
acceptance. Keep the smaller contract as a benchmark; consider a bounded local-model
comparison before more pipeline changes. This is a recommendation, not a new implementation
or inference budget. Do not add quote validators or automatically rerun cases to obtain
a pass. Full regression, production persistence, current usefulness, Built and owner shipit
remain pending. The application still follows V11.

**Local-model screen approved (2026-11-13).** The owner said “Do it!” to preparing/reviewing
a controlled comparison of installed Qwen3.5 9B and Gemma4 12B, using the same six inputs,
prompt, response schema and scoring and reusing diagnostic-3's Qwen3 baseline. This
authorizes one bounded run of **twelve new requests / thirty minutes, no retries**, after
tooling checks, independent review and exact source/input/request/identity freeze. Do not
request that same approval again. Model names will be hidden during meaning assessment;
all eighteen records, including cached baseline and failed/unsent cases, must be graded
and locked before joining the key. Familiar inputs remain familiar, not held out.

The [comparison declaration](prototypes/reviewable_draft/MODEL_COMPARISON.md) fixes serial
model/case order, thinking enabled (supported by both according to read-only metadata),
temperature zero, context 32768, six requests/fifteen minutes per model and a shared
twelve-request/thirty-minute ceiling. Only the model field varies; original action-only
modules and all 913 prior manifest entries remain unchanged. Capture preserves every
attempt/error/partial/unsent slot, with no warm-up, baseline inference, resumption or
configuration repair. Freeze and publish before inference; preparation is outside the run
clock. Fresh examples/repeated runs and broader regression are follow-up decisions, not
part of this budget. No production change, requirements weakening, Built or merge is implied.

**Local-model preparation checkpoint (2026-11-13).** The model-only adapter, bounded
two-arm capture and eighteen-record masking/grade-lock tools are implemented. Independent
review passed at `3275c1d` without findings or formal repairs; formatting, lint, strict types
and 1386 offline tests pass, six integration tests excluded. All 913 prior entries and
baseline raw/request/result/render bindings remain exact. Both local configurations were
rechecked through metadata only; no inference has run for this screen yet.

The [thirty-entry freeze](evaluation/m10/reviewable-draft/model-comparison-1/manifest.json)
pins exact source, identities, baseline evidence, declaration, inputs/snapshots/settings
and twelve model-only packets; manifest SHA256
`0c08baba4e1a1524f7ba8fa8b8c74e1a2b4b38fb8cc6798dd3c28c356d450c7d`.
Commit/push before executing the already approved twelve-request/thirty-minute run once;
do not request the same approval again. No new application behavior, quality acceptance,
follow-up test budget, Built or merge is implied by engineering preparation.

**Local-model evaluation checkpoint (2026-11-13; M10 remains unbuilt).** The approved
once-only screen used five new requests in 1381.014 seconds (23m01s), with no retries or
arm/global overrun. Qwen3.5 completed the price case then timed out on availability;
four cases were unsent. Gemma4 completed price/availability then timed out on partial
withdrawal; three cases were unsent. Both affected arms stopped at their first fixed
600-second client timeout. No resumption, configuration repair or model switch followed.
The seven unused slots authorize nothing further.

All eighteen opaque records, including six cached baseline, two failed and seven unsent
cases, were graded independently with names/technical identifiers withheld. Every grade
locked before joining the original pinned key. All three returned challenger outputs meet
their negative-control criteria; Qwen3.5 has five incomplete cases and Gemma4 four. The
cached baseline remains five passes/one critical retention failure. No challenger supplied
positive work-retention/timing evidence. Timeouts are operational incompleteness, not proof
of wrong missing answers. Familiar inputs, one repetition and incomplete coverage establish
no reliability, full-draft improvement, editing-time benefit or Obsidian acceptance.

The [report](evaluation/m10/reviewable-draft/model-comparison-1/analysis/report.md) preserves
raw captures/timeouts, exact inventory, technical verification, the masked packet, locked
grades, identity key and joined assessment under a final seal. All 913 prior entries,
thirty current freeze entries and forty original inputs remain exact. Three new outputs
and all cached baseline artifacts replay. Source/request/config/identity gates passed;
five POSTs and twenty captured metadata GETs are accounted for.

Format/lint/strict types and 1386 offline tests pass; six integration tests excluded,
capture unchanged. CI found a test fixture requiring old Git objects absent in shallow
checkouts; fixture-only fix `0e34921` reads committed frozen baseline sources. Depth-one
collection passes all51newtests. No frozen runtime or model request changed for that repair.

Keep the existing baseline. A small generation/runtime configuration investigation should
precede another quality comparison or pipeline work; thinking mode is a possible variable,
not a proven timeout cause. This is a recommendation, not new configuration/inference
permission. Fresh cases/repeats, broader regression, production persistence, current
usefulness, Built and owner shipit remain pending; application behavior stays V11.

**Offline runtime investigation checkpoint (2026-11-25; M10 remains unbuilt).** The owner
asked to start the recommended investigation. Read-only analysis of eleven saved replies/
attempts and 505 overlapping manifest entries found no drift and ran zero new model calls.
Both timeouts lack headers/body bytes and server timings; their cause remains unproven.
The completed Qwen3.5 request has 17,084 thinking characters for a 37-character answer,
while successful older baseline replies also have long traces. Returned prompt-cache
counts differ, and a saved residency snapshot cannot diagnose a timeout. The 4096 reply
reserve is a pre-send guard, not an explicit server output-token cap.

The [report](evaluation/m10/reviewable-draft/runtime-investigation-1/report.md) separates
observations from hypotheses and saves exact prospective requests. Proposed first probe:
one Qwen3.5 availability case, fresh false/true thinking pair with streaming held fixed,
two requests / seven minutes total / 180 seconds per generation, no retries. Stop the
whole probe on a timeout or other declared failure; server cancellation is unguaranteed.
This can inspect a prospective setting effect, not establish the old cause or product
quality. A separate streaming collector needs offline preparation, tests, independent
review and exact freeze before requesting execution approval. No fresh inference budget
has been agreed; old unused allowances transfer nothing. Production behavior, historical
failures, full regression, persistence/usefulness, Built and owner `shipit` gates remain.

**Streaming probe approved (2026-11-25).** The owner said “Great, run the test” to the
proposed one-case Qwen3.5 false/true pair with streaming held fixed: two generation
requests, seven minutes overall, 180 seconds per generation, no retries. Prepare,
test, independently review and publish the exact freeze before executing once; do not
request the same approval again. Preparation is outside the run clock; all validation,
metadata, loading, capture, saving and cleanup during execution count toward 420 seconds.
Stop the entire probe on the first declared failure. Unused slots authorize no retry,
resumption, different case or other model. No production or quality acceptance follows.

Read-only preparation found Ollama 0.40.13, versus the historical 0.40.9; the model digest
and boolean thinking controls match. The version difference was disclosed. Freeze the
installed version and relevant defaults for both fresh requests without changing the
service/model. Treat this as a prospective setting test on the installed runtime, not
reproduction or diagnosis of the old failure. No generation has run at this checkpoint.
Current quality defects, immutable history, production safeguards/usefulness, Built and
the owner `shipit` gate remain unchanged.

**Streaming preparation checkpoint (2026-11-25; M10 remains unbuilt).** The separate
collector/profile and 103 authored offline tests are implemented at `58bf14f`. Two
consolidated repair rounds resolved timing, interruption and accounting issues before
inference; independent final engineering review passed with no remaining findings.
Format/lint/strict types and 1489 offline tests pass; six integration tests excluded.
Production code is unchanged and all 1182 prior tracked evaluation/prototype files
verify byte-exact.

The [36-file freeze](evaluation/m10/reviewable-draft/runtime-probe-1/manifest.json)
binds exact reviewed source, tests, original inputs/proposal, complete selected snapshot,
actual request bytes, identity/defaults and host generation IDs. Manifest SHA256
`d459841b61df3ed2ecdab8e9866b7da280b2744707c56b4d2b574e7d1e4b22f2`;
generation `runtime-probe-956c51abc1a849aa9eeccee33793ceb7`. Independent read-only
validation passes, with no HTTP on import/freeze/validation and no generation yet.
Publish the exact freeze before the approved once-only run; do not request that
approval again. The fresh pair pins the disclosed installed 0.40.13 runtime.

Timestamped raw chunks and partial progress remain separate from valid complete
drafts. Single-use capture stops on its first declared failure and records conservative
attempt/unsent accounting. `manifest.json.accounting` is the explicit authority;
`final.json` is a pre-save snapshot, and post-seal/full-call wall observations remain
separate. A late overrun cannot silently become success. Save all later analysis outside
the strict freeze/capture inventories. No production integration, quality success,
Built or merge follows from engineering preparation.

**Streaming execution checkpoint (2026-11-25; M10 remains unbuilt).** The approved
once-only pair completed in 104.676 seconds, consuming both generation requests with
no retries, failures, unsent slots or overruns. The exact freeze was committed/pushed
at `a5f0e64` before inference. Independent read-only post-run audit passed all 36 frozen
artifacts plus manifest, 114 captured artifacts plus manifest, request/snapshot/identity
bindings, stream/decoder/render replay and final wall accounting. Fourteen HTTP200
exchanges account for two generation requests and twelve metadata requests; all four
identity/default gate sets match disclosed Ollama 0.40.13 and the frozen model digest.
All 1182 prior tracked evaluation/prototype files remain exact.

The [report](evaluation/m10/reviewable-draft/runtime-probe-1-analysis/report.md) records
false HTTP11.539s/load9.384s/output-evaluation0.864s/zero thinking characters, versus
true HTTP91.687s/load0.003s/output-evaluation91.566s/13,509 thinking characters. Both
meet the unchanged availability/no-action criterion; false adds two unnecessary focused
review passages, true none. This is one ordered negative-control pair with differing
load/cache conditions and returned prompt counts. It neither reproduces the old
0.40.9/non-streaming conditions nor establishes their timeout cause, reliability,
work-retention quality or a model switch. Captures remain immutable; later assessment,
launch evidence and final seal live in the sibling analysis directory.

Format/lint/strict types and 1489 offline tests pass; six integration tests excluded.
Keep the baseline and production behavior. A positive work-retention check with thinking
disabled is a possible next step requiring separately agreed scope and execution budget.
No further inference is authorized; unused wall time grants nothing. Broader quality,
regression, production persistence/edit protection, current Obsidian usefulness, Built
and owner `shipit` gates remain pending. PR #16 is not ready to merge.

**Work-retention experiment approved (2026-11-25).** The owner said “Great, run the
experiment” to the proposed focused check: one repetition each of partial withdrawal,
cancellation with replacement, qualified timing and additional undertakings, in that
order. Use `qwen3.5:9b-q4_K_M`, thinking disabled, streaming enabled and unchanged
actions prompt/schema/decoder/renderer, temperature0 and context32768. At most four
generation requests / 900 seconds overall / 180 seconds per generation, no retries.
Prepare, test, independently review and publish the exact separate freeze before
executing once; do not ask for the same approval again. Preparation is outside the
run clock; in-run validation, metadata, loading, capture, saving and cleanup count.
Stop on the first technical failure/deadline/drift or critical semantic defect once
identified; independent meaning assessment may follow capture. Unused calls transfer
nothing and never authorize resumption.

Surviving work must remain discoverable as a supported suggestion or focused review
with complete relevant context, attribution and timing qualifiers. Cancelled review
cannot become current; remaining invoice sending must survive partial withdrawal.
Replacement cannot invent a due date; qualified timing must retain not-before/next/
finance context; additional must retain both genuine undertakings and separate writing.
Generic disclaimers/transcript dumps alone do not pass. Familiar cases/one repetition/
action-only scope establish no broader draft quality or reliability. Further cases,
repetitions and full40 regression remain later separately scoped decisions. No production
integration, model switch, Built, manual acceptance or merge is authorized by this run.

**Work-retention outcome (2026-11-25; M10 remains unbuilt).** The approved once-only
experiment stopped in 15.867782917 seconds after three generation requests: two complete
rendered drafts, one literal-selection failure and one unsent case. No retries, timeouts,
overgeneration, overruns or artifact errors. Source `af210c0` passed independent review
without findings or repair rounds, and both required full suites pass1555/6excluded on
identical bytes; 66 new offline tests. The 48-artifact freeze was committed/pushed at
`9dba718` before inference, binding unchanged prompt/decoder, complete snapshots,
actual four requests and Ollama0.40.13 identity/defaults. Capture has171artifacts plus
manifest; all1347prior tracked evaluation/prototype files remain exact. Independent
capture audit verifies21HTTP200 exchanges, six identity/default gates, all sent/unsent
bindings, raw/decoder/render replay, child cleanup and exact sealed/returned accounting.

The [source-based assessment](evaluation/m10/reviewable-draft/retention-probe-1-analysis/report.md)
finds one critical defect: partial withdrawal keeps sending discoverable but includes
cancelled review under Suggested actions; visible withdrawal context does not remove
that cancelled component. Replacement meets its criterion because the retraction is
inline, with noncritical broad quotation/repeated review. Qualified timing concatenates
two passages into one primary-source quotation, triggering quote_absent and no draft;
full timing qualifiers are present in the attempted reply, not proven omitted. Additional
undertakings are unsent, with no quality evidence. No semantic assessment completed during
capture; the first detected in-run failure was the literal rejection before case four.
Later assessment preserves every already-captured artifact. Familiar cases/one repetition/
action-only evidence is neither reliability nor broader quality. Old scores are unchanged.

Keep the baseline and production behavior. Reassess current-action span selection and
separate supporting passages from primary quotations before another run; additional
literal validators cannot detect the observed currentness error. Do not relax the decoder,
repair saved quotes or selectively rerun failures. This once-only allowance is closed;
unused slot/time authorizes nothing. Further experiments need new scope/budget. Broader
cases/repetitions, full40 regression, full-draft quality, persistence/edit protection,
current synthetic Obsidian usefulness, Built and owner shipit gates remain pending.

**Offline contract reassessment (2026-11-25; proposal only).** The owner said “Ok,
lets reassess” after the failed work-retention check. Offline inspection distinguishes
missing surviving work, cancelled work selected as current, and a cross-turn quotation
that fails literal provenance despite retaining the timing qualifier. The current prompt
already states the key rules; another wording change is an untested hypothesis, and more
literal validation cannot detect a literal-but-cancelled selection. No new model calls,
live metadata, runtime/production changes or regrading ran.

The [proposal](prototypes/reviewable_draft/work-review-proposal/README.md) recommends
inspecting complete speech groups selected only by reference. Code would copy exact
original turns and separate writing; the user would decide current work and write/promote
tasks. No generated quote/title/owner/deadline/currentness field. This would change the
work-review promise, rather than repair the old action extractor. Missed work, missing
conditions/withdrawals, wrong grouping, excessive review material and usefulness remain
empirical; valid references or a full-transcript annex cannot pass them automatically.

Seven authored work-section examples preserve complete sources and writing: six familiar
development inputs and one separately Chief-authored longer input, not held out. The
longer preview manually selects four of sixteen turns in two groups, retaining partial
withdrawal/full timing and an independent conditional task. Counts illustrate the sketch,
not model retrieval performance or saved editing time. Independent critique found no
necessary corrections; all 1581 prior tracked evaluation/prototype files remain exact and
all 1555 offline tests pass, six integration tests excluded, with unchanged source.

The owner preference between focused passages with manual resolution and concise supported
action bullets is pending; an unanswered optional question is not acceptance. Keep the
previous product requirements until that decision. A chosen direction would need an
isolated offline prototype before separately scoped model evaluation. This proposal
authorizes no implementation, inference, model switch, full-draft quality acceptance,
Built or merge. Summary/decisions, full40 regression, persistence/edit protection and
current synthetic Obsidian usefulness remain separate gates; old failed grades stand.

**Passage-review direction accepted (2026-11-26).** The owner replied “This works!”
to the authored examples and the choice between focused source passages and concise
suggested-action bullets. Focused passages with manual current-work resolution and
task promotion are useful enough for the first work-review section; do not request
that format decision again. The seven examples remain authored, not model outputs
or proof of saved effort. Relevance, complete context, independent-work coverage and
review burden still need evaluation. Existing failed action-only grades stand.

The next bounded task would be an isolated offline reference-group/result/renderer
prototype before any separately scoped model evaluation. This feedback introduces
no runtime/production change, model switch, inference budget, quality pass, Built or
merge. Full-draft summary/decisions, full40 regression, persistence/edit protection
and current synthetic Obsidian usefulness remain separate gates.

**Offline passage prototype authorized (2026-11-26).** The owner said “Right, lets
do it” after accepting the passage-review direction. Implement a separate, isolated
reference-group/result/renderer prototype with complete snapshot/host generation
binding, strict groups-only references, faithful source-order copying, separate
writing, and honest empty/incomplete/unavailable host states. Include reproducible
authored previews and meaningful integrity/failure tests. Preparation remains
model-neutral and transport-free; do not alter old action semantics or relabel
failed model outputs. No live metadata, model requests, production integration,
model switch, quality pass, Built or merge is authorized. Evaluation scope/budget/
freeze and the existing full-draft/persistence/usefulness gates remain separate.

**Offline passage prototype implemented (2026-11-26; M10 remains unbuilt).** Source
`175cde2d10c08e430ad3da464a2dc7f7c7105ae2` adds the separate immutable prepared input,
reference groups/result and literal renderer; it is integrated unchanged as an ancestor.
The model-neutral payload has messages/schema only, with strict groups-only content.
All supplied speech references validate before duplicate cleanup; original source order
and distinct overlapping groups are preserved. Complete input and host generation binding
rejects migrated/tampered records. Rendering uses saved complete turns and original writing,
with no current-task, generated quote/title/owner/deadline or semantic-quality claim.
Explicit host incomplete/unavailable routes preserve valid independent groups or no groups
respectively, without salvaging malformed replies or claiming an empty selection proves
absence of work. Existing actions and production semantics are unchanged.

The [new authored preview bundle](prototypes/reviewable_draft/work-review-previews/index.md)
contains seven normal/empty examples and two labeled host-failure demonstrations. All 13
artifacts reproduce byte-for-byte, with twelve manifest output hashes and complete snapshot/
generation/group provenance in JSON. The exporter validates inputs first and creates only
new directories; existing edits, output symlinks and symlink parents are refused. Its
manifest is authored-example provenance, not production persistence or a runtime freeze.
Six inputs remain familiar; the longer input is Chief-authored/not held out. No model
selection, saved-effort or quality improvement follows from these authored outputs.

Independent exact-commit review passes with no findings/repair rounds. Formatting, lint,
strict types and 1621 offline tests pass; six integration tests excluded, 66 new targeted
tests pass.
Both worker and Chief full suites use source-identical bytes; Chief also independently
regenerated all 13 artifacts. All prior input/model evidence/grades and original authored
example bytes remain exact; the current proposal README only gains implementation status.
No inference/live metadata, model switch, production integration, Built or merge ran.
A future model check needs separately agreed criteria/budget and reviewed execution freeze;
full40 regression, summaries/decisions, persistence/edit protection and current Obsidian
usefulness remain separate gates.

**Passage-selection experiment authorized (2026-11-26).** The owner said “Ok, run
those examples and fix CI!” to one pass over the seven existing synthetic examples.
Use the accepted groups-only prompt/schema/decoder/renderer, with Qwen3.5 thinking
false, streaming true, temperature0 and context32768. Limits: seven generation
requests, 1500 seconds overall, 180 seconds per generation, no retries. A Chief-owned
meaning review follows each rendered selection before another request; stop on invalid
output, an identified critical selection defect, or transport/identity/storage/deadline
failure. Missing work, full withdrawal/timing context, grouping, relevance and review
burden are assessed separately from source/reference integrity. Freeze the reviewed
execution profile and prospective criteria before the once-only run. These familiar
examples and one repetition establish initial feasibility at most; no reliability,
saved effort, production integration, model switch, historical regrading, Built or
merge follows. Previous unused allowances remain closed. Investigate and rerun the
cancelled Python CI job separately; change workflow code only if evidence requires it.

**Passage-selection experiment stopped (2026-11-26; M10 remains unbuilt).** The
[report](evaluation/m10/reviewable-draft/work-review-probe-1-analysis/report.md)
records one Qwen3.5 request and a27.252second full-call wall, including Chief review.
The first reply is valid groups-only JSON with an empty selection: surviving invoice
sending and its original/withdrawal context are absent from the selected view. The
Chief agent identified this critical omission at the first review gate and stopped
before the six later requests. Independent saved-evidence source-meaning assessment
agrees. Those six cases are incomplete/unsent, not wrong-answer grades. The allowance
is closed; no retry, resumption, replacement or unused-slot transfer is authorized.

Exact collector source67f0251 is integrated unchanged as an ancestor; independent
engineering acceptance has no findings or repair rounds. Targeted104 and both full
offline suites pass1725tests with6integration tests excluded, plus formatting/lint/
strict types. The75artifact freeze was committed/pushed at a81f7dd before inference.
Capture integrity passes:66artifacts plus manifest, one generation/six metadata HTTP200
exchanges, two identity/default gate sets match, strict stream/decode/render replay,
saved seal equals returned accounting, no errors/retries/overruns. All1610prior tracked
evaluation/prototype files remain exact. This validates a correctly stopped incomplete
capture and identifies a new retrieval failure; the accepted authored presentation and
offline integrity do not establish automatic coverage or usefulness. Historical grades,
productionV11, full-draft/full40/persistence/usefulness and merge gates remain unchanged.

The cancelled Python CI job had no hosted runner assignment or executed steps; GitHub
reported capacity constraints. Its rerun passes Python and Swift without workflow edits.

**Thinking-enabled selection diagnostic authorized (2026-11-26).** The owner said
“Great, do it!” to three unchanged synthetic cases in order: `front_loaded_timing`
(clear commitment), the failed `partial_coordination_retracted`, and
`accepted_status_answer` (availability-only negative). Keep the accepted prompt,
schema and renderer; same Qwen3.5 model/options/streaming, with `think:true`. Caps:
three generation requests, 600 seconds overall, 180 seconds each, no retries. Chief
agent source-meaning review follows every valid render before continuation; stop on
an identified critical defect or technical/deadline failure. Freeze criteria/source/
wire/snapshot bindings before one execution. The previous false result stays cached
and unchanged; a single familiar contrast cannot prove causality or reliability.
Earlier allowances remain closed. No production integration, historical regrading,
model switch, full-draft/full40 acceptance, M10 Built or merge is authorized.

**Thinking-enabled diagnostic incomplete (2026-11-26; M10 remains unbuilt).** The
[report](evaluation/m10/reviewable-draft/work-review-thinking-1-analysis/report.md)
records one attempted generation and a 180.454-second full-call wall. The clear
commitment control hit its 180-second generation deadline while streaming thinking,
with zero answer content and no terminal done/stop. Its 5700 complete NDJSON records
contain 26184 thinking characters; no result, render, callback or meaning review was
reached. The partial-withdrawal case and availability control remain unsent. All three
semantic outcomes are incomplete and ungraded; no completed-answer omission or pass
is inferred. The cached false failure and new prepared partial request differ only
by thinking, but no new partial response exists for a matched comparison. No retry,
resumption, replacement, unused-slot transfer or further inference is authorized.

Source 78bcaf8 is integrated unchanged after independent engineering acceptance with
no findings or repairs. Targeted 129 and both source-identical full suites pass 1854
tests, six integration tests excluded, plus formatting/lint/strict types. The 76-artifact
freeze was committed/pushed at 10e099b before inference. Independent capture audit passes:
38 artifacts plus manifest, three completed metadata calls and one HTTP200 thinking
stream that timed out; one before identity set matches, all four children reaped, only
the generation child killed. Its reported local cleanup overrun is 0.006734 seconds;
global 600-second overrun is zero. Seal and returned accounting agree; original 1766
evaluation/prototype hashes remain exact. Source fidelity and correct stopping establish
no completed selection quality, causal benefit or reliability. Historical grades,
production V11, remaining quality/persistence/usefulness and merge gates are unchanged.

**Temperature comparison authorized (2026-11-26).** After read-only stream and
upstream research, the owner said “Great, do the temperature comparison.” Use the same
original `front_loaded_timing` control twice, in fixed order temperature0 then1, with
the accepted work-review prompt/schema/renderer, same Qwen3.5 digest/runtime, thinking
and streaming enabled, context32768, and a common **new** `num_predict=4096` cap.
Limits: two generation requests,600seconds overall,180seconds per generation,10seconds
per metadata exchange, no retries, one observation per temperature. The arms differ
only in temperature; the older uncapped timeout is context, not a matched control.

A strict EOF terminal `done_reason=length` with returned `eval_count=4096` is anticipated
censored evidence: retain stream/counters, publish no accepted answer or render, and
continue only after exact post-call identity/default and artifact checks. A stop answer
requires unchanged strict decoding/rendering and bounded Chief source-meaning review;
a critical defect or technical/identity/storage/deadline failure stops all later slots.
Capture completeness is separate from answer and semantic completeness. Freeze the
reviewed source, exact wires and prospective criteria before the once-only run. Record
read-only thermal severity and aggregate memory/load alongside generation; unavailable
temperature/GPU-clock channels remain explicit. One familiar case, fixed order, cold-load/
cache effects and one observation per arm establish no causal proof or reliability.
All older allowances remain closed; no new format-control requests, settings/service
changes, historical regrading, production integration, model switch, full40/full-draft
acceptance, M10 Built or merge is authorized.

**Temperature comparison stopped (2026-11-26; M10 remains unbuilt).** The
[report](evaluation/m10/reviewable-draft/work-review-temperature-1-analysis/report.md)
records both authorized observations and a238.320second full-call wall. Temperature0
returned a strict length terminal at4096output tokens,17131thinking characters and
zero answer content; no result/render/meaning review exists and its semantic grade
is incomplete. Temperature1 returned a strict stop below the cap at3130output tokens
in86.369seconds of HTTP wall, but selected groups=[] for the clear undertaking and
its NextTuesday timing. The Chief identified that completed-answer omission as critical,
and independent source-meaning review agrees. The generic empty-selection notice cannot
satisfy coverage. No retry, resumption, replacement, additional format-control request
or unused-slot transfer is authorized; this new allowance is closed.

Both generation transports completed, with14HTTP200 exchanges,4matching before/after
identity/default gates, all14children reaped and no errors/timeouts/overruns. Independent
capture/telemetry integrity audit passes. The declared capture/answer/semantic complete
flags are false because the final meaning gate failed; they do not imply missing raw
capture evidence. All120recorded OS thermal severity samples are nominal. Memory
pressure varied through normal/warning dispatch codes; temperature/GPU frequency were
unavailable, and no thermal, memory, sampling or reliability cause is established.
The fixed order has cold-load/cache and stochastic/host-state differences; the old
uncapped timeout is not a matched control. Temperature1 terminated in this observation
but did not fix selection quality.

Exact source8a1c682 is integrated unchanged after one consolidated engineering repair
round; independent formal review has no remaining findings. Targeted189 and the exact-
source full offline suite pass2043tests with6integration tests excluded, plus format/
lint/strict types. The70artifact freeze plus manifest was published atf9f7ea4 before
inference; capture is114artifacts plus manifest, with authoritative seal/returned
accounting equality and separate post-seal/full-call timing. All1895prior evaluation/
prototype files remain exact. Historical grades, productionV11, remaining full-draft/
full40/persistence/edit protection/usefulness and the owner's merge gate are unchanged.

**M11 — Synthetic evaluation set.** Two or three more made-up transcripts with
known-correct notes, beside the golden and numbers ones, so prompts and models are
compared on tests rather than by eye on real meetings: stance (a "maybe" turned into a
decision) and action-item owners.

**M12 — Stretch.** Diarization of the "them" channel; a vocabulary prompt built from my
jargon list; FLAC; auto-start when Zoom joins a call.

---

## macOS permissions

| Permission | Who gets it | Needed for |
|---|---|---|
| Microphone | Handy; `notes-capture` (itself, via disclaim) | Dictation; "me" channel |
| System Audio Recording Only (Privacy & Security → Screen & System Audio Recording) | `notes-capture` (itself, via disclaim). Ghostty can't get it: it has no usage description, so the request is silently denied | "Them" channel |
| Accessibility | Handy | Pasting dictated text |
| Calendars (Full Access) | `notes-capture` (itself, via disclaim) | Meeting titles/attendees (M5) |

Because of the disclaim relaunch, grants go to `notes-capture` itself, not Ghostty, so
other programs run in Ghostty don't inherit them.

---

## Phase 0 — Handy (in progress)

- [x] Install (`brew install --cask handy`) and grant Microphone + Accessibility
- [ ] Model: Parakeet Unified EN 0.6B first; try Whisper Turbo for a day to compare
- [ ] Hotkey: hold-to-talk, on a chord that doesn't clash with Ghostty or Claude Code
      (avoid Esc, Ctrl-C, Ctrl-R)
- [ ] Turn off any trailing newline / auto-submit; check whether Handy can restore the
      clipboard after pasting
- [ ] If pastes get dropped in Ghostty: try Debug → Reliable Paste (Beta)
- Practice:
  1. Narrate a bug as if to a pair partner, then fix the transcript by hand
  2. Do one real task fully by voice
  3. Dictate structured lists ("three things: first…")
  4. Keep a jargon list of words it gets wrong → becomes the notetaker's vocabulary prompt

---

## Open questions

- Exclude list for the global tap (e.g. Music, Spotify)? Probably later, if noise turns out
  to be a problem.

---

## Original brief

I want to build a personal, local-first meeting notetaker for my Mac. Help me plan it before we write any code.

My machine: MacBook Pro 14" M4 Pro, 48 GB RAM, macOS Tahoe 26.7.

Phase 0 — get comfortable with Handy first:
I've never used Handy (https://github.com/cjpais/Handy), a free, open source, offline speech-to-text app. My first goal is to get it installed and become comfortable using it to talk to Claude Code in the terminal, before we build anything. Help me:
- Install and configure it (permissions, model choice, hotkey, push-to-talk vs toggle)
- Make it work well in my terminal with Claude Code, including any paste or clipboard quirks
- Suggest a few practice exercises so dictating prompts becomes natural
I'm not planning to fork Handy, but its model choices and architecture may be useful reference for the notetaker.

Then, the notetaker. What I want it to do:
1. Start/stop recording with a hotkey or CLI command
2. Capture BOTH my mic and the other side of the call (Zoom, Google Meet in a browser, etc.)
3. Transcribe locally after the meeting (whisper.cpp and/or Parakeet — the same model family Handy uses)
4. Summarize the transcript into markdown with a local model (Ollama/MLX): summary, decisions, action items
5. Save it to a notes folder with a sensible filename (date + meeting title)

Preferences:
- Everything runs locally; no audio or transcripts leave my machine
- Simple over clever: a CLI tool, not a GUI app, at least for v1
- Speaker separation can be crude ("me" vs "them" via separate audio channels) — real diarization is a stretch goal

What I want from you in planning:
- Talk through technology choices for the core glue with me, with tradeoffs, rather than picking one for me
- Research the current best way to capture system audio on macOS Tahoe (Core Audio process taps vs ScreenCaptureKit vs BlackHole) and recommend one, with tradeoffs
- Propose an architecture and the smallest end-to-end v1
- Identify the riskiest piece and suggest a throwaway spike to de-risk it first
- Plan the build as small, shippable milestones, each with tests, so I have something working end-to-end as early as possible
- Call out macOS permissions I'll need to grant
- Ask me clarifying questions before finalizing anything

**Schema-grounded prompt diagnostic authorized (2026-11-26).** The owner said
“Great do it” to the proposed three-case diagnostic: `front_loaded_timing`,
`partial_coordination_retracted`, then `accepted_status_answer`, once in that order.
Append the exact existing per-case JSON schema to the accepted system prompt, with
a neutral label; no expected-answer examples or forced nonempty output. The API
format schema, original inputs, decoder and renderer stay unchanged. Keep Qwen3.5,
thinking/streaming true, temperature 1, context 32768 and num_predict 4096 fixed.

Limits are three generation requests maximum, 540 seconds overall, 180 seconds each,
10 seconds per metadata exchange and zero retries. Chief source-meaning review is
required after every valid render before the next request. Stop at the first
identified critical defect, technical/deadline failure or length-censored answer;
retain raw partial/censored evidence but publish no partial answer as a draft. Freeze
the reviewed source, request hashes, complete snapshots and prospective criteria
before one execution. Old allowances remain closed. A single familiar run can test
feasibility but proves no causal improvement, reliability or saved review effort.
No service/config/model change, schema relaxation, historical regrading, production
integration, full40/full-draft/persistence acceptance, M10 Built or merge is authorized.

**Schema-grounded prompt diagnostic complete (2026-11-26; M10 remains unbuilt).**
The [report](evaluation/m10/reviewable-draft/work-review-schema-1-analysis/report.md)
records three completed observations, all meeting their prospective development
criteria: complete T1 undertaking and Next Tuesday timing; focused T1/T2 surviving
invoice work plus withdrawal context; and no availability-only passages. Chief
in-run review and independent primary-source assessment agree, with zero critical
or noncritical findings. This is the accepted source-passage review contract, not
a repair or regrading of the earlier current-action extractor.

Exactly three generation requests completed in a 298.344-second full probe-call wall
including Chief review waits. Generation HTTP walls were 14.476, 103.217 and 59.477
seconds; returned output tokens 312, 3765 and 2210, all strict stop below 4096. The
allowance is closed: no retries, resumption, replacements or unused-time transfer.
The schema appendix is the only prompt change; the API schema, original inputs,
model, temperature 1, thinking/streaming and context/cap remain fixed. Familiar
inputs, one observation each, order/load/host-state and stochastic differences
mean this establishes no causal improvement, reliability or saved review effort.

Exact source 2d48ec9 is integrated unchanged after independent engineering acceptance
with zero source findings/repairs. Targeted 218 passed in 109.38 seconds; the single
exact-source required full suite passed 2261 tests with 6 integration tests excluded
in 635.69 seconds, plus format/lint/strict types. The 85-artifact freeze plus manifest
was published at cf02e18 before inference; capture is 174 artifacts plus manifest.
Independent replay verifies 21 HTTP 200 exchanges, 6 identity/default gate sets, all
21 children reaped, exact wires/bindings/decoder/render and saved/returned accounting;
no error, timeout, censor or overrun. All 2099 prior tracked evaluation/prototype
files remain byte-exact. Historical grades and production V11 are unchanged. Broader
regression, fresh examples/repetitions, full-draft quality, persistence/edit protection,
review effort and current synthetic Obsidian usefulness remain separate gates before
M10 Built or the owner's merge approval. Further model work needs fresh agreed scope.


**Broader passage-selection preparation (2026-11-30; offline only).** The owner said
"do it" to preparing cases, acceptance criteria and a proposed budget following the
three-control success. The [reviewable proposal](evaluation/m10/reviewable-draft/work-review-broader-proposal/README.md)
retains all seven existing authored-preview inputs and adds six fresh synthetic
inputs independently authored by a Codex worker from the accepted contract and abstract
coverage requirements, without reading historical evaluation content. The new cases
cover separated partial withdrawal, conditional timing, multiple/accepted undertakings,
full withdrawal, fact/unaccepted-request negatives and longer distracting discussion.
They are AI-authored development cases, not blinded or held out; manual reference groups
and offline source/render checks are not model-quality or saved-effort evidence.

The proposal fixes thirteen complete snapshots, their source/input hashes, thirteen
unchanged-profile request bodies, semantic criteria with acceptable layout variants,
and sixteen scheduled observations: all thirteen once, then one additional observation
each of fresh partial withdrawal, negative facts/requests and long context. Proposed
limits are16generation requests/3600seconds overall/180seconds each/10seconds metadata/
0retries, with the schema-grounded prompt, Qwen3.5, temperature1, thinking/streaming true,
context32768 and num_predict4096 fixed. Review every actual valid render before continuing;
stop at a critical meaning defect, technical/identity/storage/deadline failure or any
length censor. Record noncritical relevance/burden findings separately; later passes
cannot erase earlier failures. An all-criteria outcome requires all16reviewed valid
stop answers, zero critical/noncritical findings and all integrity/deadline gates;
completion and quality are separate.

This task spends and authorizes zero evaluation generation or live metadata requests.
All prior allowances stay closed. Its preparation inventory is not an execution freeze;
no current identity was queried and no broader collector/profile was implemented. Later
execution needs a separately reviewed implementation, required checks, current identity/
default preparation, a committed/published exact source/wire/generation freeze and
owner-agreed execution scope/budget. Historical results and production V11 are unchanged;
M10 remains unbuilt. Full40/full-draft quality, persistence/edit protection, owner review
of actual synthetic Obsidian outputs and the owner's shipit gate remain separate work.


**Broader passage-selection run authorized (2026-11-30).** The owner said "Do it"
after publication of the thirteen-input/sixteen-observation proposal. Implement and
independently review an additive bounded collector, pass required offline checks,
prepare current identity/default evidence and publish the exact execution freeze,
then execute the fixed schedule once. The original nine proposal artifacts, all
thirteen inputs and per-case meaning criteria stay unchanged. The new
[execution criteria](evaluation/m10/reviewable-draft/work-review-broader-1-analysis/criteria.json)
and [authorization](evaluation/m10/reviewable-draft/work-review-broader-1-analysis/authorization.json)
record this allowance separately from the historical offline-only preparation.

Limits are16generation requests maximum/3600seconds overall/180seconds each/
10seconds per metadata exchange/0retries; thirteen cases once, then the three
already named planned repeats. Same Qwen3.5 digest, schema-grounded prompt, strict
schema/decoder/renderer, temperature1, thinking/streaming true, context32768 and
num_predict4096, no seed override. Loading, metadata, validation, bounded Chief meaning
review, saving, cleanup and sealing share the execution deadline. A separate bounded
preparation performs at most three read-only identity/default exchanges, ten seconds
each, zero retries or generations; no model/service/configuration changes.

Review every valid actual render before continuation. Stop and close later slots at
a critical source-meaning defect, technical/identity/storage/deadline failure or any
length censor; preserve incomplete evidence without an accepted partial answer.
Noncritical relevance/burden findings remain separately reported failures of their
criteria. Planned repeats are not retries, and later passes cannot erase earlier
failures. All sixteen valid reviewed stop answers with zero critical/noncritical
findings and all integrity/deadline gates are required for the declared all-criteria
outcome, separate from completion. Raw thinking remains machine-only evidence.

Workers have zero inference/live metadata allowance. The Chief owns publication,
execution, in-run meaning review and evidence assessment. All older allowances stay
closed; no warm-up, replacement, resumption, extra observation or unused-budget
transfer. Fresh AI-authored development cases and a few planned repeats establish
no reliability, causal prompt benefit or saved effort. Production V11, historical
grades, full40/full-draft/persistence/edit protection, owner actual-output Obsidian
usefulness, M10 unbuilt status and the owner's shipit gate remain unchanged.


**Broader passage-selection run stopped (2026-11-30; M10 remains unbuilt).** The
approved once-only schedule stopped at its third request under the prospective
length rule. Two valid actual answers met their criteria: fresh partial withdrawal
with independent work, and the familiar partial-withdrawal control. The fresh
fact-and-unaccepted-request case reached 4,096 output tokens with zero answer
characters; it is incomplete/ungraded, with no accepted result, render or meaning
verdict. Thirteen slots, including all three planned repeats, were unsent/ungraded.
The required sixteen-answer all-criteria condition was not met. Zero critical and
noncritical findings concerns only the two reviewed answers, not the missing ones.

Source candidate124fd1058949dd72ab68cc805eadd3705d69f0a7, published freeze
4fb476e49add7a3df58925a9b6fba634a3c4e2a3. Freeze130artifacts+manifest131,
SHAaf2810d57e579e8620bab5d28e2dbb675280eda9463bb693f69afb0c57f564f8;
capture184artifacts+manifest185,
SHA61317c386375c8421a7751f623de129cdfbf9336458b41458a8712e9972986b5.
Three generation attempts, zero retries/warmups/replacements,419.551395292seconds
through post-audit save. All21execution HTTP exchanges200/owned children reaped,
six before/after identity/default gates matched, no technical failure/timeout/overrun.
Separate preparation used3metadata exchanges/0.149420seconds/0generations.
[Report](evaluation/m10/reviewable-draft/work-review-broader-1-analysis/report.md),
[verification](evaluation/m10/reviewable-draft/work-review-broader-1-analysis/verification.json)
and [closure](evaluation/m10/reviewable-draft/work-review-broader-1-analysis/closure.json)
keep integrity, completion and semantic acceptance separate.

The additive collector passed independent source/freeze review,135targeted tests
and required full2396pass/6integration-excluded, format/lint/strict types passing.
All2478protected files, including2383historical evaluation/prototype files, stayed
unchanged. Actual synthetic output copies and complete sources are available in a
fresh disposable scratch preview; owner usefulness is still unassessed. AI-authored
development inputs, missing broader/negative/long-context coverage and no completed
repeats establish no reliability, causal prompt benefit or saved effort.

This allowance and all earlier allowances are CLOSED. Unused requests/time authorize
no retry, resumption, replacement or later slot. Keep the stopping policy and saved
evidence; any further model experiment needs fresh agreed scope and budget. No cap,
prompt/model/configuration change, historical regrade, production integration or
real-meeting pilot follows. ProductionV11, full40/full-draft/persistence/edit safeguards,
owner usefulness, M10 unbuilt status and owner shipit gate remain unchanged.

Independent primary-capture integrity PASS and separate source-meaning review
agree with both Chief criteria passes, with0critical/noncritical findings among
the2reviewed answers and0divergences. One censored and13unsent observations
remain ungraded. No derivative correction was required; the run stays incomplete.
See [independent review](evaluation/m10/reviewable-draft/work-review-broader-1-analysis/independent-review.md)
and [joined assessment](evaluation/m10/reviewable-draft/work-review-broader-1-analysis/assessment.json).


**Completion-budget diagnostic authorized (2026-11-30).** The owner said "Go for it."
to three cases once, in fixed order: original `fresh_fact_and_request`,
`fresh_partial_withdrawal`, `fresh_long_context`. Raise only `num_predict`4096→8192;
keep the same model/digest, schema-grounded prompt, temperature1, thinking/streaming
true, context32768, no seed override, original full inputs/criteria/decoder/renderer.
New maximum3generation requests/1500seconds overall/360seconds per generation/
10seconds per metadata call/0retries. The current service/model/default identity is
gated before and after each attempt inside the execution deadline; no separate live
preparation calls, at most18metadata exchanges. All earlier allowances remain CLOSED.

Implement/review/check and publish a new additive exact-source/wire/generation freeze,
then Chief executes once. Every valid actual render, including empty/final, requires
source-meaning review before continuation. Stop all later slots at critical meaning,
technical/identity/storage/deadline failure or any length terminal. Censored answers
are incomplete/ungraded and get no accepted result/render/review. Noncritical findings
remain separate failures. No warmup/repeat/retry/replacement/resumption/unused transfer.
Completion, meaning and descriptive latency remain separate; no latency/saved-effort
target was agreed. Three development observations establish no reliability or causal
4096-vs8192 benefit. No subsequent broader/model run, old regrading, production or
service/model change, real-meeting pilot, M10 Built or merge follows from this allowance.


**Completion-budget diagnostic finished (2026-11-30; M10 remains unbuilt).** All3
once-only observations returned strict valid stop answers and met prospective meaning
criteria in Chief review: negative facts/unaccepted request[], partial withdrawal
T1/T5+T3, long contextT2/T20+T4/T25+T6+T11. Independent semantic grades were locked
before Chief-grade exposure and agree3PASS/0critical/0noncritical. Independent primary-
capture integrity PASS, no derivative corrections or divergences; its final record
and joined assessment are linked from the [report](evaluation/m10/reviewable-draft/work-review-completion-1-analysis/report.md).

The only model-body change from each exact original approved body was cap4096→8192;
prompt/model/identity/temp1/thinktrue/streamtrue/context32768/original full inputs/
criteria/decoder/renderer stayed fixed. All3output counts6086/4259/5856 exceeded4096
and stopped below8192. HTTP generation walls176.548/119.027/216.336seconds;
fullcall655.041141459s andpost-audit655.041435042s, within1500s. Three attempts,
0failed/censored/unsent/retries/timeouts/overruns,21HTTP200/owned children reaped,
6matching before/after identity/default gates,0separate live preparation calls.
Callback walls include noticing/tool/submission delays, not pure reading time.
No owner-agreed latency or saved-effort target exists.

Source48987d34c8499640d46705d8aaffbe1e4d12daf7; published freeze
07bafb676bb760ae478a253802a269e3d769d860; freeze114artifacts+manifest115,
SHA184665d122c2db138cb57a93c5164111c4ee71fa7d3cc2380da87a203a02e0a5;
capture174artifacts+manifest175, SHA71a5f989bedbfff5552788205613fd22c664a0eae39aa4770129821e09d6d55c.
Exact source passed independent review,122targeted andfull2518tests/6integration
excluded893.75s, plusformat/lint/strict types. All2870protected files, including
2725prior evaluation/prototype files, remain exact. Source formal repair rounds0;
one private verdict-helper duplicate-key fix passed10offline cases, alongside
8launcher cases. Historical evidence/grades and productionV11 stay unchanged.

The new and all prior allowances are CLOSED. No continuation, retry, replacement,
resumption, repeat, warmup or unused transfer. Any next broader check needs fresh
agreed scope and budget. Three fixed-order AI-authored development observations,
no repeats and two prior4096attempts establish no held-out performance, reliability,
causal cap benefit or saved effort. Nonempty writing was not exercised. Actual
synthetic outputs and complete sources are in a fresh disposable preview; owner
usefulness remains unassessed. Full40/full-note quality, persistence/edit protection,
owner usefulness, M10 unbuilt status and owner shipit gate remain unchanged.

The next broader check is proposed only, not approved:16generations/5400seconds
overall/360seconds each/10seconds metadata/0retry atcap8192, original13cases plus
3named repeats and the same stopping policy. No next execution has started or gained
authority; see [unapproved proposal](evaluation/m10/reviewable-draft/work-review-completion-1-analysis/next-proposal.json).


**Broader8192 check authorized (2026-12-01).** The owner said "Do it!" to the
[concrete next proposal](evaluation/m10/reviewable-draft/work-review-completion-1-analysis/next-proposal.json):
original13complete synthetic cases+3named planned repeats, fixed16-slot order,
16generations/5400seconds whole execution/360seconds generation/10seconds metadata/
0retries, cap8192. Same model/digest/defaults, schema-grounded prompt, temp1,
thinktrue/streamtrue/context32768/no seed override, unchanged decoder/renderer/criteria.
New separate authorization preserves the historical proposal at its original boundary.

Implement/review/check/publish additive exact-source/wire/generation freeze, execute
once, audit/report actual meaning/integrity/latency separately and close allowance.
Every valid actual saved render including empty/final requires Chief meaning review
before continuation. First critical meaning/technical/identity/storage/deadline failure
or ANYlength stops later slots; length incomplete/ungraded with no accepted render.
Noncritical relevance/burden findings may continue but fail their criterion. Runtime
identity/default gates before/after every attempt share5400s;0separate live preparation
calls, max96metadata exchanges. No warmups/replacements/retries/resumption/extra
observations/unused transfer. All prior allowances CLOSED. This one closes on
completion/required stop. No production/service/model/global changes, historical
regrade, real meetings, M10 Built or merge. Development inputs and3planned repeats
establish no reliability, causal cap benefit or saved effort. Full40/full-note,
persistence/edit protection, owner actual-output usefulness and owner shipit remain.


**Broader8192 check finished (2026-12-01; M10 remains unbuilt).** All16 scheduled
requests completed as valid stop answers with required Chief review. Chief and
independent source-meaning review agree14PASS/2relevanceFAIL/0critical defects.
Independent grades were locked before Chief-grade/accounting exposure; primary
capture integrity and completion PASS. The all-criteria target was not met.
See the [report](evaluation/m10/reviewable-draft/work-review-broader-8192-1-analysis/report.md)
and [joined assessment](evaluation/m10/reviewable-draft/work-review-broader-8192-1-analysis/assessment.json).

One longer case adds2unnecessary passages despite preserving its required meaning.
The planned facts/unaccepted-request repeat selects a complete unaccepted-request
group instead of the required empty selection; its first observation was empty.
Chief counts3passage/context findings; independent review consolidates them into2.
Both locked counts remain unchanged, with0grade/severity/source-reason differences
and0derivative corrections. Independent proposal/acceptance, withdrawal, timing and
both30-turn observations pass;4observations preserve nonempty writing separately.

Sixteen attempts/13unique cases/3named repeats;0failed/censored/unsent/retries/
timeouts/overruns,112HTTP200/owned children reaped and32matching identity/default
gates.0separate live preparation calls. Fullpre-audit wall2805.821181666s and
post-audit2805.821936833s (about46m46s), within5400s. HTTP walls47.494–332.192s,
output603–6897tokens below8192. Callback waits include operational delays, not pure
reading time. No agreed latency/saved-effort acceptance target exists.

Sourcecbdf9f42178f3d9e849ab4b100c35b8608052e86; freeze
d9254008ca377cf43574e8262e06c33fc36fe366,151files inclmanifest,
SHAd334a3051f1bbcd1c15d769eb02eca56472aa8b61144ead0905c8e7e66c5abc8.
Capture916files inclmanifest,
SHAd4a0a0bf53606890edd3556aa6d68617938630854d7416fdfeed7e19e2edbef7.
Exact-source source/freeze/publication reviewsPASS; format/lint/strict types and
2659unit tests/6integration-excluded pass1202.87s. All3191protected files, including
3046prior evaluation/prototype files, stay exact. Source formal repair rounds0;
one fake-clock test assertion corrected beforeS1. Source-freeze hosted CI passed
on its sole infrastructure retry after no runners/steps on attempt1;0model retries.

This and all older allowances are CLOSED. No further requests, repeats, warmups,
resumption, replacements or unused-budget transfer. Further model work requires
fresh agreed scope and budget. Historical evidence/grades and productionV11 remain
unchanged. AI-authored development cases and3planned repeats establish no held-out
performance, reliability, causal cap benefit or saved effort. Actual outputs and
complete sources are in a disposable preview; owner usefulness remains unassessed.
Focus/relevance, full40/full-note quality, production persistence/edit protection,
M10 unbuilt status and owner shipit remain gates. No real-meeting pilot or merge.


**Focused relevance diagnostic authorized (2026-12-01).** The owner said “do it”
to one prompt-only revision after the broader8192 run's two relevance failures.
The new prospective declarations are in
`evaluation/m10/reviewable-draft/work-review-relevance-1-analysis/`.
Four familiar complete synthetic cases, three fixed rounds: authored_longer_context,
fresh_fact_and_request, fresh_independent_tasks, fresh_long_context. Maximum12
new generations/3600seconds shared/360each/10metadata/0retries, unchanged8192cap,
model/digest/defaults/temp1/think/stream/context32768/no seed. Only the system prompt
prefix changes; complete inputs, schema appendix, strict decoder/renderer and four
case criteria remain exact. Additive source, independent review, required offline
checks and published freeze precede execution. Every actual valid render requires
Chief source-meaning review; first critical/technical/identity/storage/deadline or
ANYlength stops later slots. Noncritical findings may continue but fail the criterion.
No retries/replacements/warmups/resumption/unused transfer; all older allowances
remain CLOSED. This focused development diagnostic grants no historical regrade,
reliability/causal improvement claim, full40/full-note qualification, production or
service change, real-meeting pilot, M10 Built or merge.


**Focused relevance diagnostic finished (2026-12-01; M10 remains unbuilt).**
The approved one-prompt revision completed 12/12 strict valid stop answers with saved
renders and required Chief source reviews. Chief and independently locked meaning
review agree 12 PASS/0 critical/0 noncritical; primary-capture integrity PASS, no grade,
severity, source-reason or count differences. All prospective criteria are met for
this focused development diagnostic. See the
[report](evaluation/m10/reviewable-draft/work-review-relevance-1-analysis/report.md)
and [joined assessment](evaluation/m10/reviewable-draft/work-review-relevance-1-analysis/assessment.json).

Four unchanged synthetic inputs, three fixed rounds each: both previously failing
relevance cases exclude the PDF/file-location extras and unaccepted cutting request
in every observation. Independent spoken tasks/proposal-dependent acceptance/writing,
partial withdrawal and full AND/late-confirmation timing context remain intact in
all guard observations. Only the system prompt prefix changed; exact inputs/criteria,
schema appendix, decoder/renderer, model/digest/defaults/temp1/think/stream/context32768/
cap8192/no seed are retained. All 12 actual wires/host bindings and full source copies
are frozen separately from unchanged model-neutral Prepared packets.

Exactly 12 attempts/eight planned repeats,0 failed/censored/unsent/retries/warmups or
extra preparation calls. All 84 HTTP 200/owned children reaped, 72 metadata/24 matching
identity-default sets. Launcher wall 2213.430485042s, post-audit 2213.431120375s,
within 3600; generation 69.429–199.778s/output 2421–6827 tokens. Callback waits 585.374s
include operational costs, not pure reading or saved effort; no latency target exists.
Source 1c1c88c/published freeze 0e21a01, 153 freeze/688 capture files including manifests;
strict hashes in the report. Source formal repair 0; 151 targeted PASS and required
2810 PASS/6 excluded 1715.82s/format/lint/types PASS on identical bytes; older 4297 protected
and 4156 historical evaluation/prototype files remain exact. Initial pre-S1 failures
are retained. Hosted source CI attempt 1 acquired no runners/ran no steps; one hosted
workflow rerun only, source/workflow unchanged/local model retries 0. Later CI status is
kept in PR/private ledger, separate from immutable analysis.

Independent grades locked before Chief/aggregate exposure; terminal-wrap recovery
preserved the exact grade object beyond terminal whitespace. A separate Chief rationale
count-wording correction retained its original and changed no grade/callback/capture.
All 12 actual work-section renders/full sources/snapshots are copied into a fresh 37-file
scratch preview; owner usefulness remains pending and production vault/app untouched.
These familiar AI-authored inputs and three observations establish no held-out
performance, reliability, causal prompt benefit or saved effort. The allowance and
all older allowances are CLOSED, with no retry/resumption/replacement/extra observation
or unused transfer. No further model experiment is approved. Broader/full forty-case/full-note,
persistence/edit protection, owner usefulness, M10 Built and owner shipit remain gates;
production V11 unchanged, no real-meeting pilot or merge.


**Full-suite relevance regression authorized (2026-12-01; not yet executed).**
The owner accepted the proposed unchanged revised prompt on all thirteen original
complete synthetic passage cases once, then three named planned repeats (partial
withdrawal, facts/unaccepted request, long context). Maximum16 generations/5400s shared/
360s generation/10s metadata/zero retries; same8192 cap/model/digest/defaults/temp1/
think/stream/context32768/no seed and exact original case criteria. Prospective
[declarations](evaluation/m10/reviewable-draft/work-review-relevance-broader-1-analysis/authorization.json)
fix inputs, wires, order and allowance before additive source review/checks/freeze.
Every valid saved output requires Chief meaning review; first critical/technical/
identity/storage/deadline or ANY length stops. Noncritical findings remain failures;
no retries/warmups/replacements/resumption/extra observations/unused transfer.
Zero separate live preparation; before/after identity gates, reviews, storage, cleanup
and seal share5400s. Every older allowance remains CLOSED and sealed evidence exact.
This development regression grants no historical regrade, reliability/causal claim,
full40/full-note/owner-usefulness/persistence acceptance, real-meeting pilot, production
or service changes, M10 Built or merge. Only ownershipit authorizes merging.


**Full-suite relevance regression finished (2026-12-01; M10 remains unbuilt).**
The unchanged revised prompt completed 16/16 strict valid stop answers, saved renders
and mandatory Chief reviews. Chief and independently locked source-meaning review each
recorded 16 PASS with zero critical/noncritical findings; no grade, severity, count or
material source-reason disagreement. Independent primary-capture integrity passed.
All prospective development criteria were met. See the
[report](evaluation/m10/reviewable-draft/work-review-relevance-broader-1-analysis/report.md)
and [joined assessment](evaluation/m10/reviewable-draft/work-review-relevance-broader-1-analysis/assessment.json).

All thirteen original complete synthetic cases ran once, then three named repeats.
Inputs, writing, original criteria, focused revised prompt, schema, model settings and
decoder/renderer remain exact. Sixteen host bindings cover thirteen canonical wires;
only the system prefix differs from old 8192-cap requests. No historical regrade.
All 16 attempts completed, with zero failed/censored/unsent, retries or extra preparation.
All 112 HTTP exchanges returned 200; 96 metadata exchanges produced 32 matching identity
sets. Launcher wall was 2563.917950958 seconds; post-audit-save wall 2563.918774542 seconds,
within 5400. Generation walls were 18.285–241.417 seconds, reported output 289–7740 tokens.
Callback waits totalled 664.061 seconds including operational costs, not pure reading
or saved effort. No latency target exists.

Source 3df69a3 / published freeze c2f03fb; freeze 171 and capture 916 files including
manifests. Exact source passed 280 targeted and 3090 unit tests (6 excluded), plus
format/lint/strict types. Initial failures and raw logs are retained; formal source
repairs were zero. All 5196 older protected files and five S1 source files remain exact.
All 317 published-map files were verified after the run, before the handoff/Plan updates.
Independent actual JSON was locked before Chief exposure without semantic revision or
terminal-wrap reconstruction. Source CI 46727940544 passed Python/Swift on attempt 1;
later final-head status stays in the PR/private ledger, outside sealed analysis.

A fresh 49-file preview holds sixteen actual renders, full originals, exact snapshots
and an index. Owner usefulness is pending; app/vault untouched. Familiar development
inputs and three repeats establish no reliability, causal benefit or saved effort.
This and all older allowances are CLOSED with zero remaining. Full forty-case/complete-note
quality, persistence/edit protection, owner usefulness, M10 Built and owner `shipit`
remain gates. Production V11 is unchanged; no new model work, real meetings or merge.


**Owner preview feedback (2026-12-01).**
The owner reviewed the exported actual work-section previews and said, “They look good!”
This records positive feedback on those previews. Complete-note quality and usefulness,
full forty-case coverage, and persistence/edit protection remain open before M10 Built.
The sealed regression evidence and grades remain unchanged.


**Offline full-note and persistence prototype authorized (2026-12-01).**
After positive actual work-section preview feedback, the owner said “do it” to the
remaining full-note quality and persistence/edit-protection work. The bounded next
implementation adds an isolated complete-note model/renderer and immutable generation
archive, authored synthetic examples and all-forty-input mechanical roundtrips. It must
bind sections to one complete snapshot/generation, preserve independent valid content
on optional failure, save atomically without replacing prior complete/incomplete/edited
generations, detect edited Markdown, and fail closed on damaged immutable inputs.
Independent review and required offline checks precede accepted publication. This is
not production integration or fresh model-quality evidence; all model/metadata budgets
remain CLOSED, and full-note semantic quality, complete-workflow usefulness, M10 Built
and owner shipit remain separate gates. Existing contracts and sealed evidence stay exact.


**Offline full-note and persistence checkpoint (2026-12-01; M10 remains unbuilt).**
Source `4ad98d2d01da35bfa85fc385cf2668d8c3fd9c45` adds complete-note assembly with Summary/key points, Suggested decisions,
focused work passages and exact original writing, bound to one snapshot/generation.
A separate scratch archive validates and atomically publishes distinct generations,
retains prior complete/incomplete/edited notes, refuses duplicates and reports current
editable Markdown separately from its immutable generated baseline. There is no mutable
current pointer, automatic promotion or production pipeline/storage migration.

Independent source review passed after one repair cycle closing ambiguity/completion
and Markdown-format findings. Exact source passed 3306 unit tests / 6 integration
excluded, plus format/lint/strict types; targeted tests 216 PASS. Initial failures and
the intentionally interrupted first Root suite remain documented. All 6344 older
protected paths and prior grades/seals are unchanged. Actual-process races/crash,
pre/post-publication faults, strict schemas, corrupted-input listing and edit preservation
are tested. Native filesystem, cooperative-writer, external-editor and durability limits
remain explicit; macOS exercised, Linux runtime unqualified.

[Six authored full-note examples](prototypes/reviewable_draft/full-note-previews/index.md)
reproduce exactly, and a fresh scratch saving demo preserves simulated edits across a
new incomplete generation. Forty original inputs exercise mechanical roundtrips, not
full40 semantics. See the [report](evaluation/m10/reviewable-draft/full-note-persistence-1/report.md)
and [verification](evaluation/m10/reviewable-draft/full-note-persistence-1/verification.json).
Full-note model quality, complete-workflow usefulness and production integration remain
open. All model/live-metadata budgets remain CLOSED with zero remaining; no real-meeting
pilot, M10 Built or merge follows. Only owner `shipit` authorizes merging.


**Full-note generation-workflow preparation checkpoint (2026-12-01; M10 remains unbuilt).**
The owner authorized advancing the remaining full-note work. The additive
[model-facing workflow](prototypes/reviewable_draft/FULL_NOTE_WORKFLOW.md) prepares
three independently bound requests, strictly decodes complete response records with source
references, retains independent optional results and explicitly saves each validated note
as a separate immutable generation. Production defaults, CLI, vault and prior outputs
remain unchanged. New prose quality is untested; Work uses the accepted revised prompt
and unchanged schema, with thirteen historical bodies verified exact.

Independent source review passed after one repair cycle for two P2 isolation defects:
nested escaped surrogate prose and blank/whitespace/unencodable expected transport
diagnostics now become unavailable section outcomes while valid independent sections
survive. Input/integrity/unexpected/control/save failures remain fatal. The new targeted
suite passed 272 tests in 2.36 seconds; required format, lint, strict types and
3578 unit tests passed on exact S2, with 6 integration tests excluded, in
2153.95s. The first Root unit run was deliberately interrupted for repairs and is NOTPASS;
original source/logs/failing regressions remain preserved. All 6366 older protected paths
and historical model captures/grades/seals remain exact. Forty input roundtrips and six
fake transport calls with two saved generations/edit preservation are mechanical
engineering evidence. [Report](evaluation/m10/reviewable-draft/full-note-workflow-1/report.md)
and [verification](evaluation/m10/reviewable-draft/full-note-workflow-1/verification.json)
record the scope and actual source/check hashes.

The separately reviewed [fresh diagnostic proposal](evaluation/m10/reviewable-draft/full-note-workflow-1/diagnostic-proposal.md)
is pending owner agreement, not execution: six original familiar cases once each x3
sections, with at most 18 generation requests, 108 metadata checks and 7200 shared seconds;
each generation has a 360-second cap and each metadata check a 10-second cap.
There are zero retries, warmups, replacements, resumption or transfer. All 18 bodies, bindings and original
snapshots are prepared offline. Exact section/note review checkpoints, global deadline,
fixed historical identity gates, strict stop rule and zero-critical/zero-noncritical
PASS rule are declared. Actual launcher/published freeze/guards still require review.
All prior allowances stay closed, with zero calls remaining; no inference follows from this checkpoint. Fresh
model quality, semantic coverage of all forty inputs, complete-workflow owner usefulness and production
integration remain gates. Only owner `shipit` authorizes merging. Source
`11bb15b9321d7c3375921c058145420708308043`.


**First fresh full-note diagnostic approved (2026-12-02; M10 remains unbuilt).**
The owner explicitly approved the separately reviewed [six-case scope](evaluation/m10/reviewable-draft/full-note-workflow-1/diagnostic-proposal.md):
each of empty, additional, multi_claim_notes, tentative_confirmed,
partial_coordination_retracted and qualified_external_timing once, in that order, with
Summary, Suggested decisions and Work per case. Exact original inputs/writing, prospective
criteria, model settings and eighteen prepared bodies remain unchanged. The fresh ceiling
is 18 generation requests/108 live metadata exchanges/7200 shared seconds, 360 per generation,
10 per metadata exchange, zero retries/warmups/replacements/resumption/preparation calls/
unused transfer. All older allowances remain closed. Authorization pins the existing
proposal SHA256 `ca5720891369f40e6ae91332ee784ba99898ce9128c309c36f7f092a1c6f4b35`.

Before execution, independently review the actual private once-only launcher/owned child,
offline fault checks, frozen committed/published inputs/source/script pins and actual
Root read-only guards. No preparation model/metadata calls are allowed. Start the shared
clock at launcher entry before guards; gates, saves, reviews, cleanup, seal and audit all
consume it. Save/review each accepted section before another generation and each actual
complete note before another case. Critical/invalid/length/transport/identity/evidence/
deadline failure stops later slots; noncritical findings still fail the diagnostic.
PASS needs 18 accepted sections, 6 saved notes, all reviews/integrity and zero both finding
severities. Lock independent actual meaning grades before Chief/aggregate exposure;
incomplete cases remain ungraded. Do not use ordinary graceful workflow continuation
for the diagnostic. Physical overruns remain observable failures, never hidden extensions.

The current source head `2c55179193bb91e31127394a8d9728cce5da4ad3` has passed both hosted CI jobs;
source and old evidence remain exact. Raw thinking stays private and undisplayed. The
familiar six-case diagnostic is not all-40 semantic, reliability, saved-effort, current
owner usefulness or production acceptance. Production V11 unchanged; no Built/merge
follows, and owner shipit remains required. Private task state/evidence:
`.chief/runs/full-note-diagnostic-20261202`.

The private runner passed exact-source independent review after one repair cycle;
34 offline tests passed under project Python 3.13. The [frozen run declaration](evaluation/m10/reviewable-draft/full-note-diagnostic-1-analysis/README.md)
and [input manifest](evaluation/m10/reviewable-draft/full-note-diagnostic-1/manifest.json)
record this preparation. These are engineering checks, with no new model quality claim.


**First fresh full-note diagnostic stopped (2026-12-02; M10 remains unbuilt).**
The owner-approved once-only run stopped on the first case's decisions after two
sections were decoded. It used 2 generation requests and 12 metadata exchanges, saved two
Chief reviews and no complete note, leaving 16 generation slots unsent. Actual final
post-execution saving was observed at 294.536059 seconds, with no overrun. All unused
allowance is closed with zero remaining; no retry, resumption or transfer follows.

The generated decisions treated Alex's individual rollback-check undertaking as a
decision and substituted tagging for the actual agreement to release Friday. Initial
Chief review recorded one critical decision error; independent grades, saved and locked
before exposure, recorded two. [Separate adjudication](evaluation/m10/reviewable-draft/full-note-diagnostic-1-analysis/adjudication.json) accepts the
additional distinct activity/scope error without rewriting either original assessment.
The available summary passed both reviewers. All six complete-note cases remain
UNGRADED with null counts because no complete note was composed or saved.

The [report](evaluation/m10/reviewable-draft/full-note-diagnostic-1-analysis/report.md), [verification](evaluation/m10/reviewable-draft/full-note-diagnostic-1-analysis/verification.json), actual partial displays
and original sources retain the failed observation. Independent primary-integrity
review accepts the partial stopped capture: 14 HTTP200 exchanges, all children reaped,
129 sealed payload files plus manifest and separate post-seal observation, expected
critical-stop exit1. Raw response/thinking text stays private. The partial export is
actual sections only, never a manufactured full note or owner-usefulness result.

The private runner passed 34 offline tests under Python 3.13 and exact independent
review after one source repair cycle. Current format/lint/types passed, and unchanged
model-facing source retains its 3578-pass/6-excluded unit proof; no duplicate suite.
All 6379 protected paths and older source/evaluation history remain exact. The next
candidate must preserve the difference between an agreement and an undertaking before
another reviewed, freshly authorized test. No full-forty semantic, reliability, saved
effort, complete-workflow usefulness or production acceptance is established. Production
V11 stays unchanged; owner `shipit` remains the merge gate.


**Offline agreement-passage candidate checked (2026-12-02; M10 remains unbuilt).**
The [new isolated candidate](prototypes/reviewable_draft/DECISION_REVIEW.md) returns
speech references for one agreement anchor plus explicit context and copies complete
literal turns. It avoids generated decision titles while leaving Summary, Work,
full-note workflow/archive and production interfaces unchanged. Wrong legal anchors
remain visibly UNVERIFIED; parser validity does not certify agreement semantics.

The [five AUTHORED illustrations](prototypes/reviewable_draft/decision-previews/index.md)
include the unchanged motivating release agreement, with tagging/rollback promises
separate in Work, plus proposal/acceptance, qualifications and withdrawal. These are
not captured model output, a repair of the failed generation or owner-usefulness proof.
Source `751c6701a15602822852e17e994cba99587ec1cb` passed independent source review with zero source repair cycles,
192 targeted tests and 3770 unit passes/6 integration exclusions in
2073.43s, plus format/lint/strict types. The [report](evaluation/m10/reviewable-draft/decision-review-1/report.md)
retains original worker failures, Main setup error and owner-meeting-interrupted NOTPASS
history separately from the completed resumed proof. All 6473 prior protected
paths and old captures/grades remain exact.

The [separate six-observation proposal](evaluation/m10/reviewable-draft/decision-review-1/diagnostic-proposal.md)
passed independent prospective review after one role clarification and one proposal
repair. It is NOT AUTHORIZED: six generations/36 metadata exchanges/1800 shared seconds,
zero retries/warmups/replacements/resumption/preparation queries/unused transfer.
All older grants stay CLOSED0. Future reviewed collector/freeze/actual guards and a
fresh owner run approval remain required. All six accepted observations, six Chief
reviews, six valid independently hash-locked grades, complete integrity and zero both
finding severities are needed for PASS; missing grades remain UNGRADED/null.

No model/live metadata calls were made. Familiar synthetic/AI-authored evidence is
not held-out reliability, all-forty semantic quality, full-note/archive integration,
saved effort or production acceptance. Production V11 unchanged; complete-workflow
usefulness and M10 Built remain open, and owner `shipit` remains the merge gate.
