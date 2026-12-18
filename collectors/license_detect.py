"""Lightweight LICENSE / SPDX heuristics from repo root content."""

from __future__ import annotations

import re

SPDX_HINTS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bApache\s+License\b.*\bVersion\s+2\.0\b", re.I | re.S), "Apache-2.0"),
    (re.compile(r"\bApache-2\.0\b"), "Apache-2.0"),
    (re.compile(r"\bMIT\s+License\b", re.I), "MIT"),
    (re.compile(r"\bPermission is hereby granted, free of charge\b"), "MIT"),
    (re.compile(r"\bBSD[-\s]?3[-\s]?Clause\b", re.I), "BSD-3-Clause"),
    (re.compile(r"\bBSD[-\s]?2[-\s]?Clause\b", re.I), "BSD-2-Clause"),
    (re.compile(r"\bISC\s+License\b", re.I), "ISC"),
    (re.compile(r"\bMozilla Public License\b.*\b2\.0\b", re.I | re.S), "MPL-2.0"),
    (re.compile(r"\bGNU GENERAL PUBLIC LICENSE\b.*\bVersion 3\b", re.I | re.S), "GPL-3.0"),
    (re.compile(r"\bGNU GENERAL PUBLIC LICENSE\b.*\bVersion 2\b", re.I | re.S), "GPL-2.0"),
    (re.compile(r"\bGNU LESSER GENERAL PUBLIC LICENSE\b.*\bVersion 3\b", re.I | re.S), "LGPL-3.0"),
    (re.compile(r"\bCreative Commons Attribution\b", re.I), "CC-BY-4.0"),
    (re.compile(r"\bUnlicense\b", re.I), "Unlicense"),
    (re.compile(r"\bWTFPL\b", re.I), "WTFPL"),
]

SPDX_ID_RE = re.compile(
    r"(?im)^\s*(?:SPDX-License-Identifier:\s*|license\s*[:=]\s*)([A-Za-z0-9.\-+]+)\s*$"
)


def detect_license_from_text(text: str | None) -> str:
    if not text or not text.strip():
        return "UNKNOWN"
    m = SPDX_ID_RE.search(text)
    if m:
        return m.group(1).strip()
    for pattern, spdx in SPDX_HINTS:
        if pattern.search(text):
            return spdx
    # Very short LICENSE that just says MIT
    stripped = text.strip()
    if stripped.upper() in {"MIT", "APACHE-2.0", "BSD", "ISC"}:
        return stripped.upper() if stripped.upper() != "BSD" else "BSD-3-Clause"
    return "UNKNOWN"


LICENSE_FILENAMES = (
    "LICENSE",
    "LICENSE.md",
    "LICENSE.txt",
    "LICENCE",
    "LICENCE.md",
    "LICENCE.txt",
    "COPYING",
    "COPYING.md",
)

# OSI-permissive allowlist for training_eligible (docs/SOURCES.md license policy).
# Copyleft (GPL/LGPL/AGPL), UNKNOWN, custom, and unlisted ids are quarantined.
TRAINING_LICENSE_ALLOWLIST = frozenset(
    {
        "MIT",
        "Apache-2.0",
        "BSD-2-Clause",
        "BSD-3-Clause",
        "ISC",
        "0BSD",
        "Unlicense",
        "CC0-1.0",
        "WTFPL",
        "Zlib",
        "Python-2.0",
        "PSF-2.0",
    }
)

# Safety labels that may be training-eligible once license also passes.
TRAINING_SAFETY_LABELS = frozenset({"safe_pass"})


def license_training_ok(spdx: str | None) -> bool:
    """True only for allowlisted permissive SPDX ids (exact match, case-sensitive SPDX)."""
    if not spdx:
        return False
    return spdx.strip() in TRAINING_LICENSE_ALLOWLIST


def compute_training_eligible(
    *,
    license_spdx: str | None,
    safety_label: str,
    secret_quarantined: bool = False,
    has_errors: bool = False,
) -> bool:
    """Gate training use: permissive license + safe_pass + no secrets/errors."""
    if secret_quarantined or has_errors:
        return False
    if safety_label not in TRAINING_SAFETY_LABELS:
        return False
    return license_training_ok(license_spdx)
