"""Option C bounded fetch: SKILL.md root + siblings + depth<=2 refs."""

from __future__ import annotations

import base64
import json
import os
import posixpath
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .filters import is_secret_path, looks_text_path, should_include_sibling
from .license_detect import LICENSE_FILENAMES, detect_license_from_text
from .tokens import approx_token_count

DEFAULT_MAX_DEPTH = 2
DEFAULT_MAX_FILES = 50
DEFAULT_MAX_BYTES = 2_000_000
DEFAULT_MAX_TOKENS = 50_000

# Conservative refs only (docs/SOURCES.md): markdown links + explicit ./ ../ paths.
# Do NOT mine bare backtick filenames (requirements.md) or code tokens (tdd, navigator.onLine).
MD_LINK_RE = re.compile(r"\]\(\s*([^)\s]+)(?:\s+\"[^\"]*\")?\s*\)")
REL_PATH_RE = re.compile(r"(?<![\w/])(\.\.?/[^\s\)\"'`<>]+)")

# Reject path-looking noise
_BAD_REF_CHARS = re.compile(r"[(){}<>$]|://|^mailto:|^#")

MAX_FILE_FETCH_BYTES = 400_000  # single-file soft cap before reading into bundle


@dataclass
class Caps:
    max_depth: int = DEFAULT_MAX_DEPTH
    max_files: int = DEFAULT_MAX_FILES
    max_bytes: int = DEFAULT_MAX_BYTES
    max_tokens: int = DEFAULT_MAX_TOKENS


@dataclass
class BundleFile:
    path: str
    role: str
    depth: int
    text: str
    byte_size: int
    token_count: int
    sha: str | None
    html_url: str | None
    download_url: str | None


@dataclass
class FetchResult:
    repo: str
    root_path: str
    commit_sha: str
    license: str
    files: list[BundleFile] = field(default_factory=list)
    resolved_refs: list[dict[str, Any]] = field(default_factory=list)
    missing_refs: list[dict[str, Any]] = field(default_factory=list)
    truncated_by_caps: bool = False
    truncation_cap: str | None = None
    retrieved_at: str = ""
    errors: list[str] = field(default_factory=list)

    @property
    def total_bytes(self) -> int:
        return sum(f.byte_size for f in self.files)

    @property
    def total_tokens(self) -> int:
        return sum(f.token_count for f in self.files)


class GitHubClient:
    def __init__(
        self,
        token: str | None = None,
        *,
        require_token: bool = False,
        max_retries: int = 8,
        user_agent: str = "infinitic-m0-option-c-fetch",
    ) -> None:
        self.token = token or os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
        if require_token and not self.token:
            raise RuntimeError("GH_TOKEN or GITHUB_TOKEN required for Option C fetch")
        self.max_retries = max_retries
        self.user_agent = user_agent

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": self.user_agent,
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    @staticmethod
    def _retry_after_seconds(exc: urllib.error.HTTPError, attempt: int) -> float:
        """Backoff for 403/429 using Retry-After / X-RateLimit-Reset when present."""
        retry_after = exc.headers.get("Retry-After") if exc.headers else None
        if retry_after:
            try:
                return max(1.0, float(retry_after))
            except ValueError:
                pass
        reset = exc.headers.get("X-RateLimit-Reset") if exc.headers else None
        if reset:
            try:
                import time as _time

                delay = int(reset) - int(_time.time())
                if delay > 0:
                    return float(min(delay + 1, 120))
            except ValueError:
                pass
        # Exponential backoff capped at 2 minutes
        return float(min(2 ** attempt, 120))

    def get_json(self, url: str) -> Any:
        import time

        last_err: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            req = urllib.request.Request(url, headers=self._headers(), method="GET")
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except urllib.error.HTTPError as exc:
                body = exc.read().decode("utf-8", errors="replace")[:300]
                last_err = RuntimeError(f"HTTP {exc.code} for {url}: {body}")
                if exc.code in (403, 429) and attempt < self.max_retries:
                    delay = self._retry_after_seconds(exc, attempt)
                    print(
                        f"  rate-limit/backoff HTTP {exc.code}; sleeping {delay:.0f}s "
                        f"(attempt {attempt}/{self.max_retries})",
                        flush=True,
                    )
                    time.sleep(delay)
                    continue
                raise last_err from exc
            except urllib.error.URLError as exc:
                last_err = RuntimeError(f"network error for {url}: {exc}")
                if attempt < self.max_retries:
                    delay = float(min(2 ** attempt, 60))
                    print(
                        f"  network backoff; sleeping {delay:.0f}s "
                        f"(attempt {attempt}/{self.max_retries})",
                        flush=True,
                    )
                    time.sleep(delay)
                    continue
                raise last_err from exc
        raise last_err or RuntimeError(f"failed GET {url}")

    def resolve_commit(self, repo: str, ref: str) -> str:
        # If already looks like a full sha
        if re.fullmatch(r"[0-9a-f]{40}", ref):
            return ref
        # Try git ref heads/tags
        for prefix in ("heads", "tags"):
            url = f"https://api.github.com/repos/{repo}/git/ref/{prefix}/{urllib.parse.quote(ref)}"
            try:
                data = self.get_json(url)
                obj = data.get("object") or {}
                if obj.get("type") == "tag":
                    tag = self.get_json(obj["url"])
                    return tag["object"]["sha"]
                return obj["sha"]
            except RuntimeError:
                continue
        # Fallback: commits API
        url = f"https://api.github.com/repos/{repo}/commits/{urllib.parse.quote(ref)}"
        data = self.get_json(url)
        return data["sha"]

    def get_content(self, repo: str, path: str, ref: str) -> dict[str, Any]:
        url = (
            f"https://api.github.com/repos/{repo}/contents/"
            f"{urllib.parse.quote(path)}?ref={urllib.parse.quote(ref)}"
        )
        return self.get_json(url)

    def list_dir(self, repo: str, path: str, ref: str) -> list[dict[str, Any]]:
        data = self.get_content(repo, path, ref)
        if isinstance(data, list):
            return data
        raise RuntimeError(f"Expected directory listing for {repo}:{path}")


