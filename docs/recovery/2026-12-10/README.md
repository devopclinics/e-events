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
.github/disabled-workflows. The repository owner confirmed disabling Actions in both e-events and festio-infra
repository settings during this consolidation. Settings were not independently
read through an authenticated API in this session.

## Local checks

- Frontend: 436 tests passed; production build and postbuild generators passed.
- Local release tooling: 50 tests and 462 subtests passed.
- Infrastructure: 3 tests passed; local checkout is synchronized with remote main.
- Backend: initial full sweep had 2,141 passes, 13 failures, 2 skips, and 1 expected
  failure. All 13 failures came from older publication/permission test setups.
  Corrected only those fixtures and expectations, then reran the affected modules
  plus publication, staff-access, and certificate protections: 131 passed,
  1 expected failure, and 4 subtests passed. The whole backend suite was not
  rerun after these test-only corrections.

Production references were read from Kubernetes and their source commits are
all ancestors of this consolidation: a632611 (backend/frontend), 1fb4e97
(dashboard), 7da3c19 (design), 31442c1 (engagement), b0eb831 (Festiome),
0c20c92 (marketing), 3a6c27f (messaging/setup), 5e31d96 (public site),
c56ded6 (support), and 4bc0446 (ticketing). The planner image uses version
4.0.27, which is retained from the existing application history.
