#!/usr/bin/env python3
"""Require repository changes to update the architecture and usage document."""

from __future__ import annotations

import os
import subprocess
import sys


ARCHITECTURE_DOCUMENT = "docs/architecture-and-usage.md"
ZERO_SHA = "0" * 40


def git(*args: str) -> str:
    result = subprocess.run(
        ["git", *args],
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return result.stdout


def main() -> int:
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    head = os.environ.get("GITHUB_SHA") or "HEAD"
    base = (
        os.environ.get("PR_BASE_SHA")
        if event == "pull_request"
        else os.environ.get("PUSH_BEFORE_SHA")
    )

    if not base or base == ZERO_SHA:
        print("Architecture document sync check skipped: no comparable base commit.")
        return 0

    try:
        changed = [
            line.strip()
            for line in git("diff", "--name-only", f"{base}...{head}").splitlines()
            if line.strip()
        ]
    except subprocess.CalledProcessError as exc:
        sys.stderr.write(exc.stderr)
        return 2

    if not changed:
        print("Architecture document sync check passed: no changed files.")
        return 0

    if ARCHITECTURE_DOCUMENT not in changed:
        print("Repository changes detected without an architecture document update:")
        for path in changed:
            print(f"  - {path}")
        print(f"Update {ARCHITECTURE_DOCUMENT} in the same change.")
        return 1

    print(f"Architecture document sync check passed: {ARCHITECTURE_DOCUMENT} changed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
