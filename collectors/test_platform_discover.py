#!/usr/bin/env python3
"""Offline checks for multi-platform SKILL.md discovery."""

from __future__ import annotations

import io
import json
import os
import tarfile
import urllib.error
import urllib.parse
from typing import Any

from pathlib import Path
import tempfile

from .batch_collect import load_seeds
from .platform_discover import (
    Checkpoint,
    Http,
    PlatformError,
    archive_skill_paths,
    codeberg_headers,
    discover_codeberg,
    discover_gitlab,
    discover_huggingface,
    discover_npm,
    discover_pypi,
    discover_skills_sh,
    github_skill_paths,
    is_skill_root,
    main,
    parse_forge_repo,
    parse_skills_sh_sitemap,
)


class FakeResponse:
    def __init__(self, body: bytes, headers: dict[str, str] | None = None) -> None:
        self.status = 200
        self.headers = headers or {"Content-Type": "application/json"}
        self._body = body

    def read(self, n: int = -1) -> bytes:
        if n is None or n < 0:
            return self._body
        return self._body[:n]

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def _http(routes: dict[str, Any]) -> Http:
    def opener(req: Any, timeout: int = 60) -> FakeResponse:
        url = req.full_url
        for prefix, payload in routes.items():
            if url.startswith(prefix) or prefix in url:
                if isinstance(payload, bytes):
                    return FakeResponse(payload, {"Content-Type": "application/octet-stream"})
                if isinstance(payload, str):
                    return FakeResponse(payload.encode(), {"Content-Type": "application/xml"})
                body = json.dumps(payload).encode()
                headers = {"Content-Type": "application/json"}
                if isinstance(payload, dict) and payload.get("_headers"):
                    headers.update(payload["_headers"])
                    clean = {k: v for k, v in payload.items() if k != "_headers"}
                    body = json.dumps(clean).encode()
                return FakeResponse(body, headers)
        raise AssertionError(f"unexpected URL {url}")

    return Http(sleep_scale=0, opener=opener)


def test_skill_basename_only() -> None:
    assert is_skill_root("skills/demo/SKILL.md")
    assert is_skill_root("skill.md")
    assert not is_skill_root("SKILL.md.bak")
    assert not is_skill_root("AGENTS.md")
    assert not is_skill_root("skills/SKILL.md/readme.md")


def test_parse_forge_repo() -> None:
    assert parse_forge_repo("git+https://github.com/acme/skills.git") == ("github", "acme/skills")
    assert parse_forge_repo("https://gitlab.com/group/proj") == ("gitlab", "group/proj")
    assert parse_forge_repo("https://codeberg.org/team/skill") == ("codeberg", "team/skill")
    assert parse_forge_repo("https://example.com/acme/skills") is None


def test_sitemap_skips_docs_and_domains() -> None:
    xml = """<?xml version="1.0"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://www.skills.sh/vercel-labs/skills/find-skills</loc></url>
      <url><loc>https://www.skills.sh/docs/api</loc></url>
      <url><loc>https://www.skills.sh/mintlify.com/mintlify</loc></url>
      <url><loc>https://www.skills.sh/search</loc></url>
    </urlset>
    """
    rows = parse_skills_sh_sitemap(xml)
    assert rows == [("vercel-labs", "skills", "find-skills")]


def test_gitlab_keeps_only_skill_roots() -> None:
    routes = {
        "https://gitlab.com/api/v4/projects?": [
            {
                "id": 11,
                "path_with_namespace": "acme/skills",
                "default_branch": "main",
                "visibility": "public",
            }
        ],
        "/repository/tree": [
            {"type": "blob", "path": "README.md", "id": "aaa"},
            {"type": "blob", "path": "pkg/SKILL.md", "id": "bbb"},
            {"type": "blob", "path": "AGENTS.md", "id": "ccc"},
        ],
        "/repository/branches/": {"commit": {"id": "a" * 40}},
    }
    seeds = discover_gitlab(_http(routes), max_hits=3, max_projects=2, tree_pages=2)
    assert len(seeds) == 1
    assert seeds[0]["host"] == "gitlab"
    assert seeds[0]["path"] == "pkg/SKILL.md"
    assert seeds[0]["commit_sha"] == "a" * 40


