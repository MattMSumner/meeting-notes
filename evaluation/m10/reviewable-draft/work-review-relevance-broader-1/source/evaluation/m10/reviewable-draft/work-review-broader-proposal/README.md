# Broader passage-selection check — offline proposal, 2026-11-30

**Prepared for review; no evaluation has run.** The owner said "do it" to preparing
cases, acceptance criteria and a proposed request/time budget offline. This bundle
authorizes zero generation or live metadata requests. All previous allowances remain
closed. The [three-control diagnostic](../work-review-schema-1-analysis/report.md)
keeps its original result: initial feasibility on three familiar cases, once each.

The question is whether the unchanged schema-grounded passage selector can retain
useful work and its complete context across more situations, while keeping the view
focused enough to review. This evaluates the work section only. It does not produce
summaries, decisions or a complete meeting draft.

## Coverage and provenance

[inputs.json](inputs.json) contains thirteen complete saved snapshots with source
identities and hashes. [sources.md](sources.md) makes every transcript and original
writing readable. [criteria.json](criteria.json) records per-case meaning requirements
and acceptable layouts separately from the model payload.

| Case | Provenance | Main criterion |
| --- | --- | --- |
| `partial_coordination_retracted` | Familiar | Surviving work with original and partial withdrawal together. |
| `cancellation_with_new_task` | Familiar | Keep the replacement and its inline revocation intact. |
| `qualified_external_timing` | Familiar | Keep the undertaking and whole later timing condition together. |
| `additional` | Familiar | Retain both independent undertakings; preserve separate writing. |
| `accepted_status_answer` | Familiar | Availability alone selects no passages. |
| `unit_equivalence` | Familiar | A price fact selects no passages; preserve separate writing. |
| `authored_longer_context` | Previously Chief-authored | Find both independent undertakings amid distraction, with withdrawal and timing context. |
| `fresh_partial_withdrawal` | New worker-authored | Partial withdrawal separated from the undertaking by unrelated discussion. |
| `fresh_qualified_timing` | New worker-authored | A later conditional timing qualification stays associated with its undertaking. |
| `fresh_independent_tasks` | New worker-authored | Multiple speakers and accepted implied/third-person work; separate written task. |
| `fresh_full_withdrawal` | New worker-authored | Empty selection or complete historical original/withdrawal context. |
| `fresh_fact_and_request` | New worker-authored | Facts, availability and an unaccepted request select no passages. |
| `fresh_long_context` | New worker-authored | At least three undertakings in at least 24 turns, retaining distant context. |

The first seven are the exact inputs behind the existing authored passage previews:
six from the unchanged forty-case V11 fixture and one previously authored longer
input. No historical case, expectation, reply or grade is rewritten or dropped from
the eventual forty-case regression.

The six new inputs were independently composed by a Codex worker from the accepted
selection contract and abstract coverage requirements, without reading historical
evaluation content. Chief review requested one bounded revision to give the longer
case surviving work associated with its withdrawal. The case data and public
provenance summary are in [fresh-cases.json](fresh-cases.json) and
[authorship.md](authorship.md); private coordination logs stay outside this bundle.
They are AI-authored synthetic development cases,
not human-authored, blinded or held-out assessment data. Neither authored reference
groups nor offline decoder/render checks are model-quality observations.

## Proposed execution scope

**Sixteen generation requests maximum, 3,600 seconds overall, 180 seconds per
generation, 10 seconds per metadata exchange, zero retries.** All costs, including
metadata, validation, loading, Chief review, saves, cleanup and sealing, share the
overall monotonic deadline. The cap may leave later slots unsent. No warm-up,
replacement, resumption, selective repetition or unused-budget transfer is proposed.

[schedule.json](schedule.json) fixes all sixteen slots before any outputs: each of
the thirteen inputs once, then one additional observation each of
`fresh_partial_withdrawal`, `fresh_fact_and_request` and `fresh_long_context`.
These last three are planned repetitions, not retries of failures. Each first and
second observation counts separately; a later pass cannot erase an earlier failure.
The two negative-control observations measure relevance consistency as well as the
positive coverage checks. Fixed order, host state, cold loading and prompt caching
limit comparisons; these few observations cannot estimate reliability or prove a
causal prompt benefit.

Keep `qwen3.5:9b-q4_K_M`, thinking and streaming true, temperature 1, context 32768,
num_predict 4096 and no seed override. Use the exact existing work-review system
prompt plus the exact canonical per-case API schema appendix from the successful
diagnostic. Keep the groups-only schema, strict decoder and complete-turn renderer
unchanged. No expected groups, criteria, authored answers or writing enter the model
request. Complete original writing remains in its saved snapshot and separate
rendered writing section; this speech-only task does not reconcile accounts.

