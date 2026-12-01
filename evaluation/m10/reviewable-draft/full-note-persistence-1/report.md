# Offline full-note and persistence prototype — 2026-12-01

The isolated prototype now combines Summary/key points, Suggested decisions, focused
work passages and exact separately attributed writing in one source-bound full note.
Each section belongs to the same complete saved snapshot and host generation. Available
ambiguity is labelled **Needs review**; unavailable prose or incomplete/unavailable work
makes the note visibly incomplete while retaining independent usable content.

The explicit scratch archive saves each generation separately, validates the structured
record and rendering before atomic no-replace publication, and never rewrites a published
note. Loading checks immutable inputs and the generated baseline, then returns current
editable Markdown bytes with a changed flag. New incomplete drafts coexist with earlier
complete or edited drafts. Duplicate generations are refused, including identical saves.
There is no mutable current/accepted pointer, automatic promotion or cross-generation splice.

The [six full-note previews](../../../../prototypes/reviewable_draft/full-note-previews/index.md)
are **authored synthetic examples**: three normal views and unavailable-summary,
unavailable-decisions and unavailable-work demonstrations. Their prose and manual
selections are explicitly authored, never relabelled captured model generations. Main
and independent review checked each against its complete source/writing. The longer
example retains the original undertaking, review-only withdrawal, complete invoice
condition and independent checklist. The examples demonstrate structure and format;
they establish no fresh full-note model quality or saved effort.

A fresh scratch API demonstration exported all ten authored artifacts byte-for-byte,
saved an ordinary note, made a clearly labelled simulated manual edit, then saved a
new incomplete note separately. Inspection returned the exact edited bytes and changed
flag; the earlier immutable snapshot/baseline stayed exact, both generations remained
available, and a duplicate save was refused. [Export and save proof](preview-export.json)
records hashes and results. The scratch location is kept in private Chief state. No app,
production vault or real meeting was accessed or modified.

Exact-source validation: **3306 unit tests passed**, 6 integration tests excluded,
in 1913.99 seconds. Formatting reported 1374 files unchanged; lint and strict types
passed. The new targeted suite passed **216 tests** in 1.63 seconds. Tests include actual
two-process duplicate/different-generation races, an actual partial-write process exit,
errors/interrupts through publication and after commit, no-replace empty-directory races,
corrupted manifests/inputs, path guards, CRLF edits and forty original-input mechanical
serialize/render/store/load roundtrips. **The forty-input checks are not semantic/model
quality regression.** [Verification](verification.json) and the [raw unit log](required-unit-tests.log)
retain exact commands, hashes and counts.

[Independent source review](source-review.md) passed after one bounded repair cycle:
known ambiguity no longer falsely implies unfinished analysis, and Markdown Python
examples now pass Ruff formatting. Both prose kinds and six ambiguity-plus-real-failure
combinations are covered. The reviewer additionally checked all 27 state combinations
in memory and reproduced all ten authored artifacts. Initial lint/type failures and
passing targeted runs remain archived. The first Root full-suite attempt was deliberately
interrupted to apply these repairs; it is not represented as a passing suite. All
6344 older protected paths and every historical model result/grade/seal remain exact.

Source commit: `4ad98d2d01da35bfa85fc385cf2668d8c3fd9c45`. [Implementation and API](../../../../prototypes/reviewable_draft/FULL_NOTE.md)
describe the native exclusive rename, retained lock/claims/stages, strict record schema
and failure boundaries. macOS was exercised locally; Linux is not runtime-qualified.
The guarantees cover cooperating archive writers on supported filesystems, with observed
path/file-drift checks. External editors do not take the archive lock; inspection can
fail during edits or reflect bytes read before a later edit. An exception immediately
after publication can leave a committed generation; there is no automatic rollback or
resumption. Requested fsync calls do not guarantee survival of every power loss.

Production V11 is unchanged, and M10 remains unbuilt. Actual full-note model quality,
full forty-case semantic coverage, production persistence integration and complete-workflow
usefulness remain separate gates. Every prior model/live-metadata allowance remains
CLOSED with zero calls remaining. Further inference needs fresh agreed scope and budget;
only owner `shipit` authorizes the merge workflow.
