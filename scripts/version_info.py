#!/usr/bin/env python3
"""Compute the next release version for the Android workflow.

Usage::

    python scripts/version_info.py --latest v0.1.0 --bump patch

Prints ``key=value`` lines suitable for ``$GITHUB_OUTPUT``:

    version=0.1.1
    code=102
    tag=v0.1.1
"""

from __future__ import annotations

import argparse
import re


def parse(version: str) -> tuple[int, int, int]:
    v = re.sub(r"^v", "", version.strip())
    parts = [int(x) for x in v.split(".")[:3]]
    while len(parts) < 3:
        parts.append(0)
    return parts[0], parts[1], parts[2]


def next_version(latest: str, bump: str) -> str:
    major, minor, patch = parse(latest)
    bump = (bump or "patch").strip().lower()
    if re.fullmatch(r"\d+\.\d+\.\d+", bump):
        return bump
    if bump == "major":
        return f"{major + 1}.0.0"
    if bump == "minor":
        return f"{major}.{minor + 1}.0"
    return f"{major}.{minor}.{patch + 1}"


def version_code(version: str) -> int:
    major, minor, patch = parse(version)
    return major * 10000 + minor * 100 + patch


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--latest", default="v0.0.0")
    ap.add_argument("--bump", default="patch")
    args = ap.parse_args()
    new = next_version(args.latest, args.bump)
    print(f"version={new}")
    print(f"code={version_code(new)}")
    print(f"tag=v{new}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
