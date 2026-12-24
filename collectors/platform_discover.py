#!/usr/bin/env python3
"""Discover public SKILL.md / skill.md roots beyond GitHub code search.

Platforms:
  gitlab, codeberg, huggingface, npm, pypi, skills_sh

Modes:
  --dry-run       Print the planned official API calls (default, no network)
  --live-sample   Tiny probe; print confirmed roots; write nothing
  --discover      Write a seeds JSON (do not start this unless asked)
  --discover --full
                  Page one platform to exhaustion and checkpoint progress.
                  Do not start this unless asked.

A seed is kept only when the file basename is exactly SKILL.md or skill.md.
GitHub remains the only Option C fetch host. Seeds resolved to a public
GitHub repo are emitted with host=github so a later collect can fetch them.
Other hosts are discovery output until a host-aware fetcher exists.

Never prints tokens. Uses GH_TOKEN only for GitHub tree confirmation.
Uses CODEBERG_TOKEN, FORGEJO_TOKEN, or GITEA_TOKEN for Codeberg when set.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

USER_AGENT = "infinitic-agent-skill-safety-collector-discover"
SKILL_BASENAMES = frozenset({"SKILL.md", "skill.md"})
PLATFORMS = ("gitlab", "codeberg", "huggingface", "npm", "pypi", "skills_sh")

# Per-host pause. Codeberg robots.txt asks for crawl-delay 2.
HOST_SLEEP = {
    "gitlab.com": 1.0,
    "codeberg.org": 2.0,
    "huggingface.co": 0.4,
    "registry.npmjs.org": 0.3,
    "pypi.org": 0.4,
    "www.skills.sh": 0.5,
    "skills.sh": 0.5,
    "api.github.com": 0.4,
}

MAX_ARCHIVE_BYTES = 15_000_000
DEFAULT_TREE_PAGES = 30


def is_skill_root(path: str) -> bool:
    name = path.replace("\\", "/").rstrip("/").rsplit("/", 1)[-1]
    return name in SKILL_BASENAMES


def skill_parent(path: str) -> str:
    parts = path.replace("\\", "/").strip("/").split("/")
    if len(parts) < 2:
        return ""
    return parts[-2]


class PlatformError(RuntimeError):
    def __init__(self, platform: str, message: str) -> None:
        super().__init__(message)
        self.platform = platform


class Http:
    """Small stdlib client with per-host pacing and 403/429 backoff."""

    def __init__(
        self,
        *,
        sleep_scale: float = 1.0,
        opener: Callable[..., Any] | None = None,
    ) -> None:
        self.sleep_scale = sleep_scale
        self._opener = opener or urllib.request.urlopen
        self._last: dict[str, float] = {}

    def _pace(self, host: str) -> None:
        delay = HOST_SLEEP.get(host, 0.4) * self.sleep_scale
        prev = self._last.get(host)
        if prev is not None and delay > 0:
            wait = delay - (time.monotonic() - prev)
            if wait > 0:
                time.sleep(wait)
        self._last[host] = time.monotonic()

    def request(
        self,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        max_bytes: int | None = None,
        retries: int = 5,
    ) -> tuple[int, dict[str, str], bytes]:
        host = urlparse(url).hostname or ""
        merged = {
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        }
        if headers:
            merged.update(headers)
        last_err: Exception | None = None
        for attempt in range(1, retries + 1):
            self._pace(host)
            req = urllib.request.Request(url, headers=merged, method="GET")
            try:
                with self._opener(req, timeout=60) as resp:
                    status = getattr(resp, "status", 200)
                    raw_headers = {k.lower(): v for k, v in resp.headers.items()}
                    if max_bytes is None:
                        body = resp.read()
                    else:
                        body = resp.read(max_bytes + 1)
                        if len(body) > max_bytes:
                            raise PlatformError(host, f"response larger than {max_bytes} bytes: {url}")
                    return status, raw_headers, body
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:300]
                last_err = exc
                # Codeberg's anonymous repo search currently returns this 429
                # even when the baseline API budget is unused. Retrying the same
                # search does not clear it.
                search_blocked = (
                    host == "codeberg.org"
                    and exc.code == 429
                    and "high influx" in detail.lower()
                    and "/repos/search" in url
                )
                if search_blocked:
                    raise PlatformError(host, f"HTTP {exc.code} for {url}: {detail}") from exc
                if exc.code in (403, 429, 503) and attempt < retries:
                    retry_after = exc.headers.get("Retry-After") if exc.headers else None
                    try:
                        delay = float(retry_after) if retry_after else float(min(2**attempt, 30))
                    except ValueError:
                        delay = float(min(2**attempt, 30))
                    print(
                        f"  {host} HTTP {exc.code}; sleeping {delay:.0f}s "
                        f"(attempt {attempt}/{retries})",
                        file=sys.stderr,
                        flush=True,
                    )
                    time.sleep(delay * max(self.sleep_scale, 0.01))
                    continue
                raise PlatformError(host, f"HTTP {exc.code} for {url}: {detail}") from exc
            except urllib.error.URLError as exc:
                last_err = exc
                if attempt < retries:
                    time.sleep(float(min(2**attempt, 20)) * max(self.sleep_scale, 0.01))
                    continue
                raise PlatformError(host, f"network error for {url}: {exc}") from exc
        raise PlatformError(host, f"request failed for {url}: {last_err}")

    def json(self, url: str, *, headers: dict[str, str] | None = None) -> tuple[Any, dict[str, str]]:
        _status, resp_headers, body = self.request(url, headers=headers)
        return json.loads(body.decode("utf-8")), resp_headers

    def text(self, url: str, *, headers: dict[str, str] | None = None) -> str:
        _status, _headers, body = self.request(url, headers=headers)
        return body.decode("utf-8", errors="replace")


def _seed(
    *,
    host: str,
    repo: str,
    path: str,
    ref: str,
    html_url: str,
    query_id: str,
    sha: str = "",
    commit_sha: str = "",
    discovered_via: str = "",
) -> dict[str, str]:
    row = {
        "host": host,
        "repo": repo,
        "path": path,
        "ref": ref,
        "sha": sha,
        "html_url": html_url,
        "query_id": query_id,
    }
    if commit_sha:
        row["commit_sha"] = commit_sha
    if discovered_via:
        row["discovered_via"] = discovered_via
    return row


def _limit_reached(count: int, limit: int | None) -> bool:
    return limit is not None and count >= limit


class Checkpoint:
    """Resume state for one platform's full discovery scan."""

    def __init__(self, path: str, platform: str) -> None:
        self.path = Path(path)
        self.platform = platform
        self.processed: set[str] = set()
        self.seeds: list[dict[str, str]] = []
        self.done = False
        if self.path.exists():
            payload = json.loads(self.path.read_text(encoding="utf-8"))
            if payload.get("platform") != platform:
                raise PlatformError(platform, f"checkpoint platform mismatch: {self.path}")
            self.processed = set(payload.get("processed") or [])
            self.seeds = list(payload.get("seeds") or [])
            self.done = bool(payload.get("done"))

    def seen(self, key: str) -> bool:
        return key in self.processed

    def remember(self, key: str, seeds: list[dict[str, str]]) -> None:
        self.processed.add(key)
        if seeds:
            self.seeds = _dedupe(self.seeds + seeds)
        self.save()

    def finish(self, seeds: list[dict[str, str]]) -> None:
        self.seeds = _dedupe(seeds)
        self.done = True
        self.save()

    def save(self) -> None:
        payload = {
            "platform": self.platform,
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "done": self.done,
            "processed": sorted(self.processed),
            "seeds": _dedupe(self.seeds),
        }
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        tmp.replace(self.path)