def _decode_content(item: dict[str, Any]) -> str:
    encoding = item.get("encoding")
    content = item.get("content") or ""
    if encoding == "base64":
        raw = base64.b64decode(content)
        return raw.decode("utf-8", errors="replace")
    if isinstance(content, str):
        return content
    return ""


def _norm_repo_path(path: str) -> str:
    """Normalize repo-relative paths without stripping meaningful leading dots.

    Note: str.lstrip('./') is wrong here — it treats '.' and '/' as a character
    set and would turn '.cursor/skills/...' into 'cursor/skills/...'.
    """
    path = path.replace("\\", "/")
    while "//" in path:
        path = path.replace("//", "/")
    while path.startswith("./"):
        path = path[2:]
    if path.startswith("/"):
        path = path[1:]
    return path


def _is_followable_ref(raw: str, *, from_markdown_link: bool) -> bool:
    """True if raw looks like a real local/repo path worth fetching."""
    if not raw or raw.startswith(("http://", "https://", "mailto:", "#")):
        return False
    if _BAD_REF_CHARS.search(raw):
        return False
    if raw.startswith("?"):
        return False
    # Strip optional anchors for path checks
    path_only = raw.split("#", 1)[0]
    if not path_only:
        return False
    if path_only.startswith(("./", "../", "/")):
        return looks_text_path(path_only) or bool(posixpath.splitext(path_only)[1])
    if "/" in path_only:
        return looks_text_path(path_only)
    # Same-dir markdown links like ](tests.md) — allow; bare prose filenames are not links
    if from_markdown_link and looks_text_path(path_only):
        return True
    return False


def extract_refs(markdown: str, current_dir: str) -> list[str]:
    """Extract followable local refs from markdown links and explicit ./ ../ paths."""
    found: list[str] = []
    text = markdown or ""

    candidates: list[tuple[str, bool]] = []
    for m in MD_LINK_RE.finditer(text):
        candidates.append((m.group(1).strip().strip("\"'"), True))
    for m in REL_PATH_RE.finditer(text):
        candidates.append((m.group(1).strip().strip("\"'"), False))

    for raw, from_link in candidates:
        raw = raw.rstrip(".,;:!?")
        if not _is_followable_ref(raw, from_markdown_link=from_link):
            continue
        path_only = raw.split("#", 1)[0]
        if path_only.startswith("./") or path_only.startswith("../"):
            joined = posixpath.normpath(posixpath.join(current_dir, path_only))
        elif path_only.startswith("/"):
            joined = path_only.lstrip("/")
        else:
            joined = posixpath.normpath(posixpath.join(current_dir, path_only))
        joined = _norm_repo_path(joined)
        if not joined or joined in found:
            continue
        if _BAD_REF_CHARS.search(joined):
            continue
        base = posixpath.basename(joined)
        if not base or base in {".", ".."}:
            continue
        if not looks_text_path(joined):
            continue
        found.append(joined)
    return found


