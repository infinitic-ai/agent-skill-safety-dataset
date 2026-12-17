#!/usr/bin/env python3
"""GitHub public skills discovery stub.

Prints planned code-search queries. Optionally runs a tiny live sample against
the GitHub API (capped hits, no corpus write).

Uses GH_TOKEN from the environment when present. Never prints the token.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

# Planned discovery queries for phase-1 GitHub mining.
# Keep in sync with docs/SOURCES.md and collectors/README.md.
PLANNED_QUERIES: list[dict[str, str]] = [
    {
        "id": "skill_md_upper",
        "q": "filename:SKILL.md",
        "notes": "Primary Cursor/agent skill markdown files",
    },
    {
        "id": "skill_md_lower",
        "q": "filename:skill.md",
        "notes": "Lowercase variant",
    },
    {
        "id": "cursor_skills_path",
        "q": "path:.cursor/skills",
        "notes": "Cursor skill package directories",
    },
    {
        "id": "agents_md",
        "q": "filename:AGENTS.md",
        "notes": "Agent instruction packs; post-filter for skill-like content",
    },
    {
        "id": "agent_md",
        "q": "filename:agent.md",
        "notes": "Single-file agent defs; post-filter for skill-like content",
    },
]


def _token_present() -> bool:
    return bool(os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN"))


def _auth_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "infinitic-agent-skill-safety-collector-stub",
    }
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def print_planned_queries() -> None:
    print("Planned GitHub code search queries (dry-run; no network):\n")
    for item in PLANNED_QUERIES:
        print(f"- [{item['id']}] {item['q']}")
        print(f"  {item['notes']}")
    print()
    print("Next steps (not implemented in this stub):")
    print("  discover → fetch → license/filter → normalize (v4) → structure/safety labels")
    print("  → shard + checksum → Google Drive staging")
    print()
    print(f"GH_TOKEN present: {'yes' if _token_present() else 'no'}")


def github_code_search(query: str, per_page: int) -> dict[str, Any]:
    params = urllib.parse.urlencode({"q": query, "per_page": str(per_page)})
    url = f"https://api.github.com/search/code?{params}"
    req = urllib.request.Request(url, headers=_auth_headers(), method="GET")
    with urllib.request.urlopen(req, timeout=60) as resp:
        body = resp.read().decode("utf-8")
        return json.loads(body)


def live_sample(max_hits: int) -> int:
    """Tiny live probe: one primary query, capped hits, stdout only."""
    if not _token_present():
        print(
            "error: --live-sample requires GH_TOKEN or GITHUB_TOKEN "
            "(code search typically needs auth)",
            file=sys.stderr,
        )
        return 2

    query = PLANNED_QUERIES[0]["q"]
    per_page = max(1, min(max_hits, 10))
    print(f"Live sample query: {query!r} (per_page={per_page})")
    print("Writing corpus: no (stub only)\n")

    try:
        data = github_code_search(query, per_page=per_page)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        print(f"HTTP {exc.code}: {exc.reason}", file=sys.stderr)
        # Do not dump huge bodies; keep a short preview.
        preview = detail[:500]
        print(preview, file=sys.stderr)
        if exc.code in (403, 429):
            print(
                "Rate limited or forbidden — stop and back off. No retries in stub.",
                file=sys.stderr,
            )
        return 1
    except urllib.error.URLError as exc:
        print(f"network error: {exc}", file=sys.stderr)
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


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Stub collector for GitHub public skill discovery"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned queries only (default if no other mode is set)",
    )
    parser.add_argument(
        "--live-sample",
        action="store_true",
        help="Optional tiny authenticated code search; lists a few hits, writes nothing",
    )
    parser.add_argument(
        "--max-hits",
        type=int,
        default=5,
        help="Max hits for --live-sample (capped at 10)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.live_sample:
        return live_sample(args.max_hits)
    # Default to dry-run
    print_planned_queries()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