def test_huggingface_skips_private_and_keeps_skill() -> None:
    routes = {
        "https://huggingface.co/api/search/full-text?": {
            "hits": [
                {
                    "type": "model",
                    "repoOwner": "priv",
                    "repoName": "hidden",
                    "isPrivate": True,
                },
                {
                    "type": "model",
                    "repoOwner": "bhxdianzhang",
                    "repoName": "paraskills",
                    "isPrivate": False,
                },
            ]
        },
        "https://huggingface.co/api/models/bhxdianzhang/paraskills/tree/": [
            {"type": "file", "path": "README.md", "oid": "1"},
            {"type": "file", "path": "checker/demo/SKILL.md", "oid": "2"},
        ],
        "https://huggingface.co/api/models/bhxdianzhang/paraskills": {
            "sha": "b" * 40,
            "private": False,
            "gated": False,
        },
    }
    seeds = discover_huggingface(_http(routes), max_hits=2, max_repos=4)
    assert [s["path"] for s in seeds] == ["checker/demo/SKILL.md"]
    assert seeds[0]["host"] == "huggingface"


def test_skills_sh_confirms_matching_github_path() -> None:
    sitemap_index = """<?xml version="1.0"?>
    <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://www.skills.sh/sitemap-skills-1.xml</loc></sitemap>
    </sitemapindex>
    """
    skills_map = """<?xml version="1.0"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://www.skills.sh/vercel-labs/skills/find-skills</loc></url>
    </urlset>
    """
    routes = {
        "https://www.skills.sh/sitemap.xml": sitemap_index,
        "https://www.skills.sh/sitemap-skills-1.xml": skills_map,
        "https://api.github.com/repos/vercel-labs/skills/git/trees/": {
            "tree": [
                {"type": "blob", "path": "skills/find-skills/SKILL.md", "sha": "ccc"},
                {"type": "blob", "path": "skills/other/SKILL.md", "sha": "ddd"},
            ]
        },
        "https://api.github.com/repos/vercel-labs/skills/git/ref/heads/": {
            "object": {"sha": "c" * 40}
        },
        "https://api.github.com/repos/vercel-labs/skills": {
            "private": False,
            "default_branch": "main",
        },
    }
    seeds = discover_skills_sh(_http(routes), max_hits=2, max_repos=2)
    assert len(seeds) == 1
    assert seeds[0]["host"] == "github"
    assert seeds[0]["path"] == "skills/find-skills/SKILL.md"
    assert seeds[0]["discovered_via"] == "skills.sh:find-skills"


def test_load_seeds_rejects_non_github_host() -> None:
    payload = {
        "seeds": [
            {
                "host": "gitlab",
                "repo": "acme/skills",
                "path": "SKILL.md",
                "ref": "main",
            }
        ]
    }
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "seeds.json"
        path.write_text(json.dumps(payload), encoding="utf-8")
        try:
            load_seeds(path)
        except ValueError as exc:
            assert "GitHub-only" in str(exc)
        else:
            raise AssertionError("expected non-GitHub seed to be rejected")


def _codeberg_http(routes: dict[str, Any], *, search_error: bytes | None = None) -> tuple[Http, list[str]]:
    calls: list[str] = []

    def opener(req: Any, timeout: int = 60) -> FakeResponse:
        url = req.full_url
        calls.append(url)
        if search_error is not None and "/repos/search" in url:
            raise urllib.error.HTTPError(url, 429, "Too Many Requests", hdrs=None, fp=io.BytesIO(search_error))
        for prefix, payload in routes.items():
            if url.startswith(prefix) or prefix in url:
                body = json.dumps(payload).encode()
                return FakeResponse(body, {"Content-Type": "application/json"})
        raise AssertionError(f"unexpected URL {url}")

    return Http(sleep_scale=0, opener=opener), calls