def _dedupe(seeds: list[dict[str, str]]) -> list[dict[str, str]]:
    seen: set[tuple[str, str, str]] = set()
    out: list[dict[str, str]] = []
    for seed in seeds:
        key = (seed["host"], seed["repo"], seed["path"])
        if key in seen:
            continue
        seen.add(key)
        out.append(seed)
    return out


def parse_github_repo(url: str | None) -> str | None:
    if not url:
        return None
    text = url.strip()
    if text.startswith("git+"):
        text = text[4:]
    text = text.replace("git://", "https://").replace("ssh://git@", "https://")
    if text.startswith("git@github.com:"):
        text = "https://github.com/" + text.split(":", 1)[1]
    parsed = urlparse(text)
    host = (parsed.hostname or "").lower()
    if host not in {"github.com", "www.github.com"}:
        return None
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2:
        return None
    owner, repo = parts[0], parts[1]
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not owner or not repo:
        return None
    return f"{owner}/{repo}"


def parse_forge_repo(url: str | None) -> tuple[str, str] | None:
    """Return (host, owner/repo) for github, gitlab, or codeberg source URLs."""
    gh = parse_github_repo(url)
    if gh:
        return "github", gh
    if not url:
        return None
    text = url.strip()
    if text.startswith("git+"):
        text = text[4:]
    parsed = urlparse(text.replace("git://", "https://"))
    host = (parsed.hostname or "").lower()
    mapping = {
        "gitlab.com": "gitlab",
        "www.gitlab.com": "gitlab",
        "codeberg.org": "codeberg",
        "www.codeberg.org": "codeberg",
    }
    forge = mapping.get(host)
    if not forge:
        return None
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2:
        return None
    repo = parts[1][:-4] if parts[1].endswith(".git") else parts[1]
    return forge, f"{parts[0]}/{repo}"


def github_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": USER_AGENT,
    }
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _github_tree(http: Http, repo: str, ref: str, *, recursive: bool) -> dict[str, Any]:
    suffix = "?recursive=1" if recursive else ""
    data, _ = http.json(
        f"https://api.github.com/repos/{repo}/git/trees/{urllib.parse.quote(ref)}{suffix}",
        headers=github_headers(),
    )
    return data if isinstance(data, dict) else {}


def _github_walk_tree(
    http: Http,
    repo: str,
    tree_sha: str,
    prefix: str,
    seen: set[str],
) -> list[tuple[str, str]]:
    if not tree_sha or tree_sha in seen:
        return []
    seen.add(tree_sha)
    data = _github_tree(http, repo, tree_sha, recursive=False)
    paths: list[tuple[str, str]] = []
    for item in data.get("tree") or []:
        name = item.get("path") or ""
        path = f"{prefix}{name}"
        if item.get("type") == "blob" and is_skill_root(path):
            paths.append((path, item.get("sha") or ""))
        elif item.get("type") == "tree" and item.get("sha"):
            paths.extend(_github_walk_tree(http, repo, item["sha"], path + "/", seen))
    return paths


def github_skill_paths(http: Http, repo: str) -> tuple[str, list[tuple[str, str]]]:
    meta, _ = http.json(f"https://api.github.com/repos/{repo}", headers=github_headers())
    if meta.get("private"):
        return "", []
    branch = meta.get("default_branch") or "main"
    ref, _ = http.json(
        f"https://api.github.com/repos/{repo}/git/ref/heads/{urllib.parse.quote(branch)}",
        headers=github_headers(),
    )
    commit = ((ref.get("object") or {}).get("sha")) or ""
    tree = _github_tree(http, repo, commit or branch, recursive=True)
    if tree.get("truncated"):
        root = commit or branch
        return commit, _github_walk_tree(http, repo, root, "", set())
    paths: list[tuple[str, str]] = []
    for item in tree.get("tree") or []:
        path = item.get("path") or ""
        if item.get("type") == "blob" and is_skill_root(path):
            paths.append((path, item.get("sha") or ""))
    return commit, paths


def gitlab_skill_paths(
    http: Http,
    project_id: str | int,
    *,
    max_pages: int | None,
) -> list[tuple[str, str]]:
    paths: list[tuple[str, str]] = []
    page = 1
    while max_pages is None or page <= max_pages:
        url = (
            "https://gitlab.com/api/v4/projects/"
            f"{urllib.parse.quote(str(project_id), safe='')}/repository/tree"
            f"?recursive=true&per_page=100&page={page}"
        )
        data, headers = http.json(url)
        if not isinstance(data, list) or not data:
            break
        for item in data:
            path = item.get("path") or ""
            if item.get("type") == "blob" and is_skill_root(path):
                paths.append((path, item.get("id") or ""))
        nxt = headers.get("x-next-page") or ""
        if not nxt:
            break
        page = int(nxt)
    return paths


def gitlab_commit(http: Http, project_id: str | int, branch: str) -> str:
    url = (
        "https://gitlab.com/api/v4/projects/"
        f"{urllib.parse.quote(str(project_id), safe='')}/repository/branches/"
        f"{urllib.parse.quote(branch, safe='')}"
    )
    data, _ = http.json(url)
    return ((data.get("commit") or {}).get("id")) or ""


def codeberg_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/json",
        "User-Agent": USER_AGENT,
    }
    token = (
        os.environ.get("CODEBERG_TOKEN")
        or os.environ.get("FORGEJO_TOKEN")
        or os.environ.get("GITEA_TOKEN")
    )
    if token:
        headers["Authorization"] = f"token {token}"
    return headers


def codeberg_json(http: Http, url: str) -> tuple[Any, dict[str, str]]:
    return http.json(url, headers=codeberg_headers())


def codeberg_skill_paths(http: Http, repo: str, ref: str) -> list[tuple[str, str]]:
    owner, name = repo.split("/", 1)
    paths: list[tuple[str, str]] = []
    page = 1
    while page <= 50:
        url = (
            f"https://codeberg.org/api/v1/repos/{urllib.parse.quote(owner)}/"
            f"{urllib.parse.quote(name)}/git/trees/{urllib.parse.quote(ref)}"
            f"?recursive=true&per_page=1000&page={page}"
        )
        data, _ = codeberg_json(http, url)
        entries = data.get("tree") if isinstance(data, dict) else data
        if not entries:
            break
        for item in entries:
            path = item.get("path") or ""
            kind = item.get("type")
            if kind in (None, "blob", "file") and is_skill_root(path):
                paths.append((path, item.get("sha") or ""))
        truncated = bool(isinstance(data, dict) and data.get("truncated"))
        if not truncated and len(entries) < 1000:
            break
        page += 1
    return paths


