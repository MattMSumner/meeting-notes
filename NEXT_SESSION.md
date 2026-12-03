# Handoff — 2026-12-03, four audit follow-ups shipped

The owner approved shipping all four fixes from the fresh code audit. PRs 29–32 are merged
into main through `git shipit`, and their feature branches were deleted locally and remotely.
Independent source and composition reviews passed.

| Fix | PR |
| --- | --- |
| Control commands tolerate invalid unrelated settings | [30](https://github.com/MattMSumner/meeting-notes/pull/30) |
| Validate timestamps before transcript publication | [29](https://github.com/MattMSumner/meeting-notes/pull/29) |
| Recoverable signed-app installation | [31](https://github.com/MattMSumner/meeting-notes/pull/31) |
| Spoken decimal number checks | [32](https://github.com/MattMSumner/meeting-notes/pull/32) |

The combined source tree passes formatting, lint, full strict typing, 821 Python unit tests
(6 integration tests excluded), and 58 synthetic Swift tests. Checks use synthetic data;
no inference, real meetings or audio hardware were used for source validation.

Signed capture-app installation and local shortcut refresh remain separate from source merges.
The installer keeps its default recording check; `--skip-check` explicitly installs without
activating audio capture. Local launchers should use the stable repository entry point,
which picks up shipped Python changes, rather than a disposable worktree.
No live model or capture-quality claim follows from the synthetic checks.

M9 remains retired and M10 cancelled. M11/M12 remain discussion only; these maintenance
fixes do not begin either milestone. Previous shipped maintenance handoff follows unchanged.

---

# Handoff — 2026-12-03, audit maintenance shipped

The owner approved shipping all nine audit fixes. PRs 20–28 are merged into main after
independent source review and combined validation. Their feature branches were deleted
locally and remotely through `git shipit`. The table records their original dependencies.

| Fix | PR | Parent |
| --- | --- | --- |
| Capture descendants | [22](https://github.com/MattMSumner/meeting-notes/pull/22) | main |
| Coherent transcription | [23](https://github.com/MattMSumner/meeting-notes/pull/23) | [20](https://github.com/MattMSumner/meeting-notes/pull/20) |
| Capture write/conversion errors | [24](https://github.com/MattMSumner/meeting-notes/pull/24) | [20](https://github.com/MattMSumner/meeting-notes/pull/20) |
| Atomic files and manifest recovery | [20](https://github.com/MattMSumner/meeting-notes/pull/20) | main |
| Failed/stalled tap recovery | [28](https://github.com/MattMSumner/meeting-notes/pull/28) | [24](https://github.com/MattMSumner/meeting-notes/pull/24) |
| Processing exclusion and retryable handoff | [25](https://github.com/MattMSumner/meeting-notes/pull/25) | [22](https://github.com/MattMSumner/meeting-notes/pull/22) |
| Spoken numeric evidence | [21](https://github.com/MattMSumner/meeting-notes/pull/21) | main |
| Retry request budgets | [26](https://github.com/MattMSumner/meeting-notes/pull/26) | [21](https://github.com/MattMSumner/meeting-notes/pull/21) |
| Incomplete transcription display | [27](https://github.com/MattMSumner/meeting-notes/pull/27) | [23](https://github.com/MattMSumner/meeting-notes/pull/23) |

The combined Python checkout passes formatting, lint, strict types and 602 unit
tests (6 integration tests excluded). Its native tree matches the reviewed tap branch's
58 passing synthetic Swift tests. No models, audio hardware or real meetings were used.
PR 26 newly enforces a 4,096-token generation cap, including thinking;
its live model quality was not tested. See the PR checks for current hosted CI results.

The automatic recording → transcription → summary workflow remains the product direction.
M9 remains retired and M10 cancelled. M11/M12 still need discussion and a selected scope;
this maintenance work does not start either milestone. Existing user files stay protected.

Earlier retirement handoff follows unchanged.

---

# Handoff — 2026-12-02, handwritten-notes work retired

The owner is not using handwritten meeting notes and chose to stop this direction.
[PR16's conclusion](https://github.com/MattMSumner/meeting-notes/pull/16#issuecomment-7360665118)
is posted and the PR is closed unmerged. Its local M10 branch was deleted; the remote
branch retains the published implementation and experimental evidence.

This change removes M9's automatic handwritten-note creation, Obsidian opening and
generated backlinks. Existing handwritten files and meeting metadata are preserved;
old meetings remain usable. Keep the current automatic recording/transcription/summary
workflow, one-hour cap and Stop/recovery safeguards. No M10 code is being adopted.

M9 is retired and M10 is cancelled in [plan.md](plan.md). All M10 inference allowances,
including the unapproved six-case proposal, remain closed. No new model, transcription
or hardware runs are authorized by this cleanup. Local checks use synthetic doubles.

Next is discussion of M11 (a small synthetic regression set) and M12 (speaker labels,
vocabulary, FLAC, automatic start). Neither has a selected scope or implementation
approval. Keep the existing milestone numbers until that discussion.

The M9 removal and roadmap updates use a clean branch from current main. Only owner
`shipit` authorizes merging; closing PR16 did not merge any experimental work.
