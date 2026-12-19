#!/usr/bin/env python3
"""Merge M3 seed JSON files (dedupe by repo+path)."""

from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


def merge(files: list[Path]) -> dict:
    seen: set[tuple[str, str]] = set()
    seeds: list[dict] = []
    for path in files:
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        for s in data.get("seeds") if isinstance(data, dict) else data:
            key = (s.get("repo"), s.get("path"))
            if not key[0] or not key[1] or key in seen:
                continue
            seen.add(key)
            seeds.append(s)
    return {
        "description": "M3 collect seeds (unused union + partitioned discover)",
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n_seeds": len(seeds),
        "source_files": [str(p) for p in files if p.is_file()],
        "seeds": seeds,
    }


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("inputs", nargs="+", type=Path)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args(argv)
    doc = merge(args.inputs)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    print(f"merged n_seeds={doc['n_seeds']} → {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())