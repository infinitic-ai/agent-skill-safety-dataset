#!/usr/bin/env python3
"""M3 batch collector: scale toward ~100M combined tokens (M2 + M3 new)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .batch_collect import load_seen_keys, load_seeds, run_batch
from .option_c_fetch import Caps

M2_TOKEN_BASELINE = 10_191_650
M3_COMBINED_TARGET = 100_000_000


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Run Infinitic M3 multi-shard Option C collection")
    p.add_argument("--seeds", required=True, help="Path to seeds JSON")
    p.add_argument("--out-dir", required=True, help="Output directory for shards + summary")
    p.add_argument(
        "--target-tokens",
        type=int,
        default=max(1, M3_COMBINED_TARGET - M2_TOKEN_BASELINE),
        help="Stop once this M3 run reaches approx kept tokens (default ~=89.8M)",
    )
    p.add_argument(
        "--seen-shards",
        action="append",
        default=[],
        metavar="DIR",
        help="Prior shard roots to skip (repeatable)",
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
        milestone="M3",
        shard_prefix="skills_v4_shard_m3",
        annotation_version="m3",
        risk_tag="m3_unlabeled_safety",
        user_agent="infinitic-m3-option-c-fetch",
        target_tokens=max(1, args.target_tokens),
        shard_max_tokens=max(1, args.shard_max_tokens),
        shard_max_records=max(1, args.shard_max_records),
        sleep_s=max(0.0, args.sleep),
        seen_ids=seen_ids,
        seen_digests=seen_digests,
        drive_staging_notes=(
            "M3 shards under staging/m3/ for Drive; keep GitHub lean. "
            "Combined M2+M3 token target: 100_000_000. Do not overwrite staging/m2/."
        ),
    )
    summary["m2_token_baseline"] = M2_TOKEN_BASELINE
    summary["combined_target_tokens"] = M3_COMBINED_TARGET
    summary["combined_token_count"] = M2_TOKEN_BASELINE + int(summary.get("total_token_count") or 0)
    summary["combined_target_reached"] = summary["combined_token_count"] >= M3_COMBINED_TARGET
    out = Path(args.out_dir) / "m3_run_summary.json"
    import json

    out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    if summary["n_records"] == 0 and summary.get("prior_seen_skip_count", 0) == 0:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())