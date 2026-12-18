#!/usr/bin/env python3
"""M0 end-to-end CLI: seeds → Option C fetch → normalize → shard."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .filters import dedupe_records
from .normalize_v4 import normalize_fetch
from .option_c_fetch import Caps, GitHubClient, OptionCFetcher
from .shard_writer import write_shard


def load_seeds(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict) and "seeds" in data:
        seeds = data["seeds"]
    elif isinstance(data, list):
        seeds = data
    else:
        raise ValueError("seeds file must be a list or {\"seeds\": [...]}")
    out = []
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


def run(seeds: list[dict], out_dir: Path, caps: Caps) -> dict:
    client = GitHubClient()
    fetcher = OptionCFetcher(client=client, caps=caps)
    records = []
    failures = []

    for seed in seeds:
        repo, path, ref = seed["repo"], seed["path"], seed["ref"]
        print(f"fetch {repo}:{path}@{ref[:12]}…")
        try:
            result = fetcher.fetch(repo, path, ref)
            rec = normalize_fetch(result, caps=caps)
            if rec is None:
                failures.append({"seed": seed, "error": "root missing", "details": result.errors})
                print(f"  FAIL root missing / errors={result.errors}")
                continue
            print(
                f"  OK files={len(result.files)} tokens={result.total_tokens} "
                f"license={result.license} eligible={rec.get('training_eligible')} "
                f"truncated={result.truncated_by_caps} missing={len(result.missing_refs)}"
            )
            records.append(rec)
        except Exception as exc:  # noqa: BLE001 — CLI boundary
            failures.append({"seed": seed, "error": str(exc)})
            print(f"  FAIL {exc}")

    records, deduped = dedupe_records(records)
    if deduped:
        print(f"dedup dropped {len(deduped)}: {[d.get('reason') for d in deduped]}")

    written = write_shard(
        records,
        out_dir,
        shard_name="skills_v4_shard_m0",
        extra_manifest={
            "milestone": "M0",
            "caps": {
                "max_depth": caps.max_depth,
                "max_files": caps.max_files,
                "max_bytes": caps.max_bytes,
                "max_tokens": caps.max_tokens,
            },
            "failures": failures,
            "dedup_dropped": deduped,
            "seeds": seeds,
        },
    )
    manifest = written["manifest"]
    print("\n=== M0 summary ===")
    print(f"n_records: {manifest['n_records']}")
    print(f"total_token_count: {manifest['total_token_count']}")
    print(f"truncated_count: {manifest['truncated_count']}")
    print(f"license_unknown_count: {manifest['license_unknown_count']}")
    print(f"sample ids: {manifest['record_ids']}")
    print(f"jsonl: {written['jsonl_path']}")
    print(f"sha256: {manifest['sha256']}")
    if failures:
        print(f"failures: {len(failures)}")
    return written


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Run Infinitic M0 Option C pipeline")
    p.add_argument(
        "--seeds",
        required=True,
        help="Path to seeds JSON (list or {seeds:[...]})",
    )
    p.add_argument("--out-dir", required=True, help="Output directory for shard + manifest")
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
    written = run(seeds, Path(args.out_dir), caps)
    if written["manifest"]["n_records"] == 0:
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