def hf_kind_plural(kind: str) -> str:
    return {"model": "models", "dataset": "datasets", "space": "spaces"}.get(kind, "models")


def hf_skill_paths(
    http: Http,
    kind: str,
    repo_id: str,
    *,
    max_pages: int | None = 20,
) -> tuple[str, list[tuple[str, str]]]:
    plural = hf_kind_plural(kind)
    info, _ = http.json(f"https://huggingface.co/api/{plural}/{repo_id}")
    if info.get("private") or info.get("gated"):
        return "", []
    sha = info.get("sha") or "main"
    paths: list[tuple[str, str]] = []
    url = (
        f"https://huggingface.co/api/{plural}/{repo_id}/tree/"
        f"{urllib.parse.quote(str(sha))}?recursive=true"
    )
    pages = 0
    while url and (max_pages is None or pages < max_pages):
        pages += 1
        data, headers = http.json(url)
        if not isinstance(data, list):
            break
        for item in data:
            path = item.get("path") or ""
            if item.get("type") == "file" and is_skill_root(path):
                paths.append((path, item.get("oid") or ""))
        url = _next_link(headers.get("link") or "")
    return str(sha), paths


def _next_link(link_header: str) -> str:
    for part in link_header.split(","):
        if 'rel="next"' in part or "rel=next" in part:
            start = part.find("<")
            end = part.find(">")
            if start >= 0 and end > start:
                return part[start + 1 : end]
    return ""


def archive_skill_paths(blob: bytes) -> list[str]:
    paths: list[str] = []
    with tarfile.open(fileobj=io.BytesIO(blob), mode="r:*") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            name = member.name.replace("\\", "/")
            if ".." in name.split("/"):
                continue
            if is_skill_root(name):
                paths.append(name)
    return paths


def _gitlab_offset_limited(exc: PlatformError) -> bool:
    text = str(exc).lower()
    return "offset" in text and ("maximum" in text or "pagination" in text or "http 400" in text)


def _gitlab_project_page(
    http: Http,
    query: str,
    *,
    page: int,
    keyset: bool,
    cursor_url: str,
    full: bool,
) -> tuple[list[dict[str, Any]], dict[str, str], str, bool]:
    if cursor_url:
        data, headers = http.json(cursor_url)
        return (
            data if isinstance(data, list) else [],
            headers,
            _next_link(headers.get("link") or ""),
            True,
        )
    params: dict[str, str] = {
        "search": query,
        "simple": "true",
        "visibility": "public",
        "per_page": "100" if full or keyset else "20",
    }
    if keyset:
        params.update({"pagination": "keyset", "order_by": "id", "sort": "asc"})
    else:
        params.update({"page": str(page), "order_by": "last_activity_at"})
    try:
        data, headers = http.json("https://gitlab.com/api/v4/projects?" + urllib.parse.urlencode(params))
    except PlatformError as exc:
        if full and not keyset and _gitlab_offset_limited(exc):
            return _gitlab_project_page(
                http, query, page=1, keyset=True, cursor_url="", full=True
            )
        raise
    return (
        data if isinstance(data, list) else [],
        headers,
        _next_link(headers.get("link") or ""),
        keyset,
    )


def discover_gitlab(
    http: Http,
    *,
    max_hits: int | None,
    max_projects: int | None,
    tree_pages: int | None,
    full: bool = False,
    checkpoint: Checkpoint | None = None,
) -> list[dict[str, str]]:
    if checkpoint and checkpoint.done:
        return list(checkpoint.seeds)
    seeds: list[dict[str, str]] = list(checkpoint.seeds) if checkpoint else []
    seen_projects: set[str] = set()
    queries = ("SKILL.md", "skill.md", "agent skills")
    for query in queries:
        page = 1
        checked = 0
        keyset = False
        cursor_url = ""
        while not _limit_reached(len(seeds), max_hits) and not _limit_reached(checked, max_projects):
            if not keyset and max_hits is not None and page > 5:
                break
            projects, headers, next_url, used_keyset = _gitlab_project_page(
                http, query, page=page, keyset=keyset, cursor_url=cursor_url, full=full
            )
            if used_keyset:
                keyset = True
                cursor_url = next_url
            if not projects:
                break
            for project in projects:
                if _limit_reached(len(seeds), max_hits) or _limit_reached(checked, max_projects):
                    break
                path_ns = project.get("path_with_namespace") or ""
                if not path_ns or path_ns in seen_projects:
                    continue
                if project.get("visibility") not in (None, "public"):
                    continue
                seen_projects.add(path_ns)
                key = f"gitlab:{path_ns}"
                if checkpoint and checkpoint.seen(key):
                    continue
                checked += 1
                branch = project.get("default_branch") or "main"
                found_seeds: list[dict[str, str]] = []
                try:
                    found = gitlab_skill_paths(http, project.get("id") or path_ns, max_pages=tree_pages)
                    commit = gitlab_commit(http, project.get("id") or path_ns, branch) if found else ""
                except PlatformError as exc:
                    print(f"  gitlab skip {path_ns}: {exc}", file=sys.stderr)
                    if checkpoint:
                        checkpoint.remember(key, [])
                    continue
                ref = commit or branch
                for path, blob_sha in found:
                    found_seeds.append(
                        _seed(
                            host="gitlab",
                            repo=path_ns,
                            path=path,
                            ref=ref,
                            sha=blob_sha,
                            commit_sha=commit,
                            html_url=f"https://gitlab.com/{path_ns}/-/blob/{ref}/{path}",
                            query_id=f"gitlab_project_search:{query}",
                            discovered_via="gitlab",
                        )
                    )
                    if _limit_reached(len(seeds) + len(found_seeds), max_hits):
                        break
                seeds.extend(found_seeds)
                if checkpoint:
                    checkpoint.remember(key, found_seeds)
            if keyset:
                if not cursor_url:
                    break
                continue
            nxt = headers.get("x-next-page") or ""
            if not nxt:
                break
            page = int(nxt)
        if _limit_reached(len(seeds), max_hits):
            break
    seeds = _dedupe(seeds)
    if max_hits is not None:
        seeds = seeds[:max_hits]
    if checkpoint:
        checkpoint.finish(seeds)
    return seeds


def _codeberg_search_blocked(exc: PlatformError) -> bool:
    text = str(exc).lower()
    return "http 429" in text and "high influx" in text and "/repos/search" in text