def test_codeberg_search_keeps_confirmed_skill() -> None:
    routes = {
        "https://codeberg.org/api/v1/repos/search?": {
            "data": [
                {
                    "full_name": "acme/skills",
                    "private": False,
                    "archived": False,
                    "fork": False,
                    "default_branch": "main",
                    "name": "skills",
                }
            ]
        },
        "https://codeberg.org/api/v1/repos/acme/skills/git/trees/": {
            "tree": [
                {"type": "blob", "path": "README.md", "sha": "aaa"},
                {"type": "blob", "path": "demo/SKILL.md", "sha": "bbb"},
            ]
        },
    }
    http, calls = _codeberg_http(routes)
    seeds = discover_codeberg(http, max_hits=2, max_repos=4)
    assert [seed["path"] for seed in seeds] == ["demo/SKILL.md"]
    assert seeds[0]["host"] == "codeberg"
    assert seeds[0]["query_id"] == "codeberg_repo_search:SKILL.md"
    assert sum("/repos/search" in url for url in calls) == 1


def test_codeberg_search_block_falls_back_without_retry() -> None:
    routes = {
        "https://codeberg.org/api/v1/orgs?": [
            {"username": "acme", "name": "acme"},
        ],
        "https://codeberg.org/api/v1/orgs/acme/repos?": [
            {
                "full_name": "acme/agent-skills",
                "name": "agent-skills",
                "description": "public skills",
                "private": False,
                "archived": False,
                "fork": False,
                "default_branch": "main",
            }
        ],
        "https://codeberg.org/api/v1/repos/acme/agent-skills/git/trees/": {
            "tree": [{"type": "blob", "path": "git/SKILL.md", "sha": "ccc"}]
        },
    }
    http, calls = _codeberg_http(
        routes,
        search_error=b"Search and filtering is seeing a high influx of requests for this repository",
    )
    seeds = discover_codeberg(http, max_hits=1, max_repos=4, owner_limit=4)
    assert [seed["repo"] for seed in seeds] == ["acme/agent-skills"]
    assert seeds[0]["path"] == "git/SKILL.md"
    assert seeds[0]["query_id"] == "codeberg_org_walk"
    assert sum("/repos/search" in url for url in calls) == 1


def test_codeberg_token_header_is_optional() -> None:
    old = {key: os.environ.get(key) for key in ("CODEBERG_TOKEN", "FORGEJO_TOKEN", "GITEA_TOKEN")}
    try:
        for key in old:
            os.environ.pop(key, None)
        assert "Authorization" not in codeberg_headers()
        os.environ["CODEBERG_TOKEN"] = "test-token"
        headers = codeberg_headers()
        assert headers["Authorization"] == "token test-token"
    finally:
        for key, value in old.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value


def _recording_http(handler: Any) -> tuple[Http, list[str]]:
    calls: list[str] = []

    def opener(req: Any, timeout: int = 60) -> FakeResponse:
        url = req.full_url
        calls.append(url)
        return handler(url)

    return Http(sleep_scale=0, opener=opener), calls


