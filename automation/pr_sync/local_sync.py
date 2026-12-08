"""Merge pyfa-org/master into every open Pyfa PR branch and push the result.

Standalone git logic used by the local Langflow component. It has no LangGraph or
other runtime dependencies beyond git and the Python standard library.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

FORK = "Skybladev2/Pyfa"
UPSTREAM = "pyfa-org/Pyfa"
FORK_URL = f"https://github.com/{FORK}.git"
UPSTREAM_URL = f"https://github.com/{UPSTREAM}.git"


def git(repo: Path, *args: str, token: str | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    command = ["git", "-C", str(repo), "-c", "safe.directory=*"]
    if token:
        command += ["-c", f"http.extraheader=Authorization: Bearer {token}"]
    command += list(args)
    result = subprocess.run(command, capture_output=True, text=True)
    if check and result.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)} failed: {(result.stderr or result.stdout).strip()}")
    return result


def rev(repo: Path, ref: str) -> str:
    return git(repo, "rev-parse", ref).stdout.strip()


def _get_json(url: str, token: str) -> object:
    # curl copes with the proxy setup here; urllib sometimes ends the body short.
    result = subprocess.run(
        (
            "curl", "--silent", "--show-error",
            "--header", f"Authorization: Bearer {token}",
            "--header", "Accept: application/vnd.github+json",
            url,
        ),
        capture_output=True,
        text=True,
        timeout=120,
    )
    if result.returncode != 0:
        raise RuntimeError(f"GET {url} failed: {result.stderr.strip()}")
    return json.loads(result.stdout)


def discover_branches(token: str, owner: str = "Skybladev2") -> list[str]:
    branches: list[str] = []
    page = 1
    while True:
        pulls = _get_json(
            f"https://api.github.com/repos/{UPSTREAM}/pulls?state=open&per_page=100&page={page}",
            token,
        )
        for pull in pulls:
            head_repo = (pull.get("head") or {}).get("repo") or {}
            if (
                pull.get("user", {}).get("login") == owner
                and (head_repo.get("owner") or {}).get("login") == owner
            ):
                branches.append(pull["head"]["ref"])
        if len(pulls) < 100:
            return branches
        page += 1


def sync_branch(repo: Path, branch: str, token: str, dry_run: bool) -> dict:
    git(repo, "fetch", "--no-tags", UPSTREAM_URL, f"refs/heads/master:refs/remotes/upstream/master")
    git(
        repo,
        "fetch", "--no-tags", FORK_URL,
        f"+refs/heads/{branch}:refs/remotes/origin/{branch}",
    )
    behind = int(git(repo, "rev-list", "--count", f"origin/{branch}..upstream/master").stdout.strip())
    if behind == 0:
        return {"branch": branch, "behind": 0, "merged": False, "pushed": False,
                "message": f"{branch} already contains upstream/master; nothing to do"}

    git(repo, "checkout", "-B", branch, f"refs/remotes/origin/{branch}")
    git(
        repo, "merge", "--no-ff", "--no-edit", "upstream/master",
        "-m", f"Merge upstream/master into {branch}",
    )
    if git(repo, "merge-base", "--is-ancestor", "upstream/master", "HEAD", check=False).returncode != 0:
        raise RuntimeError(f"merged {branch} does not contain upstream/master")

    if dry_run:
        return {"branch": branch, "behind": behind, "merged": True, "pushed": False,
                "message": f"dry run: merged upstream/master into {branch} (head {rev(repo, 'HEAD')[:9]})"}

    git(repo, "push", FORK_URL, f"HEAD:refs/heads/{branch}")
    return {"branch": branch, "behind": behind, "merged": True, "pushed": True,
            "message": f"merged upstream/master into {branch} and pushed (head {rev(repo, 'HEAD')[:9]})"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-dir", required=True)
    parser.add_argument("--token-file", required=True)
    parser.add_argument("--branch", action="append", default=[])
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    repo = Path(args.repo_dir)
    token = Path(args.token_file).read_text(encoding="utf-8").strip()
    if not token:
        raise SystemExit("empty GitHub token file")

    dirty = git(repo, "status", "--porcelain").stdout.strip()
    if dirty:
        raise SystemExit("worktree has uncommitted changes; refusing to update branches")

    branches = args.branch or discover_branches(token)
    if not branches:
        print("no open PR branches found")
        return 0

    results = []
    failed = False
    for branch in branches:
        try:
            result = sync_branch(repo, branch, token, args.dry_run)
        except Exception as exc:  # keep going so one bad branch does not hide the rest
            failed = True
            result = {"branch": branch, "error": str(exc), "message": f"{branch}: ERROR {exc}"}
        results.append(result)
        if not args.json:
            print(result["message"])

    if args.json:
        print(json.dumps({"ok": not failed, "results": results}, indent=2))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
