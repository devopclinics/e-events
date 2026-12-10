# Working source consolidation — 2026-12-10

Main incorporates deployed application source through a632611 and the existing
main history, plus the single-signatory certificate fix and scoped local build
hook fix. Infrastructure deployment stays on the existing image references.

## Preserved drafts

- `results-print-report-draft.patch`: uncommitted Results print presentation from
  worktrees/results-print-report. Preserved without enabling an unfinished UI change.
  This patch uses zero context; restoration requires `git apply --unidiff-zero`.
- `organizer-journey-draft/`: the two untracked source/test files from
  release-prep/engagement-foundations-20261016/organizer-journey-complete. These
  predate the current implementation and must not replace the newer active module.

Original worktrees and drafts remain intact. The release-prep app-candidate
checkout reports 1,285 changes, mostly staged deletions; those are not adopted
as application updates. Older feature and staging branches remain available for
comparison; divergent historical experiments are not merged over deployed code.

## Deployment

Build and test locally, push versioned images to Docker Hub, then update the
reviewed image references in festio-infra. Argo CD watches infrastructure main.
An application-source push alone does not change production image references.

GitHub workflows are retained outside the executable workflow directory, in
.github/disabled-workflows. Repository-wide Actions disablement requires authenticated settings
access and must be verified separately.
