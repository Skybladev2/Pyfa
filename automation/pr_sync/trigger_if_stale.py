"""Dispatch the PR branch sync workflow when its last run is older than a threshold.

Designed to be started by a systemd timer at boot and periodically while the host is
online. The GitHub schedule already runs daily, so this is only a catch-up path for
hosts whose online window is short.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

DEFAULT_REPO = "Skybladev2/Pyfa"
DEFAULT_WORKFLOW = "update-pr-branch.yml"
DEFAULT_REF = "master"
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


def _request(method: str, url: str, token: str, body: dict | None = None) -> tuple[int, bytes]:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data, method=method)
    request.add_header("Authorization", f"Bearer {token}")
    request.add_header("Accept", "application/vnd.github+json")
    if data is not None:
        request.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def _parse_time(value: str) -> dt.datetime:
    return dt.datetime.fromisoformat(value.replace("Z", "+00:00"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=os.environ.get("PR_SYNC_TRIGGER_REPO", DEFAULT_REPO))
    parser.add_argument("--workflow", default=DEFAULT_WORKFLOW)
    parser.add_argument("--ref", default=DEFAULT_REF)
    parser.add_argument("--max-age-hours", type=float, default=DEFAULT_MAX_AGE_HOURS)
    parser.add_argument("--repo-dir", default=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    parser.add_argument("--force", action="store_true", help="dispatch even if the last run is recent")
    parser.add_argument("--dry-run", action="store_true", help="report the decision without dispatching")
    args = parser.parse_args(argv)

    token = _token(args.repo_dir)
    runs_url = f"{API}/repos/{args.repo}/actions/workflows/{args.workflow}/runs?per_page=1"
    status, payload = _request("GET", runs_url, token)
    if status != 200:
        print(f"error: listing runs failed with HTTP {status}: {payload[:300]!r}", file=sys.stderr)
        return 1

    runs = json.loads(payload).get("workflow_runs", [])
    if not runs:
        print("no previous runs found; dispatching")
        stale = True
    else:
        last = runs[0]
        created = _parse_time(last["created_at"])
        age = dt.datetime.now(dt.timezone.utc) - created
        print(
            f"last run {last['id']} created {last['created_at']} "
            f"({age.total_seconds() / 3600:.1f}h ago, status={last['status']}, conclusion={last['conclusion']})"
        )
        stale = age >= dt.timedelta(hours=args.max_age_hours) and last["status"] == "completed"
        if last["status"] != "completed":
            print("a run is already in progress; not dispatching")

    if not stale and not args.force:
        print(f"last run is younger than {args.max_age_hours:g}h; nothing to do")
        return 0

    if args.dry_run:
        print("dry run: would dispatch")
        return 0

    dispatch_url = f"{API}/repos/{args.repo}/actions/workflows/{args.workflow}/dispatches"
    status, payload = _request("POST", dispatch_url, token, {"ref": args.ref})
    if status not in (201, 204):
        print(f"error: dispatch failed with HTTP {status}: {payload[:300]!r}", file=sys.stderr)
        return 1
    print(f"dispatched {args.workflow} on {args.ref}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
