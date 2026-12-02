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
