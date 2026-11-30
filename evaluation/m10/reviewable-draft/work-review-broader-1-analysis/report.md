# Broader passage-selection evaluation — incomplete

The once-only run stopped on its third request, as required by the prospective length rule. Two valid answers met their source-meaning criteria. The fact-and-unaccepted-request case reached the 4,096-token output cap without answer content and is **incomplete/ungraded**. Thirteen later slots, including every planned repeat, were never sent. The declared sixteen-answer all-criteria condition was not met; this does not qualify the configuration for broader use.

The allowance is **closed**. There were three generation attempts, zero retries, replacements or warmups. Unused requests and time authorize no continuation. All historical captures and grades remain unchanged. Production V11 and M10 unbuilt status are unchanged.

## Actual observations

| Slot | Case | Actual selected groups | Outcome | Generation HTTP wall | Output tokens |
| --- | --- | --- | --- | ---: | ---: |
| 01 | Fresh partial withdrawal | T1/T5; T3 | Criteria met | 116.399 s | 4,049 |
| 02 | Familiar partial withdrawal | T1/T2 | Criteria met | 107.191 s | 3,844 |
| 03 | Fresh facts and unaccepted request | No answer | Length-censored; ungraded | 129.891 s | 4,096 |
| 04–13 | Remaining initial observations | No requests | Unsent; ungraded | — | — |
| 14–16 | Three planned repeats | No requests | Unsent; ungraded | — | — |

These are actual outputs, not the earlier authored previews. Chief review compared each valid render with its complete frozen original speech/writing and the prospective criteria before permitting continuation. Neither valid answer contained irrelevant selections, missing required context, duplicated passages or invented work. This finding covers two answers, not the missing fourteen observations.

- [Slot 01 actual render](../work-review-broader-1/results/01-fresh_partial_withdrawal/work-review.md) keeps the two-part offer and later lamination-only withdrawal together (T1/T5), retaining surviving photography. Brin's independent cash-float reconciliation after close remains in its own group (T3). The four descriptive distractors are excluded. All 252 selected speech characters occur once, from 468 original speech characters.
- [Slot 02 actual render](../work-review-broader-1/results/02-partial_coordination_retracted/work-review.md) keeps both original turns together (T1/T2), retaining invoice sending and the review-only withdrawal. All 74 original speech characters are retained once. The human is asked to determine currentness; no generated task state is asserted.
- [Slot 03 outcome](../work-review-broader-1/results/03-fresh_fact_and_request/outcome.json) records a valid length terminal with a matching 4,096 counter, 16,583 thinking characters and zero answer characters. There is no accepted result, rendered answer or meaning-review record. No semantic conclusion about negative relevance follows from thinking or the missing answer.

Both reviewed originals have empty handwritten text. Cases testing nonempty writing, distant conditions, long context and independent undertakings remain unobserved. No repeat was completed; no repeatability result exists.

## Execution and integrity

Source candidate: `124fd1058949dd72ab68cc805eadd3705d69f0a7`. The immutable execution freeze was committed and pushed at `4fb476e49add7a3df58925a9b6fba634a3c4e2a3` before launch. Chief verified remote HEAD and all committed freeze bytes before starting; the independent reviewer's direct remote/publication confirmation arrived after execution had begun and is recorded as such.

Freeze: 130 artifacts plus manifest (131 files), manifest SHA256 `af2810d57e579e8620bab5d28e2dbb675280eda9463bb693f69afb0c57f564f8`. Capture: 184 artifacts plus manifest (185 files), manifest SHA256 `61317c386375c8421a7751f623de129cdfbf9336458b41458a8712e9972986b5`. Analysis remains outside both strict inventories. The [offline replay](verification.json) reproduces all saved bindings, stream counts, valid strict decodes/renders, outcome inventories and original evidence hashes; it makes no model or metadata calls.

The fixed schedule contains 13 unique synthetic inputs and three additional planned observations. The unchanged schema-grounded prompt used `qwen3.5:9b-q4_K_M`, temperature 1, thinking/streaming true, context 32,768 and output cap 4,096, with no seed override. Ollama version 0.40.13, model digest, capabilities, thinking policy and defaults matched at all six before/after gates. Eighteen execution metadata exchanges and three generation exchanges were HTTP 200, with all 21 owned HTTP children reaped, no technical failures, timeouts or deadline overruns. Maximum metadata wall was 0.077161 s. Separate identity preparation used three read-only metadata exchanges in 0.149420 s and no generations.

The sealed accounting elapsed 419.550552083 s. Post-seal wall was 419.550843875 s, launcher pre-audit wall 419.550899625 s, and post-audit-save wall 419.551395292 s (about seven minutes), all below 3,600 s. The seal exists and audit save succeeded; capture, answer and review completion remain false because the schedule stopped early. Successful program exit and evidence preservation do not imply completion or quality acceptance.

Chief callback waits were 14.938627333 s and 48.334706583 s, including time to notice the completed render, assess and submit the verdict. They are operational wall observations, not a saved-effort measurement or a pure reading-time benchmark. Generation HTTP walls include transport/loading/streaming and are not GPU-only timings.

[Engineering evidence](engineering.json): independent source and actual-freeze reviews passed. The exact five added source files passed 135 targeted tests and the required full suite: **2,396 passed, 6 integration tests excluded** (1,062.17 s), with formatting, lint and strict types passing. All 2,478 protected files, including 2,383 prior evaluation/prototype files, remained unchanged. The collector was additive; old source, bodies, captures and verdicts were preserved.

The [independent primary-capture review](independent-review.md) passed, and its separate source-meaning grades agreed with Chief assessment: two criteria passes, zero critical/noncritical findings among those two answers, one censored/ungraded observation and thirteen unsent/ungraded observations. No derivative correction was required. The reviewer recorded its meaning assessments before consulting the Chief verdicts. This was not a blinded assessment. The [joined assessment](assessment.json) keeps integrity acceptance and limited semantic grades separate from the incomplete run. The earlier verification snapshot retains its then-pending review wording; the independent handoff supplies the later verdict.

The two exact actual renders, three complete synthetic source notes/snapshots and one unavailable notice were copied to a fresh disposable preview folder. Its [file manifest](actual-preview.json) verifies ten files. No production vault was modified and no app was opened. Owner usefulness remains unassessed.

## Limits and next decision

The inputs are AI-authored development material, neither blinded nor held out. One fresh positive case and one familiar positive control produced valid results. The fresh negative case was censored; the other cases and all repeats were unsent. This gives no broad negative-relevance, longer-context, reliability, causal prompt-benefit or saved-effort result. Zero findings among two reviewed answers does not characterize the remaining schedule.

The current thinking-enabled configuration did not complete this bounded broader check. Keep the existing evidence and stopping policy. Any further model experiment needs fresh agreed scope and budget; there is no authorized retry, replacement, resumption, cap increase or model/service/configuration change. Full40/full-draft quality, production snapshot/persistence/edit protection and owner usefulness from actual synthetic Obsidian outputs remain separate gates before M10 Built and owner `shipit`. No real-meeting pilot or merge is authorized.

See [Chief assessment](chief-assessment.json), [verification](verification.json), [launch accounting](launch.json), [final timing observation](launch-final-observation.json), [prospective criteria](criteria.json), [authorization](authorization.json) and [closed allowance](closure.json). Raw thinking is retained only as machine evidence; this report uses counts, not its text.

The [analysis seal](seal.json) inventories this sibling analysis separately from the immutable freeze and capture.
