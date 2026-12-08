# PR branch sync (LangGraph)

Keeps the open PR branches (`focus-graph` for [PR #2741](https://github.com/pyfa-org/Pyfa/pull/2741),
`fix/damage-stats-target-projections` for [PR #2827](https://github.com/pyfa-org/Pyfa/pull/2827),
and `feature/fit-stats-comparison` for [PR #2833](https://github.com/pyfa-org/Pyfa/pull/2833))
up to date with `pyfa-org/Pyfa:master`. The graph is deterministic and does not call
an LLM: LangGraph is used to express the check/merge/verify/push flow.

## How it decides

1. Fetch `origin/<branch>` and `upstream/master`.
2. Count the commits in `upstream/master` that are not in `origin/<branch>`.
3. If the count is zero, do nothing.
4. Otherwise merge `upstream/master` into `<branch>` with a merge commit,
   verify the base is contained in the result, and push to the PR branch.
5. If the merge conflicts, abort it and fail the run without pushing.
6. Repeat for every branch returned by `gh pr list --repo pyfa-org/Pyfa --author
   Skybladev2 --state open`; the workflow's `branches` input can still narrow it to
   an explicit space-separated list.

## Running locally

```bash
python -m venv .venv-pr-sync
.venv-pr-sync/bin/pip install -r automation/pr_sync/requirements.txt
.venv-pr-sync/bin/python -m automation.pr_sync --branch focus-graph --dry-run
```

Remove `--dry-run` to merge and push. The checkout must be allowed to push to
`origin/<branch>`, and the working tree must be clean.

## Scheduled run

`.github/workflows/update-pr-branch.yml` runs the graph daily at 05:00 UTC and can
also be started manually from the Actions tab. Scheduled workflows execute from
the repository's default branch, so this workflow file has to live on `master`.

GitHub disables scheduled workflows in forks by default. Enable them once under
**Actions → Keep PR branch up to date → Enable workflow**.

The workflow pushes with the repository `GITHUB_TOKEN`, so the update does not
trigger further workflows on the PR branch (GitHub suppresses workflow runs from
token pushes). If the branch's CI must run after an automatic update, pass a
personal access token with `contents: write` to the checkout step instead.

## LangGraph Platform

`langgraph.json` exposes the graph as `pr_sync` for `langgraph dev` or deployment.
A hosted deployment still needs access to the repository and a push credential;
runs on the GitHub Actions schedule above are the supported path here.

## Catch-up trigger for short online windows

The GitHub schedule can be delayed while the machine that owns the fork is offline.
`trigger_if_stale.py` and the units in `systemd/` dispatch the workflow when the host
comes online, but only if the last run is 24 hours old or older.

```bash
cp automation/pr_sync/systemd/pyfa-pr-sync.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now pyfa-pr-sync.timer
```

The timer checks 90 seconds after boot and every 15 minutes while the user manager is
running. `Persistent=true` also runs a missed check at the next boot. The script reads
a token from `GH_TOKEN`, `GITHUB_TOKEN`, or the git credential helper.
