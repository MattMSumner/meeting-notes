# Offline full-note and immutable archive prototype

This additive prototype combines prose Summary/key points, Suggested decisions, the
existing focused complete work passages and separately attributed original writing.
Every section is a draft requiring review. It implements structural provenance and
scratch-storage safeguards only. Source meaning, useful emphasis, omitted work,
fresh full-note model quality and owner editing benefit remain empirical gates.
Production V11 and every older prototype/fixture/capture/grade remain unchanged.
M10 remains unbuilt. No model, live metadata, service or integration calls run here.

## Complete note

```python
from prototypes.reviewable_draft import full_note, work_review

summary = full_note.prose(snapshot, generation, "summary", summary_json)
decisions = full_note.prose(snapshot, generation, "decisions", decisions_json)
work = work_review.decode(work_review.prepare(snapshot, generation), groups_json)
note = full_note.assemble(snapshot, generation, summary, decisions, work)
assert full_note.loads(full_note.dumps(note)) == note
markdown = full_note.render(note)
```

`snapshot` is the existing complete frozen `Snapshot`: title, start, attendees,
author, whole transcript and exact original writing. Missing/unreadable input is an
error, never optional-analysis failure; missing writing is not manufactured as empty.
Explicit empty writing is valid. Imports perform no fixture reads, network calls or
writes. There is no sender, prompt, model configuration or semantic classifier here.

The prose decoder accepts exactly `{"items":[{"text":"...","sources":["T1"]}]}`.
It never accepts model-owned states, notices, identities or extra fields. Only speech
references may support prose. Existing `Section`/`Item` records can also be supplied,
including available `needs_review` analysis with an ambiguity notice and focused sources.
It displays **Needs review** and retains its notice/context without making the note
incomplete merely because of known ambiguity. `unavailable(...)` is a
separate host-owned operation with no accepted items. Host states are not valid model
output and do not rescue rejected or truncated JSON. Independent valid prose/work
can survive optional unavailable sections; the full renderer prominently marks the
note incomplete. Only unavailable prose or incomplete/unavailable work makes the note
incomplete. Incomplete/unavailable work uses existing host-owned operations.
No older sections are substituted. Empty selection says only that no passages were
selected, never that there is no work.

Each section and every nested work/group must match the exact snapshot and host
generation. The full deterministic SHA256 binding covers the complete snapshot,
all prose text, notices, states and references, and complete work state/groups/bindings.
Frozen records are revalidated, including their nested values, at render/serialization
boundaries. Versioned JSON rejects duplicate keys, nonfinite values, wrong types,
unknown and missing fields at every level. A stale binding rejects changed prose or
writing even when references happen to exist. Binding consistency is not a signature,
semantic validation or proof of model origin: host code can author a new internally
consistent record.

Summary/decision prose is escaped ordinary Markdown with readable speaker/time source
labels and focused literal excerpts. Work copies whole turns independently with
group boundaries, preserving withdrawals, conditions, whitespace and full timing.
The code infers no tasks, owners, deadlines or currentness. The person decides what
to write or promote. No task checkboxes or implementation identities are added as
product prose. Literal source/writing may themselves contain arbitrary identifiers or
checkbox-like text. Dynamic fences cannot be closed by embedded source fences.
Writing appears once in its own author-attributed section, never as generated prose.
JSON/archive inputs retain it exactly, including CRLF, indentation and missing final
newline. Markdown needs a delimiter newline before the closing literal fence; that
formatting boundary is not a change to the saved writing.

## Explicit per-generation scratch archive

```python
from pathlib import Path
from prototypes.reviewable_draft.full_note_store import Store

# Caller creates/selects an ordinary existing scratch directory explicitly.
store = Store(Path("/private/tmp/my-full-note-scratch"))
saved = store.save(note)  # exact committed generation, never “current”
inspection = store.load(generation)
inspection.note  # validated immutable structured baseline
inspection.markdown_bytes  # current user-editable bytes, not regenerated truth
inspection.markdown  # strict UTF8, with CRLF preserved
inspection.markdown_changed  # compared with the rerendered generated baseline
store.list_generations()  # inspected inventory, no selection of latest/accepted
```

The generation path is `g-` plus the SHA256 of the opaque host generation, directly
under the selected root. Slashes in ordinary host identities do not become directories;
parent-traversal identities/paths are refused. The root and every parent must already
be ordinary directories, opened through descriptors with `O_NOFOLLOW`. Archive files
and lock must be ordinary regular files with one link. Existing targets, symlinks,
FIFOs, nonordinary files and drift fail closed.

Each committed directory contains exactly:

