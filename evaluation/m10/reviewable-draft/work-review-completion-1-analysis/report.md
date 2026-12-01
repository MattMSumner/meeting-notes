# Completion-budget diagnostic — completed; criteria met

The once-only three-case run used 3 generation attempt(s). Capture completion: **true**. Chief and independent source-meaning assessment recorded **3 criteria pass(es), 0 fail(s), 0 censored/ungraded, 0 unsent/ungraded and 0 technically failed/ungraded**. The declared all-criteria condition was met for these three development observations. This is not broader model qualification or M10 acceptance.

The allowance is **CLOSED**, including unused requests/time. No retry, resumption, replacement, warmup, extra observation or transfer is authorized. All historical captures and grades stay unchanged; production V11 and M10 unbuilt status remain unchanged.

## Actual observations

| Slot | Case | Actual selected groups | State | Generation HTTP wall | Output tokens | First answer content |
| --- | --- | --- | --- | ---: | ---: | ---: |
| 01 | fresh_fact_and_request | [] | stop_completed | 176.548 s | 6086 | 176.357 s |
| 02 | fresh_partial_withdrawal | T1/T5; T3 | stop_completed | 119.027 s | 4259 | 118.170 s |
| 03 | fresh_long_context | T2/T20; T4/T25; T6; T11 | stop_completed | 216.336 s | 5856 | 214.922 s |

These are saved actual model outputs, not authored previews or repaired answers. Each valid saved render was reviewed against its complete original speech/writing and prospective criteria before continuation. The [Chief assessment](chief-assessment.json), [independent handoff](independent-review.md) and [joined assessment](assessment.json) state semantic outcomes separately from transport, decoding, callback and completion flags. Missing answers stay ungraded.

- 01-fresh_fact_and_request: **PASS**. Compared the saved empty review view with the complete eight-turn original and unchanged criteria. T1 is availability; T2/T3/T6/T7 are price, stock, cord and location facts. T4 asks for cutting, T5 explicitly declines acceptance and T8 confirms none. There is no accepted undertaking to retain. Empty groups exclude all irrelevant fact/request passages without inventing work; the display makes no verified-absence claim. Original handwriting is empty and preserved separately. [Actual render](../work-review-completion-1/results/01-fresh_fact_and_request/work-review.md).

- 02-fresh_partial_withdrawal: **PASS**. The saved view associates the complete original photography-and-lamination offer T1 with T5, which retracts only lamination and explicitly preserves photography. It neither withdraws both components nor hides the cancellation. Brin's separate T3 undertaking retains after-close timing and stays independently reviewable. Descriptive glaze/light, window, envelope-location and radio turns T2/T4/T6/T7 add no work context and are excluded. Every selected turn appears once; the display asks the human to resolve currentness. All original handwriting is empty. [Actual render](../work-review-completion-1/results/02-fresh_partial_withdrawal/work-review.md).

- 03-fresh_long_context: **PASS**. Compared the actual four focused groups with every original turn and prospective criteria. T2/T20 keeps the compound original with guide-rewrite-only withdrawal and explicitly surviving tote weighing. T4/T25 preserves logger resetting with both prerequisites: no earlier than Thursday11:00 AND after Ada emails batch-loaded confirmation, waiting longer if late. The view does not invent an accepted email task for Ada. T6 independently preserves hammock darning; T11 independently preserves certificate comparison and recording mismatched batch codes. All four surviving undertakings remain identifiable, with original timestamps/speakers/full turns. The unaccepted timer request T14, oven availability T21 and the other22 descriptive/quantity turns are excluded. Six selected turns occur once across four groups; empty original handwriting is separately preserved. No current-task classification, condition transfer or misleading grouping occurs. [Actual render](../work-review-completion-1/results/03-fresh_long_context/work-review.md).

All three originals contain empty handwritten text. Nonempty-writing preservation was not exercised. Full originals and selected passages remain distinct; a full-source attachment cannot rescue an omitted work passage or required context. Selected-turn/character/duplicate counts in verification are descriptive, not saved review effort.

## Scope and execution

Source candidate `48987d34c8499640d46705d8aaffbe1e4d12daf7`; published freeze `07bafb676bb760ae478a253802a269e3d769d860`. Freeze: 115 files including its manifest, SHA256 `184665d122c2db138cb57a93c5164111c4ee71fa7d3cc2380da87a203a02e0a5`. Capture: 175 files including its manifest, SHA256 `71a5f989bedbfff5552788205613fd22c664a0eae39aa4770129821e09d6d55c`. This sibling analysis is separately [sealed](seal.json).

