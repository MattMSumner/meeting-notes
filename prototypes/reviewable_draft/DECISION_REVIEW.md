# Offline possible agreement passages

This new candidate replaces generated decision titles with complete literal agreement
turns and explicit supporting context. It is an isolated offline prototype. Existing
summary, Work, full-note workflow, archive and production interfaces remain unchanged.
All model and live metadata allowances remain **CLOSED0**. No sender, model call,
metadata query, production configuration or vault operation is provided here.

The motivating unchanged synthetic `empty` fixture contains an individual tagging
undertaking (T1), an individual rollback-check undertaking (T2) and the explicit
"Agreed, release Friday." (T3). The new AUTHORED mapping selects T3 literally and keeps
T1 and T2 as separate AUTHORED Work groups. It does not repair the captured failed
generation, change its assessments or establish that a model can select these correctly.

## Selection contract

`decision_review.prepare(snapshot, generation_id)` requires a complete revalidated
`Snapshot` and a nonblank host generation string. Every input field, including writing,
metadata and host identity, must encode strictly as UTF8. The complete source and
writing remain bound to the prepared input; only speech and meeting metadata appear
in its model-neutral selection payload.

The complete model response has exactly this shape:

```json
{"selections": [{"agreement": "T3", "context": ["T1"]}]}
```

An agreement is exactly one speech reference; context is an array of other speech
references. No model prose, quotes, titles, owners, dates, states or identity fields
are accepted. Strict decoding rejects duplicate keys, nonfinite constants, extra or
missing fields, wrong types, unknown references, N references and self-context.
All supplied rows and references are validated before deduplication. Duplicate context
references and identical selections canonicalize mechanically. Repeated anchors with
different context are ambiguous and rejected. Selections sort by anchor chronology;
their context sorts by source chronology. Rendering interleaves each anchor and its
context in complete source chronology while keeping their explicit roles.

The prompt distinguishes agreements from unilateral undertakings, facts, unaccepted
proposals or requests and bare acknowledgments. It asks for proposal context needed by
elliptical acceptance and full later conditions, qualifications and withdrawals. It
does not resolve currentness or use keyword rules to judge meaning. The validator has
no semantic oracle: a wrong but structurally legal T1 or T2 agreement anchor is accepted
as **UNVERIFIED**, never as proof of agreement or a passing meaning result.

`Prepared`, `Selection` and `Result` are distinct frozen records. Domain-separated
SHA256 bindings cover complete snapshot, generation, exact prepared payload, anchor
and context roles, selection content and host state. Nested records revalidate at
construction, serialization and rendering boundaries. Hashes detect changed or mixed
records; they are not authentication against someone deliberately rebuilding bindings.
`prepared_dumps` / `prepared_loads` and `dumps` / `loads` have strict versioned record
kinds and exact fields. No new full-note archive schema is introduced.

`decode` accepts a complete valid selection. `host_incomplete` is a separate host route
for independently valid groups only; it never salvages malformed or truncated model
content. `host_unavailable` retains complete input and no accepted passages. A valid
empty selection remains distinct from unavailability and does not prove no agreements.

`render_section` copies literal complete selected turns using the existing escaping,
fence and source helpers, marks selected agreement and context roles, and requires human
review. `render_result` adds separately attributed exact original writing once. Neither
falls back to the full transcript or generates semantic conflict/resolution prose.

## Pure wire adapter

`decision_generation.prepare(snapshot, host_generation)` returns immutable canonical
request bytes. Settings are fixed at `qwen3.5:9b-q4_K_M`, temperature 1, thinking and
streaming enabled, context 32768 and output cap 8192, with no seed. The complete schema
is supplied in `format` and appended to the system prompt. The estimate counts every
UTF8 request byte, including the duplicated schema, and reserves the full 8192 output
plus 1024 framing allowance. Oversized requests fail before truncation. This conservative
estimate is not a token measurement or a guarantee about server chat framing.

`decode(prepared, raw_bytes)` reuses only the existing pure
`full_note_generation._content` parser and its pure dependencies. It requires complete
newline-terminated NDJSON, exact model and assistant role, strict event/message fields
and types, one final `stop`, nonnegative integer counters only on the terminal event,
and `eval_count <= 8192`. Partial, length, error, trailing, duplicate-key, nonfinite and
invalid Unicode streams fail. Durations and prompt counters are not output token counts.
Generic `DecodeError` text exposes no private thinking. Input, packet integrity and
control exceptions stay fatal; there is no blanket catch or automatic failure fallback.

`Accepted` binds the packet, raw SHA256 and decision result. Raw bytes remain on the
caller-owned in-memory record with repr suppressed; no artifact exports them. Validation
and the adapter's `render` reparse the raw bytes and revalidate the outcome. Use those
boundaries before consuming an accepted response. Request `dumps` / `loads` are strict
and versioned. No transport or IO runs at import or during these core APIs.

The core import closure is `decision_generation`, `decision_review`,
`full_note_generation`, `full_note`, `work_review`, `generation`, `model`, `render`
and package initializers, plus Python's standard library. No runtime probe, diagnostic
collector, HTTP helper, archive store or example loader is imported by the core.

## AUTHORED examples and checks

[The deterministic preview packet](decision-previews/index.md) includes the exact
original `empty` input plus four newly AUTHORED synthetic examples: unilateral-only,
proposal and elliptical acceptance, qualified agreement and withdrawn agreement.
Every example is explicitly AUTHORED, with complete source annex, structured records,
manifest and hashes. Composition validates matching decision and existing Work records,
uses the existing Work renderer, inserts the new section before original writing, and
retains the writing once. This is an authored section composition, not a captured or
generated full note. Explicit export requires a fresh directory:

```sh
python -B -m prototypes.reviewable_draft.decision_examples --output-dir NEW_DIRECTORY
```

Targeted tests cover literal T3, separate T1/T2 Work, wrong legal anchors remaining
unverified, proposal/acceptance context, unaccepted requests, conditions, withdrawals,
writing-only confirmation, exact multiline/fenced source, empty/incomplete/unavailable,
tampering at every bound layer, strict JSON/NDJSON, counters, raw privacy, context byte
limits and pure imports/APIs. All forty original snapshots undergo mechanical complete
prepare and serialization roundtrips only. These are engineering checks, not forty-case
meaning coverage, fresh model quality, held-out reliability or owner usefulness.

A prospective quality evaluation should independently assess the actual selected
agreement and necessary context on the unchanged release fixture and the four authored
cases, explicitly counting wrong undertaking anchors, missed agreements and omitted
conditions/withdrawals. Source review and mechanical tests cannot supply those grades.
Chief must prepare a concrete bounded proposal and obtain fresh owner authorization
before any model or metadata request. A full-note workflow migration and diagnostic
runner are separate future work. No evaluation is authorized by this document.
