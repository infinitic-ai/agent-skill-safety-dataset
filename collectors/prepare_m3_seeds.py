#!/usr/bin/env python3
"""Build M3 seed list: unused union seeds + optional discover merge."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

from .github_skills_search import load_excluded_repo_paths


def filter_unused(seeds: list[dict], excluded: set[tuple[str, str]]) -> list[dict]:
    out: list[dict] = []
    for s in seeds:
        key = (s.get("repo"), s.get("path"))
        if key[0] and key[1] and key not in excluded:
            out.append(s)
    return out


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Prepare M3 seeds from M2 union minus collected")
    p.add_argument("--union-seeds", type=Path, default=Path("staging/m2/m2_seeds.json"))
    p.add_argument(
        "--exclude-shards",
        action="append",
        default=["staging/m1", "staging/m2"],
        metavar="DIR",
    )
    p.add_argument("--out", type=Path, default=Path("staging/m3/m3_seeds_unused_from_union.json"))
    args = p.parse_args(argv)
    excluded = load_excluded_repo_paths([], [Path(d) for d in args.exclude_shards])
    data = json.loads(args.union_seeds.read_text(encoding="utf-8"))
    union = data.get("seeds") if isinstance(data, dict) else data
    unused = filter_unused(union, excluded)
    payload = {
        "description": "M2 union seeds not yet present in staging/m1 or staging/m2 shards",
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n_seeds": len(unused),
        "n_union": len(union),
        "n_excluded_repo_paths": len(excluded),
        "seeds": unused,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"unused_from_union={len(unused)} / union={len(union)} → {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())