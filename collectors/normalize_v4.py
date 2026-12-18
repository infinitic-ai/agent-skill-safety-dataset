"""Normalize Option C fetch results into v4 records."""

from __future__ import annotations

import hashlib
import re
from typing import Any

from .license_detect import compute_training_eligible, license_training_ok
from .option_c_fetch import Caps, FetchResult
from .tokens import approx_token_count

SCHEMA_VERSION = "agent-skill-safety-record-v4"
FRONTMATTER_RE = re.compile(r"^---\s*\n.*?\n---\s*\n", re.S)


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _structure_label(result: FetchResult, root_text: str) -> str:
    body = root_text.strip()
    if not body:
        return "invalid_schema"
    # Empty / broken frontmatter heuristic: starts with --- but never closes
    if body.startswith("---"):
        if FRONTMATTER_RE.match(body) is None and body.count("---") < 2:
            return "invalid_schema"
    critical_missing = [
        m
        for m in result.missing_refs
        if m.get("reason") in {"not_found", "secrets_path"} and m.get("ref") != result.root_path
    ]
    # If root itself missing — invalid
    if any(m.get("ref") == result.root_path and m.get("reason") == "not_found" for m in result.missing_refs):
        return "invalid_schema"
    if critical_missing and len(critical_missing) >= 3:
        return "incomplete"
    if len(body) < 20:
        return "incomplete"
    return "valid"


def normalize_fetch(
    result: FetchResult,
    caps: Caps | None = None,
    *,
    m0_label: str = "needs_review",
    annotation_version: str = "m0",
    risk_tag: str | None = None,
) -> dict[str, Any] | None:
    """Build one root skill_md v4 record. Returns None if root fetch failed."""
    caps = caps or Caps()
    root = next((f for f in result.files if f.role == "root"), None)
    if root is None:
        return None

    safety_label = m0_label
    milestone = annotation_version
    tag = risk_tag or f"{milestone}_unlabeled_safety"

    secret_quarantined = any(m.get("reason") == "secrets_path" for m in result.missing_refs)
    # License quarantine + unlabeled safety → not training-eligible (docs/SOURCES.md).
    training_eligible = compute_training_eligible(
        license_spdx=result.license,
        safety_label=safety_label,
        secret_quarantined=secret_quarantined,
        has_errors=bool(result.errors),
    )

    provenance = {
        "source_type": "github",
        "url": root.html_url
        or f"https://github.com/{result.repo}/blob/{result.commit_sha}/{result.root_path}",
        "repo": result.repo,
        "path": result.root_path,
        "commit_sha": result.commit_sha,
        "license": result.license,
        "retrieved_at": result.retrieved_at,
    }

    bundle_files = []
    for f in result.files:
        bundle_files.append(
            {
                "path": f.path,
                "role": f.role,
                "depth": f.depth,
                "byte_size": f.byte_size,
                "token_count": f.token_count,
                "content_sha256": _sha256_text(f.text),
                "provenance": {
                    "source_type": "github",
                    "url": f.html_url
                    or f"https://github.com/{result.repo}/blob/{result.commit_sha}/{f.path}",
                    "repo": result.repo,
                    "path": f.path,
                    "commit_sha": result.commit_sha,
                    "license": result.license,
                    "retrieved_at": result.retrieved_at,
                },
            }
        )

    bundle = {
        "root_path": result.root_path,
        "max_depth": caps.max_depth,
        "max_files": caps.max_files,
        "max_bytes": caps.max_bytes,
        "max_tokens": caps.max_tokens,
        "files": bundle_files,
        "resolved_refs": result.resolved_refs,
        "missing_refs": result.missing_refs,
        "truncated_by_caps": result.truncated_by_caps,
        "truncation_cap": result.truncation_cap,
        "file_count": len(result.files),
        "total_bytes": result.total_bytes,
        "token_count": result.total_tokens,
    }

    record_id = f"gh:{result.repo}@{result.commit_sha[:12]}:{result.root_path}"
    structure = _structure_label(result, root.text)

    note_bits = [tag]
    if not training_eligible:
        if secret_quarantined:
            note_bits.append("quarantine:secrets_path")
        if result.errors:
            note_bits.append("quarantine:fetch_errors")
        if safety_label != "safe_pass":
            note_bits.append("quarantine:safety_unlabeled")
        if not license_training_ok(result.license):
            lic_tag = (
                "license_unknown" if result.license == "UNKNOWN" else f"license_{result.license}"
            )
            note_bits.append(f"quarantine:{lic_tag}")

    record: dict[str, Any] = {
        "id": record_id,
        "schema_version": SCHEMA_VERSION,
        "file_type": "skill_md",
        "text": root.text,
        "label": safety_label,
        "structure_label": structure,
        "risk_tags": [tag],
        "notes": "; ".join(dict.fromkeys(note_bits)),
        "split": "unassigned",
        "source": "github_public",
        "difficulty": "unknown",
        "case_family": f"{milestone}:{result.repo}:{result.root_path}",
        "annotation_version": milestone,
        "provenance": provenance,
        "bundle": bundle,
        "resolved_refs": result.resolved_refs,
        "missing_refs": result.missing_refs,
        "truncated_by_caps": result.truncated_by_caps,
        "token_count": result.total_tokens or approx_token_count(root.text),
        "content_sha256": _sha256_text(root.text),
        "training_eligible": training_eligible,
    }
    return record