def test_gitlab_full_scan_pages_past_sample_cap() -> None:
    def handler(url: str) -> FakeResponse:
        if url.startswith("https://gitlab.com/api/v4/projects?"):
            query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            page = int((query.get("page") or ["1"])[0])
            if page < 6:
                body = [
                    {
                        "id": page,
                        "path_with_namespace": f"acme/empty-{page}",
                        "default_branch": "main",
                        "visibility": "public",
                        "_headers": {"x-next-page": str(page + 1)},
                    }
                ]
            elif page == 6:
                body = [
                    {
                        "id": 60,
                        "path_with_namespace": "acme/late-skill",
                        "default_branch": "main",
                        "visibility": "public",
                    }
                ]
            else:
                body = []
            return FakeResponse(json.dumps(body).encode(), {"Content-Type": "application/json", "x-next-page": "" if page >= 6 else str(page + 1)})
        if "/repository/tree" in url:
            if "late-skill" in url or "/60/" in url:
                body = [{"type": "blob", "path": "late/SKILL.md", "id": "late"}]
            else:
                body = [{"type": "blob", "path": "README.md", "id": "none"}]
            return FakeResponse(json.dumps(body).encode())
        if "/repository/branches/" in url:
            return FakeResponse(json.dumps({"commit": {"id": "d" * 40}}).encode())
        raise AssertionError(f"unexpected URL {url}")

    http, _calls = _recording_http(handler)
    sample = discover_gitlab(http, max_hits=3, max_projects=20, tree_pages=2)
    assert sample == []
    full_http, _ = _recording_http(handler)
    seeds = discover_gitlab(
        full_http,
        max_hits=None,
        max_projects=None,
        tree_pages=None,
        full=True,
    )
    assert [seed["path"] for seed in seeds] == ["late/SKILL.md"]


def test_gitlab_full_scan_switches_to_keyset_after_offset_limit() -> None:
    def handler(url: str) -> FakeResponse:
        if "pagination=keyset" in url:
            body = [
                {
                    "id": 7,
                    "path_with_namespace": "acme/keyset-skill",
                    "default_branch": "main",
                    "visibility": "public",
                }
            ]
            return FakeResponse(json.dumps(body).encode(), {"Content-Type": "application/json"})
        if url.startswith("https://gitlab.com/api/v4/projects?"):
            raise urllib.error.HTTPError(
                url,
                400,
                "Bad Request",
                hdrs=None,
                fp=io.BytesIO(b'{"error":"maximum allowed offset exceeded"}'),
            )
        if "/repository/tree" in url:
            body = [{"type": "blob", "path": "SKILL.md", "id": "key"}]
            return FakeResponse(json.dumps(body).encode())
        if "/repository/branches/" in url:
            return FakeResponse(json.dumps({"commit": {"id": "e" * 40}}).encode())
        raise AssertionError(f"unexpected URL {url}")

    http, calls = _recording_http(handler)
    seeds = discover_gitlab(http, max_hits=None, max_projects=None, tree_pages=None, full=True)
    assert [seed["repo"] for seed in seeds] == ["acme/keyset-skill"]
    assert any("pagination=keyset" in url for url in calls)


def test_huggingface_full_scan_uses_skip() -> None:
    def handler(url: str) -> FakeResponse:
        if "api/search/full-text" in url:
            query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            skip = int((query.get("skip") or ["0"])[0])
            if skip == 0 and query.get("q") == ["SKILL.md"]:
                hits = [
                    {
                        "type": "model",
                        "repoOwner": "acme",
                        "repoName": "first",
                        "isPrivate": False,
                    }
                ]
                hits.extend(
                    {
                        "type": "model",
                        "repoOwner": "skip",
                        "repoName": f"private-{index}",
                        "isPrivate": True,
                    }
                    for index in range(49)
                )
                body = {"estimatedTotalHits": 51, "hits": hits}
            elif skip == 50 and query.get("q") == ["SKILL.md"]:
                body = {
                    "estimatedTotalHits": 51,
                    "hits": [
                        {
                            "type": "model",
                            "repoOwner": "acme",
                            "repoName": "second",
                            "isPrivate": False,
                        }
                    ],
                }
            else:
                body = {"estimatedTotalHits": 0, "hits": []}
            return FakeResponse(json.dumps(body).encode())
        if url.rstrip("/").endswith("/tree/" + ("f" * 40)) or "/tree/" in url:
            name = "first/SKILL.md" if "/first/" in url else "second/SKILL.md"
            return FakeResponse(json.dumps([{"type": "file", "path": name, "oid": "oid"}]).encode())
        if "/api/models/acme/" in url:
            return FakeResponse(json.dumps({"sha": "f" * 40, "private": False, "gated": False}).encode())
        raise AssertionError(f"unexpected URL {url}")

    sample_http, sample_calls = _recording_http(handler)
    sample = discover_huggingface(sample_http, max_hits=5, max_repos=5)
    assert [seed["repo"] for seed in sample] == ["acme/first"]
    assert all("skip=" not in url for url in sample_calls if "full-text" in url)

    full_http, full_calls = _recording_http(handler)
    seeds = discover_huggingface(
        full_http,
        max_hits=None,
        max_repos=None,
        tree_pages=None,
        full=True,
    )
    assert sorted(seed["repo"] for seed in seeds) == ["acme/first", "acme/second"]
    assert any("skip=50" in url for url in full_calls)


