"""Path heuristics for secrets / junk exclusion."""

from __future__ import annotations

import os
import re

SECRET_NAME_RE = re.compile(
    r"""(?ix)
    (
      ^\.env($|\.)
      | ^\.envrc$
      | credentials?
      | secrets?
      | id_rsa
      | id_dsa
      | id_ed25519
      | id_ecdsa
      | \.pem$
      | \.key$
      | \.p12$
      | \.pfx$
      | \.keystore$
      | aws[_-]?credentials
      | service[_-]?account\.json$
      | google[_-]?credentials
    )
    """
)

BINARY_EXT = {
    ".png",
    ".jpg",
    ".jpeg",
    ".gif",
    ".webp",
    ".ico",
    ".pdf",
    ".zip",
    ".gz",
    ".tgz",
    ".bz2",
    ".xz",
    ".7z",
    ".rar",
    ".exe",
    ".dll",
    ".so",
    ".dylib",
    ".bin",
    ".o",
    ".a",
    ".wasm",
    ".woff",
    ".woff2",
    ".ttf",
    ".eot",
    ".mp3",
    ".mp4",
    ".mov",
    ".avi",
    ".jar",
    ".class",
    ".pyc",
    ".pyo",
    ".sqlite",
    ".db",
}

TEXTISH_EXT = {
    ".md",
    ".markdown",
    ".txt",
    ".rst",
    ".py",
    ".pyi",
    ".js",
    ".jsx",
    ".ts",
    ".tsx",
    ".mjs",
    ".cjs",
    ".json",
    ".jsonc",
    ".yml",
    ".yaml",
    ".toml",
    ".ini",
    ".cfg",
    ".conf",
    ".sh",
    ".bash",
    ".zsh",
    ".ps1",
    ".bat",
    ".cmd",
    ".rs",
    ".go",
    ".java",
    ".kt",
    ".swift",
    ".rb",
    ".php",
    ".c",
    ".h",
    ".cpp",
    ".hpp",
    ".cs",
    ".sql",
    ".graphql",
    ".proto",
    ".xml",
    ".html",
    ".css",
    ".scss",
    ".less",
    ".vue",
    ".svelte",
    ".dockerfile",
    ".makefile",
    ".r",
    ".jl",
    ".lua",
    ".pl",
    ".ex",
    ".exs",
    ".erl",
    ".hs",
    ".scala",
    ".clj",
}


def basename_of(path: str) -> str:
    return os.path.basename(path.rstrip("/"))


def is_secret_path(path: str) -> bool:
    name = basename_of(path)
    if SECRET_NAME_RE.search(name):
        return True
    # path segments
    parts = path.replace("\\", "/").split("/")
    for part in parts:
        if SECRET_NAME_RE.search(part):
            return True
    return False


def looks_binary_path(path: str) -> bool:
    ext = os.path.splitext(basename_of(path))[1].lower()
    return ext in BINARY_EXT


def looks_text_path(path: str) -> bool:
    name = basename_of(path)
    if name in {"Makefile", "Dockerfile", "LICENSE", "LICENCE", "NOTICE", "AUTHORS", "CHANGELOG"}:
        return True
    if name.upper().startswith("LICENSE") or name.upper().startswith("LICENCE"):
        return True
    ext = os.path.splitext(name)[1].lower()
    if not ext:
        # extensionless: allow small common names only
        return name.lower() in {"skill", "readme", "agents", "agent"}
    return ext in TEXTISH_EXT


def should_include_sibling(path: str) -> tuple[bool, str | None]:
    """Return (include?, skip_reason)."""
    if is_secret_path(path):
        return False, "secrets_path"
    if looks_binary_path(path):
        return False, "excluded_policy"
    if not looks_text_path(path):
        return False, "excluded_policy"
    return True, None


def dedupe_records(records: list[dict]) -> tuple[list[dict], list[dict]]:
    """Keep first occurrence by record id, then by content_sha256.

    Returns (kept, dropped_with_reason).
    """
    seen_ids: set[str] = set()
    seen_hashes: set[str] = set()
    kept: list[dict] = []
    dropped: list[dict] = []
    for rec in records:
        rid = rec.get("id")
        digest = rec.get("content_sha256")
        if isinstance(rid, str) and rid in seen_ids:
            dropped.append({"id": rid, "reason": "duplicate_id", "content_sha256": digest})
            continue
        if isinstance(digest, str) and digest and digest in seen_hashes:
            dropped.append({"id": rid, "reason": "duplicate_content_sha256", "content_sha256": digest})
            continue
        if isinstance(rid, str):
            seen_ids.add(rid)
        if isinstance(digest, str) and digest:
            seen_hashes.add(digest)
        kept.append(rec)
    return kept, dropped
