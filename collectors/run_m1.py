#!/usr/bin/env python3
"""M1 batch collector: seeds → Option C fetch → multi-shard JSONL toward a token target."""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .filters import dedupe_records
from .normalize_v4 import normalize_fetch
from .option_c_fetch import Caps, GitHubClient, OptionCFetcher
from .shard_writer import write_shard


def load_seeds(path: Path) -> list[dict[str, str]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "seeds" in data:
        seeds = data["seeds"]
    elif isinstance(data, list):
        seeds = data
    else:
        raise ValueError("seeds file must be a list or {\"seeds\": [...]}")
    out: list[dict[str, str]] = []
    for s in seeds:
        if not s.get("repo") or not s.get("path"):
            raise ValueError(f"seed missing repo/path: {s}")
        out.append(
            {
                "repo": s["repo"],
                "path": s["path"],
                "ref": s.get("ref") or s.get("commit_sha") or "main",
            }
        )
    return out


def _flush_shard(
    *,
    shard_records: list[dict[str, Any]],
    shard_idx: int,
    out_dir: Path,
    caps: Caps,
    failures_slice: list[dict[str, Any]],
    deduped_slice: list[dict[str, Any]],
) -> dict[str, Any]:
    shard_name = f"skills_v4_shard_m1_{shard_idx:04d}"
    shard_dir = out_dir / shard_name
    written = write_shard(
        shard_records,
        shard_dir,
        shard_name=shard_name,
        extra_manifest={
            "milestone": "M1",
            "shard_index": shard_idx,
            "caps": {
                "max_depth": caps.max_depth,
                "max_files": caps.max_files,
                "max_bytes": caps.max_bytes,
                "max_tokens": caps.max_tokens,
            },
            "failures": failures_slice,
            "dedup_dropped": deduped_slice,
        },
    )
    print(
        f"  wrote shard {shard_name}: "
        f"n={written['manifest']['n_records']} "
        f"tokens={written['manifest']['total_token_count']}",
        flush=True,
    )
    return {
        "shard_name": shard_name,
        "shard_dir": str(shard_dir),
        "n_records": written["manifest"]["n_records"],
        "total_token_count": written["manifest"]["total_token_count"],
        "sha256": written["manifest"]["sha256"],
        "jsonl_file": written["manifest"]["jsonl_file"],
        "training_eligible_count": sum(
            1 for r in shard_records if r.get("training_eligible")
        ),
    }


def run(
    seeds: list[dict[str, str]],
    out_dir: Path,
    caps: Caps,
    *,
    target_tokens: int,
    shard_max_tokens: int,
    shard_max_records: int,
    sleep_s: float,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    client = GitHubClient(
        require_token=True,
        user_agent="infinitic-m1-option-c-fetch",
    )
    fetcher = OptionCFetcher(client=client, caps=caps)

    all_kept: list[dict[str, Any]] = []
    shard_buf: list[dict[str, Any]] = []
    shard_failures: list[dict[str, Any]] = []
    shard_deduped: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    deduped_all: list[dict[str, Any]] = []
    shard_summaries: list[dict[str, Any]] = []
    shard_idx = 0
    total_tokens = 0
    target_reached = False
    stopped_reason = "exhausted_seeds"

    def shard_buf_tokens() -> int:
        return sum(int(r.get("token_count") or 0) for r in shard_buf)

    def maybe_flush(*, force: bool = False) -> None:
        nonlocal shard_idx, shard_buf, shard_failures, shard_deduped
        if not shard_buf:
            return
        over_tokens = shard_buf_tokens() >= shard_max_tokens
        over_records = len(shard_buf) >= shard_max_records
        if force or over_tokens or over_records:
            shard_idx += 1
            summary = _flush_shard(
                shard_records=shard_buf,
                shard_idx=shard_idx,
                out_dir=out_dir,
                caps=caps,
                failures_slice=shard_failures,
                deduped_slice=shard_deduped,
            )
            shard_summaries.append(summary)
            shard_buf = []
            shard_failures = []
            shard_deduped = []

    for i, seed in enumerate(seeds, start=1):
        if total_tokens >= target_tokens:
            target_reached = True
            stopped_reason = "target_tokens"
            break

        repo, path, ref = seed["repo"], seed["path"], seed["ref"]
        print(f"[{i}/{len(seeds)}] fetch {repo}:{path}@{ref[:12]}…", flush=True)
        try:
            result = fetcher.fetch(repo, path, ref)
            rec = normalize_fetch(
                result,
                caps=caps,
                annotation_version="m1",
                risk_tag="m1_unlabeled_safety",
            )
            if rec is None:
                fail = {"seed": seed, "error": "root missing", "details": result.errors}
                failures.append(fail)
                shard_failures.append(fail)
                print(f"  FAIL root missing / errors={result.errors}", flush=True)
            else:
                # Global dedupe: keep first by id / content_sha256 across the whole run.
                probe = all_kept + [rec]
                kept_probe, dropped = dedupe_records(probe)
                if len(kept_probe) == len(all_kept):
                    drop = dropped[-1] if dropped else {
                        "id": rec.get("id"),
                        "reason": "duplicate",
                        "content_sha256": rec.get("content_sha256"),
                    }
                    deduped_all.append(drop)
                    shard_deduped.append(drop)
                    print(f"  DEDUP {drop.get('reason')}", flush=True)
                else:
                    shard_buf.append(rec)
                    all_kept.append(rec)
                    total_tokens += int(rec.get("token_count") or 0)
                    print(
                        f"  OK files={len(result.files)} tokens={result.total_tokens} "
                        f"license={result.license} eligible={rec.get('training_eligible')} "
                        f"running_tokens={total_tokens}/{target_tokens}",
                        flush=True,
                    )
                    maybe_flush(force=False)
        except Exception as exc:  # noqa: BLE001 — CLI boundary
            fail = {"seed": seed, "error": str(exc)}
            failures.append(fail)
            shard_failures.append(fail)
            print(f"  FAIL {exc}", flush=True)

        if sleep_s > 0:
            time.sleep(sleep_s)

    maybe_flush(force=True)

    if total_tokens >= target_tokens:
        target_reached = True
        stopped_reason = "target_tokens"
    elif not seeds:
        stopped_reason = "no_seeds"
    elif not all_kept and failures:
        stopped_reason = "all_failed"

    training_eligible_count = sum(1 for r in all_kept if r.get("training_eligible"))
    summary: dict[str, Any] = {
        "milestone": "M1",
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n_seeds": len(seeds),
        "n_records": len(all_kept),
        "total_token_count": total_tokens,
        "n_shards": len(shard_summaries),
        "target_tokens": target_tokens,
        "target_reached": target_reached,
        "stopped_reason": stopped_reason,
        "training_eligible_count": training_eligible_count,
        "failure_count": len(failures),
        "dedup_dropped_count": len(deduped_all),
        "shard_max_tokens": shard_max_tokens,
        "shard_max_records": shard_max_records,
        "caps": {
            "max_depth": caps.max_depth,
            "max_files": caps.max_files,
            "max_bytes": caps.max_bytes,
            "max_tokens": caps.max_tokens,
        },
        "shards": shard_summaries,
        "drive_staging_notes": (
            "Copy shard dirs + this summary under staging/m1/ for Google Drive handoff. "
            "Keep GitHub lean; production shards live on Drive. Prefer under ~50MB in-repo "
            "staging (summary + first few shards if oversized)."
        ),
    }

    summary_path = out_dir / "m1_run_summary.json"
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    print("\n=== M1 summary ===")
    print(f"n_records: {summary['n_records']}")
    print(f"total_token_count: {summary['total_token_count']}")
    print(f"n_shards: {summary['n_shards']}")
    print(f"target_reached: {summary['target_reached']}")
    print(f"training_eligible_count: {summary['training_eligible_count']}")
    print(f"failures: {summary['failure_count']}")
    print(f"dedup_dropped: {summary['dedup_dropped_count']}")
    print(f"summary: {summary_path}")
    return summary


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
    summary = run(
        seeds,
        Path(args.out_dir),
        caps,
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
