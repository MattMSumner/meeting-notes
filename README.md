# meeting-notes

A local-first meeting notetaker for macOS. It records both sides of a call (your mic and
the computer's audio), transcribes them on-device with NVIDIA Parakeet (via MLX), summarizes
the conversation with a local model served by [Ollama](https://ollama.com), and writes a
note and its transcript into an Obsidian vault. No audio, transcripts or summaries leave
the machine.

Status: **M8**, overlapping backchannels folded inline in transcripts. See [plan.md](plan.md)
for the roadmap.

## Setup

Needs an Apple Silicon Mac, [uv](https://docs.astral.sh/uv/), ffmpeg and Ollama:

```sh
brew install uv ffmpeg ollama
brew services start ollama
ollama pull qwen3:30b      # ~19 GB
uv sync
capture/install.sh         # builds and signs NotesCapture.app, then checks it can record
```

The capture installer prepares and verifies a signed app before replacing the current one.
If installation, registration or the recording check fails, it restores the previous app;
on a first install, it removes the failed attempt. If rollback itself fails, it reports where
the previous app is retained for recovery. `capture/install.sh --skip-check` builds, signs
and installs without starting microphone or system-audio checks. The default still runs
the check; a failed check exits with an error even when the previous app is restored.

The first transcription downloads the speech model (`mlx-community/parakeet-tdt-0.6b-v2`)
from Hugging Face. After that, everything runs offline.

For meeting titles from your calendar, sync it to macOS: System Settings → Internet
Accounts → add your Google account with only Calendars on (no calendar app needed). The
first recording asks for Calendars access for NotesCapture.

Get consent from everyone in a meeting before recording it.

## Usage

### From Spotlight

```sh
uv run scripts/install-shortcuts.py
```

This adds two shortcuts (confirm each import in Shortcuts, and allow them to run scripts
when asked). Run the installer from your configured terminal: it captures supported
`MEETING_NOTES_*` settings and PATH, including Homebrew tools. The launchers use plain
`/bin/sh` without reading interactive shell startup files. Reinstall after changing settings;
delete existing copies first to avoid duplicate shortcuts. Run them from Spotlight by name:

- **Start meeting notes** asks for a title, suggesting the meeting on your calendar now
  (empty means Untitled), and starts recording in the background. The orange and purple menu bar indicators show it's recording.
- **Stop meeting notes** stops it. The transcript and summary are written in the
  background, and a notification says when the note is ready.

### From a terminal

```sh
uv run notes start --title "Weekly Sync"    # record in the background
uv run notes status                         # what's recording or being written
uv run notes stop                           # stop; the note is written in the background
uv run notes record --title "Weekly Sync"   # or: record in the foreground
uv run notes transcribe <meeting-id>        # re-run transcription (and the summary)
uv run notes summarize <meeting-id>         # re-run the summary
uv run notes render <meeting-id>            # re-write the note and transcript
uv run notes check                          # check the mic and system audio can be recorded
```

Recordings stop automatically after **one hour** by default, then transcribe and summarize
as usual. Set `MEETING_NOTES_MAX_RECORDING_SECONDS` to a positive, finite number of seconds
for a different limit. `notes record --duration SECONDS` can shorten the recording but cannot
exceed that cap. Manual stop still works, and reaching the limit is reported in the terminal
and, for background recordings, by notification.

Recording no longer creates or opens `_handwritten.md` files. Existing handwritten
files remain untouched.

If a recording's process dies (a crash, a restart), `notes status` says so and `notes stop`
recovers it: it stops the orphaned capture and writes the note from what was recorded.
Recovery retains a stopping session until the capture helper is confirmed gone. Interrupted
recovery stays retryable. Repeated Stop commands wait for active recovery without interrupting
it, including the handoff from foreground capture to transcription. Stop reports failure if
a competing recovery leaves capture unresolved instead of treating the attempt as success.
Start rechecks for unfinished capture before creating a meeting, including orphaned
sessions; foreground recording also refuses until they are recovered. Malformed
sessions and missing or damaged meeting metadata do not prevent capture shutdown; notifications
fall back to the meeting ID. Missing metadata may still need repair before processing audio.
The automatic recording timer runs in Python; a surviving helper after a process crash is
handled by this recovery path. Background jobs log to `notes.log` in the meeting's folder.

Each meeting gets a folder of audio and intermediate files in
`~/Library/Application Support/meeting-notes/meetings/<meeting-id>/`. The note goes to
`~/development/notes/meetings/YYYY-MM-DD_<title>_<HHMM>.md` and links to its transcript in
`~/development/notes/meetings/transcripts/`. If you edit either file in Obsidian, re-running
a stage leaves it alone rather than overwriting your changes.

Transcription publishes both channels together in `transcription.json` only after both
succeed. A failed attempt leaves the previous transcript and summary usable. Summaries
are saved as `summary.<generation>.json`, bound to that transcript; after a successful
retranscription, the old summary remains stored but is never used for the new transcript.
Older meetings with flat `segments.me.json`, `segments.them.json` and `summary.json` still
read normally. Once migrated, `MeetingDir.save_segments` rejects individual channel writes;
use `save_transcription` to replace the complete channel map.

In the transcript, short acknowledgments that overlap the other speaker appear inline,
with their own speaker and timestamp. Standalone replies stay separate, and the summary
model still receives the original turns. Run `notes render <meeting-id>` to apply this
formatting to an older meeting's stored segments, without transcribing or summarizing again.

Settings are environment variables:

| Variable | Default |
|---|---|
| `MEETING_NOTES_MAX_RECORDING_SECONDS` | `3600` (one-hour recording cap) |
| `MEETING_NOTES_DATA_DIR` | `~/Library/Application Support/meeting-notes/meetings` |
| `MEETING_NOTES_NOTES_DIR` | `~/development/notes/meetings` |
| `MEETING_NOTES_MODEL` | `mlx-community/parakeet-tdt-0.6b-v2` (speech to text) |
| `MEETING_NOTES_MY_NAME` | first name on your macOS account (what the summary calls you) |
| `MEETING_NOTES_SUMMARY_MODEL` | `qwen3:30b` (Ollama) |
| `MEETING_NOTES_NUM_CTX` | `32768` (tokens; must fit the request, retry history and generation) |
| `MEETING_NOTES_SUMMARY_THINK` | `1` (let the model reason first; `0` for models that can't) |
| `MEETING_NOTES_OLLAMA_URL` | `http://localhost:11434` |

Before each summary request, including JSON repair and numeric correction, a conservative
estimate checks the complete serialized UTF8 request: prompt, meeting metadata, transcript,
schema, options and any retry history. It divides the serialized byte count (including JSON
escapes) by three and rounds up, adds 64 tokens per message plus 64 for the next assistant
message, and reserves 4096 tokens for generation. This retains the previous English sizing
heuristic while accounting for the full request. It is an estimate, not a guarantee about
a model's tokenizer or chat template; shorten the input or adjust `MEETING_NOTES_NUM_CTX` if
the check refuses it.

The existing 4096-token reply allowance is now also enforced as an explicit generation cap
(`num_predict=4096`), including thinking and the JSON answer. A reply stopped for length is
rejected: either the context or generation cap may have been reached. Raising
`MEETING_NOTES_NUM_CTX` does not raise the fixed generation cap. An oversized JSON repair
fails clearly; if a numeric correction or its JSON repair cannot fit, the valid first
summary is kept with any remaining numeric warnings. Retry counts are unchanged. These
checks have synthetic unit coverage; no live model quality or latency validation was run
for this change.

The summary prompt is in [`src/meeting_notes/prompts/summary.md`](src/meeting_notes/prompts/summary.md).

## Development

```sh
uv run pytest                  # unit tests (fast, no model or audio needed)
uv run pytest -m integration   # real models and audio hardware; never runs in CI
uv run pyright                 # strict type checking
uv run ruff check . && uv run ruff format --check .
```