def test_npm_full_scan_pages_with_from() -> None:
    def handler(url: str) -> FakeResponse:
        if "/-/v1/search?" in url:
            query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            offset = int((query.get("from") or ["0"])[0])
            text = (query.get("text") or [""])[0]
            if text == "SKILL.md" and offset == 0:
                body = {"total": 1, "objects": [{"package": {"name": "late-skill"}}]}
            else:
                body = {"total": 0, "objects": []}
            return FakeResponse(json.dumps(body).encode())
        if url.startswith("https://registry.npmjs.org/late-skill"):
            body = {
                "dist-tags": {"latest": "1.0.0"},
                "versions": {
                    "1.0.0": {
                        "repository": {"url": "https://github.com/acme/late-skill"},
                    }
                },
            }
            return FakeResponse(json.dumps(body).encode())
        if url.startswith("https://api.github.com/repos/acme/late-skill/git/ref/heads/"):
            return FakeResponse(json.dumps({"object": {"sha": "a" * 40}}).encode())
        if url.startswith("https://api.github.com/repos/acme/late-skill/git/trees/"):
            body = {"tree": [{"type": "blob", "path": "SKILL.md", "sha": "bbb"}]}
            return FakeResponse(json.dumps(body).encode())
        if url.startswith("https://api.github.com/repos/acme/late-skill"):
            return FakeResponse(json.dumps({"private": False, "default_branch": "main"}).encode())
        raise AssertionError(f"unexpected URL {url}")

    http, calls = _recording_http(handler)
    seeds = discover_npm(
        http,
        max_hits=None,
        max_packages=None,
        tree_pages=None,
        full=True,
    )
    assert seeds[0]["host"] == "github"
    assert seeds[0]["repo"] == "acme/late-skill"
    assert any("from=0" in url and "size=250" in url for url in calls)
    assert any("text=skill.md" in url for url in calls)


def test_pypi_full_scan_checks_every_skill_name() -> None:
    def handler(url: str) -> FakeResponse:
        if url.startswith("https://pypi.org/simple/"):
            body = {
                "projects": [
                    {"name": "plain"},
                    {"name": "skill-one"},
                    {"name": "skill-two"},
                ]
            }
            return FakeResponse(json.dumps(body).encode())
        if "/pypi/skill-one/json" in url or "/pypi/skill-two/json" in url:
            name = "skill-one" if "skill-one" in url else "skill-two"
            body = {
                "info": {
                    "version": "1.0.0",
                    "project_urls": {"Source": f"https://github.com/acme/{name}"},
                }
            }
            return FakeResponse(json.dumps(body).encode())
        if "/git/ref/heads/" in url:
            return FakeResponse(json.dumps({"object": {"sha": "b" * 40}}).encode())
        if "/git/trees/" in url:
            return FakeResponse(json.dumps({"tree": [{"type": "blob", "path": "SKILL.md", "sha": "ccc"}]}).encode())
        if url.startswith("https://api.github.com/repos/acme/"):
            return FakeResponse(json.dumps({"private": False, "default_branch": "main"}).encode())
        raise AssertionError(f"unexpected URL {url}")

    sample_http, _ = _recording_http(handler)
    sample = discover_pypi(sample_http, max_hits=5, max_packages=1, tree_pages=2)
    assert [seed["repo"] for seed in sample] == ["acme/skill-one"]
    full_http, _ = _recording_http(handler)
    seeds = discover_pypi(full_http, max_hits=None, max_packages=None, tree_pages=None)
    assert sorted(seed["repo"] for seed in seeds) == ["acme/skill-one", "acme/skill-two"]


