#!/usr/bin/env python3
"""GitHub public SKILL.md discovery stub.

Default scope: filename:SKILL.md and filename:skill.md only.
Optionally prints broader experimental queries behind --include-broader
(default OFF). Broader mode still targets SKILL.md paths — not hooks,
manifests, or AGENTS.md as discovery roots.

Option C package bundling (skill-folder siblings + depth-2 reference
closure under max-files/bytes/tokens caps) is a future collector step —
see collectors/README.md and docs/SOURCES.md. This stub does not fetch
bundles or write a corpus.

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
    print("Next steps (not implemented in this stub):")
    print("  discover → Option C bundle (siblings + depth≤2 refs, caps)")
    print("  → license/filter → normalize (v4, file_type=skill_md + bundle)")
    print("  → structure/safety labels → shard + checksum → Google Drive staging")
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
        data = github_code_search(query, per_page=per_page)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        print(f"HTTP {exc.code}: {exc.reason}", file=sys.stderr)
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
        description=(
            "Stub collector for GitHub public SKILL.md discovery "
            "(defaults to filename:SKILL.md / filename:skill.md only)"
        )
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print planned queries only (default if no other mode is set)",
    )
    parser.add_argument(
        "--include-broader",
        action="store_true",
        default=False,
        help=(
            "Also list experimental SKILL.md path queries "
            "(default OFF; does not enable hooks/manifests/AGENTS.md)"
        ),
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
    print_planned_queries(include_broader=args.include_broader)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
