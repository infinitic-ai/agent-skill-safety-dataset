#!/usr/bin/env python3
"""M2 batch collector: broader seeds, skip prior shards, ~10M token target."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .batch_collect import load_seen_keys, load_seeds, run_batch
from .option_c_fetch import Caps


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Run Infinitic M2 multi-shard Option C collection")
    p.add_argument("--seeds", required=True, help="Path to seeds JSON (list or {seeds:[...]})")
    p.add_argument("--out-dir", required=True, help="Output directory for shards + summary")
    p.add_argument(
        "--target-tokens",
        type=int,
        default=10_000_000,
        help="Stop once kept records reach this approx token total (default 10_000_000)",
    )
    p.add_argument(
        "--seen-shards",
        action="append",
        default=[],
        metavar="DIR",
        help="Prior shard tree(s) to skip (repeatable); ids + content_sha256 from *.jsonl",
    )
    p.add_argument("--shard-max-tokens", type=int, default=40_000)
    p.add_argument("--shard-max-records", type=int, default=50)
    p.add_argument("--sleep", type=float, default=0.5)
    p.add_argument("--max-depth", type=int, default=2)
    p.add_argument("--max-files", type=int, default=50)
    p.add_argument("--max-bytes", type=int, default=2_000_000)
    p.add_argument("--max-tokens", type=int, default=50_000)
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    seeds = load_seeds(Path(args.seeds))
    seen_dirs = [Path(d) for d in args.seen_shards]
    seen_ids, seen_digests = load_seen_keys(seen_dirs)
    caps = Caps(
        max_depth=args.max_depth,
        max_files=args.max_files,
        max_bytes=args.max_bytes,
        max_tokens=args.max_tokens,
    )
    summary = run_batch(
        seeds,
        Path(args.out_dir),
        caps,
        milestone="M2",
        shard_prefix="skills_v4_shard_m2",
        annotation_version="m2",
        risk_tag="m2_unlabeled_safety",
        user_agent="infinitic-m2-option-c-fetch",
        target_tokens=max(1, args.target_tokens),
        shard_max_tokens=max(1, args.shard_max_tokens),
        shard_max_records=max(1, args.shard_max_records),
        sleep_s=max(0.0, args.sleep),
        seen_ids=seen_ids,
        seen_digests=seen_digests,
    )
    if summary["n_records"] == 0 and summary.get("prior_seen_skip_count", 0) == 0:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())