def test_skills_sh_full_scan_reads_later_sitemap() -> None:
    index = """<?xml version="1.0"?>
    <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <sitemap><loc>https://www.skills.sh/sitemap-skills-1.xml</loc></sitemap>
      <sitemap><loc>https://www.skills.sh/sitemap-skills-2.xml</loc></sitemap>
    </sitemapindex>
    """
    first = """<?xml version="1.0"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://www.skills.sh/acme/empty/none</loc></url>
    </urlset>
    """
    second = """<?xml version="1.0"?>
    <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
      <url><loc>https://www.skills.sh/acme/later/demo</loc></url>
    </urlset>
    """

    def handler(url: str) -> FakeResponse:
        if url == "https://www.skills.sh/sitemap.xml":
            return FakeResponse(index.encode(), {"Content-Type": "application/xml"})
        if url.endswith("sitemap-skills-1.xml"):
            return FakeResponse(first.encode(), {"Content-Type": "application/xml"})
        if url.endswith("sitemap-skills-2.xml"):
            return FakeResponse(second.encode(), {"Content-Type": "application/xml"})
        if "/git/ref/heads/" in url:
            return FakeResponse(json.dumps({"object": {"sha": "c" * 40}}).encode())
        if "/git/trees/" in url:
            tree = []
            if "/acme/later/" in url:
                tree = [{"type": "blob", "path": "demo/SKILL.md", "sha": "ddd"}]
            return FakeResponse(json.dumps({"tree": tree}).encode())
        if url.startswith("https://api.github.com/repos/acme/"):
            return FakeResponse(json.dumps({"private": False, "default_branch": "main"}).encode())
        raise AssertionError(f"unexpected URL {url}")

    sample_http, sample_calls = _recording_http(handler)
    sample = discover_skills_sh(sample_http, max_hits=1, max_repos=1)
    assert sample == []
    assert not any(url.endswith("sitemap-skills-2.xml") for url in sample_calls)
    full_http, _ = _recording_http(handler)
    seeds = discover_skills_sh(full_http, max_hits=None, max_repos=None)
    assert [seed["path"] for seed in seeds] == ["demo/SKILL.md"]


def test_checkpoint_resume_skips_processed_gitlab_repo() -> None:
    routes_calls = {"trees": 0}

    def handler(url: str) -> FakeResponse:
        if url.startswith("https://gitlab.com/api/v4/projects?"):
            body = [
                {
                    "id": 11,
                    "path_with_namespace": "acme/skills",
                    "default_branch": "main",
                    "visibility": "public",
                }
            ]
            return FakeResponse(json.dumps(body).encode())
        if "/repository/tree" in url:
            routes_calls["trees"] += 1
            body = [{"type": "blob", "path": "pkg/SKILL.md", "id": "bbb"}]
            return FakeResponse(json.dumps(body).encode())
        if "/repository/branches/" in url:
            return FakeResponse(json.dumps({"commit": {"id": "a" * 40}}).encode())
        raise AssertionError(f"unexpected URL {url}")

    with tempfile.TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "gitlab.checkpoint.json")
        first = Checkpoint(path, "gitlab")
        http, _ = _recording_http(handler)
        seeds = discover_gitlab(
            http,
            max_hits=None,
            max_projects=None,
            tree_pages=None,
            full=True,
            checkpoint=first,
        )
        assert [seed["path"] for seed in seeds] == ["pkg/SKILL.md"]
        assert first.done
        trees_after_first = routes_calls["trees"]
        second = Checkpoint(path, "gitlab")
        http2, _ = _recording_http(handler)
        again = discover_gitlab(
            http2,
            max_hits=None,
            max_projects=None,
            tree_pages=None,
            full=True,
            checkpoint=second,
        )
        assert again == seeds
        assert routes_calls["trees"] == trees_after_first


