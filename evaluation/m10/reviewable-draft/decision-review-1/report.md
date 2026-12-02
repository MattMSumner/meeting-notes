# Offline agreement-passage candidate

The new candidate copies the complete selected agreement passage and explicit context
instead of generating a decision title. In the unchanged synthetic `empty` example,
the AUTHORED mapping copies “Agreed, release Friday.” while the tagging and rollback
promises remain separate Work groups. The earlier failed model output and original
grades are unchanged.

Source commit: `751c6701a15602822852e17e994cba99587ec1cb`. Read the [API/design](../../../../prototypes/reviewable_draft/DECISION_REVIEW.md),
[five AUTHORED previews](../../../../prototypes/reviewable_draft/decision-previews/index.md),
[complete source annex](../../../../prototypes/reviewable_draft/decision-previews/sources.md),
[source receipt](source-review.json), [source integration](source-integration.json)
and [verification](verification.json).

The model returns references only: one agreement anchor and separate supporting
context. Strict records bind complete snapshot, writing, generation and roles.
The adapter accepts only complete validated stop streams. Literal passages remain
**UNVERIFIED — human review required**. A wrong but structurally legal anchor still
passes structural validation; these examples and regressions do not prove model quality.
Existing Summary, Work, full-note workflow/archive and production interfaces stay unchanged.

Engineering validation on exact held S1: **192 [targeted passes](targeted-tests.log)** (0.36s), including
all forty original inputs mechanically; independent source review PASS with zero
source repair cycles and 63 additional in-memory probes. Required checks passed:
1421 files left unchanged; lint and strict types clean; **3770 unit passes, 6 integration
exclusions, 2073.43s pytest-reported**. Unit command wall was 2073.853332s;
all-check wall was 2080.862526s. See [raw unit log](required-unit-tests.log),
[required proof](required-checks-proof.json) and [separate completed-proof review](completed-check-review.json).
All 6473 protected prior paths and all sixteen held source additions remain exact.

The initial worker fixture/format/lint/type failures were retained and corrected before
S1. Main's first check launch failed before any check because its manifest was missing.
The next suite was intentionally stopped for the owner's meeting and is NOTPASS; the
fresh resumed run supplies the completed proof. [History](history.json) preserves
those distinctions. The original source receipt's pending-check field is historical;
later proof is separate. No completed successful unit suite was repeated.

The scratch [preview export proof](preview-export.json) covers nine exact checked-in
AUTHORED artifacts. It is not model output, a repaired capture, a generated full note
or an owner-usefulness result. Old actual previews and sealed evidence remain intact.

The [fresh six-observation proposal](diagnostic-proposal.md) passed independent proposal
review after one input-role clarification and one batched proposal revision. It remains
**NOT AUTHORIZED**: six generations, 36 metadata exchanges and 1800 shared seconds are
prospective ceilings only. All prior model/live metadata allowance remains **CLOSED0**;
this offline task made zero model/metadata calls. Future collector/freeze/guards and
fresh owner run approval remain separate gates.

The saved [base CI snapshot](base-ci.json) records Python success and Swift cancelled
with no steps, overall failure on the prior head; no cause is inferred. Later final-head
CI is separate. No capture source changed. Familiar/authored development evidence
establishes no reliability, full-note compatibility or semantic quality, saved effort,
production acceptance or M10 Built. Owner `shipit` remains the merge gate.