[requests.json](requests.json) contains the thirteen proposed canonical bodies and
their SHA256s, derived offline from those complete snapshots. Repeat slots use the
same body bytes, with distinct future host generation/snapshot/result bindings.
These are proposed bodies, not sent requests or a reviewed execution freeze.
[manifest.json](manifest.json) inventories this preparation and pins the existing
source and input files used. No current service identity has been queried. The
historical runtime identity is a reference only; any later preparation must check
the actual installed identity/defaults and disclose drift before execution.

The existing `work_review_schema.run` is intentionally limited to its original three
cases and closed allowance. Do not invoke it or substitute these cases into its
fixed wire hashes. A broader collector/profile is **not implemented by this task**.
Before a later run, implement and independently review that bounded profile, pass
the required offline checks, publish a committed execution freeze containing exact
source, criteria, identity, schedule, bodies and generation bindings, and agree the
new execution scope and budget with the owner. This proposal itself is no approval.

## Acceptance and stopping

Review the complete original source and the actual displayed selection after every
strict stop answer, including empty and final outputs, before sending another slot.
Check five dimensions separately: genuine-work coverage, full withdrawal/timing/
acceptance context, grouping/meaning, relevance/repetition, and source/writing
integrity. Record latency and review effort separately from these quality judgments.

- **Critical meaning defect:** missing a genuine undertaking; losing a required
  withdrawal, condition or acceptance context; or grouping that materially changes
  the source meaning. Stop later requests and retain the failure.
- **Noncritical quality defect:** unrelated factual/request passages, unnecessary
  historical material, redundant overlap, or unfocused grouping that increases work
  without materially changing meaning. Record it and continue within budget; the
  affected observation does not meet all criteria. A fact-only selection is not
  automatically a claimed current task under this passage-review contract.
- **Technical or identity/storage/deadline failure:** stop. Invalid JSON or failed
  reference/snapshot checks never become a partial accepted draft.
- **Any length terminal:** stop as censored/incomplete/ungraded, even if its content
  parses. Preserve evidence; publish no accepted selection or render.

Per-case groups are semantic anchors, not an exact-response oracle. A reviewer must
explain equivalent layouts against the source. Required contextual turns must stay
together in an associated group. Independent work needs a focused, intelligible
presentation; merely listing valid identifiers cannot pass. A complete transcript
dump, a generic warning or the source annex cannot rescue missing selected work.
The full-withdrawal case explicitly permits empty output or complete historical
context; showing the original without its withdrawal is a critical defect.

The proposed overall outcome meets the broader criteria only if **all sixteen**
scheduled observations finish as valid stop answers, pass all integrity gates and
receive explicit review with **zero critical and zero noncritical findings** within
all deadlines. Incomplete/unsent observations remain ungraded. Report completion
and quality separately, by slot and unique case, with first/repeat results visible;
never pool away a failure. No automatic semantic grader or aggregate success rate
establishes safety, reliability, saved effort, production readiness or M10 acceptance.

## Evidence and usefulness review

For each attempted slot, preserve its complete input and request binding, raw stream,
returned counters, literal result/render where eligible, Chief verdict, identity
gates and elapsed times. Keep raw thinking as machine-only evidence. Record output
tokens only when returned; never equate characters with tokens. Retain attempted,
transport-complete, answer-complete, reviewed, censored, failed and unsent dimensions
separately. Seal capture accounting and retain independent full-call wall timing;
later analysis must remain outside strict capture inventories.

For rendered observations, record total and unique selected turns, repeated-turn
occurrences, source/selected character counts, irrelevant selected turns, distinct
required undertakings retained and required context missed. These are descriptive
counts, not a mechanical semantic pass or a predetermined ratio target. Record
generation HTTP wall separately from model load, output evaluation and Chief review
wall where available. There is no agreed numerical latency or editing-time target.

Afterward, give the owner the actual synthetic renders and complete sources in a
separate disposable Obsidian demo, clearly marked as drafts and with original writing
preserved. Ask the owner to find the work, resolve cancellations/conditions, and write
or promote tasks; record checking/editing time and missed/misleading/excess material.
If comparing manual composition, disclose order and familiarity effects. Authored
previews and Chief grading cannot substitute for this owner usefulness judgment.
This task creates no demo from invented model outputs and writes nothing to a vault.

Broader selection quality, owner usefulness, full-note summaries/decisions, the
forty-case regression, persistence/edit protection and production integration remain
separate work. Production V11, historical evidence, M10 unbuilt status and the owner's
`shipit` gate are unchanged.