def _codeberg_repo_worth_tree(repo: dict[str, Any], *, owner_matched: bool) -> bool:
    if owner_matched:
        return True
    blob = " ".join(
        [
            str(repo.get("name") or ""),
            str(repo.get("description") or ""),
            " ".join(repo.get("topics") or []),
        ]
    ).lower()
    return "skill" in blob


def _codeberg_seeds_from_repos(
    http: Http,
    repos: list[dict[str, Any]],
    *,
    max_hits: int | None,
    query_id: str,
    owner_matched: bool,
    already: set[str],
    budget: list[int],
    checkpoint: Checkpoint | None = None,
) -> list[dict[str, str]]:
    seeds: list[dict[str, str]] = []
    for repo in repos:
        if _limit_reached(len(seeds), max_hits) or budget[0] <= 0:
            break
        if repo.get("private") or repo.get("archived") or repo.get("fork"):
            continue
        if not _codeberg_repo_worth_tree(repo, owner_matched=owner_matched):
            continue
        full = repo.get("full_name") or ""
        if "/" not in full or full in already:
            continue
        key = f"codeberg:{full}"
        if checkpoint and checkpoint.seen(key):
            already.add(full)
            continue
        already.add(full)
        budget[0] -= 1
        branch = repo.get("default_branch") or "main"
        found_seeds: list[dict[str, str]] = []
        try:
            found = codeberg_skill_paths(http, full, branch)
        except PlatformError as exc:
            print(f"  codeberg skip {full}: {exc}", file=sys.stderr)
            if checkpoint:
                checkpoint.remember(key, [])
            continue
        for path, blob_sha in found:
            found_seeds.append(
                _seed(
                    host="codeberg",
                    repo=full,
                    path=path,
                    ref=branch,
                    sha=blob_sha,
                    html_url=f"https://codeberg.org/{full}/src/branch/{branch}/{path}",
                    query_id=query_id,
                    discovered_via="codeberg",
                )
            )
            if _limit_reached(len(seeds) + len(found_seeds), max_hits):
                break
        seeds.extend(found_seeds)
        if checkpoint:
            checkpoint.remember(key, found_seeds)
    return seeds


def _discover_codeberg_search(
    http: Http,
    *,
    max_hits: int | None,
    max_repos: int | None,
    checkpoint: Checkpoint | None = None,
) -> list[dict[str, str]]:
    if checkpoint and checkpoint.done:
        return list(checkpoint.seeds)
    seeds: list[dict[str, str]] = list(checkpoint.seeds) if checkpoint else []
    already: set[str] = set()
    budget = [max_repos if max_repos is not None else 10**9]
    page = 1
    page_cap = None if max_hits is None else 10
    page_size = 50 if max_repos is None else min(50, max_repos)
    while not _limit_reached(len(seeds), max_hits) and budget[0] > 0 and (page_cap is None or page <= page_cap):
        params = urllib.parse.urlencode(
            {"q": "SKILL.md", "limit": str(page_size), "page": str(page)}
        )
        data, _ = codeberg_json(http, f"https://codeberg.org/api/v1/repos/search?{params}")
        repos = data.get("data") if isinstance(data, dict) else data
        if not repos:
            break
        remaining = None if max_hits is None else max_hits - len(seeds)
        seeds.extend(
            _codeberg_seeds_from_repos(
                http,
                repos,
                max_hits=remaining,
                query_id="codeberg_repo_search:SKILL.md",
                owner_matched=True,
                already=already,
                budget=budget,
                checkpoint=checkpoint,
            )
        )
        if len(repos) < page_size:
            break
        page += 1
    seeds = _dedupe(seeds)
    if max_hits is not None:
        seeds = seeds[:max_hits]
    if checkpoint:
        checkpoint.finish(seeds)
    return seeds


def _codeberg_owner_repos(http: Http, owner: str, *, org: bool) -> list[dict[str, Any]]:
    kinds = ("orgs", "users") if org else ("users", "orgs")
    last_error: PlatformError | None = None
    for kind in kinds:
        repos: list[dict[str, Any]] = []
        page = 1
        try:
            while page <= 3:
                params = urllib.parse.urlencode({"limit": "50", "page": str(page)})
                data, _ = codeberg_json(
                    http,
                    f"https://codeberg.org/api/v1/{kind}/{urllib.parse.quote(owner)}/repos?{params}",
                )
                if not isinstance(data, list) or not data:
                    break
                repos.extend(data)
                if len(data) < 50:
                    break
                page += 1
            return repos
        except PlatformError as exc:
            last_error = exc
            if "HTTP 404" not in str(exc):
                raise
    if last_error:
        raise last_error
    return []


def _discover_codeberg_fallback(
    http: Http,
    *,
    max_hits: int,
    max_repos: int,
    owner_limit: int,
) -> list[dict[str, str]]:
    """Find Codeberg skill repos without /repos/search.

    Anonymous repo search can return HTTP 429 while owner, repo, and tree
    endpoints still work. This walk lists a bounded set of public orgs and
    users, then confirms SKILL.md in the repository tree. It is not a full
    Codeberg scan: repo search is the only practical complete index.
    """
    seeds: list[dict[str, str]] = []
    already: set[str] = set()
    tree_budget = [max(max_repos, max_hits)]
    owners_left = [max(1, owner_limit)]

    def consider(repos: list[dict[str, Any]], *, query_id: str, owner_matched: bool) -> None:
        seeds.extend(
            _codeberg_seeds_from_repos(
                http,
                repos,
                max_hits=max_hits - len(seeds),
                query_id=query_id,
                owner_matched=owner_matched,
                already=already,
                budget=tree_budget,
            )
        )

    page = 1
    while len(seeds) < max_hits and tree_budget[0] > 0 and owners_left[0] > 0 and page <= 8:
        params = urllib.parse.urlencode({"limit": "50", "page": str(page)})
        orgs, _ = codeberg_json(http, f"https://codeberg.org/api/v1/orgs?{params}")
        if not isinstance(orgs, list) or not orgs:
            break
        for org in orgs:
            if len(seeds) >= max_hits or tree_budget[0] <= 0 or owners_left[0] <= 0:
                break
            name = org.get("username") or org.get("name") or ""
            if not name:
                continue
            owners_left[0] -= 1
            try:
                repos = _codeberg_owner_repos(http, name, org=True)
            except PlatformError as exc:
                print(f"  codeberg skip org {name}: {exc}", file=sys.stderr)
                continue
            consider(repos, query_id="codeberg_org_walk", owner_matched=False)
        if len(orgs) < 50:
            break
        page += 1

    # users/search requires a query. Single letters page public users without
    # using the blocked /repos/search endpoint. Only the login is kept.
    for letter in "abcdefghijklmnopqrstuvwxyz":
        if len(seeds) >= max_hits or tree_budget[0] <= 0 or owners_left[0] <= 0:
            break
        page = 1
        while len(seeds) < max_hits and tree_budget[0] > 0 and owners_left[0] > 0 and page <= 4:
            params = urllib.parse.urlencode({"q": letter, "limit": "50", "page": str(page)})
            data, _ = codeberg_json(http, f"https://codeberg.org/api/v1/users/search?{params}")
            owners = data.get("data") if isinstance(data, dict) else []
            if not owners:
                break
            for owner_row in owners:
                if len(seeds) >= max_hits or tree_budget[0] <= 0 or owners_left[0] <= 0:
                    break
                login = owner_row.get("login") or ""
                if not login:
                    continue
                owners_left[0] -= 1
                try:
                    repos = _codeberg_owner_repos(http, login, org=False)
                except PlatformError as exc:
                    print(f"  codeberg skip owner {login}: {exc}", file=sys.stderr)
                    continue
                consider(repos, query_id=f"codeberg_user_walk:{letter}", owner_matched=False)
            if len(owners) < 50:
                break
            page += 1
    return _dedupe(seeds)[:max_hits]