- `snapshot.json`: complete original input, including exact writing.
- `full-note.json`: validated structured full note, version and bindings.
- `generated.md`: immutable baseline, equal to rerendering the validated full note.
- `note.md`: initially the generated bytes; editable by the user after publication.
- `manifest.json`: canonical versioned identity/binding and SHA256 inventory of the
  four baseline files, explicitly naming the editable file. It does not hash itself.

On inspection the snapshot, structured record, baseline and manifest are separately
validated and cross-checked. Manifest bytes must equal the canonical manifest rebuilt
from the validated structured record and rendering. It cannot redefine edited Markdown
as generated truth. Missing/unreadable/changed immutable inputs or manifest reject
both load and listing. Edited `note.md` bytes remain separate and are never written
back. Invalid UTF8/missing/nonordinary editable files fail without changing them.

An ordinary retained `.full-note.lock` uses an exclusive `flock` on each independent
open description. It serializes cooperating threads/processes across duplicate checks,
exclusive permanent `.claim-g-...` creation, stage writes, reload/cross-checks and
publication. The lock file is never deleted. Failed/interrupted claims stay reserved:
choose a new host generation rather than retrying/resuming that identity.

Files are exclusively created and fsynced in a new same-filesystem `.staged-...`
directory. The entire stage is reloaded, validated and compared with the exact input
and rendered baseline before publication. Publication uses macOS `renameatx_np` with
`RENAME_EXCL` (`0x00000004`), or Linux `renameat2` with `RENAME_NOREPLACE`. These are true
atomic no-replace operations, including against an existing empty directory. Missing
platform/symbol/filesystem support and rename errors fail closed; there is no ordinary
rename fallback. Staged files and claims remain as crash evidence. Staged directories
never load/list as committed generations and are never silently resumed. Unrecognized
work is retained, never automatically cleaned up.

No same-generation save overwrites anything, even identical bytes. A newer incomplete
generation coexists with prior complete or edited generations; there is no mutable
latest/accepted pointer, automatic currentness or splicing. Saving never changes a
published file. Two actual-process duplicate/distinct-generation races, actual process
exit during a partial write, and injected storage errors/interrupts exercise these
boundaries. Before publication an error leaves only claim/stage evidence; prior notes
and edits stay exact. Immediately after publication (including final directory fsync),
an exception may leave a fully committed generation. There is deliberately no rollback.
Inspect that exact identity to resolve an ambiguous save result; do not retry it.

The macOS branch was exercised locally. The Linux branch is not runtime-qualified here.
The guarantees assume ordinary local macOS/Linux filesystems supporting these syscalls
and cooperative archive writers. `flock` does not lock external editors. All observed
file/path drift is checked, and saving never rewrites published Markdown, but there is
no transactional snapshot of arbitrary simultaneous external edits, no prevention of
hostile namespace/lock replacement and no signed tamper protection. Inspection may
fail or reflect bytes read before an editor's later write. File and directory fsyncs
are requested; hardware/filesystem behavior and lack of macOS `F_FULLFSYNC` mean this
does not promise survival of every power loss or storage failure. No automated crash
recovery, lock removal, vault rewrite or production storage migration is included.

## AUTHORED examples and checks

The [six previews](full-note-previews/index.md) combine three normal examples and
unavailable-summary, unavailable-decisions and unavailable-work demonstrations.
They use unchanged familiar synthetic sources, including the existing Chief-authored
longer source, not held out. Prose is newly manual; groups derive from explicitly
authored work mappings (plus a new manual release-example mapping). They are new
authored host records, never relabelled captured model results or one actual full-note
model generation. The machine-readable manifest pins original inputs/manual mappings,
complete snapshot identities, section outcomes, writing/transcript and all output hashes.

```sh
PYTHONDONTWRITEBYTECODE=1 /Users/matthewsumner/development/meeting-notes/.venv/bin/python \
  -m prototypes.reviewable_draft.full_note_examples --case unavailable_summary

PYTHONDONTWRITEBYTECODE=1 /Users/matthewsumner/development/meeting-notes/.venv/bin/python \
  -m prototypes.reviewable_draft.full_note_examples \
  --output-dir /private/tmp/new-full-note-previews
```

The fresh-only exporter requires an existing ordinary parent and refuses every existing
destination, including edited or interrupted exports. It opens no app and writes no
vault. The checked-in authored artifacts reproduce byte for byte. Forty parameterized
checks serialize, render, archive and load every original frozen input unchanged,
including original writing. These are **mechanical forty-input checks, not full40
semantic regression or full-note quality evidence**. Actual inference and metadata
authority remain CLOSED, with no transferred old allowance. Chief owns independent
acceptance, full-suite checks, integration and any later explicit commit instruction.
