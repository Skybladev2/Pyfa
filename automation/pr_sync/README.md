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
`trigger_if_stale.py` runs the graph locally when the host comes online, but only if
the last local run succeeded 24 hours ago or more. It reads the open PRs from
`pyfa-org/Pyfa`, works in a dedicated clean worktree under
`~/.local/state/pyfa-pr-sync/repo`, and pushes with the git credential helper.

```bash
cp automation/pr_sync/systemd/pyfa-pr-sync.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now pyfa-pr-sync.timer
```

The timer checks 90 seconds after boot and every 15 minutes while the user manager is
running. `Persistent=true` also runs a missed check at the next boot. Run the graph
once by hand with:

```bash
~/.venvs/pyfa-pr-sync/bin/python automation/pr_sync/trigger_if_stale.py --dry-run
```

## LangGraph Studio

The graph is exposed as `pr_sync` by `langgraph.json`. Start the local agent server
and open the Studio URL it prints:

```bash
python3 -m venv ~/.venvs/pyfa-pr-sync
~/.venvs/pyfa-pr-sync/bin/pip install "langgraph==1.0.4" "langgraph-cli[inmem]"
cp automation/pr_sync/systemd/pyfa-langgraph-studio.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now pyfa-langgraph-studio.service
# https://smith.langchain.com/studio/?baseUrl=http://127.0.0.1:2024
```

A run takes `branch` (for example `focus-graph`), `repo_dir`, `base_url`,
`base_remote`, `base_branch`, and `dry_run`. The scheduled timer is separate and
covers every open PR branch automatically.