def discover_codeberg(
    http: Http,
    *,
    max_hits: int | None,
    max_repos: int | None,
    owner_limit: int | None = None,
    full: bool = False,
    checkpoint: Checkpoint | None = None,
) -> list[dict[str, str]]:
    try:
        return _discover_codeberg_search(
            http,
            max_hits=max_hits,
            max_repos=max_repos,
            checkpoint=checkpoint,
        )
    except PlatformError as exc:
        if not _codeberg_search_blocked(exc):
            raise
        if full:
            raise PlatformError(
                "codeberg",
                "repo search is blocked; full Codeberg scan stays pending until search returns 200",
            ) from exc
        print(
            "  codeberg repo search is blocked for anonymous clients; "
            "falling back to a bounded owner and repository listing",
            file=sys.stderr,
            flush=True,
        )
        sample_hits = max_hits if max_hits is not None else 1
        sample_repos = max_repos if max_repos is not None else 6
        return _discover_codeberg_fallback(
            http,
            max_hits=sample_hits,
            max_repos=sample_repos,
            owner_limit=owner_limit if owner_limit is not None else max(8, sample_repos),
        )


def discover_huggingface(
    http: Http,
    *,
    max_hits: int | None,
    max_repos: int | None,
    tree_pages: int | None = 20,
    full: bool = False,
    checkpoint: Checkpoint | None = None,
) -> list[dict[str, str]]:
    if checkpoint and checkpoint.done:
        return list(checkpoint.seeds)
    seeds: list[dict[str, str]] = list(checkpoint.seeds) if checkpoint else []
    checked = 0
    seen: set[str] = set()
    for query in ("SKILL.md", "skill.md"):
        skip = 0
        limit = 50 if full or max_repos is None else min(max(max_repos, 5), 50)
        while not _limit_reached(len(seeds), max_hits) and not _limit_reached(checked, max_repos):
            params = {"q": query, "limit": str(limit)}
            if full:
                params["skip"] = str(skip)
            data, _ = http.json(
                "https://huggingface.co/api/search/full-text?" + urllib.parse.urlencode(params)
            )
            hits = data.get("hits") or []
            if not hits:
                break
            for hit in hits:
                if _limit_reached(len(seeds), max_hits) or _limit_reached(checked, max_repos):
                    break
                if hit.get("isPrivate"):
                    continue
                kind = hit.get("type") or "model"
                owner = hit.get("repoOwner") or ""
                name = hit.get("repoName") or ""
                if not owner or not name:
                    continue
                repo_id = f"{owner}/{name}"
                seen_key = f"{kind}:{repo_id}"
                if seen_key in seen:
                    continue
                seen.add(seen_key)
                key = f"huggingface:{seen_key}"
                if checkpoint and checkpoint.seen(key):
                    continue
                checked += 1
                found_seeds: list[dict[str, str]] = []
                try:
                    sha, found = hf_skill_paths(http, kind, repo_id, max_pages=tree_pages)
                except PlatformError as exc:
                    print(f"  huggingface skip {repo_id}: {exc}", file=sys.stderr)
                    if checkpoint:
                        checkpoint.remember(key, [])
                    continue
                prefix = {"dataset": "datasets/", "space": "spaces/"}.get(kind, "")
                for path, oid in found:
                    found_seeds.append(
                        _seed(
                            host="huggingface",
                            repo=repo_id,
                            path=path,
                            ref=sha or "main",
                            sha=oid,
                            commit_sha=sha,
                            html_url=f"https://huggingface.co/{prefix}{repo_id}/blob/{sha or 'main'}/{path}",
                            query_id=f"hf_full_text:{query}",
                            discovered_via="huggingface",
                        )
                    )
                    if _limit_reached(len(seeds) + len(found_seeds), max_hits):
                        break
                seeds.extend(found_seeds)
                if checkpoint:
                    checkpoint.remember(key, found_seeds)
            if not full:
                break
            skip += len(hits)
            estimate = data.get("estimatedTotalHits", data.get("nbHits"))
            if estimate is not None and skip >= int(estimate):
                break
            if len(hits) < limit:
                break
        if _limit_reached(len(seeds), max_hits):
            break
    seeds = _dedupe(seeds)
    if max_hits is not None:
        seeds = seeds[:max_hits]
    if checkpoint:
        checkpoint.finish(seeds)
    return seeds


def _confirm_forge_skills(
    http: Http,
    forge: str,
    repo: str,
    *,
    discovered_via: str,
    query_id: str,
    tree_pages: int | None,
) -> list[dict[str, str]]:
    seeds: list[dict[str, str]] = []
    if forge == "github":
        commit, found = github_skill_paths(http, repo)
        ref = commit or "main"
        for path, blob_sha in found:
            seeds.append(
                _seed(
                    host="github",
                    repo=repo,
                    path=path,
                    ref=ref,
                    sha=blob_sha,
                    commit_sha=commit,
                    html_url=f"https://github.com/{repo}/blob/{ref}/{path}",
                    query_id=query_id,
                    discovered_via=discovered_via,
                )
            )
        return seeds
    if forge == "gitlab":
        found = gitlab_skill_paths(http, repo, max_pages=tree_pages)
        commit = ""
        try:
            meta, _ = http.json(
                "https://gitlab.com/api/v4/projects/" + urllib.parse.quote(repo, safe="")
            )
            branch = meta.get("default_branch") or "main"
            commit = gitlab_commit(http, repo, branch) if found else ""
        except PlatformError:
            branch = "main"
        ref = commit or branch
        for path, blob_sha in found:
            seeds.append(
                _seed(
                    host="gitlab",
                    repo=repo,
                    path=path,
                    ref=ref,
                    sha=blob_sha,
                    commit_sha=commit,
                    html_url=f"https://gitlab.com/{repo}/-/blob/{ref}/{path}",
                    query_id=query_id,
                    discovered_via=discovered_via,
                )
            )
        return seeds
    if forge == "codeberg":
        meta, _ = codeberg_json(http, f"https://codeberg.org/api/v1/repos/{repo}")
        if meta.get("private"):
            return []
        branch = meta.get("default_branch") or "main"
        found = codeberg_skill_paths(http, repo, branch)
        for path, blob_sha in found:
            seeds.append(
                _seed(
                    host="codeberg",
                    repo=repo,
                    path=path,
                    ref=branch,
                    sha=blob_sha,
                    html_url=f"https://codeberg.org/{repo}/src/branch/{branch}/{path}",
                    query_id=query_id,
                    discovered_via=discovered_via,
                )
            )
        return seeds
    return []


