# Pyfa PR branch sync (Langflow)

`local_sync.py` merges `pyfa-org/Pyfa:master` into every open PR branch in this
fork, verifies the merge contains the upstream base, and pushes the merge commit.
It uses only `git`, `curl`, and the Python standard library.

The scheduler runs it through the **Pyfa PR Branch Sync** flow in the local
Langflow instance (`http://localhost:7860`). The Langflow flow, API key, and
scheduler live in the Langflow host directory:

- `~/langflow/pyfa_sync_component.py` — custom component that runs `local_sync.py`
- `~/langflow/configure-pyfa-sync-flow.py` — creates/updates the flow
- `~/langflow/run-pyfa-sync-if-due.sh` — runs the flow only when the last success
  is at least 24 hours old
- `~/langflow/pyfa-pr-sync.{service,timer}` — systemd timer (every 15 minutes,
  plus at boot, with `Persistent=true`)

The component works in the clean worktree at
`~/.local/state/pyfa-pr-sync/repo` and reads the current GitHub token from
`~/.local/state/pyfa-pr-sync/github-token`, which the scheduler refreshes from the
git credential helper before each run.

Running the sync by hand:

```bash
~/langflow/run-pyfa-sync-if-due.sh --force
```

The same logic can be run directly on the host:

```bash
python3 automation/pr_sync/local_sync.py \
  --repo-dir ~/.local/state/pyfa-pr-sync/repo \
  --token-file ~/.local/state/pyfa-pr-sync/github-token \
  --dry-run
```
