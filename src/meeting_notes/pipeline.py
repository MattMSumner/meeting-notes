"""The stages that turn a recorded meeting into files in the vault."""

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from meeting_notes.config import Config
from meeting_notes.figures import unsaid_numbers
from meeting_notes.merge import Line, SpeakerTrack, merge
from meeting_notes.render import TranscriptionStatus, render_note, render_transcript, timestamp
from meeting_notes.store import MeetingDir, Transcription
from meeting_notes.summary import Summarizer, SummaryError
from meeting_notes.transcript import Segment, Transcriber
from meeting_notes.wavfile import repair_wav_header

# Channel name (file stem) -> speaker label, in the order ties are broken.
SPEAKERS = {"me": "Me", "them": "Them"}


def transcribe(meeting_dir: MeetingDir, transcriber: Transcriber) -> None:
    state = meeting_dir.capture_state()
    if not state.valid_manifest:
        # The recording didn't finish cleanly, so its WAV headers may be unfinished.
        for channel in SPEAKERS:
            if meeting_dir.audio(channel).is_file():
                repair_wav_header(meeting_dir.audio(channel))
    channels: dict[str, list[Segment]] = {}
    for channel, capture in state.captures.items():
        if channel in SPEAKERS and capture.has_audio:
            channels[channel] = transcriber.transcribe(meeting_dir.audio(channel))
    meeting_dir.save_transcription(channels)


@dataclass(frozen=True)
class Conversation:
    lines: list[Line]
    transcript_lines: list[Line]
    """The display view, with overlapping backchannels folded into asides."""
    transcribed: bool
    """Every channel with audio has been transcribed."""
    warnings: list[str]
    """Problems with the recording that the reader should know about."""
    transcription: Transcription | None = None
    """The authoritative segments used for these lines and their dependent summary."""
    transcription_status: TranscriptionStatus | None = None
    """Progress on required channels; None derives status from held data for older callers."""


def conversation(meeting_dir: MeetingDir) -> Conversation:
    """Both sides' transcribed segments, interleaved in time."""
    state = meeting_dir.capture_state()
    captures = state.captures
    required = tuple(
        channel
        for channel, capture in captures.items()
        if channel in SPEAKERS and capture.has_audio
    )
    transcription = meeting_dir.load_transcription(legacy_channels=required)
    completed = set(required).intersection(transcription.channels)
    status: TranscriptionStatus = "not-started"
    if completed:
        status = "complete" if len(completed) == len(required) else "partial"
    tracks: list[SpeakerTrack] = []
    warnings = [state.warning] if state.warning is not None else []
    transcribed = True
    for channel, speaker in SPEAKERS.items():
        capture = captures.get(channel)
        if capture is None:
            continue
        if capture.error is not None:
            saved = (
                "Only the audio saved before the failure is available."
                if capture.has_audio
                else "No usable audio was saved."
            )
            warnings.append(f'The "{speaker}" capture failed: {capture.error}. {saved}')
            if not capture.has_audio:
                continue
        if capture.all_zero:
            warnings.append(
                f'The "{speaker}" audio was silent (all zeros), so it wasn\'t transcribed. '
                "If this was a call, macOS probably blocked capture: run `notes check`."
            )
        elif capture.offset is None:
            warnings.append(
                f'No "{speaker}" audio was recorded at all. If this was a call, check the '
                "notes-capture output for errors and run `notes check`."
            )
        elif channel in transcription.channels:
            tracks.append(SpeakerTrack(speaker, capture.offset, transcription.channels[channel]))
        else:
            transcribed = False
            warnings.append(f'The "{speaker}" audio has not been transcribed yet.')
    return Conversation(
        merge(tracks),
        merge(tracks, fold_backchannels=True),
        transcribed,
        warnings,
        transcription,
        status,
    )


def transcript_text(lines: Sequence[Line], my_name: str) -> str:
    """The conversation as plain text for the summary model.

    My lines are labelled with my name, not "Me": told only "Me", the model guesses who
    that is, sometimes crediting me to someone else or calling me by a role. A turn split
    into paragraphs is one line again, so it doesn't read as several turns."""
    names = {"Me": my_name}
    turns: list[Line] = []
    for line in lines:
        if turns and turns[-1].speaker == line.speaker:
            turns[-1] = Line(turns[-1].start, line.speaker, f"{turns[-1].text} {line.text}")
        else:
            turns.append(line)
    return "\n".join(
        f"[{timestamp(turn.start)}] {names.get(turn.speaker, turn.speaker)}: {turn.text}"
        for turn in turns
    )


class NotTranscribed(SummaryError):
    pass


def summarize(
    meeting_dir: MeetingDir, talk: Conversation, summarizer: Summarizer, my_name: str
) -> None:
    """Writes summary.json. Raises SummaryError if the model fails."""
    if not talk.transcribed:
        raise NotTranscribed(
            f"It hasn't been transcribed yet: run `notes transcribe {meeting_dir.id}`"
        )
    if not talk.lines:
        # The note says no speech was detected. A delayed call must not clear a newer summary.
        meeting_dir.clear_summary(transcription=talk.transcription)
        return
    meeting_dir.save_summary(
        summarizer.summarize(meeting_dir.load_meeting(), transcript_text(talk.lines, my_name)),
        transcription=talk.transcription,
    )


@dataclass(frozen=True)
class Rendered:
    note: Path
    transcript: Path
    skipped: list[Path]
    """Files left alone because they were edited in the vault since they were written."""


def render(meeting_dir: MeetingDir, talk: Conversation, config: Config) -> Rendered:
    """Writes the note and the transcript into the vault."""
    meeting = meeting_dir.load_meeting()
    note = config.notes_dir / f"{meeting.note_stem}.md"
    transcript = config.transcripts_dir / f"{meeting.transcript_stem}.md"
    status = talk.transcription_status
    if status is None:
        if talk.transcribed:
            status = "complete"
        elif (
            talk.lines
            or talk.transcript_lines
            or (
                talk.transcription is not None
                and any(channel in SPEAKERS for channel in talk.transcription.channels)
            )
        ):
            status = "partial"
        else:
            status = "not-started"
    note_warnings = list(talk.warnings)
    try:
        summary = meeting_dir.load_summary(transcription=talk.transcription)
    except SummaryError as error:
        summary = None
        retry = "summarize" if status == "complete" else "transcribe"
        note_warnings.append(f"{error}. To retry: `notes {retry} {meeting_dir.id}`")
    if summary is not None:
        said = "\n".join(
            [
                meeting.title,
                f"{meeting.started_at:%Y-%m-%d %H:%M}",
                *meeting.attendees,
                *(line.text for line in talk.lines),
            ]
        )
        if unsaid := unsaid_numbers(summary, said):
            note_warnings.append(
                f"Nobody said {'this number' if len(unsaid) == 1 else 'these numbers'} in "
                f"the meeting: {', '.join(unsaid)}. The summary may have worked "
                f"{'it' if len(unsaid) == 1 else 'them'} out, so check against the transcript."
            )
    skipped = meeting_dir.write_unless_edited(
        {
            transcript: render_transcript(
                meeting,
                talk.transcript_lines,
                talk.warnings,
                transcription_status=status,
                meeting_id=meeting_dir.id,
            ),
            note: render_note(
                meeting,
                summary,
                meeting_dir.id,
                bool(talk.lines),
                note_warnings,
                transcription_status=status,
            ),
        }
    )
    return Rendered(note, transcript, skipped)
