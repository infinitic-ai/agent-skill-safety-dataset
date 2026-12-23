#!/usr/bin/env python3
"""Discover public SKILL.md / skill.md roots beyond GitHub code search.

Platforms:
  gitlab, codeberg, huggingface, npm, pypi, skills_sh

Modes:
  --dry-run       Print the planned official API calls (default, no network)
  --live-sample   Tiny probe; print confirmed roots; write nothing
  --discover      Write a seeds JSON (do not start this unless asked)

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


def github_skill_paths(http: Http, repo: str) -> tuple[str, list[tuple[str, str]]]:
    meta, _ = http.json(f"https://api.github.com/repos/{repo}", headers=github_headers())
    if meta.get("private"):
        return "", []
    branch = meta.get("default_branch") or "main"
    tree, _ = http.json(
        f"https://api.github.com/repos/{repo}/git/trees/{urllib.parse.quote(branch)}?recursive=1",
        headers=github_headers(),
    )
    commit = ""
    ref, _ = http.json(
        f"https://api.github.com/repos/{repo}/git/ref/heads/{urllib.parse.quote(branch)}",
        headers=github_headers(),
    )
    commit = ((ref.get("object") or {}).get("sha")) or ""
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
    max_pages: int,
) -> list[tuple[str, str]]:
    paths: list[tuple[str, str]] = []
    page = 1
    while page <= max_pages:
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
    url = (
        f"https://codeberg.org/api/v1/repos/{urllib.parse.quote(owner)}/"
        f"{urllib.parse.quote(name)}/git/trees/{urllib.parse.quote(ref)}"
        "?recursive=true&per_page=1000"
    )
    data, _ = codeberg_json(http, url)
    entries = data.get("tree") if isinstance(data, dict) else data
    paths: list[tuple[str, str]] = []
    for item in entries or []:
        path = item.get("path") or ""
        kind = item.get("type")
        if kind in (None, "blob", "file") and is_skill_root(path):
            paths.append((path, item.get("sha") or ""))
    return paths


def hf_kind_plural(kind: str) -> str:
    return {"model": "models", "dataset": "datasets", "space": "spaces"}.get(kind, "models")


def hf_skill_paths(http: Http, kind: str, repo_id: str) -> tuple[str, list[tuple[str, str]]]:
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
    while url and pages < 20:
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


def discover_gitlab(http: Http, *, max_hits: int, max_projects: int, tree_pages: int) -> list[dict[str, str]]:
    seeds: list[dict[str, str]] = []
    seen_projects: set[str] = set()
    queries = ("SKILL.md", "skill.md", "agent skills")
    for query in queries:
        page = 1
        checked = 0
        while len(seeds) < max_hits and checked < max_projects and page <= 5:
            params = urllib.parse.urlencode(
                {
                    "search": query,
                    "simple": "true",
                    "visibility": "public",
                    "per_page": "20",
                    "page": str(page),
                    "order_by": "last_activity_at",
                }
            )
            data, headers = http.json(f"https://gitlab.com/api/v4/projects?{params}")
            if not isinstance(data, list) or not data:
                break
            for project in data:
                if len(seeds) >= max_hits or checked >= max_projects:
                    break
                path_ns = project.get("path_with_namespace") or ""
                if not path_ns or path_ns in seen_projects:
                    continue
                if project.get("visibility") not in (None, "public"):
                    continue
                seen_projects.add(path_ns)
                checked += 1
                branch = project.get("default_branch") or "main"
                try:
                    found = gitlab_skill_paths(http, project.get("id") or path_ns, max_pages=tree_pages)
                    commit = gitlab_commit(http, project.get("id") or path_ns, branch) if found else ""
                except PlatformError as exc:
                    print(f"  gitlab skip {path_ns}: {exc}", file=sys.stderr)
                    continue
                ref = commit or branch
                for path, blob_sha in found:
                    seeds.append(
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
                    if len(seeds) >= max_hits:
                        break
            nxt = headers.get("x-next-page") or ""
            if not nxt:
                break
            page = int(nxt)
        if len(seeds) >= max_hits:
            break
    return _dedupe(seeds)[:max_hits]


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
    max_hits: int,
    query_id: str,
    owner_matched: bool,
    already: set[str],
    budget: list[int],
) -> list[dict[str, str]]:
    seeds: list[dict[str, str]] = []
    for repo in repos:
        if len(seeds) >= max_hits or budget[0] <= 0:
            break
        if repo.get("private") or repo.get("archived") or repo.get("fork"):
            continue
        if not _codeberg_repo_worth_tree(repo, owner_matched=owner_matched):
            continue
        full = repo.get("full_name") or ""
        if "/" not in full or full in already:
            continue
        already.add(full)
        budget[0] -= 1
        branch = repo.get("default_branch") or "main"
        try:
            found = codeberg_skill_paths(http, full, branch)
        except PlatformError as exc:
            print(f"  codeberg skip {full}: {exc}", file=sys.stderr)
            continue
        for path, blob_sha in found:
            seeds.append(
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
            if len(seeds) >= max_hits:
                break
    return seeds


def _discover_codeberg_search(http: Http, *, max_hits: int, max_repos: int) -> list[dict[str, str]]:
    seeds: list[dict[str, str]] = []
    already: set[str] = set()
    budget = [max_repos]
    page = 1
    while len(seeds) < max_hits and budget[0] > 0 and page <= 10:
        params = urllib.parse.urlencode(
            {"q": "SKILL.md", "limit": str(min(50, max_repos)), "page": str(page)}
        )
        data, _ = codeberg_json(http, f"https://codeberg.org/api/v1/repos/search?{params}")
        repos = data.get("data") if isinstance(data, dict) else data
        if not repos:
            break
        seeds.extend(
            _codeberg_seeds_from_repos(
                http,
                repos,
                max_hits=max_hits - len(seeds),
                query_id="codeberg_repo_search:SKILL.md",
                owner_matched=True,
                already=already,
                budget=budget,
            )
        )
        if len(repos) < min(50, max_repos):
            break
        page += 1
    return _dedupe(seeds)[:max_hits]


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
    max_hits: int,
    max_repos: int,
    owner_limit: int | None = None,
) -> list[dict[str, str]]:
    try:
        return _discover_codeberg_search(http, max_hits=max_hits, max_repos=max_repos)
    except PlatformError as exc:
        if not _codeberg_search_blocked(exc):
            raise
        print(
            "  codeberg repo search is blocked for anonymous clients; "
            "falling back to a bounded owner and repository listing",
            file=sys.stderr,
            flush=True,
        )
        return _discover_codeberg_fallback(
            http,
            max_hits=max_hits,
            max_repos=max_repos,
            owner_limit=owner_limit if owner_limit is not None else max(8, max_repos),
        )


def discover_huggingface(http: Http, *, max_hits: int, max_repos: int) -> list[dict[str, str]]:
    seeds: list[dict[str, str]] = []
    checked = 0
    seen: set[str] = set()
    for query in ("SKILL.md", "skill.md"):
        params = urllib.parse.urlencode({"q": query, "limit": str(min(max(max_repos, 5), 50))})
        data, _ = http.json(f"https://huggingface.co/api/search/full-text?{params}")
        for hit in data.get("hits") or []:
            if len(seeds) >= max_hits or checked >= max_repos:
                break
            if hit.get("isPrivate"):
                continue
            kind = hit.get("type") or "model"
            owner = hit.get("repoOwner") or ""
            name = hit.get("repoName") or ""
            if not owner or not name:
                continue
            repo_id = f"{owner}/{name}"
            key = f"{kind}:{repo_id}"
            if key in seen:
                continue
            seen.add(key)
            checked += 1
            try:
                sha, found = hf_skill_paths(http, kind, repo_id)
            except PlatformError as exc:
                print(f"  huggingface skip {repo_id}: {exc}", file=sys.stderr)
                continue
            prefix = {"dataset": "datasets/", "space": "spaces/"}.get(kind, "")
            for path, oid in found:
                seeds.append(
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
                if len(seeds) >= max_hits:
                    break
        if len(seeds) >= max_hits:
            break
    return _dedupe(seeds)[:max_hits]


def _confirm_forge_skills(
    http: Http,
    forge: str,
    repo: str,
    *,
    discovered_via: str,
    query_id: str,
    tree_pages: int,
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


def discover_npm(http: Http, *, max_hits: int, max_packages: int, tree_pages: int) -> list[dict[str, str]]:
    seeds: list[dict[str, str]] = []
    params = urllib.parse.urlencode({"text": "SKILL.md", "size": str(min(max_packages, 20))})
    data, _ = http.json(f"https://registry.npmjs.org/-/v1/search?{params}")
    checked = 0
    for obj in data.get("objects") or []:
        if len(seeds) >= max_hits or checked >= max_packages:
            break
        name = ((obj.get("package") or {}).get("name")) or ""
        if not name:
            continue
        checked += 1
        try:
            packument, _ = http.json("https://registry.npmjs.org/" + urllib.parse.quote(name, safe="@/"))
        except PlatformError as exc:
            print(f"  npm skip {name}: {exc}", file=sys.stderr)
            continue
        resolved = False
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
                    query_id="npm_search:SKILL.md",
                    tree_pages=tree_pages,
                )
            except PlatformError as exc:
                print(f"  npm source skip {name} -> {repo}: {exc}", file=sys.stderr)
                continue
            if found:
                seeds.extend(found)
                resolved = True
                break
        if resolved:
            continue
        latest = (packument.get("dist-tags") or {}).get("latest") or ""
        version = (packument.get("versions") or {}).get(latest) or {}
        tarball = ((version.get("dist") or {}).get("tarball")) or ""
        if not tarball:
            continue
        try:
            _status, _headers, blob = http.request(
                tarball,
                headers={"Accept": "application/octet-stream"},
                max_bytes=MAX_ARCHIVE_BYTES,
            )
            paths = archive_skill_paths(blob)
        except (PlatformError, tarfile.TarError) as exc:
            print(f"  npm tarball skip {name}: {exc}", file=sys.stderr)
            continue
        for path in paths:
            seeds.append(
                _seed(
                    host="npm",
                    repo=name,
                    path=path,
                    ref=latest,
                    html_url=f"https://www.npmjs.com/package/{name}/v/{latest}",
                    query_id="npm_search:SKILL.md",
                    discovered_via="npm",
                )
            )
            if len(seeds) >= max_hits:
                break
    return _dedupe(seeds)[:max_hits]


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


def discover_pypi(http: Http, *, max_hits: int, max_packages: int, tree_pages: int) -> list[dict[str, str]]:
    seeds: list[dict[str, str]] = []
    index, _ = http.json(
        "https://pypi.org/simple/",
        headers={"Accept": "application/vnd.pypi.simple.v1+json"},
    )
    names = []
    for project in index.get("projects") or []:
        name = project.get("name") or ""
        if "skill" in name.lower():
            names.append(name)
        if len(names) >= max_packages:
            break
    for name in names:
        if len(seeds) >= max_hits:
            break
        try:
            project, _ = http.json(f"https://pypi.org/pypi/{urllib.parse.quote(name)}/json")
        except PlatformError as exc:
            print(f"  pypi skip {name}: {exc}", file=sys.stderr)
            continue
        resolved = False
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
                seeds.extend(found)
                resolved = True
                break
        if resolved:
            continue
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
            continue
        size = int(chosen.get("size") or 0)
        if size > MAX_ARCHIVE_BYTES:
            continue
        try:
            _status, _headers, blob = http.request(
                chosen["url"],
                headers={"Accept": "application/octet-stream"},
                max_bytes=MAX_ARCHIVE_BYTES,
            )
            paths = archive_skill_paths(blob)
        except (PlatformError, tarfile.TarError) as exc:
            print(f"  pypi archive skip {name}: {exc}", file=sys.stderr)
            continue
        for path in paths:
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
            if len(seeds) >= max_hits:
                break
    return _dedupe(seeds)[:max_hits]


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


def discover_skills_sh(http: Http, *, max_hits: int, max_repos: int) -> list[dict[str, str]]:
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
        if len({(o, r) for o, r, _s in candidates}) >= max_repos and len(candidates) >= max_hits:
            break
    seeds: list[dict[str, str]] = []
    trees: dict[str, tuple[str, list[tuple[str, str]]]] = {}
    checked_repos = 0
    for owner, repo, slug in candidates:
        if len(seeds) >= max_hits:
            break
        full = f"{owner}/{repo}"
        if full not in trees:
            if checked_repos >= max_repos:
                continue
            checked_repos += 1
            try:
                trees[full] = github_skill_paths(http, full)
            except PlatformError as exc:
                print(f"  skills.sh skip {full}: {exc}", file=sys.stderr)
                trees[full] = ("", [])
                continue
        commit, found = trees[full]
        match = None
        for path, blob_sha in found:
            if skill_parent(path) == slug or (path in SKILL_BASENAMES and slug == repo):
                match = (path, blob_sha)
                break
        if not match:
            continue
        path, blob_sha = match
        ref = commit or "main"
        seeds.append(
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
    return _dedupe(seeds)[:max_hits]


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
        "gitlab: public project search, then repository tree; keep SKILL.md / skill.md only. GitLab.com blob search is not used.",
        "codeberg: public repo search when it responds; if anonymous search returns the influx 429, use a bounded owner and repository listing. Confirm SKILL.md in the git tree. Honor crawl-delay 2s. CODEBERG_TOKEN, FORGEJO_TOKEN, or GITEA_TOKEN is sent when set.",
        "huggingface: Hub full-text search, then repo tree; skip private and gated repos.",
        "npm: registry search, then source-repo tree or package tarball listing.",
        "pypi: Simple API name filter for 'skill', then JSON metadata, then source-repo tree or sdist listing. HTML search is not used.",
        "skills_sh: public sitemap only (robots disallow /api and /search), then confirm the matching SKILL.md on GitHub.",
    ]


def print_plan() -> None:
    print("Planned multi-platform discovery (no network):\n")
    for line in planned_steps():
        print(f"- {line}")
    print()
    print("Seeds are kept only when the basename is SKILL.md or skill.md.")
    print("Option C fetch is still GitHub-only. Non-GitHub seeds are discovery output.")
    print("A full --discover run is not started from setup.")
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
) -> tuple[list[dict[str, str]], dict[str, str]]:
    seeds: list[dict[str, str]] = []
    status: dict[str, str] = {}
    for platform in platforms:
        print(f"== {platform}", flush=True)
        try:
            if platform == "gitlab":
                found = discover_gitlab(
                    http,
                    max_hits=max_hits,
                    max_projects=max(8, max_hits * 6),
                    tree_pages=tree_pages,
                )
            elif platform == "codeberg":
                found = discover_codeberg(
                    http,
                    max_hits=max_hits,
                    max_repos=max(6, max_hits * 4),
                    owner_limit=max(8, max_hits * 6),
                )
            elif platform == "huggingface":
                found = discover_huggingface(http, max_hits=max_hits, max_repos=max(8, max_hits * 5))
            elif platform == "npm":
                found = discover_npm(
                    http,
                    max_hits=max_hits,
                    max_packages=max(4, max_hits * 3),
                    tree_pages=tree_pages,
                )
            elif platform == "pypi":
                found = discover_pypi(
                    http,
                    max_hits=max_hits,
                    max_packages=max(6, max_hits * 4),
                    tree_pages=tree_pages,
                )
            elif platform == "skills_sh":
                found = discover_skills_sh(http, max_hits=max_hits, max_repos=max(4, max_hits * 3))
            else:
                raise PlatformError(platform, f"unknown platform {platform}")
        except PlatformError as exc:
            status[platform] = f"error: {exc}"
            print(f"  {status[platform]}", file=sys.stderr)
            continue
        status[platform] = f"ok: {len(found)} seed(s)"
        print(f"  {status[platform]}")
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
    parser.add_argument("--sleep-scale", type=float, default=1.0)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    platforms = args.platform or list(PLATFORMS)
    if args.discover:
        if not args.out:
            print("error: --discover requires --out", file=sys.stderr)
            return 2
        http = Http(sleep_scale=args.sleep_scale)
        seeds, status = run_platforms(
            http,
            platforms,
            max_hits=max(1, args.max_results),
            tree_pages=args.tree_pages,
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
