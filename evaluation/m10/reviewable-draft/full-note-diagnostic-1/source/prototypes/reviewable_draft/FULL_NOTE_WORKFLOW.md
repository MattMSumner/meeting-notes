# Offline full-note model-facing workflow

This additive prototype prepares three independent requests for **Summary/key points**,
**Suggested decisions** and **Work passages**, in that fixed order. It connects the
existing [full-note assembly](FULL_NOTE.md) and its caller-selected immutable archive
to an explicitly required transport. There is no default transport, HTTP implementation,
CLI, model call, metadata call, retry, resume, mutable current pointer or production
integration here. Calling these APIs supplies no budget or inference authorization.
All earlier model and live-metadata budgets remain **CLOSED0**.

Fresh full-note quality, full forty-case semantics, production integration, complete
workflow owner usefulness and **M10 Built remain pending**. Prose prompts have not had
fresh model-quality testing. Structural bindings and readable drafts cannot establish
source meaning, absence of omitted work, model origin or saved editing effort.

## Runnable offline example

Run this Python from the repository root with the existing Root virtual environment.
It uses authored synthetic empty responses and a disposable scratch archive; it spends
zero model calls. A real transport would require a separately approved runner/allowance.

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from prototypes.reviewable_draft import full_note_generation as generation
from prototypes.reviewable_draft import full_note_workflow as workflow
from prototypes.reviewable_draft.full_note_store import Store
from prototypes.reviewable_draft.model import Snapshot

snapshot = Snapshot(
    "Synthetic offline example",
    "2026-12-01T09:00:00-05:00",
    ("Pat",),
    "Sam",
    "[00:00:00] Sam: We can discuss the mock release.\n[00:00:05] Pat: Let us discuss it later.\n",
    "  Original synthetic writing.\r\n",
)
bundle = generation.prepare(snapshot, "offline-example-1")
calls = []


def fake_transport(body: bytes) -> bytes:
    request = json.loads(body)
    calls.append(body)
    field = "groups" if "groups" in request["format"]["properties"] else "items"
    event = {
        "model": generation.MODEL,
        "message": {"role": "assistant", "content": json.dumps({field: []})},
        "done": True,
        "done_reason": "stop",
        "eval_count": 8,
    }
    return json.dumps(event).encode("utf-8") + b"\n"


# A single packet can also be decoded independently, without calling any transport.
accepted = generation.decode(bundle.packets[0], fake_transport(bundle.packets[0].body))
assert accepted.outcome.state == "draft"
calls.clear()
result = workflow.generate(
    bundle,
    fake_transport,
    summary_failure_refs=("T1",),
    decisions_failure_refs=("T2",),
)
assert len(calls) == 3
assert not result.note.incomplete

with TemporaryDirectory(prefix="offline-full-note-") as directory:
    store = Store(Path(directory).resolve())
    saved = workflow.save(result, store)
    inspection = store.load(bundle.generation_id)
    assert inspection.note == result.note
    assert not inspection.markdown_changed
    assert saved.generation_id == bundle.generation_id
    assert len(store.list_generations()) == 1
