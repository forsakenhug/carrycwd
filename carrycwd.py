#!/usr/bin/env python3
"""Find the same project directory in another existing Git worktree."""
import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import re
import subprocess
import sys

GIT_LOCAL_OVERRIDES = {
    "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE",
    "GIT_PREFIX", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES",
}
OID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")


class CannotResolve(Exception):
    """The target cannot be confirmed; never use the target root as a fallback."""


@dataclass(frozen=True)
class Worktree:
    path: Path
    head: str
    branch: str | None
    bare: bool
    prunable: bool


def git(cwd, *args):
    env = {key: value for key, value in os.environ.items() if key.upper() not in GIT_LOCAL_OVERRIDES}
    result = subprocess.run(["git", "-C", str(cwd), *args], env=env, check=False,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=15)
    if result.returncode != 0:
        message = result.stderr.decode("utf-8", errors="replace").strip()
        raise CannotResolve(message or "Git could not inspect the selected checkout.")
    return result.stdout


def root_of(cwd):
    return Path(os.fsdecode(git(cwd, "rev-parse", "--show-toplevel").removesuffix(b"\n")
                            .removesuffix(b"\r"))).resolve(strict=True)


def worktrees(cwd):
    # Porcelain -z preserves spaces and paths with non-ASCII characters.
    raw = git(cwd, "worktree", "list", "--porcelain", "-z")
    entries = []
    for record in raw.split(b"\0\0"):
        fields = {}
        for line in record.strip(b"\0").split(b"\0"):
            key, _, value = line.partition(b" ")
            fields[key] = value
        if not fields.get(b"worktree"):
            continue
        ref = os.fsdecode(fields[b"branch"]) if b"branch" in fields else None
        entries.append(Worktree(Path(os.fsdecode(fields[b"worktree"])),
                                fields.get(b"HEAD", b"").decode("ascii"),
                                ref.removeprefix("refs/heads/") if ref else None,
                                b"bare" in fields, b"prunable" in fields))
    return entries


def resolve(start, branch=None, path=None, expect_head=None):
    start = start.resolve(strict=True)
    if not start.is_dir():
        raise CannotResolve("--from must be an existing directory.")
    source = root_of(start)
    project = start.relative_to(source)

    entries = worktrees(source)
    if branch is not None:
        branch = branch.removeprefix("refs/heads/")
        matches = [entry for entry in entries if entry.branch == branch]
    else:
        target_path = path.resolve(strict=True)
        matches = [entry for entry in entries if entry.path.resolve() == target_path]
    if len(matches) != 1:
        raise CannotResolve("Expected one registered target worktree. Check 'git worktree list' or select its exact root with --worktree.")
    target = matches[0]
    if target.bare or target.prunable or not target.path.is_dir():
        raise CannotResolve("The registered destination is unavailable or is a bare repository.")
    target_root = target.path.resolve(strict=True)
    if root_of(target_root) != target_root:
        raise CannotResolve("The destination no longer resolves to its registered Git root.")

    try:
        directory = (target_root / project).resolve(strict=True)
    except (FileNotFoundError, NotADirectoryError) as exc:
        raise CannotResolve(f"Project '{project.as_posix()}' does not exist in the destination. Not falling back to its root.") from exc
    if not directory.is_dir() or not directory.is_relative_to(target_root):
        raise CannotResolve("The matching project is not a directory inside the destination.")
    if root_of(directory) != target_root:
        raise CannotResolve("The matching project belongs to a nested repository, not the destination worktree.")

    head = git(target_root, "rev-parse", "--verify", "HEAD^{commit}").decode("ascii").strip()
    # Re-read registration after resolving the path; do not print a branch that changed during the lookup.
    current = [entry for entry in worktrees(source) if entry.path.resolve() == target_root]
    if not OID.fullmatch(head) or head != target.head or current != [target]:
        raise CannotResolve("The destination changed during lookup. Try again.")
    if expect_head is not None and head != expect_head:
        raise CannotResolve(f"Destination is not the requested commit (actual {head}).")
    return {"cwd": str(directory), "worktree": str(target_root), "project": project.as_posix(),
            "branch": target.branch, "head": head}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from", dest="source", type=Path, default=Path.cwd(),
                        help="start directory; defaults to the current working directory")
    destination = parser.add_mutually_exclusive_group(required=True)
    destination.add_argument("--branch", help="exact branch checked out in a registered worktree")
    destination.add_argument("--worktree", type=Path, help="exact path to an existing registered worktree root")
    parser.add_argument("--expect-head", help="reject the destination unless it has this full commit ID")
    parser.add_argument("--json", action="store_true", help="include worktree, project, branch, and full commit")
    args = parser.parse_args(argv)
    if args.expect_head is not None and not OID.fullmatch(args.expect_head):
        parser.error("--expect-head requires a full lowercase Git commit ID")
    try:
        result = resolve(args.source, branch=args.branch, path=args.worktree, expect_head=args.expect_head)
        # Plain output is intended to be consumed as one literal path, never evaluated as shell text.
        if not args.json and any(ord(c) < 32 or ord(c) == 127 for c in result["cwd"]):
            raise CannotResolve("This path contains control characters. Use --json.")
        print(json.dumps(result, ensure_ascii=True) if args.json else result["cwd"])
    except (CannotResolve, OSError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        print("carrycwd: " + str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
