#!/usr/bin/env python3
"""M1 batch collector: seeds → Option C fetch → multi-shard JSONL toward a token target."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .batch_collect import load_seeds, run_batch
from .option_c_fetch import Caps


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Run Infinitic M1 multi-shard Option C collection")
    p.add_argument(
        "--seeds",
        required=True,
        help="Path to seeds JSON (list or {seeds:[...]})",
    )
    p.add_argument("--out-dir", required=True, help="Output directory for shards + summary")
    p.add_argument(
        "--target-tokens",
        type=int,
        default=1_000_000,
        help="Stop once kept records reach this approx token total (default 1_000_000)",
    )
    p.add_argument(
        "--shard-max-tokens",
        type=int,
        default=40_000,
        help="Flush a new shard when buffer reaches this many tokens (default 40000)",
    )
    p.add_argument(
        "--shard-max-records",
        type=int,
        default=50,
        help="Flush a new shard when buffer reaches this many records (default 50)",
    )
    p.add_argument(
        "--sleep",
        type=float,
        default=0.5,
        help="Seconds to sleep between seed fetches (default 0.5)",
    )
    p.add_argument("--max-depth", type=int, default=2)
    p.add_argument("--max-files", type=int, default=50)
    p.add_argument("--max-bytes", type=int, default=2_000_000)
    p.add_argument("--max-tokens", type=int, default=50_000)
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    seeds = load_seeds(Path(args.seeds))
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
        milestone="M1",
        shard_prefix="skills_v4_shard_m1",
        annotation_version="m1",
        risk_tag="m1_unlabeled_safety",
        user_agent="infinitic-m1-option-c-fetch",
        target_tokens=max(1, args.target_tokens),
        shard_max_tokens=max(1, args.shard_max_tokens),
        shard_max_records=max(1, args.shard_max_records),
        sleep_s=max(0.0, args.sleep),
    )
    if summary["n_records"] == 0:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())