```

## Prepare and decode

`generation.prepare(snapshot, host_generation)` is pure and returns an immutable
`Prepared` with exactly three immutable `Packet` records. Every packet retains the
complete same validated saved `Snapshot`, exact original writing digest, host generation,
section-specific request identity, canonical actual UTF8 body, body SHA256 and binding.
Snapshot identity includes title, timezone-bearing ISO start, attendees, author, whole
transcript and exact original writing. Missing writing is invalid; explicit empty writing
is valid. Host generations must be nonblank UTF8 and contain no parent-traversal segment.

`packet.payload()` returns fresh data; changes to that dict do not change the saved body.
At use, packet/bundle validation rebuilds and checks prompts, schema, all inputs, options,
request identity, hashes and bindings. Reordered/missing/extra sections, stale bodies,
changed writing/metadata, mixed generations and mixed complete snapshots fail. This is
consistency checking, not a signature against a host authoring new consistent records.
Imports do not read fixtures or call historical freeze/run/transport functions.

All requests explicitly use `qwen3.5:9b-q4_K_M`, `think=true`, `stream=true`, temperature
`1`, `num_ctx=32768`, `num_predict=8192`, with no seed or other options. The complete final
canonical body includes both messages, schema, appended schema and, for prose, exact
separately attributed original writing. The **context estimate** counts one unit per
UTF8 byte of that whole body, reserves the full **8192** output/thinking allowance plus
**1024** units of framing overhead, and rejects totals above **32768** before transport.
It never truncates or substitutes inputs. This conservative byte-based ceiling is not
an exact model-token measurement or proof of actual server framing. A future runner
must check actual context/tokenization constraints against its verified model/runtime;
it cannot enlarge, silently trim or substitute this prepared request.

The work body reuses `work_review.prepare(...).payload()` unchanged except the system
prefix, schema appendix and explicit model/settings. `WORK_PROMPT` embeds the exact
accepted revised relevance prefix from
[evaluation/m10/reviewable-draft/work-review-relevance-broader-1-analysis/prompt.txt](../../evaluation/m10/reviewable-draft/work-review-relevance-broader-1-analysis/prompt.txt).
The appendix is `\nOutput JSON Schema (also supplied in format):\n`, compact sorted JSON
of the existing `format` schema and a final newline. Offline tests compare canonical
actual work bytes and hashes against all thirteen frozen accepted request bodies on
identical complete snapshots. Work writing remains bound in the complete snapshot but
outside the accepted historical model payload. No fixture is read at API runtime.

Work accepts exactly `{"groups":[["T1","T2"]]}` through existing `work_review.decode`:
nonempty groups, speech refs only, existing normalization, no prose or host fields.
Prose accepts exactly `{"items":[{"text":"Readable claim","sources":["T1"]}]}` through
existing `full_note.prose`: nonblank text, nonempty distinct speech refs, no identities,
states, notices or extra fields. The schema requires an object with only `items`, an
array of objects with only `text` and `sources`; `text` is a string with minimum length
one, and `sources` an array of distinct strings from the snapshot speech-reference enum
with at least one entry. Both section arrays may be empty and remain ordinary drafts.
Separate summary/decision prompts request concise source-backed claims, exact quantities
and conditions, no invented or withdrawn decisions. Writing guides emphasis only; speech
supports every prose claim. These instructions do not provide semantic validation.

`generation.decode(packet, raw_bytes)` accepts a complete raw NDJSON stream and returns
an immutable `Accepted` record with packet, raw SHA256, outcome, binding and original raw
bytes. Validation reparses bytes and compares the outcome before later use. Raw evidence
has a suppressed repr. Do not display or publish raw thinking; the caller retains raw
bytes separately for private evidence. No thinking text is returned as accepted prose.

The local decoder's behavioral source is
[`runtime_probe.Stream`](runtime_probe.py), whose runner import graph reads historical
hash baselines at import time. The new parser is an independent pure implementation,
**not a byte-exact inherited parser**. It checks strict UTF8, duplicate keys, nonfinite
constants, exact event/message fields and types, assistant role and exact model name.
Each line must be a JSON object. Only a single final `done=true, done_reason=stop` event
may terminate; missing newline, partial/error/length streams, trailing bytes, whitespace,
blank lines or events yield no accepted content, even with valid-looking earlier JSON.
Optional timestamps must be strings; terminal counters/durations must be nonnegative
integers, never booleans, and only occur on the terminal event. `eval_count`, when
present, cannot exceed 8192. Counters are optional; no timing/token counter is invented.
Nested decoded model content must also serialize as canonical strict UTF8 before it
can become an accepted outcome; escaped surrogate prose is a decode failure.
Only `model`, `created_at`, `message`, `done`, `done_reason`, `total_duration`,
`load_duration`, `prompt_eval_duration`, `eval_duration`, `prompt_eval_count`,
`eval_count` and `prompt_eval_cached_count` are allowed at event level. A message has
only `role`, `content` and optional string `thinking`. Raw thinking is never rendered.

## Transport and failure boundaries

`workflow.generate(bundle, transport, *, summary_failure_refs, decisions_failure_refs)`
requires an explicit callable `bytes -> bytes`. It validates the whole bundle and both
focused fallback contexts **before any call**, then invokes only that callable once
per section in fixed order, at most **three transport calls per generation**. There
are no retries, cached/prior section reuse, warmups or network fallbacks. A callback can
abort later calls. Inputs and prior attempts are revalidated around caller boundaries.
This API cannot enforce how many external requests a supplied callable makes.

The caller must supply distinct existing speech refs for both prose failure contexts
in advance. Each must select **1–3 turns totaling at most 4096 UTF8 bytes** of original
turn text. Empty refs, writing refs, unknown/duplicate refs, or oversized contexts fail
before calls. Limits prevent a blanket large transcript dump; they do not establish
semantic relevance or genuine-work retention. This is explicitly **host-supplied focused
context**, not model selection or proof that work survived. The host must choose useful
context; mechanical validation cannot do so. Failed work uses `host_unavailable` with
no accepted groups. Genuine work retention cannot be claimed from unavailable work.

Only expected transport failures (`OSError`, including timeouts, or the explicit
`TransportFailure`) and `generation.DecodeError` become section-specific unavailable
outcomes. `TransportFailure(message, raw=partial_bytes)` retains partial evidence; an
ordinary OS error has no supplied raw bytes. Malformed/truncated/length streams retain
the complete supplied raw bytes and a decode failure, never salvage content. Error
stage/type/message remain private attempt evidence, not product prose. Valid UTF8
nonblank transport diagnostics are preserved; blank, whitespace-only or unencodable
messages use the exception type as a safe nonblank fallback without changing raw bytes.
Independent valid sections survive, and the note is clearly incomplete. A valid empty section
remains draft and establishes no absence of work.

Preparation, input, identity, integrity, wrong transport-return types and unexpected
programmer exceptions propagate and stop further calls. `KeyboardInterrupt` and
`SystemExit` always propagate immediately with no subsequent calls or automatic save.
A future transport must capture an interrupted attempt outside this API if needed.
There is no automatic retry/resume; a caller must not infer authorization to rerun.

The returned `Result` separately retains all three bound `Attempt` records and the
fully composed `full_note.assemble(...)` result. Each attempt binds packet, original
raw/error evidence and accepted/unavailable outcome to the same saved snapshot and
host generation. Result validation rechecks every packet, evidence/outcome and assembly.
Host error records establish consistency only, not authenticated transport provenance.

## Save and inspect

`workflow.save(result, store)` revalidates the whole result and fully composed note,
then calls only the explicit existing `Store.save`. The existing archive exclusively
publishes a separate generation; there is no replacement or current pointer. Older
complete and actually edited notes remain byte-exact, and duplicate generations are
refused. `store.load(host_generation)` returns validated baseline records plus current
editable Markdown bytes and its changed flag; `store.list_generations()` selects no
latest/accepted note. See [archive boundaries](FULL_NOTE.md) for locking, filesystem,
external-editor and power-loss limits.

The existing five-file archive **does not durably store raw attempts or transport
errors**. The returned attempt/evidence object is separate and in memory. A future
runner owns private durable raw capture and attempt accounting; saving a note is not
proof that raw evidence was saved. Store exceptions are distinct from optional-section
failures and propagate unchanged. An error after publication may leave a committed
generation; inspect that exact identity before taking any action. There is no rollback,
retry, resume, vault write, production store migration or implicit spending authority.

A future actual runner must own an exclusive once-only generation claim, fresh explicit
allowance, model/runtime identity and default checks, hard deadline and call accounting,
private durable raw capture, and the required human review. These APIs neither perform
nor waive those duties. Three actual generations per complete note must be budgeted,
including failed or possibly sent attempts. The targeted fake-transport tests and all
forty original-input mechanical prepare/decode/assemble/save/load/render roundtrips
provide engineering evidence only, not new model-quality or semantic acceptance.
