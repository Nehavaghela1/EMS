"""Split the slow test files across CI shards, deterministically, by file.

    python scripts/ci_shard.py --shards 4 --index 1   # files for shard 1 (of 1..4)
    python scripts/ci_shard.py --shards 4 --check     # prove the split loses nothing

The fast directories (FAST_DIRS) are not sharded: CI runs them as their own
job, once, so they fail early and are never run twice.

Every other test file under tests/ goes to exactly one shard. Files are placed
heaviest first onto the lightest shard (ties: lowest shard number), using the
seconds recorded in tests/ci_shard_weights.json. A file missing from that list
weighs the median, so a new test file is still placed, never dropped. The same
file list and weights always give the same split: no randomness.

Refresh the weights when the shards drift apart (one full run):
    pytest -q --junitxml=/tmp/run.xml && python scripts/ci_shard.py --weights-from /tmp/run.xml
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TESTS = REPO_ROOT / "tests"
WEIGHTS = TESTS / "ci_shard_weights.json"
FAST_DIRS = ("tests/unit", "tests/security", "tests/isolation")


def all_test_files() -> list[str]:
    # pytest's default discovery patterns (pyproject sets no python_files).
    found = {*TESTS.rglob("test_*.py"), *TESTS.rglob("*_test.py")}
    return sorted(p.relative_to(REPO_ROOT).as_posix() for p in found)


def is_fast(path: str) -> bool:
    return any(path == d or path.startswith(d + "/") for d in FAST_DIRS)


def load_weights() -> dict[str, float]:
    if not WEIGHTS.exists():
        return {}
    data: dict[str, float] = json.loads(WEIGHTS.read_text())
    return data


def split(files: list[str], shards: int, weights: dict[str, float]) -> list[list[str]]:
    known = [weights[f] for f in files if f in weights]
    default = statistics.median(known) if known else 1.0
    order = sorted(files, key=lambda f: (-weights.get(f, default), f))
    buckets: list[list[str]] = [[] for _ in range(shards)]
    loads = [0.0] * shards
    for f in order:
        i = min(range(shards), key=lambda k: (loads[k], k))
        buckets[i].append(f)
        loads[i] += weights.get(f, default)
    return [sorted(b) for b in buckets]


def weights_from_junit(xml_path: str) -> dict[str, float]:
    per_file: dict[str, float] = defaultdict(float)
    for case in ET.parse(xml_path).getroot().iter("testcase"):
        # classname is "tests.rules.test_x" or "tests.rules.test_x.TestClass".
        parts = case.get("classname", "").split(".")
        for n in range(len(parts), 0, -1):
            candidate = "/".join(parts[:n]) + ".py"
            if (REPO_ROOT / candidate).exists():
                per_file[candidate] += float(case.get("time", "0"))
                break
    return {f: round(t, 1) for f, t in sorted(per_file.items()) if not is_fast(f)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--shards", type=int, default=4)
    ap.add_argument("--index", type=int, help="1-based shard number")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--weights-from", metavar="JUNIT_XML")
    args = ap.parse_args()

    if args.weights_from:
        WEIGHTS.write_text(json.dumps(weights_from_junit(args.weights_from), indent=1) + "\n")
        print(f"wrote {WEIGHTS.relative_to(REPO_ROOT)}")
        return 0

    files = all_test_files()
    slow = [f for f in files if not is_fast(f)]
    weights = load_weights()
    buckets = split(slow, args.shards, weights)

    if args.check:
        placed = [f for b in buckets for f in b]
        fast = [f for f in files if is_fast(f)]
        problems = []
        if len(placed) != len(set(placed)):
            problems.append("a file is on more than one shard")
        if sorted(placed + fast) != files:
            problems.append("a test file is on no shard and not in a fast directory")
        if any(not b for b in buckets):
            problems.append("a shard is empty")
        for i, b in enumerate(buckets, 1):
            load = sum(weights.get(f, 0.0) for f in b)
            print(f"shard {i}: {len(b)} files, {load:.0f}s recorded")
        print(f"fast: {len(fast)} files in {', '.join(FAST_DIRS)}")
        print(f"total: {len(files)} test files")
        for p in problems:
            print(f"ERROR: {p}", file=sys.stderr)
        return 1 if problems else 0

    if args.index is None or not 1 <= args.index <= args.shards:
        ap.error(f"--index must be 1..{args.shards}")
    print(" ".join(buckets[args.index - 1]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
