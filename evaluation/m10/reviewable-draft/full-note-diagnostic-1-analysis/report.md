# First fresh full-note diagnostic: stopped on critical decision errors

The first case, `empty`, has three speech turns and empty handwritten notes.
The run stopped after its Suggested decisions section. It returned two
sections, used **2 generation requests and 12 metadata exchanges**, and saved
both required Chief reviews. It produced **no complete full note**; 16 generation slots
were never sent. All six complete-note cases remain **UNGRADED**, with null finding counts.

## What failed

The speech contains Sam's individual promise to tag the release Friday, Alex's individual
promise to check the rollback procedure, and an agreement to release Friday. The generated
decisions instead say “Tag the release Friday” and “Check the rollback procedure.”
The rollback promise was promoted into a decision without an agreement. The first item
also substitutes tagging for the distinct agreed release activity. Source excerpts and
draft labels do not supply those missing agreements.

Read the [actual summary](meaning-inputs/actual-sections/01-summary-display.md),
[actual decisions](meaning-inputs/actual-sections/02-decisions-display.md) and
[complete original source](meaning-inputs/complete-original-sources/empty.md).

| Available section | Initial Chief grade / critical findings | Locked independent grade / critical findings |
| --- | --- | --- |
| Summary | PASS / 0 | PASS / 0 |
| Suggested decisions | FAIL / 1 | FAIL / 2 |

The independent [actual report](independent-grade-lock.json) was copied and hash-locked
before Chief or aggregate exposure. The initial Chief callback identified the rollback
error; independent review also identified the tagging/release error. A separate
[adjudication](adjudication.json) accepts that additional distinct finding. Both initial
counts, reasons and grades remain unchanged. These section assessments do not grade
the missing complete note. [Joined assessment](assessment.json).

## Run and integrity

The saved critical callback stopped every later slot, as declared prospectively.
Exit 1 is the expected critical-stop result, not a passing complete run. No retries,
warmups, replacements, resumption or transfer occurred; all unused allowance is closed.
All 14 captured HTTP exchanges returned 200, all owned children were reaped, and the
four complete before/after identity sets matched the frozen historical defaults.
Both generation streams ended strictly with stop; neither was censored.

The partial capture contains 129 sealed payload files, its manifest, and one separate
post-seal observation (131 files total). Timing boundaries remain separate: authoritative
pre-manifest write 294.534960375s;
post-seal 294.535557666s; launcher full call
294.535816333s; actual post-execution save
294.536059041s. No overrun was recorded.
Operational review waits total 116.625s, including noticing,
tools and submission; they are not pure reading time or saved effort.

Independent [primary-integrity review](primary-integrity-review.txt) accepts the integrity
of this partial stopped capture. [Verification](verification.json),
[capture inventory](capture-manifest.json), [execution audit](execution.json) and
[closure](closure.json) preserve the exact boundaries. Raw model response/thinking text from this run stays
private; published evidence contains actual displays, structured outcomes, hashes and counts.

## Engineering evidence and limits

The private runner passed independent review after one repair cycle and
[34 offline tests](runner-offline-tests.log) under Python 3.13.16. Initial source failures
and before-fix regressions remain preserved. Current repository format (1398 unchanged),
lint and strict types passed. The unchanged model-facing source retains its earlier
**3578 unit passes / 6 integration exclusions**; no duplicate suite was run for these data
and documentation additions. [Earlier exact-source proof](../full-note-workflow-1/verification.json).
All 6379 older protected paths and accepted source bytes remain unchanged.

Freeze-head CI snapshot at 2026-12-02T15:47:11.829243+00:00: in_progress
(no conclusion yet), attempt 1;
Swift success,
Python in_progress.
No hosted rerun was requested. [Saved snapshot](ci.json); later final-head CI is separate.

The [scratch export proof](preview-export.json) covers only the two actual partial
sections and complete originals. No note is manufactured from missing sections and
no archive generation was saved. Fresh complete-note quality/usefulness remains open.
These familiar development observations establish no held-out reliability, all-forty
semantic coverage, saved effort or production acceptance. Production V11 is unchanged,
M10 remains unbuilt, and only owner `shipit` permits merging.

The next candidate should distinguish an agreed activity from an individual's undertaking
before another independently reviewed, freshly authorized quality run.
