#!/usr/bin/env python3
"""Offline checks for multi-platform SKILL.md discovery."""

from __future__ import annotations

import io
import json
import tarfile
from typing import Any

from pathlib import Path
import tempfile

from .batch_collect import load_seeds
from .platform_discover import (
    Http,
    archive_skill_paths,
    discover_gitlab,
    discover_huggingface,
    discover_skills_sh,
    is_skill_root,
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
    test_load_seeds_rejects_non_github_host()
    test_archive_lists_skill_members_only()
    print("OK")
