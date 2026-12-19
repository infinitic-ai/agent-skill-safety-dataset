#!/usr/bin/env python3
"""GitHub public SKILL.md discovery.

Modes:
  --dry-run       Print planned queries (default)
  --live-sample   Tiny authenticated probe (stdout only)
  --discover      Paginated code search → seeds JSON for M1

Default scope: filename:SKILL.md and filename:skill.md only.
Optionally includes broader experimental path queries behind --include-broader
(default OFF). Broader mode still targets SKILL.md paths — not hooks,
manifests, or AGENTS.md as discovery roots.

Uses GH_TOKEN from the environment when present. Never prints the token.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Default discovery queries — SKILL.md / skill.md only.
# Keep in sync with docs/SOURCES.md and collectors/README.md.
DEFAULT_QUERIES: list[dict[str, str]] = [
    {
        "id": "skill_md_upper",
        "q": "filename:SKILL.md",
        "notes": "Primary public skill markdown files",
    },
    {
        "id": "skill_md_lower",
        "q": "filename:skill.md",
        "notes": "Lowercase filename variant",
    },
]

# Experimental only — still SKILL.md-oriented; not hooks/manifests/AGENTS.md.
# Enabled solely via --include-broader (default OFF).
BROADER_QUERIES: list[dict[str, str]] = [
    {
        "id": "cursor_skills_skill_md",
        "q": "path:.cursor/skills filename:SKILL.md",
        "notes": "Experimental: Cursor skills dirs, still SKILL.md only",
    },
]

# GitHub code search returns at most 1000 results per query (10 × 100).
SEARCH_PER_PAGE = 100
SEARCH_MAX_PAGES = 10
SEARCH_RESULT_CAP = 1000

# Partition grid for --partition-for-scale (SKILL.md / skill.md only).
FILENAME_QUERIES = ("filename:SKILL.md", "filename:skill.md")
PATH_PARTITIONS: list[tuple[str, str]] = [
    ("", ""),
    ("claude_skills", "path:.claude/skills"),
    ("cursor_skills", "path:.cursor/skills"),
    ("agents_skills", "path:.agents/skills"),
    ("codex_skills", "path:.codex/skills"),
    ("github_skills", "path:.github/skills"),
    ("skills_dir", "path:skills"),
]
# (id, size_qualifier, lo_inclusive, hi_inclusive or None for open-ended high)
SIZE_PARTITIONS: list[tuple[str, str, int, int | None]] = [
    ("lt1500", "size:<1500", 0, 1499),
    ("1500_4000", "size:1500..4000", 1500, 4000),
    ("4001_10000", "size:4001..10000", 4001, 10000),
    ("gt10000", "size:>10000", 10001, None),
]


def _token_present() -> bool:
    return bool(os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN"))


def _auth_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "infinitic-agent-skill-safety-collector-discover",
    }
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def planned_queries(*, include_broader: bool) -> list[dict[str, str]]:
    queries = list(DEFAULT_QUERIES)
    if include_broader:
        queries.extend(BROADER_QUERIES)
    return queries


def print_planned_queries(*, include_broader: bool) -> None:
    mode = "default SKILL.md only"
    if include_broader:
        mode = "default + --include-broader (experimental SKILL.md path hints)"
    print(f"Planned GitHub code search queries ({mode}; no network):\n")
    for item in planned_queries(include_broader=include_broader):
        print(f"- [{item['id']}] {item['q']}")
        print(f"  {item['notes']}")
    print()
    if not include_broader:
        print("Tip: pass --include-broader to show experimental SKILL.md path queries.")
        print("     Hooks, manifests, and AGENTS.md are not corpus sources.\n")
    print("Next steps:")
    print("  --discover → seeds JSON → python -m collectors.run_m1 …")
    print("  → Option C bundle → license/filter → normalize → shard + checksum")
    print()
    print(f"GH_TOKEN present: {'yes' if _token_present() else 'no'}")


def _retry_after_seconds(exc: urllib.error.HTTPError, attempt: int) -> float:
    retry_after = exc.headers.get("Retry-After") if exc.headers else None
    if retry_after:
        try:
            return max(1.0, float(retry_after))
        except ValueError:
            pass
    reset = exc.headers.get("X-RateLimit-Reset") if exc.headers else None
    if reset:
        try:
            delay = int(reset) - int(time.time())
            if delay > 0:
                return float(min(delay + 1, 180))
        except ValueError:
            pass
    return float(min(2 ** attempt, 120))


def github_code_search(
    query: str,
    *,
    per_page: int,
    page: int = 1,
    max_retries: int = 8,
) -> dict[str, Any]:
    params = urllib.parse.urlencode(
        {"q": query, "per_page": str(per_page), "page": str(page)}
    )
    url = f"https://api.github.com/search/code?{params}"
    last_err: Exception | None = None
    for attempt in range(1, max_retries + 1):
        req = urllib.request.Request(url, headers=_auth_headers(), method="GET")
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                body = resp.read().decode("utf-8")
                return json.loads(body)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            last_err = exc
            if exc.code in (403, 429) and attempt < max_retries:
                delay = _retry_after_seconds(exc, attempt)
                print(
                    f"  search rate-limit HTTP {exc.code}; sleeping {delay:.0f}s "
                    f"(attempt {attempt}/{max_retries})",
                    file=sys.stderr,
                    flush=True,
                )
                time.sleep(delay)
                continue
            print(f"HTTP {exc.code}: {exc.reason}", file=sys.stderr)
            print(detail[:500], file=sys.stderr)
            raise
        except urllib.error.URLError as exc:
            last_err = exc
            if attempt < max_retries:
                delay = float(min(2 ** attempt, 60))
                print(
                    f"  search network backoff; sleeping {delay:.0f}s",
                    file=sys.stderr,
                    flush=True,
                )
                time.sleep(delay)
                continue
            raise
    raise RuntimeError(f"code search failed for {query!r}: {last_err}")


def live_sample(max_hits: int) -> int:
    """Tiny live probe: filename:SKILL.md only, capped hits, stdout only."""
    if not _token_present():
        print(
            "error: --live-sample requires GH_TOKEN or GITHUB_TOKEN "
            "(code search typically needs auth)",
            file=sys.stderr,
        )
        return 2

    query = DEFAULT_QUERIES[0]["q"]
    per_page = max(1, min(max_hits, 10))
    print(f"Live sample query: {query!r} (per_page={per_page})")
    print("Writing corpus: no (stub only)\n")

    try:
        data = github_code_search(query, per_page=per_page, page=1)
    except (urllib.error.HTTPError, urllib.error.URLError, RuntimeError) as exc:
        print(f"search failed: {exc}", file=sys.stderr)
        return 1

    total = data.get("total_count")
    incomplete = data.get("incomplete_results")
    items = data.get("items") or []
    print(f"total_count (API): {total}  incomplete_results: {incomplete}")
    print(f"showing up to {per_page} hit(s):\n")

    for i, item in enumerate(items[:per_page], start=1):
        repo = (item.get("repository") or {}).get("full_name")
        path = item.get("path")
        html_url = item.get("html_url")
        sha = item.get("sha")
        print(f"{i}. {repo}:{path}")
        print(f"   sha={sha}")
        print(f"   url={html_url}")

    if not items:
        print("(no items returned)")
    return 0


def parse_record_id_to_repo_path(record_id: str) -> tuple[str, str] | None:
    """Parse v4 record id gh:owner/repo@sha12:path → (repo, path)."""
    if not record_id.startswith("gh:"):
        return None
    body = record_id[3:]
    at = body.rfind("@")
    if at < 0:
        return None
    repo = body[:at]
    tail = body[at + 1 :]
    colon = tail.find(":")
    if colon < 0:
        return None
    path = tail[colon + 1 :]
    if not repo or not path:
        return None
    return repo, path


def load_excluded_repo_paths(
    seed_files: list[Path],
    shard_dirs: list[Path],
) -> set[tuple[str, str]]:
    excluded: set[tuple[str, str]] = set()
    for path in seed_files:
        if not path.is_file():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        seeds = data.get("seeds") if isinstance(data, dict) else data
        if not isinstance(seeds, list):
            continue
        for s in seeds:
            repo, p = s.get("repo"), s.get("path")
            if repo and p:
                excluded.add((repo, p))
    for root in shard_dirs:
        if not root.is_dir():
            continue
        for jsonl_path in root.rglob("skills_v4_shard_*.jsonl"):
            try:
                with jsonl_path.open(encoding="utf-8") as fh:
                    for line in fh:
                        line = line.strip()
                        if not line:
                            continue
                        rec = json.loads(line)
                        rid = rec.get("id")
                        if isinstance(rid, str):
                            parsed = parse_record_id_to_repo_path(rid)
                            if parsed:
                                excluded.add(parsed)
                        prov = rec.get("provenance") or {}
                        if prov.get("repo") and prov.get("path"):
                            excluded.add((prov["repo"], prov["path"]))
            except OSError:
                continue
    return excluded


def _size_qualifier(lo: int, hi: int | None) -> str:
    if lo <= 0 and hi is not None and hi < 1500:
        return f"size:<{hi + 1}"
    if hi is None:
        return f"size:>{lo - 1}"
    return f"size:{lo}..{hi}"


def _parse_size_qualifier(q: str) -> tuple[int, int | None] | None:
    import re

    m = re.search(r"size:<(\d+)", q)
    if m:
        hi = int(m.group(1)) - 1
        return 0, max(0, hi)
    m = re.search(r"size:>(\d+)", q)
    if m:
        return int(m.group(1)) + 1, None
    m = re.search(r"size:(\d+)\.\.(\d+)", q)
    if m:
        return int(m.group(1)), int(m.group(2))
    return None


def _split_size_range(lo: int, hi: int | None) -> list[tuple[int, int | None]]:
    if hi is not None and hi > lo:
        mid = (lo + hi) // 2
        if mid < hi:
            return [(lo, mid), (mid + 1, hi)]
    if hi is None and lo < 50_000:
        span_hi = lo + 20_000
        return [(lo, span_hi), (span_hi + 1, None)]
    return []


def _build_query(*, filename_q: str, path_q: str, size_q: str) -> str:
    parts = [filename_q]
    if path_q:
        parts.append(path_q)
    if size_q:
        parts.append(size_q)
    return " ".join(parts)


def _item_to_seed(item: dict[str, Any], *, query_id: str) -> dict[str, Any] | None:
    repo_obj = item.get("repository") or {}
    if repo_obj.get("private"):
        return None
    repo = repo_obj.get("full_name")
    path = item.get("path")
    if not repo or not path:
        return None
    name = Path(path).name
    if name not in {"SKILL.md", "skill.md"}:
        return None
    default_branch = repo_obj.get("default_branch") or "main"
    return {
        "repo": repo,
        "path": path,
        "ref": default_branch,
        "sha": item.get("sha"),
        "html_url": item.get("html_url"),
        "query_id": query_id,
    }


def discover_seeds(
    *,
    max_results: int,
    include_broader: bool,
    sleep_s: float,
) -> dict[str, Any]:
    """Paginated search across planned queries; dedupe by (repo, path)."""
    if not _token_present():
        raise RuntimeError(
            "--discover requires GH_TOKEN or GITHUB_TOKEN (code search needs auth)"
        )

    queries = planned_queries(include_broader=include_broader)
    seen: set[tuple[str, str]] = set()
    seeds: list[dict[str, Any]] = []
    query_stats: list[dict[str, Any]] = []

    for q in queries:
        if len(seeds) >= max_results:
            break
        qid, query = q["id"], q["q"]
        print(f"discover query [{qid}] {query!r}", flush=True)
        pages_fetched = 0
        total_count = None
        incomplete = None
        for page in range(1, SEARCH_MAX_PAGES + 1):
            if len(seeds) >= max_results:
                break
            data = github_code_search(query, per_page=SEARCH_PER_PAGE, page=page)
            pages_fetched += 1
            total_count = data.get("total_count")
            incomplete = data.get("incomplete_results")
            items = data.get("items") or []
            if not items:
                break
            added = 0
            for item in items:
                if len(seeds) >= max_results:
                    break
                seed = _item_to_seed(item, query_id=qid)
                if seed is None:
                    continue
                key = (seed["repo"], seed["path"])
                if key in seen:
                    continue
                seen.add(key)
                seeds.append(seed)
                added += 1
            print(
                f"  page {page}: +{added} unique "
                f"(running={len(seeds)}/{max_results}, api_total={total_count})",
                flush=True,
            )
            if len(items) < SEARCH_PER_PAGE:
                break
            # Stay under search secondary rate limit (~30 req/min).
            if sleep_s > 0:
                time.sleep(sleep_s)
        query_stats.append(
            {
                "id": qid,
                "q": query,
                "pages_fetched": pages_fetched,
                "total_count": total_count,
                "incomplete_results": incomplete,
            }
        )
        if sleep_s > 0:
            time.sleep(sleep_s)

    return {
        "description": (
            "M1 discovery seeds from GitHub code search "
            "(filename:SKILL.md / skill.md). Refs are default_branch at discovery time."
        ),
        "discovered_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n_seeds": len(seeds),
        "max_results": max_results,
        "include_broader": include_broader,
        "queries": query_stats,
        "seeds": seeds,
    }


def _collect_query_pages(
    query: str,
    *,
    query_id: str,
    seen: set[tuple[str, str]],
    excluded: set[tuple[str, str]],
    seeds: list[dict[str, Any]],
    max_new: int,
    sleep_s: float,
    query_stats: list[dict[str, Any]],
) -> int:
    """Fetch up to 1000 hits for one query; return count added."""
    added_total = 0
    pages_fetched = 0
    total_count = None
    incomplete = None
    for page in range(1, SEARCH_MAX_PAGES + 1):
        if len(seeds) >= max_new:
            break
        data = github_code_search(query, per_page=SEARCH_PER_PAGE, page=page)
        pages_fetched += 1
        total_count = data.get("total_count")
        incomplete = data.get("incomplete_results")
        items = data.get("items") or []
        if not items:
            break
        added = 0
        for item in items:
            if len(seeds) >= max_new:
                break
            seed = _item_to_seed(item, query_id=query_id)
            if seed is None:
                continue
            key = (seed["repo"], seed["path"])
            if key in seen or key in excluded:
                continue
            seen.add(key)
            seeds.append(seed)
            added += 1
        added_total += added
        if len(items) < SEARCH_PER_PAGE:
            break
        if sleep_s > 0:
            time.sleep(sleep_s)
    query_stats.append(
        {
            "id": query_id,
            "q": query,
            "pages_fetched": pages_fetched,
            "total_count": total_count,
            "incomplete_results": incomplete,
            "seeds_added": added_total,
        }
    )
    return added_total


def _discover_partition_recursive(
    query: str,
    query_id: str,
    *,
    seen: set[tuple[str, str]],
    excluded: set[tuple[str, str]],
    seeds: list[dict[str, Any]],
    max_new: int,
    sleep_s: float,
    query_stats: list[dict[str, Any]],
    depth: int = 0,
) -> None:
    if len(seeds) >= max_new:
        return
    if depth > 12:
        _collect_query_pages(
            query,
            query_id=query_id,
            seen=seen,
            excluded=excluded,
            seeds=seeds,
            max_new=max_new,
            sleep_s=sleep_s,
            query_stats=query_stats,
        )
        return

    try:
        probe = github_code_search(query, per_page=1, page=1)
    except (urllib.error.HTTPError, urllib.error.URLError, RuntimeError):
        _collect_query_pages(
            query,
            query_id=query_id,
            seen=seen,
            excluded=excluded,
            seeds=seeds,
            max_new=max_new,
            sleep_s=sleep_s,
            query_stats=query_stats,
        )
        return

    total_count = int(probe.get("total_count") or 0)
    if sleep_s > 0:
        time.sleep(sleep_s)

    if total_count > SEARCH_RESULT_CAP:
        size_rng = _parse_size_qualifier(query)
        if size_rng is not None:
            lo, hi = size_rng
            splits = _split_size_range(lo, hi)
            if splits:
                filename_part = ""
                path_parts: list[str] = []
                for part in query.split():
                    if part.startswith("filename:"):
                        filename_part = part
                    elif part.startswith("path:"):
                        path_parts.append(part)
                path_part = " ".join(path_parts)
                for i, (slo, shi) in enumerate(splits):
                    sub_q = _build_query(
                        filename_q=filename_part,
                        path_q=path_part,
                        size_q=_size_qualifier(slo, shi),
                    )
                    sub_id = f"{query_id}_sub{i}"
                    print(
                        f"  subdivide [{query_id}] total={total_count} → {sub_q!r}",
                        flush=True,
                    )
                    _discover_partition_recursive(
                        sub_q,
                        sub_id,
                        seen=seen,
                        excluded=excluded,
                        seeds=seeds,
                        max_new=max_new,
                        sleep_s=sleep_s,
                        query_stats=query_stats,
                        depth=depth + 1,
                    )
                return
        print(
            f"  warn: partition [{query_id}] total_count={total_count}>1000 "
            f"and cannot subdivide; capping at 1000 hits",
            flush=True,
        )

    print(f"partition [{query_id}] {query!r} (api_total={total_count})", flush=True)
    _collect_query_pages(
        query,
        query_id=query_id,
        seen=seen,
        excluded=excluded,
        seeds=seeds,
        max_new=max_new,
        sleep_s=sleep_s,
        query_stats=query_stats,
    )


def discover_seeds_partitioned(
    *,
    max_new: int,
    min_new: int,
    excluded: set[tuple[str, str]],
    sleep_s: float,
) -> dict[str, Any]:
    """Grid of path × size × filename partitions; skip excluded repo+path."""
    if not _token_present():
        raise RuntimeError(
            "--discover requires GH_TOKEN or GITHUB_TOKEN (code search needs auth)"
        )

    seen: set[tuple[str, str]] = set()
    seeds: list[dict[str, Any]] = []
    query_stats: list[dict[str, Any]] = []
    partitions_scheduled = 0

    for path_id, path_q in PATH_PARTITIONS:
        for size_id, size_q, _lo, _hi in SIZE_PARTITIONS:
            for fi, filename_q in enumerate(FILENAME_QUERIES):
                if len(seeds) >= max_new:
                    break
                fn_id = "skill_md_upper" if fi == 0 else "skill_md_lower"
                qid = f"p_{path_id or 'any'}_{size_id}_{fn_id}"
                query = _build_query(filename_q=filename_q, path_q=path_q, size_q=size_q)
                partitions_scheduled += 1
                _discover_partition_recursive(
                    query,
                    qid,
                    seen=seen,
                    excluded=excluded,
                    seeds=seeds,
                    max_new=max_new,
                    sleep_s=sleep_s,
                    query_stats=query_stats,
                    depth=0,
                )
                if sleep_s > 0:
                    time.sleep(sleep_s)

    n_partitions_executed = len(query_stats)
    return {
        "description": (
            "M2 partitioned discovery (filename:SKILL.md / skill.md only). "
            "Path and size qualifiers split GitHub's 1000-result search cap."
        ),
        "discovered_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "partition_for_scale": True,
        "n_seeds": len(seeds),
        "n_new_seeds": len(seeds),
        "min_new_target": min_new,
        "max_new": max_new,
        "n_excluded_repo_paths": len(excluded),
        "partitions_scheduled": partitions_scheduled,
        "n_partitions_executed": n_partitions_executed,
        "queries": query_stats,
        "seeds": seeds,
    }


def merge_seed_documents(
    base: dict[str, Any] | None,
    new_doc: dict[str, Any],
) -> dict[str, Any]:
    """Union seeds by (repo, path); new_doc seeds appended after base."""
    seen: set[tuple[str, str]] = set()
    merged: list[dict[str, Any]] = []
    for doc in (base, new_doc):
        if not doc:
            continue
        for s in doc.get("seeds") or []:
            key = (s.get("repo"), s.get("path"))
            if not key[0] or not key[1] or key in seen:
                continue
            seen.add(key)
            merged.append(s)
    return {
        "description": (
            "Union of prior M2 discovery seeds and partitioned scale discover "
            "(filename:SKILL.md / skill.md)."
        ),
        "discovered_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n_seeds": len(merged),
        "partition_for_scale": True,
        "seeds": merged,
    }


def write_seeds(payload: dict[str, Any], out_path: Path) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "GitHub public SKILL.md discovery "
            "(defaults to filename:SKILL.md / filename:skill.md only)"
        )
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned queries only (default if no other mode is set)",
    )
    mode.add_argument(
        "--live-sample",
        action="store_true",
        help="Optional tiny authenticated code search; lists a few hits, writes nothing",
    )
    mode.add_argument(
        "--discover",
        action="store_true",
        help="Paginated authenticated search; write seeds JSON for M1 collection",
    )
    parser.add_argument(
        "--include-broader",
        action="store_true",
        default=False,
        help=(
            "Also use experimental SKILL.md path queries "
            "(default OFF; does not enable hooks/manifests/AGENTS.md)"
        ),
    )
    parser.add_argument(
        "--max-hits",
        type=int,
        default=5,
        help="Max hits for --live-sample (capped at 10)",
    )
    parser.add_argument(
        "--max-results",
        type=int,
        default=500,
        help="Max unique seeds for --discover (default 500)",
    )
    parser.add_argument(
        "--out",
        default="collectors/fixtures/m1_seeds.json",
        help="Output path for --discover seeds JSON",
    )
    parser.add_argument(
        "--sleep",
        type=float,
        default=2.0,
        help="Seconds to sleep between search pages/queries (default 2.0)",
    )
    parser.add_argument(
        "--partition-for-scale",
        action="store_true",
        help=(
            "With --discover: use path×size×filename grid to pass GitHub's 1000-hit "
            "cap per query (SKILL.md / skill.md only)"
        ),
    )
    parser.add_argument(
        "--min-new-seeds",
        type=int,
        default=2500,
        help="Target new unique seeds for --partition-for-scale (default 2500)",
    )
    parser.add_argument(
        "--exclude-seeds",
        action="append",
        default=[],
        metavar="FILE",
        help="Seed JSON to exclude by repo+path (repeatable)",
    )
    parser.add_argument(
        "--exclude-shards",
        action="append",
        default=[],
        metavar="DIR",
        help="Shard tree to exclude repo+path from record ids (repeatable)",
    )
    parser.add_argument(
        "--union-out",
        metavar="FILE",
        help="Write union of --exclude-seeds file(s) and new seeds to this path",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.live_sample:
        return live_sample(args.max_hits)
    if args.discover:
        try:
            if args.partition_for_scale:
                seed_files = [Path(p) for p in args.exclude_seeds]
                shard_dirs = [Path(p) for p in args.exclude_shards]
                excluded = load_excluded_repo_paths(seed_files, shard_dirs)
                max_new = max(args.min_new_seeds, args.max_results, 1)
                payload = discover_seeds_partitioned(
                    max_new=max_new,
                    min_new=max(1, args.min_new_seeds),
                    excluded=excluded,
                    sleep_s=max(0.0, args.sleep),
                )
                if args.union_out:
                    base_doc = None
                    if seed_files:
                        for sf in seed_files:
                            if sf.is_file():
                                base_doc = json.loads(sf.read_text(encoding="utf-8"))
                                break
                    union = merge_seed_documents(base_doc, payload)
                    write_seeds(union, Path(args.union_out))
                    print(
                        f"Union {union['n_seeds']} seeds → {args.union_out}",
                        flush=True,
                    )
            else:
                payload = discover_seeds(
                    max_results=max(1, args.max_results),
                    include_broader=args.include_broader,
                    sleep_s=max(0.0, args.sleep),
                )
        except Exception as exc:  # noqa: BLE001 — CLI boundary
            print(f"error: {exc}", file=sys.stderr)
            return 1
        out = Path(args.out)
        write_seeds(payload, out)
        label = "new" if args.partition_for_scale else ""
        print(f"\nWrote {payload['n_seeds']} {label} seeds → {out}")
        if args.partition_for_scale:
            print(
                f"partitions_executed={payload.get('n_partitions_executed')} "
                f"min_new_target={payload.get('min_new_target')}",
                flush=True,
            )
        return 0 if payload["n_seeds"] > 0 else 2
    print_planned_queries(include_broader=args.include_broader)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
