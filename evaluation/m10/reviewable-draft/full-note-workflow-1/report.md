# Full-note model-facing workflow preparation

The offline workflow now prepares three independent, source-bound requests and combines
their complete responses into a saved reviewable note. Summary and Suggested decisions
use items-only prose; Work uses the existing focused-passage contract and accepted revised prompt.
All sections bind one complete original snapshot and host generation. An unavailable
optional section leaves independent valid sections usable. The explicit archive preserves
older complete and edited generations, and refuses duplicate generations.

The [API](../../../../prototypes/reviewable_draft/FULL_NOTE_WORKFLOW.md) has an executable
fake-transport example and no default HTTP sender or production CLI. Raw attempts are
returned separately; they are not durable inside the existing five-file note archive.
The context estimate, caller responsibilities, unavailable-context limits and archive
filesystem/edit/power-loss boundaries are documented. Production V11 remains unchanged.

Exact-source checks passed **3578 unit tests**, with 6 integration tests excluded,
in 2153.95s; format, lint and strict types passed. New targeted tests passed **272**
in 2.36s. They include strict malformed/length/truncation streams, input/request/evidence
mutation, interruption, failure isolation and saving/edit preservation. Thirteen historical
work bodies match exactly; all forty original inputs pass mechanical workflow/archive
roundtrips. These checks provide engineering evidence. [Raw unit log](required-unit-tests.log)
and [verification](verification.json) retain actual commands, source pins and check hashes.

[Independent source review](source-review.md) passed after one repair cycle for two P2
failure-isolation defects. Original source snapshots, failing regressions and raw logs
remain archived. The first Root unit attempt was deliberately interrupted for these
repairs and is recorded as NOTPASS. All 6366 older protected
paths and historical model captures/grades/seals remain exact.

A fresh scratch test used six authored fake transport calls and zero model calls to
save a complete note, simulate a manual edit, then save an incomplete note with both
malformed prose and an unencodable transport diagnostic. Valid work remained available,
returned attempts retained raw evidence, and the archive kept the exact earlier edited
bytes. Duplicate saving failed.
The private scratch proof records the actual file hashes. It establishes no model quality
or owner usefulness.

The [reviewed diagnostic proposal](diagnostic-proposal.md) declares six original cases,
eighteen prepared requests, prospective criteria and exact request/time/stopping limits.
No fresh allowance is authorized. All earlier model/live-metadata allowances remain
CLOSED with zero calls remaining. Fresh full-note model quality, semantic coverage of
all forty inputs, current complete-workflow
usefulness and production integration remain open. M10 remains unbuilt; only owner
`shipit` authorizes the merge workflow. Source commit: `11bb15b9321d7c3375921c058145420708308043`.