def _html_blob_url(repo: str, sha: str, path: str) -> str:
    return f"https://github.com/{repo}/blob/{sha}/{path}"


class OptionCFetcher:
    def __init__(self, client: GitHubClient | None = None, caps: Caps | None = None) -> None:
        self.client = client or GitHubClient()
        self.caps = caps or Caps()

    def fetch(self, repo: str, path: str, ref: str = "main") -> FetchResult:
        retrieved_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        commit = self.client.resolve_commit(repo, ref)
        result = FetchResult(
            repo=repo,
            root_path=_norm_repo_path(path),
            commit_sha=commit,
            license="UNKNOWN",
            retrieved_at=retrieved_at,
        )

        # License from repo root
        result.license = self._detect_repo_license(repo, commit)

        # Root SKILL.md
        try:
            root_item = self.client.get_content(repo, result.root_path, commit)
        except RuntimeError as exc:
            result.errors.append(str(exc))
            result.missing_refs.append(
                {"ref": result.root_path, "reason": "not_found", "detail": str(exc)[:200]}
            )
            return result

        if isinstance(root_item, list):
            result.errors.append("root path is a directory")
            return result

        root_text = _decode_content(root_item)
        root_file = self._make_file(
            repo,
            commit,
            result.root_path,
            root_text,
            role="root",
            depth=0,
            item=root_item,
        )
        if not self._try_add(result, root_file):
            return result

        # Siblings in skill directory
        skill_dir = posixpath.dirname(result.root_path) or ""
        try:
            listing = self.client.list_dir(repo, skill_dir or ".", commit)
        except RuntimeError as exc:
            result.missing_refs.append(
                {
                    "ref": skill_dir or ".",
                    "reason": "other",
                    "detail": f"sibling list failed: {exc}"[:200],
                }
            )
            listing = []

        for entry in listing:
            if entry.get("type") != "file":
                continue
            sib_path = _norm_repo_path(entry.get("path") or "")
            if not sib_path or sib_path == result.root_path:
                continue
            ok, reason = should_include_sibling(sib_path)
            if not ok:
                result.missing_refs.append(
                    {"ref": sib_path, "reason": reason or "excluded_policy", "detail": "sibling skipped"}
                )
                continue
            if result.truncated_by_caps:
                break
            try:
                item = self.client.get_content(repo, sib_path, commit)
                text = _decode_content(item)
                bf = self._make_file(
                    repo, commit, sib_path, text, role="sibling", depth=1, item=item
                )
                if self._try_add(result, bf):
                    result.resolved_refs.append(
                        {"ref": sib_path, "resolved_path": sib_path, "resolved_url": bf.html_url, "depth": 1}
                    )
            except RuntimeError as exc:
                result.missing_refs.append(
                    {"ref": sib_path, "reason": "not_found", "detail": str(exc)[:200]}
                )

        # Depth-bounded reference following from included markdown/text
        queue: list[tuple[str, int, str]] = []  # (path, depth, text)
        for f in list(result.files):
            if f.path.lower().endswith((".md", ".markdown", ".txt", ".rst")):
                queue.append((f.path, f.depth, f.text))

        seen_paths = {f.path for f in result.files}
        seen_ref_strings: set[str] = set()

        while queue and not result.truncated_by_caps:
            src_path, src_depth, src_text = queue.pop(0)
            if src_depth >= self.caps.max_depth:
                continue
            current_dir = posixpath.dirname(src_path) or ""
            for ref in extract_refs(src_text, current_dir):
                if ref in seen_ref_strings:
                    continue
                seen_ref_strings.add(ref)
                next_depth = src_depth + 1
                if next_depth > self.caps.max_depth:
                    result.missing_refs.append(
                        {"ref": ref, "reason": "over_depth", "detail": f"from {src_path}"}
                    )
                    continue
                if is_secret_path(ref):
                    result.missing_refs.append(
                        {"ref": ref, "reason": "secrets_path", "detail": f"from {src_path}"}
                    )
                    continue
                ok, reason = should_include_sibling(ref)
                if not ok:
                    result.missing_refs.append(
                        {
                            "ref": ref,
                            "reason": reason or "excluded_policy",
                            "detail": f"from {src_path}",
                        }
                    )
                    continue
                if ref in seen_paths:
                    result.resolved_refs.append(
                        {"ref": ref, "resolved_path": ref, "resolved_url": None, "depth": next_depth}
                    )
                    continue
                try:
                    item = self.client.get_content(repo, ref, commit)
                    if isinstance(item, list):
                        result.missing_refs.append(
                            {
                                "ref": ref,
                                "reason": "excluded_policy",
                                "detail": "directory ref not expanded",
                            }
                        )
                        continue
                    text = _decode_content(item)
                    bf = self._make_file(
                        repo, commit, ref, text, role="reference", depth=next_depth, item=item
                    )
                    if self._try_add(result, bf):
                        seen_paths.add(ref)
                        result.resolved_refs.append(
                            {
                                "ref": ref,
                                "resolved_path": ref,
                                "resolved_url": bf.html_url,
                                "depth": next_depth,
                            }
                        )
                        if ref.lower().endswith((".md", ".markdown", ".txt", ".rst")):
                            queue.append((ref, next_depth, text))
                    else:
                        # cap already recorded
                        break
                except RuntimeError as exc:
                    result.missing_refs.append(
                        {"ref": ref, "reason": "not_found", "detail": str(exc)[:200]}
                    )

        return result

    def _detect_repo_license(self, repo: str, commit: str) -> str:
        for name in LICENSE_FILENAMES:
            try:
                item = self.client.get_content(repo, name, commit)
                if isinstance(item, dict):
                    return detect_license_from_text(_decode_content(item))
            except RuntimeError:
                continue
        # GitHub license API as fallback
        try:
            data = self.client.get_json(f"https://api.github.com/repos/{repo}/license")
            lic = (data.get("license") or {}).get("spdx_id")
            if lic and lic != "NOASSERTION":
                return lic
        except RuntimeError:
            pass
        return "UNKNOWN"

    def _make_file(
        self,
        repo: str,
        commit: str,
        path: str,
        text: str,
        *,
        role: str,
        depth: int,
        item: dict[str, Any],
    ) -> BundleFile:
        raw_size = int(item.get("size") or len(text.encode("utf-8")))
        return BundleFile(
            path=path,
            role=role,
            depth=depth,
            text=text,
            byte_size=raw_size,
            token_count=approx_token_count(text),
            sha=item.get("sha"),
            html_url=item.get("html_url") or _html_blob_url(repo, commit, path),
            download_url=item.get("download_url"),
        )

    def _try_add(self, result: FetchResult, bf: BundleFile) -> bool:
        if bf.byte_size > MAX_FILE_FETCH_BYTES:
            result.missing_refs.append(
                {
                    "ref": bf.path,
                    "reason": "over_bytes_cap",
                    "detail": f"single file {bf.byte_size} > {MAX_FILE_FETCH_BYTES}",
                }
            )
            return False
        if len(result.files) >= self.caps.max_files:
            result.truncated_by_caps = True
            result.truncation_cap = "files"
            result.missing_refs.append(
                {"ref": bf.path, "reason": "over_files_cap", "detail": "max_files reached"}
            )
            return False
        if result.total_bytes + bf.byte_size > self.caps.max_bytes:
            result.truncated_by_caps = True
            result.truncation_cap = "bytes"
            result.missing_refs.append(
                {"ref": bf.path, "reason": "over_bytes_cap", "detail": "max_bytes reached"}
            )
            return False
        if result.total_tokens + bf.token_count > self.caps.max_tokens:
            result.truncated_by_caps = True
            result.truncation_cap = "tokens"
            result.missing_refs.append(
                {"ref": bf.path, "reason": "over_tokens_cap", "detail": "max_tokens reached"}
            )
            return False
        result.files.append(bf)
        return True
