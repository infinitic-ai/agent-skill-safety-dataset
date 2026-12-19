#!/usr/bin/env python3
"""Unit checks for seed fetch ref resolution in batch_collect."""

from __future__ import annotations

from .batch_collect import parse_commit_from_html_url, resolve_seed_fetch_ref


def test_parse_commit_from_html_url() -> None:
    url = (
        "https://github.com/dataforseo/mcp-server-typescript/blob/"
        "43778f934f77e572853f034de825e0051d371fe0/SKILL.md"
    )
    assert parse_commit_from_html_url(url) == "43778f934f77e572853f034de825e0051d371fe0"
    assert parse_commit_from_html_url(None) is None
    assert parse_commit_from_html_url("https://github.com/x/y/tree/main/SKILL.md") is None


def test_resolve_prefers_html_url_commit_not_blob_sha() -> None:
    """Search ``sha`` is blob id; html_url carries the git commit."""
    seed = {
        "repo": "dataforseo/mcp-server-typescript",
        "path": "SKILL.md",
        "ref": "main",
        "sha": "1fa97ec3cd207a6a30c3077f10c6f05063c2af29",
        "html_url": (
            "https://github.com/dataforseo/mcp-server-typescript/blob/"
            "43778f934f77e572853f034de825e0051d371fe0/SKILL.md"
        ),
    }
    assert resolve_seed_fetch_ref(seed) == "43778f934f77e572853f034de825e0051d371fe0"
    assert resolve_seed_fetch_ref(seed) != seed["sha"]


def test_resolve_commit_sha_when_no_html_url_commit() -> None:
    seed = {
        "repo": "org/repo",
        "path": "SKILL.md",
        "ref": "main",
        "commit_sha": "abcdef0123456789abcdef0123456789abcdef01",
        "html_url": "https://github.com/org/repo",
    }
    assert resolve_seed_fetch_ref(seed) == "abcdef0123456789abcdef0123456789abcdef01"


def test_resolve_non_main_ref_fallback() -> None:
    seed = {
        "repo": "org/repo",
        "path": "SKILL.md",
        "ref": "develop",
        "sha": "deadbeef" * 5,
    }
    assert resolve_seed_fetch_ref(seed) == "develop"


def test_resolve_main_placeholder_without_commit() -> None:
    seed = {"repo": "org/repo", "path": "SKILL.md", "ref": "main", "sha": "1" * 40}
    assert resolve_seed_fetch_ref(seed) == "main"


if __name__ == "__main__":
    test_parse_commit_from_html_url()
    test_resolve_prefers_html_url_commit_not_blob_sha()
    test_resolve_commit_sha_when_no_html_url_commit()
    test_resolve_non_main_ref_fallback()
    test_resolve_main_placeholder_without_commit()
    print("OK")