def _source_urls_from_npm(packument: dict[str, Any]) -> list[str]:
    urls: list[str] = []
    latest = (packument.get("dist-tags") or {}).get("latest")
    version = (packument.get("versions") or {}).get(latest) or {}
    repo = version.get("repository") or packument.get("repository")
    if isinstance(repo, str):
        urls.append(repo)
    elif isinstance(repo, dict) and repo.get("url"):
        urls.append(str(repo["url"]))
    home = version.get("homepage") or packument.get("homepage")
    if isinstance(home, str):
        urls.append(home)
    return urls


def _npm_package_seeds(
    http: Http,
    name: str,
    *,
    query_id: str,
    tree_pages: int | None,
    max_hits: int | None,
    already: int,
) -> list[dict[str, str]]:
    seeds: list[dict[str, str]] = []
    packument, _ = http.json("https://registry.npmjs.org/" + urllib.parse.quote(name, safe="@/"))
    for url in _source_urls_from_npm(packument):
        parsed = parse_forge_repo(url)
        if not parsed:
            continue
        forge, repo = parsed
        try:
            found = _confirm_forge_skills(
                http,
                forge,
                repo,
                discovered_via=f"npm:{name}",
                query_id=query_id,
                tree_pages=tree_pages,
            )
        except PlatformError as exc:
            print(f"  npm source skip {name} -> {repo}: {exc}", file=sys.stderr)
            continue
        if found:
            return found
    latest = (packument.get("dist-tags") or {}).get("latest") or ""
    version = (packument.get("versions") or {}).get(latest) or {}
    tarball = ((version.get("dist") or {}).get("tarball")) or ""
    if not tarball:
        return []
    _status, _headers, blob = http.request(
        tarball,
        headers={"Accept": "application/octet-stream"},
        max_bytes=MAX_ARCHIVE_BYTES,
    )
    for path in archive_skill_paths(blob):
        seeds.append(
            _seed(
                host="npm",
                repo=name,
                path=path,
                ref=latest,
                html_url=f"https://www.npmjs.com/package/{name}/v/{latest}",
                query_id=query_id,
                discovered_via="npm",
            )
        )
        if _limit_reached(already + len(seeds), max_hits):
            break
    return seeds


def discover_npm(
    http: Http,
    *,
    max_hits: int | None,
    max_packages: int | None,
    tree_pages: int | None,
    full: bool = False,
    checkpoint: Checkpoint | None = None,
) -> list[dict[str, str]]:
    if checkpoint and checkpoint.done:
        return list(checkpoint.seeds)
    seeds: list[dict[str, str]] = list(checkpoint.seeds) if checkpoint else []
    checked = 0
    seen: set[str] = set()
    queries = ("SKILL.md", "skill.md") if full else ("SKILL.md",)
    size = 250 if full or max_packages is None else min(max_packages, 20)
    for query in queries:
        offset = 0
        query_id = f"npm_search:{query}"
        while not _limit_reached(len(seeds), max_hits) and not _limit_reached(checked, max_packages):
            params = {"text": query, "size": str(size)}
            if full:
                params["from"] = str(offset)
            try:
                data, _ = http.json(
                    "https://registry.npmjs.org/-/v1/search?" + urllib.parse.urlencode(params)
                )
            except PlatformError as exc:
                if full and offset > 0:
                    print(f"  npm search stopped at from={offset}: {exc}", file=sys.stderr)
                    break
                raise
            objects = data.get("objects") or []
            if not objects:
                break
            for obj in objects:
                if _limit_reached(len(seeds), max_hits) or _limit_reached(checked, max_packages):
                    break
                name = ((obj.get("package") or {}).get("name")) or ""
                if not name or name in seen:
                    continue
                seen.add(name)
                key = f"npm:{name}"
                if checkpoint and checkpoint.seen(key):
                    continue
                checked += 1
                try:
                    found = _npm_package_seeds(
                        http,
                        name,
                        query_id=query_id,
                        tree_pages=tree_pages,
                        max_hits=max_hits,
                        already=len(seeds),
                    )
                except (PlatformError, tarfile.TarError) as exc:
                    print(f"  npm skip {name}: {exc}", file=sys.stderr)
                    if checkpoint:
                        checkpoint.remember(key, [])
                    continue
                seeds.extend(found)
                if checkpoint:
                    checkpoint.remember(key, found)
            if not full:
                break
            offset += len(objects)
            total = data.get("total")
            if total is not None and offset >= int(total):
                break
            if len(objects) < size:
                break
        if _limit_reached(len(seeds), max_hits):
            break
    seeds = _dedupe(seeds)
    if max_hits is not None:
        seeds = seeds[:max_hits]
    if checkpoint:
        checkpoint.finish(seeds)
    return seeds


def _pypi_source_urls(project: dict[str, Any]) -> list[str]:
    info = project.get("info") or {}
    urls: list[str] = []
    project_urls = info.get("project_urls") or {}
    if isinstance(project_urls, dict):
        for key in ("Source", "Source Code", "Repository", "Code", "Homepage", "Home"):
            value = project_urls.get(key)
            if isinstance(value, str):
                urls.append(value)
        for value in project_urls.values():
            if isinstance(value, str):
                urls.append(value)
    home = info.get("home_page")
    if isinstance(home, str):
        urls.append(home)
    return urls


def _pypi_package_seeds(
    http: Http,
    name: str,
    *,
    tree_pages: int | None,
    max_hits: int | None,
    already: int,
) -> list[dict[str, str]]:
    project, _ = http.json(f"https://pypi.org/pypi/{urllib.parse.quote(name)}/json")
    for url in _pypi_source_urls(project):
        parsed = parse_forge_repo(url)
        if not parsed:
            continue
        forge, repo = parsed
        try:
            found = _confirm_forge_skills(
                http,
                forge,
                repo,
                discovered_via=f"pypi:{name}",
                query_id="pypi_simple_name:skill",
                tree_pages=tree_pages,
            )
        except PlatformError as exc:
            print(f"  pypi source skip {name} -> {repo}: {exc}", file=sys.stderr)
            continue
        if found:
            return found
    version = (project.get("info") or {}).get("version") or ""
    files = (project.get("releases") or {}).get(version) or project.get("urls") or []
    chosen = None
    for item in files:
        if item.get("packagetype") == "sdist" and item.get("url"):
            chosen = item
            break
    if chosen is None:
        for item in files:
            if item.get("url") and str(item.get("filename") or "").endswith((".tar.gz", ".zip")):
                chosen = item
                break
    if not chosen:
        return []
    size = int(chosen.get("size") or 0)
    if size > MAX_ARCHIVE_BYTES:
        return []
    _status, _headers, blob = http.request(
        chosen["url"],
        headers={"Accept": "application/octet-stream"},
        max_bytes=MAX_ARCHIVE_BYTES,
    )
    seeds: list[dict[str, str]] = []
    for path in archive_skill_paths(blob):
        seeds.append(
            _seed(
                host="pypi",
                repo=name,
                path=path,
                ref=version,
                html_url=f"https://pypi.org/project/{name}/",
                query_id="pypi_simple_name:skill",
                discovered_via="pypi",
            )
        )
        if _limit_reached(already + len(seeds), max_hits):
            break
    return seeds