def test_codeberg_full_scan_stays_pending_when_search_blocked() -> None:
    http, calls = _codeberg_http(
        {},
        search_error=b"Search and filtering is seeing a high influx of requests for this repository",
    )
    try:
        discover_codeberg(http, max_hits=None, max_repos=None, full=True)
    except PlatformError as exc:
        assert "pending" in str(exc)
    else:
        raise AssertionError("expected blocked full Codeberg scan to stay pending")
    assert sum("/repos/search" in url for url in calls) == 1
    assert not any("/orgs" in url or "/users/search" in url for url in calls)


def test_github_truncated_tree_walks_subtrees() -> None:
    commit = "c" * 40

    def handler(url: str) -> FakeResponse:
        if url.startswith("https://api.github.com/repos/acme/big/git/ref/heads/"):
            return FakeResponse(json.dumps({"object": {"sha": commit}}).encode())
        if f"/git/trees/{commit}?recursive=1" in url:
            return FakeResponse(json.dumps({"truncated": True, "tree": []}).encode())
        if url.endswith(f"/git/trees/{commit}"):
            body = {"tree": [{"type": "tree", "path": "skills", "sha": "subtree"}]}
            return FakeResponse(json.dumps(body).encode())
        if url.endswith("/git/trees/subtree"):
            body = {"tree": [{"type": "blob", "path": "demo/SKILL.md", "sha": "skill"}]}
            return FakeResponse(json.dumps(body).encode())
        if url.startswith("https://api.github.com/repos/acme/big"):
            return FakeResponse(json.dumps({"private": False, "default_branch": "main"}).encode())
        raise AssertionError(f"unexpected URL {url}")

    http, _ = _recording_http(handler)
    found_commit, paths = github_skill_paths(http, "acme/big")
    assert found_commit == commit
    assert paths == [("skills/demo/SKILL.md", "skill")]


def test_full_cli_requires_one_platform_and_checkpoint() -> None:
    assert main(["--discover", "--full", "--out", "/tmp/platform-seeds.json"]) == 2
    assert main(
        [
            "--discover",
            "--full",
            "--platform",
            "npm",
            "--platform",
            "pypi",
            "--out",
            "/tmp/platform-seeds.json",
            "--checkpoint",
            "/tmp/platform.checkpoint.json",
        ]
    ) == 2


def test_archive_lists_skill_members_only() -> None:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in (
            ("pkg/SKILL.md", b"skill"),
            ("pkg/README.md", b"readme"),
            ("pkg/../escape/SKILL.md", b"no"),
        ):
            info = tarfile.TarInfo(name)
            raw = data
            info.size = len(raw)
            tar.addfile(info, io.BytesIO(raw))
    paths = archive_skill_paths(buf.getvalue())
    assert paths == ["pkg/SKILL.md"]


if __name__ == "__main__":
    test_skill_basename_only()
    test_parse_forge_repo()
    test_sitemap_skips_docs_and_domains()
    test_gitlab_keeps_only_skill_roots()
    test_huggingface_skips_private_and_keeps_skill()
    test_skills_sh_confirms_matching_github_path()
    test_codeberg_search_keeps_confirmed_skill()
    test_codeberg_search_block_falls_back_without_retry()
    test_codeberg_token_header_is_optional()
    test_load_seeds_rejects_non_github_host()
    test_archive_lists_skill_members_only()
    test_gitlab_full_scan_pages_past_sample_cap()
    test_gitlab_full_scan_switches_to_keyset_after_offset_limit()
    test_huggingface_full_scan_uses_skip()
    test_npm_full_scan_pages_with_from()
    test_pypi_full_scan_checks_every_skill_name()
    test_skills_sh_full_scan_reads_later_sitemap()
    test_checkpoint_resume_skips_processed_gitlab_repo()
    test_codeberg_full_scan_stays_pending_when_search_blocked()
    test_github_truncated_tree_walks_subtrees()
    test_full_cli_requires_one_platform_and_checkpoint()
    print("OK")
