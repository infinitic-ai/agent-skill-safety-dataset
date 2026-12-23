"""Shared multi-shard Option C batch collector (M1/M2+)."""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_HTML_URL_COMMIT_RE = re.compile(r"/blob/([0-9a-f]{40})/", re.IGNORECASE)
_GIT_SHA40_RE = re.compile(r"^[0-9a-f]{40}$", re.IGNORECASE)


def parse_commit_from_html_url(html_url: str | None) -> str | None:
    """Return git commit sha from a github.com/.../blob/<sha>/... html_url."""
    if not html_url:
        return None
    match = _HTML_URL_COMMIT_RE.search(html_url)
    return match.group(1).lower() if match else None


def resolve_seed_fetch_ref(seed: dict[str, Any]) -> str:
    """Choose git ref for Option C fetch. Never use search blob ``sha`` as a commit."""
    commit = parse_commit_from_html_url(seed.get("html_url"))
    if commit:
        return commit
    explicit = seed.get("commit_sha")
    if isinstance(explicit, str) and _GIT_SHA40_RE.fullmatch(explicit):
        return explicit.lower()
    ref = seed.get("ref")
    if isinstance(ref, str) and ref.strip() and ref != "main":
        return ref.strip()
    if isinstance(ref, str) and ref.strip():
        return ref.strip()
    return "main"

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
        raise ValueError('seeds file must be a list or {"seeds": [...]}')
    out: list[dict[str, str]] = []
    for s in seeds:
        if not s.get("repo") or not s.get("path"):
            raise ValueError(f"seed missing repo/path: {s}")
        host = s.get("host") or "github"
        if host != "github":
            raise ValueError(
                f"seed host {host!r} is discovery-only; Option C fetch is GitHub-only: {s}"
            )
        out.append(
            {
                "repo": s["repo"],
                "path": s["path"],
                "ref": resolve_seed_fetch_ref(s),
            }
        )
    return out


def load_seen_keys(seen_dirs: list[Path]) -> tuple[set[str], set[str]]:
    """Load record ids and content_sha256 digests from prior shard JSONL trees."""
    seen_ids: set[str] = set()
    seen_digests: set[str] = set()
    for root in seen_dirs:
        if not root.is_dir():
            continue
        for jsonl_path in sorted(root.rglob("*.jsonl")):
            try:
                with jsonl_path.open(encoding="utf-8") as fh:
                    for line in fh:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            rec = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        rid = rec.get("id")
                        if isinstance(rid, str) and rid:
                            seen_ids.add(rid)
                        digest = rec.get("content_sha256")
                        if isinstance(digest, str) and digest:
                            seen_digests.add(digest)
            except OSError:
                continue
    return seen_ids, seen_digests


def _flush_shard(
    *,
    shard_records: list[dict[str, Any]],
    shard_idx: int,
    out_dir: Path,
    caps: Caps,
    milestone: str,
    shard_prefix: str,
    failures_slice: list[dict[str, Any]],
    deduped_slice: list[dict[str, Any]],
) -> dict[str, Any]:
    shard_name = f"{shard_prefix}_{shard_idx:04d}"
    shard_dir = out_dir / shard_name
    written = write_shard(
        shard_records,
        shard_dir,
        shard_name=shard_name,
        extra_manifest={
            "milestone": milestone,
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


def run_batch(
    seeds: list[dict[str, str]],
    out_dir: Path,
    caps: Caps,
    *,
    milestone: str,
    shard_prefix: str,
    annotation_version: str,
    risk_tag: str,
    user_agent: str,
    target_tokens: int,
    shard_max_tokens: int,
    shard_max_records: int,
    sleep_s: float,
    seen_ids: set[str] | None = None,
    seen_digests: set[str] | None = None,
    drive_staging_notes: str | None = None,
) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    seen_ids = seen_ids or set()
    seen_digests = seen_digests or set()

    client = GitHubClient(require_token=True, user_agent=user_agent)
    fetcher = OptionCFetcher(client=client, caps=caps)

    all_kept: list[dict[str, Any]] = []
    shard_buf: list[dict[str, Any]] = []
    shard_failures: list[dict[str, Any]] = []
    shard_deduped: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []
    deduped_all: list[dict[str, Any]] = []
    prior_seen_skips: list[dict[str, Any]] = []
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
                milestone=milestone,
                shard_prefix=shard_prefix,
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
                annotation_version=annotation_version,
                risk_tag=risk_tag,
            )
            if rec is None:
                fail = {"seed": seed, "error": "root missing", "details": result.errors}
                failures.append(fail)
                shard_failures.append(fail)
                print(f"  FAIL root missing / errors={result.errors}", flush=True)
            else:
                rid = rec.get("id")
                digest = rec.get("content_sha256")
                if (isinstance(rid, str) and rid in seen_ids) or (
                    isinstance(digest, str) and digest in seen_digests
                ):
                    skip = {
                        "seed": seed,
                        "id": rid,
                        "content_sha256": digest,
                        "reason": "seen_prior_shard",
                    }
                    prior_seen_skips.append(skip)
                    shard_deduped.append(skip)
                    deduped_all.append(skip)
                    print(f"  SKIP seen_prior_shard id={rid}", flush=True)
                else:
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
                        if isinstance(rid, str):
                            seen_ids.add(rid)
                        if isinstance(digest, str):
                            seen_digests.add(digest)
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
    prior_seen_skip_count = len(prior_seen_skips)

    default_staging = (
        f"Copy shard dirs + this summary under staging/{milestone.lower()}/ for Google Drive "
        "handoff. Keep GitHub lean; production shards live on Drive. Prefer under ~50MB in-repo "
        "staging (summary + first few shards if oversized)."
    )

    summary: dict[str, Any] = {
        "milestone": milestone,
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
        "prior_seen_skip_count": prior_seen_skip_count,
        "shard_max_tokens": shard_max_tokens,
        "shard_max_records": shard_max_records,
        "caps": {
            "max_depth": caps.max_depth,
            "max_files": caps.max_files,
            "max_bytes": caps.max_bytes,
            "max_tokens": caps.max_tokens,
        },
        "shards": shard_summaries,
        "drive_staging_notes": drive_staging_notes or default_staging,
    }

    summary_name = f"{milestone.lower()}_run_summary.json"
    summary_path = out_dir / summary_name
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    print(f"\n=== {milestone} summary ===")
    print(f"n_records: {summary['n_records']}")
    print(f"total_token_count: {summary['total_token_count']}")
    print(f"n_shards: {summary['n_shards']}")
    print(f"target_reached: {summary['target_reached']}")
    print(f"prior_seen_skip_count: {prior_seen_skip_count}")
    print(f"training_eligible_count: {summary['training_eligible_count']}")
    print(f"failures: {summary['failure_count']}")
    print(f"dedup_dropped: {summary['dedup_dropped_count']}")
    print(f"summary: {summary_path}")
    return summary