def discover_pypi(
    http: Http,
    *,
    max_hits: int | None,
    max_packages: int | None,
    tree_pages: int | None,
    checkpoint: Checkpoint | None = None,
) -> list[dict[str, str]]:
    if checkpoint and checkpoint.done:
        return list(checkpoint.seeds)
    seeds: list[dict[str, str]] = list(checkpoint.seeds) if checkpoint else []
    index, _ = http.json(
        "https://pypi.org/simple/",
        headers={"Accept": "application/vnd.pypi.simple.v1+json"},
    )
    names = []
    for project in index.get("projects") or []:
        name = project.get("name") or ""
        if "skill" in name.lower():
            names.append(name)
        if _limit_reached(len(names), max_packages):
            break
    for name in names:
        if _limit_reached(len(seeds), max_hits):
            break
        key = f"pypi:{name}"
        if checkpoint and checkpoint.seen(key):
            continue
        try:
            found = _pypi_package_seeds(
                http,
                name,
                tree_pages=tree_pages,
                max_hits=max_hits,
                already=len(seeds),
            )
        except (PlatformError, tarfile.TarError) as exc:
            print(f"  pypi skip {name}: {exc}", file=sys.stderr)
            if checkpoint:
                checkpoint.remember(key, [])
            continue
        seeds.extend(found)
        if checkpoint:
            checkpoint.remember(key, found)
    seeds = _dedupe(seeds)
    if max_hits is not None:
        seeds = seeds[:max_hits]
    if checkpoint:
        checkpoint.finish(seeds)
    return seeds


def parse_skills_sh_sitemap(xml_text: str) -> list[tuple[str, str, str]]:
    """Return (owner, repo, slug) for GitHub-style sitemap URLs."""
    root = ET.fromstring(xml_text)
    ns = ""
    if root.tag.startswith("{"):
        ns = root.tag.split("}", 1)[0] + "}"
    rows: list[tuple[str, str, str]] = []
    for loc in root.findall(f".//{ns}loc"):
        url = (loc.text or "").strip()
        parsed = urlparse(url)
        if parsed.hostname not in {"skills.sh", "www.skills.sh"}:
            continue
        parts = [p for p in parsed.path.split("/") if p]
        if len(parts) != 3:
            continue
        owner, repo, slug = parts
        if "." in owner or owner in {"docs", "search", "api"}:
            continue
        rows.append((owner, repo, slug))
    return rows


def discover_skills_sh(
    http: Http,
    *,
    max_hits: int | None,
    max_repos: int | None,
    checkpoint: Checkpoint | None = None,
) -> list[dict[str, str]]:
    if checkpoint and checkpoint.done:
        return list(checkpoint.seeds)
    index = http.text(
        "https://www.skills.sh/sitemap.xml",
        headers={"Accept": "application/xml"},
    )
    root = ET.fromstring(index)
    ns = root.tag.split("}", 1)[0] + "}" if root.tag.startswith("{") else ""
    sitemap_urls = []
    for loc in root.findall(f".//{ns}loc"):
        url = (loc.text or "").strip()
        if "sitemap-skills-" in url:
            sitemap_urls.append(url)
    candidates: list[tuple[str, str, str]] = []
    for sitemap_url in sitemap_urls:
        xml_text = http.text(sitemap_url, headers={"Accept": "application/xml"})
        candidates.extend(parse_skills_sh_sitemap(xml_text))
        if (
            max_repos is not None
            and max_hits is not None
            and len({(o, r) for o, r, _s in candidates}) >= max_repos
            and len(candidates) >= max_hits
        ):
            break
    seeds: list[dict[str, str]] = list(checkpoint.seeds) if checkpoint else []
    trees: dict[str, tuple[str, list[tuple[str, str]]]] = {}
    checked_repos = 0
    for owner, repo, slug in candidates:
        if _limit_reached(len(seeds), max_hits):
            break
        full = f"{owner}/{repo}"
        key = f"skills_sh:{full}/{slug}"
        if checkpoint and checkpoint.seen(key):
            continue
        found_seeds: list[dict[str, str]] = []
        if full not in trees:
            if _limit_reached(checked_repos, max_repos):
                continue
            checked_repos += 1
            try:
                trees[full] = github_skill_paths(http, full)
            except PlatformError as exc:
                print(f"  skills.sh skip {full}: {exc}", file=sys.stderr)
                trees[full] = ("", [])
                if checkpoint:
                    checkpoint.remember(key, [])
                continue
        commit, found = trees[full]
        match = None
        for path, blob_sha in found:
            if skill_parent(path) == slug or (path in SKILL_BASENAMES and slug == repo):
                match = (path, blob_sha)
                break
        if match:
            path, blob_sha = match
            ref = commit or "main"
            found_seeds.append(
                _seed(
                    host="github",
                    repo=full,
                    path=path,
                    ref=ref,
                    sha=blob_sha,
                    commit_sha=commit,
                    html_url=f"https://github.com/{full}/blob/{ref}/{path}",
                    query_id="skills_sh_sitemap",
                    discovered_via=f"skills.sh:{slug}",
                )
            )
        seeds.extend(found_seeds)
        if checkpoint:
            checkpoint.remember(key, found_seeds)
    seeds = _dedupe(seeds)
    if max_hits is not None:
        seeds = seeds[:max_hits]
    if checkpoint:
        checkpoint.finish(seeds)
    return seeds


DISCOVERERS = {
    "gitlab": discover_gitlab,
    "codeberg": discover_codeberg,
    "huggingface": discover_huggingface,
    "npm": discover_npm,
    "pypi": discover_pypi,
    "skills_sh": discover_skills_sh,
}


