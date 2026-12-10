# GitHub workflows disabled

Tests, builds, and releases run locally. Workflow definitions are retained here
for reference. GitHub cannot execute workflows from this directory. Keep
`.github/scripts` and `.github/tests`: local release tooling uses them.
Do not add executable files under `.github/workflows`.

Repository Settings > Actions > General > Disable actions is also needed to
block workflows on older branches. Removing workflow files from main does not
change repository settings or cancel existing runs.
