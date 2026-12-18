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
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.live_sample:
        return live_sample(args.max_hits)
    if args.discover:
        try:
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
        print(f"\nWrote {payload['n_seeds']} seeds → {out}")
        return 0 if payload["n_seeds"] > 0 else 2
    print_planned_queries(include_broader=args.include_broader)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