def planned_steps() -> list[str]:
    return [
        "gitlab: public project search, then repository tree; keep SKILL.md / skill.md only. GitLab.com blob search is not used. A full scan pages past the sample cap and switches to keyset pagination if the offset limit is hit.",
        "codeberg: public repo search when it responds; if anonymous search returns the influx 429, use a bounded owner and repository listing. Confirm SKILL.md in the git tree. Honor crawl-delay 2s. CODEBERG_TOKEN, FORGEJO_TOKEN, or GITEA_TOKEN is sent when set. A full scan pages repo search only and stays pending while search is blocked.",
        "huggingface: Hub full-text search, then repo tree; skip private and gated repos. A full scan pages with limit and skip.",
        "npm: registry search, then source-repo tree or package tarball listing. A full scan pages SKILL.md and skill.md with size=250.",
        "pypi: Simple API name filter for 'skill', then JSON metadata, then source-repo tree or sdist listing. HTML search is not used. A full scan checks every name that contains skill.",
        "skills_sh: public sitemap only (robots disallow /api and /search), then confirm the matching SKILL.md on GitHub. A full scan reads every skill sitemap and caches GitHub trees.",
    ]


def print_plan() -> None:
    print("Planned multi-platform discovery (no network):\n")
    for line in planned_steps():
        print(f"- {line}")
    print()
    print("Seeds are kept only when the basename is SKILL.md or skill.md.")
    print("Option C fetch is still GitHub-only. Non-GitHub seeds are discovery output.")
    print("A full --discover --full run is not started from setup.")
    print("Full scan command, when asked: --discover --full --platform NAME --out PATH --checkpoint PATH")
    token = bool(os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN"))
    print(f"GH_TOKEN present: {'yes' if token else 'no'}")
    codeberg_token = bool(
        os.environ.get("CODEBERG_TOKEN")
        or os.environ.get("FORGEJO_TOKEN")
        or os.environ.get("GITEA_TOKEN")
    )
    print(f"CODEBERG_TOKEN present: {'yes' if codeberg_token else 'no'}")


def run_platforms(
    http: Http,
    platforms: list[str],
    *,
    max_hits: int,
    tree_pages: int,
    full: bool = False,
    checkpoint: Checkpoint | None = None,
) -> tuple[list[dict[str, str]], dict[str, str]]:
    seeds: list[dict[str, str]] = []
    status: dict[str, str] = {}
    hit_cap = None if full else max_hits
    page_cap = None if full else tree_pages
    for platform in platforms:
        print(f"== {platform}", flush=True)
        try:
            if platform == "gitlab":
                found = discover_gitlab(
                    http,
                    max_hits=hit_cap,
                    max_projects=None if full else max(8, max_hits * 6),
                    tree_pages=page_cap,
                    full=full,
                    checkpoint=checkpoint,
                )
            elif platform == "codeberg":
                found = discover_codeberg(
                    http,
                    max_hits=hit_cap,
                    max_repos=None if full else max(6, max_hits * 4),
                    owner_limit=None if full else max(8, max_hits * 6),
                    full=full,
                    checkpoint=checkpoint,
                )
            elif platform == "huggingface":
                found = discover_huggingface(
                    http,
                    max_hits=hit_cap,
                    max_repos=None if full else max(8, max_hits * 5),
                    tree_pages=page_cap if full else 20,
                    full=full,
                    checkpoint=checkpoint,
                )
            elif platform == "npm":
                found = discover_npm(
                    http,
                    max_hits=hit_cap,
                    max_packages=None if full else max(4, max_hits * 3),
                    tree_pages=page_cap,
                    full=full,
                    checkpoint=checkpoint,
                )
            elif platform == "pypi":
                found = discover_pypi(
                    http,
                    max_hits=hit_cap,
                    max_packages=None if full else max(6, max_hits * 4),
                    tree_pages=page_cap,
                    checkpoint=checkpoint,
                )
            elif platform == "skills_sh":
                found = discover_skills_sh(
                    http,
                    max_hits=hit_cap,
                    max_repos=None if full else max(4, max_hits * 3),
                    checkpoint=checkpoint,
                )
            else:
                raise PlatformError(platform, f"unknown platform {platform}")
        except PlatformError as exc:
            status[platform] = f"error: {exc}"
            print(f"  {status[platform]}", file=sys.stderr)
            continue
        status[platform] = f"ok: {len(found)} seed(s)"
        print(f"  {status[platform]}")
        if not full:
            for seed in found:
                print(f"  - {seed['host']} {seed['repo']}:{seed['path']}")
        seeds.extend(found)
    return _dedupe(seeds), status


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Print planned calls (default)")
    mode.add_argument("--live-sample", action="store_true", help="Tiny live probe; stdout only")
    mode.add_argument("--discover", action="store_true", help="Write seeds JSON")
    parser.add_argument(
        "--platform",
        action="append",
        choices=PLATFORMS,
        help="Platform to query. Repeatable. Default: all setup platforms.",
    )
    parser.add_argument("--max-hits", type=int, default=3, help="Confirmed seeds per platform for live sample / discover cap")
    parser.add_argument("--max-results", type=int, default=50, help="Discover cap per platform")
    parser.add_argument("--tree-pages", type=int, default=DEFAULT_TREE_PAGES)
    parser.add_argument("--out", type=str, default="", help="Seeds JSON path for --discover")
    parser.add_argument(
        "--full",
        action="store_true",
        help="Page one platform to exhaustion. Requires --discover, one --platform, --out, and --checkpoint.",
    )
    parser.add_argument("--checkpoint", type=str, default="", help="Resume file for --discover --full")
    parser.add_argument("--sleep-scale", type=float, default=1.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    platforms = args.platform or list(PLATFORMS)
    if args.full and not args.discover:
        print("error: --full requires --discover", file=sys.stderr)
        return 2
    if args.discover:
        if not args.out:
            print("error: --discover requires --out", file=sys.stderr)
            return 2
        checkpoint = None
        if args.full:
            if not args.platform or len(platforms) != 1:
                print("error: --full requires exactly one --platform", file=sys.stderr)
                return 2
            if not args.checkpoint:
                print("error: --full requires --checkpoint", file=sys.stderr)
                return 2
            try:
                checkpoint = Checkpoint(args.checkpoint, platforms[0])
            except PlatformError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 2
        http = Http(sleep_scale=args.sleep_scale)
        seeds, status = run_platforms(
            http,
            platforms,
            max_hits=max(1, args.max_results),
            tree_pages=args.tree_pages,
            full=args.full,
            checkpoint=checkpoint,
        )
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "platforms": platforms,
            "status": status,
            "seeds": seeds,
        }
        out = args.out
        with open(out, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
            fh.write("\n")
        print(f"wrote {len(seeds)} seed(s) to {out}")
        return 0 if any(v.startswith("ok:") for v in status.values()) else 1

    if args.live_sample:
        http = Http(sleep_scale=args.sleep_scale)
        print("Live sample: confirmed SKILL.md roots only; writing corpus: no\n")
        _seeds, status = run_platforms(
            http,
            platforms,
            max_hits=max(1, min(args.max_hits, 5)),
            tree_pages=min(args.tree_pages, 8),
        )
        print("\nStatus:")
        for platform in platforms:
            print(f"- {platform}: {status.get(platform, 'not run')}")
        return 0 if any(v.startswith("ok:") for v in status.values()) else 1

    print_plan()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