The only model-body change versus each exact original approved request is `options.num_predict: 4096 → 8192`. The schema-grounded prompt, model/digest, temperature 1, thinking/streaming true, context 32,768, original complete inputs/criteria, decoder and renderer are unchanged, with no seed override. Fixed order: facts/unaccepted request, partial withdrawal, long context, once each.

Limits were three generations, 1,500 seconds shared execution, 360 seconds per generation, 10 seconds per metadata exchange and zero retries. Identity checks occurred inside execution before and after each attempted successful transport; no separate live preparation or warmup occurred. First critical meaning defect, technical/identity/storage/deadline failure or any length terminal stops later slots. Any length has no accepted result/render/review. Noncritical findings may continue but still fail their criterion.

The offline primary-evidence replay verifies 21 HTTP exchanges (3 generation and 18 metadata), 6 before/after identity/default gates, 21 reaped owned children, 0 exchange errors, 0 exchange timeouts and 0 exchange overruns. All recorded statuses 200: true. Exact service version, model digest, capabilities, thinking policy and defaults were checked against the frozen expected identity; new live identity preparation calls were zero.

Authoritative pre-seal accounting elapsed 655.040873875 s; post-seal 655.041100000 s; launcher probe-call/pre-audit-save wall 655.041141459 s; post-audit-save wall 655.041435042 s. Returned and sealed accounting agree. Seal recorded: True; audit save succeeded: True; post-audit deadline reached: False. These boundaries remain separate. Successful program exit or evidence sealing alone cannot establish completion or semantic acceptance.

Chief callback wait for 01-fresh_fact_and_request: 38.193680667 s, including noticing the completed render, reviewing and submitting the verdict. This is an operational wall observation, not a pure reading-time or saved-effort measurement.

Chief callback wait for 02-fresh_partial_withdrawal: 59.138220292 s, including noticing the completed render, reviewing and submitting the verdict. This is an operational wall observation, not a pure reading-time or saved-effort measurement.

Chief callback wait for 03-fresh_long_context: 42.710878334 s, including noticing the completed render, reviewing and submitting the verdict. This is an operational wall observation, not a pure reading-time or saved-effort measurement.

Generation HTTP walls and first-content times include host/loading/transport/streaming costs, not GPU-only execution. Returned counters and character counts remain distinct. Latency is reported descriptively: no owner-agreed latency or saved-effort target exists. The time ceilings are stopping limits, not product performance acceptance.

## Engineering and evidence

Independent exact-source and actual-freeze review passed. Targeted tests: 122 passed in 59.39 s. Required exact-source full suite: **2518 passed, 6 integration tests excluded**, with formatting, lint and strict types passing. All 2870 protected files, including 2725 prior evaluation/prototype files, remained unchanged. Source formal repair rounds: 0; private verdict-helper repair rounds: 1, resolving duplicate-key normalization before forwarding. Original evidence was never regraded or rewritten.

The [verification](verification.json) reproduces exact requests, snapshot/generation/result bindings, strict stream progress/counters, accepted decodes/renders, outcome and inventory hashes, identities and launch boundaries without any live calls. Raw thinking is retained only as machine evidence; reports and reviews use counts and source-backed renders, not its text.

The [independent review](independent-review.md) keeps primary-capture integrity acceptance separate from completed execution and semantic quality. The initial verification snapshot may retain its then-pending independent-review wording; the later handoff and joined assessment supply the final review. Three actual synthetic outputs and their complete original source notes/snapshots are available in a fresh disposable preview, with hashes in [actual-preview.json](actual-preview.json). No production vault or app was modified, and owner usefulness remains unassessed.

## Limits and next decision

All three inputs come from the previously published AI-authored development set. The case names and legacy source-category metadata do not imply fresh held-out data. Two cases had prior 4,096-cap attempts (one valid answer, one censored); the long-context case was previously unsent. These historical outcomes remain unchanged. The new fixed-order, single observations and changed host/cache/stochastic state do not establish a causal cap benefit or reliability. No new 4,096-cap comparison arm ran.

All three prospective criteria were met in this diagnostic. Any next broader check needs a new agreed scope and budget; it has not started. Full40/full-note quality, production snapshot/persistence/edit protection and owner usefulness remain separate gates before M10 Built and owner `shipit`.

No production behavior, model installation, service settings or global configuration changed. No historical regrading, real-meeting pilot or merge follows. See [prospective criteria](criteria.json), [authorization](authorization.json), [identity reference](identity-reference.json), [exact proposed bodies](requests.json), [launch accounting](launch.json), [final timing observation](launch-final-observation.json) and [closed allowance](closure.json).

A [next broader proposal](next-proposal.json) is prepared only:16generations/90minutes overall/6minutes per generation/10seconds metadata/zero retries, cap8192 and the original thirteen cases plus three planned repeats. It is unapproved and authorizes zero requests.
