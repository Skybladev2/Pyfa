"""Run the PR branch sync graph locally when it has not run for 24 hours.

Intended to be started by a systemd timer at boot and periodically while the host is
online. The branches come from the open pull requests on pyfa-org/Pyfa; the graph runs
on this machine and pushes the merge commits itself.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

DEFAULT_REPO = "pyfa-org/Pyfa"
DEFAULT_BASE_URL = "https://github.com/pyfa-org/Pyfa.git"
DEFAULT_MAX_AGE_HOURS = 24.0
API = "https://api.github.com"


def _token(repo_dir: str) -> str:
    for name in ("GH_TOKEN", "GITHUB_TOKEN"):
        value = os.environ.get(name)
        if value:
            return value
    result = subprocess.run(
        ("git", "-C", repo_dir, "credential", "fill"),
        input="protocol=https\nhost=github.com\n\n",
        text=True,
        capture_output=True,
        check=True,
    )
    for line in result.stdout.splitlines():
        if line.startswith("password="):
            return line.partition("=")[2]
    raise SystemExit("no GitHub token found in GH_TOKEN, GITHUB_TOKEN, or git credential helper")


def _api_get(url: str, token: str) -> tuple[int, bytes]:
    # curl handles the proxy setup on this host; urllib read() can end short mid-body.
    result = subprocess.run(
        (
            "curl", "--silent", "--show-error",
            "--header", f"Authorization: Bearer {token}",
            "--header", "Accept: application/vnd.github+json",
            "--write-out", "\n%{http_code}",
            url,
        ),
        capture_output=True,
        text=True,
        timeout=60,
    )
    body, _, code = result.stdout.rpartition("\n")
    if result.returncode != 0:
        return 0, (result.stderr or result.stdout).encode()
    return int(code or 0), body.encode()


def discover_open_pr_branches(repo: str, token: str, owner: str) -> list[str]:
    branches: list[str] = []
    page = 1
    while True:
        url = f"{API}/repos/{repo}/pulls?state=open&per_page=100&page={page}"
        status, payload = _api_get(url, token)
        if status != 200:
            raise SystemExit(f"listing open PRs failed with HTTP {status}: {payload[:300]!r}")
        pulls = json.loads(payload)
        for pull in pulls:
            head_repo = (pull.get("head") or {}).get("repo") or {}
            head_owner = (head_repo.get("owner") or {}).get("login")
            if pull.get("user", {}).get("login") == owner and head_owner == owner:
                branches.append(pull["head"]["ref"])
        if len(pulls) < 100:
            return branches
        page += 1


def _state_path() -> Path:
    base = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state"))
    return base / "pyfa-pr-sync" / "last-success.json"


def _last_success(path: Path) -> dt.datetime | None:
    try:
        data = json.loads(path.read_text())
        return dt.datetime.fromisoformat(data["finished_at"])
    except (FileNotFoundError, KeyError, ValueError):
        return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=os.environ.get("PR_SYNC_TRIGGER_REPO", DEFAULT_REPO))
    parser.add_argument("--owner", default=os.environ.get("PR_SYNC_TRIGGER_OWNER", "Skybladev2"))
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--max-age-hours", type=float, default=DEFAULT_MAX_AGE_HOURS)
    parser.add_argument("--repo-dir", default=str(Path(__file__).resolve().parents[2]))
    parser.add_argument(
        "--work-dir",
        default=str(Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "pyfa-pr-sync" / "repo"),
        help="clean worktree used for merges, so local edits are never touched",
    )
    parser.add_argument("--branch", action="append", default=[], help="limit to one or more branches")
    parser.add_argument("--force", action="store_true", help="sync even if the last success is recent")
    parser.add_argument("--dry-run", action="store_true", help="show the decision without merging or pushing")
    args = parser.parse_args(argv)

    state_path = _state_path()
    last = _last_success(state_path)
    now = dt.datetime.now(dt.timezone.utc)
    if last is not None:
        age = now - last
        print(f"last local success {last.isoformat()} ({age.total_seconds() / 3600:.1f}h ago)")
        if age < dt.timedelta(hours=args.max_age_hours) and not args.force:
            print(f"last local run is younger than {args.max_age_hours:g}h; nothing to do")
            return 0
    else:
        print("no previous local run recorded")

    token = _token(args.repo_dir)
    branches = args.branch or discover_open_pr_branches(args.repo, token, args.owner)
    if not branches:
        print("no open PR branches found; nothing to do")
        return 0
    print("branches:", ", ".join(branches))

    repo_root = str(Path(args.repo_dir).resolve())
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)
    from automation.pr_sync.graph import graph

    work_dir = Path(args.work_dir)
    if not (work_dir / ".git").exists():
        work_dir.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(("git", "-C", repo_root, "worktree", "prune"), check=False)
        subprocess.run(
            ("git", "-C", repo_root, "worktree", "add", "--detach", str(work_dir), "origin/master"),
            check=True,
        )

    failed: list[str] = []
    for branch in branches:
        print(f"=== {branch} ===")
        result = graph.invoke(
            {
                "repo_dir": str(work_dir),
                "branch": branch,
                "remote": "origin",
                "base_url": args.base_url,
                "base_remote": "upstream",
                "base_branch": "master",
                "dry_run": args.dry_run,
            }
        )
        print(result.get("message", "no message"))
        if result.get("error"):
            failed.append(branch)

    if failed:
        print(f"failed branches: {', '.join(failed)}", file=sys.stderr)
        return 1

    if not args.dry_run:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(
            json.dumps(
                {
                    "finished_at": dt.datetime.now(dt.timezone.utc).isoformat(),
                    "branches": branches,
                },
                indent=2,
            )
        )
    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
