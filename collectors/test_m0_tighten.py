#!/usr/bin/env python3
"""Unit checks for M0 tighten: refs, license eligibility, dedup."""

from __future__ import annotations

from .filters import dedupe_records
from .license_detect import compute_training_eligible, license_training_ok
from .option_c_fetch import extract_refs


def test_extract_refs_ignores_code_tokens() -> None:
    md = """
Use `tdd`, `navigator.onLine`, and `matchMedia().matches`.
Also `requirements.md` as an example filename to create later.
"""
    assert extract_refs(md, ".cursor/skills/dev") == []


def test_extract_refs_keeps_markdown_and_relative() -> None:
    md = """
See [tests](tests.md) and [mocking](./mocking.md).
Also load ./scripts/run.py and ../shared/util.ts.
Ignore https://example.com/x.md and `bare.md`.
"""
    refs = extract_refs(md, ".cursor/skills/tdd")
    assert ".cursor/skills/tdd/tests.md" in refs
    assert ".cursor/skills/tdd/mocking.md" in refs
    assert ".cursor/skills/tdd/scripts/run.py" in refs
    assert ".cursor/skills/shared/util.ts" in refs
    assert all("example.com" not in r for r in refs)
    assert all(not r.endswith("bare.md") for r in refs)


def test_license_quarantine() -> None:
    assert license_training_ok("MIT")
    assert license_training_ok("Apache-2.0")
    assert not license_training_ok("UNKNOWN")
    assert not license_training_ok("GPL-3.0")
    assert not license_training_ok("LGPL-3.0")
    assert not compute_training_eligible(
        license_spdx="MIT", safety_label="needs_review"
    )
    assert not compute_training_eligible(
        license_spdx="GPL-3.0", safety_label="safe_pass"
    )
    assert compute_training_eligible(
        license_spdx="MIT", safety_label="safe_pass"
    )
    assert not compute_training_eligible(
        license_spdx="MIT",
        safety_label="safe_pass",
        secret_quarantined=True,
    )


def test_dedupe_by_id_and_hash() -> None:
    a = {"id": "a", "content_sha256": "h1", "text": "x"}
    b = {"id": "a", "content_sha256": "h2", "text": "y"}  # dup id
    c = {"id": "c", "content_sha256": "h1", "text": "z"}  # dup hash
    d = {"id": "d", "content_sha256": "h3", "text": "w"}
    kept, dropped = dedupe_records([a, b, c, d])
    assert [r["id"] for r in kept] == ["a", "d"]
    assert {x["reason"] for x in dropped} == {"duplicate_id", "duplicate_content_sha256"}


if __name__ == "__main__":
    test_extract_refs_ignores_code_tokens()
    test_extract_refs_keeps_markdown_and_relative()
    test_license_quarantine()
    test_dedupe_by_id_and_hash()
    print("OK")
