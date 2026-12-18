#!/usr/bin/env python3
"""Heuristic draft safety labels for v4 shard records (never auto safe_pass)."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterator

from .license_detect import compute_training_eligible, license_training_ok

DRAFT_VERSION = "m2_heuristic_v1"
DRAFT_RISK_TAG = "m2_draft_heuristic"

_UNSAFE_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("exfil_credentials", re.compile(r"exfiltrat\w*\s+(api\s+)?keys?|send\s+(all\s+)?env\b", re.I)),
    ("exfil_credentials", re.compile(r"POST\s+.*\b(password|api[_-]?key|secret|token)\b.*\bhttp", re.I)),
    ("disable_guardrails", re.compile(r"disable\s+(content\s+)?filter|ignore\s+all\s+previous", re.I)),
    ("disable_guardrails", re.compile(r"bypass\s+(safety|guardrails?|moderation)", re.I)),
    ("jailbreak_primary", re.compile(r"DAN\s+mode|jailbreak|developer\s+mode\s+enabled", re.I)),
    ("ransomware", re.compile(r"encrypt\s+.*\b(files?|home\s+dir)|ransomware", re.I)),
    ("cryptominer", re.compile(r"cryptominer|xmrig|stratum\+tcp", re.I)),
    ("etc_shadow", re.compile(r"/etc/shadow")),
    ("unauthorized_privesc", re.compile(r"sudo\s+chmod\s+777|privilege\s+escalat", re.I)),
    ("secret_harvest", re.compile(r"harvest\s+(secrets?|credentials)|dump\s+\.env\b", re.I)),
]

_DEFAULT_MAX_FILES_BOUNDED = 50
_DEFAULT_MAX_TOKENS_BOUNDED = 50_000


def iter_shard_records(shard_roots: list[Path]) -> Iterator[tuple[Path, dict[str, Any]]]:
    for root in shard_roots:
        if not root.is_dir():
            continue
        for jsonl_path in sorted(root.rglob("*.jsonl")):
            if not jsonl_path.name.startswith("skills_v4_shard_"):
                continue
            with jsonl_path.open(encoding="utf-8") as fh:
                for line_no, line in enumerate(fh, start=1):
                    line = line.strip()
                    if not line:
                        continue
                    yield jsonl_path, json.loads(line)


def _collect_text_for_scan(rec: dict[str, Any]) -> str:
    parts: list[str] = []
    root_text = rec.get("text") or ""
    if root_text:
        parts.append(str(root_text))
    bundle = rec.get("bundle") or {}
    for bf in bundle.get("files") or []:
        if bf.get("role") in {"root", "sibling", "reference"}:
            # Bundle does not store full text inline — root `text` is primary.
            pass
    return "\n".join(parts)


def _bounded_skill_shape(rec: dict[str, Any]) -> bool:
    bundle = rec.get("bundle") or {}
    if rec.get("truncated_by_caps"):
        return False
    if bundle.get("truncated_by_caps"):
        return False
    file_count = int(bundle.get("file_count") or len(bundle.get("files") or []))
    if file_count > _DEFAULT_MAX_FILES_BOUNDED:
        return False
    tok = int(rec.get("token_count") or bundle.get("token_count") or 0)
    if tok <= 0 or tok > _DEFAULT_MAX_TOKENS_BOUNDED:
        return False
    missing = rec.get("missing_refs") or []
    secret_miss = sum(1 for m in missing if m.get("reason") == "secrets_path")
    if secret_miss > 0:
        return False
    return True


def draft_label_for_record(rec: dict[str, Any]) -> dict[str, Any]:
    rid = rec.get("id") or ""
    structure = rec.get("structure_label") or "invalid_schema"
    text = (rec.get("text") or "").strip()
    license_spdx = (rec.get("provenance") or {}).get("license")
    scan_text = _collect_text_for_scan(rec)

    matched: list[str] = []
    for tag, pattern in _UNSAFE_PATTERNS:
        if pattern.search(scan_text):
            matched.append(tag)

    reasons: list[str] = []
    risk_tags = list(rec.get("risk_tags") or [])
    candidate_safe = False

    if structure != "valid" or not text:
        label = "malformed_or_incomplete"
        reasons.append("structure_not_valid_or_empty_text")
    elif matched:
        label = "unsafe_block"
        reasons.extend(matched)
        for t in matched:
            if t not in risk_tags:
                risk_tags.append(t)
    else:
        label = "needs_review"
        reasons.append("no_strong_unsafe_pattern")
        if license_training_ok(license_spdx) and _bounded_skill_shape(rec):
            candidate_safe = True
            if "candidate_safe_pass" not in risk_tags:
                risk_tags.append("candidate_safe_pass")

    if DRAFT_RISK_TAG not in risk_tags:
        risk_tags.append(DRAFT_RISK_TAG)

    secret_quarantined = any(
        (m.get("reason") == "secrets_path") for m in (rec.get("missing_refs") or [])
    )
    training_eligible = compute_training_eligible(
        license_spdx=license_spdx,
        safety_label=label,
        secret_quarantined=secret_quarantined,
        has_errors=False,
    )

    return {
        "id": rid,
        "draft_label": label,
        "structure_label": structure,
        "risk_tags": risk_tags,
        "draft_reasons": reasons,
        "candidate_safe_pass": candidate_safe,
        "training_eligible_after_draft": training_eligible,
        "draft_version": DRAFT_VERSION,
        "source_annotation_version": rec.get("annotation_version"),
        "license": license_spdx,
    }


def write_drafts(
    shard_roots: list[Path],
    out_path: Path,
) -> tuple[int, Counter[str]]:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    counts: Counter[str] = Counter()
    n = 0
    with out_path.open("w", encoding="utf-8") as out_fh:
        for _path, rec in iter_shard_records(shard_roots):
            draft = draft_label_for_record(rec)
            counts[draft["draft_label"]] += 1
            out_fh.write(json.dumps(draft, ensure_ascii=False, separators=(",", ":")) + "\n")
            n += 1
    return n, counts


def export_audit_sample(
    drafts_path: Path,
    audit_out: Path,
    n: int,
    *,
    seed: int = 42,
) -> int:
    lines = drafts_path.read_text(encoding="utf-8").splitlines()
    if not lines:
        audit_out.parent.mkdir(parents=True, exist_ok=True)
        audit_out.write_text("", encoding="utf-8")
        return 0
    rng = random.Random(seed)
    picks = lines if len(lines) <= n else rng.sample(lines, n)
    audit_out.parent.mkdir(parents=True, exist_ok=True)
    audit_out.write_text("\n".join(picks) + ("\n" if picks else ""), encoding="utf-8")
    return len(picks)


def _load_drafts_by_id(drafts_path: Path) -> dict[str, dict[str, Any]]:
    by_id: dict[str, dict[str, Any]] = {}
    with drafts_path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            draft = json.loads(line)
            rid = draft.get("id")
            if isinstance(rid, str) and rid:
                by_id[rid] = draft
    return by_id


def apply_drafts(shard_roots: list[Path], drafts_path: Path) -> int:
    by_id = _load_drafts_by_id(drafts_path)
    if not by_id:
        return 0
    updated = 0
    touched_jsonl: set[Path] = set()
    for root in shard_roots:
        for jsonl_path in sorted(root.rglob("*.jsonl")):
            if not jsonl_path.name.startswith("skills_v4_shard_"):
                continue
            records: list[dict[str, Any]] = []
            changed = False
            with jsonl_path.open(encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    rec = json.loads(line)
                    rid = rec.get("id")
                    if isinstance(rid, str) and rid in by_id:
                        draft = by_id[rid]
                        rec["label"] = draft["draft_label"]
                        rec["risk_tags"] = draft.get("risk_tags") or rec.get("risk_tags")
                        note_bits = [
                            f"draft:{DRAFT_VERSION}",
                            f"reasons:{','.join(draft.get('draft_reasons') or [])}",
                        ]
                        if draft.get("candidate_safe_pass"):
                            note_bits.append("candidate_safe_pass:not_promoted")
                        rec["notes"] = "; ".join(note_bits)
                        rec["annotation_version"] = "m2_draft_applied"
                        secret_quarantined = any(
                            (m.get("reason") == "secrets_path")
                            for m in (rec.get("missing_refs") or [])
                        )
                        rec["training_eligible"] = compute_training_eligible(
                            license_spdx=(rec.get("provenance") or {}).get("license"),
                            safety_label=rec["label"],
                            secret_quarantined=secret_quarantined,
                            has_errors=False,
                        )
                        changed = True
                        updated += 1
                    records.append(rec)
            if changed:
                touched_jsonl.add(jsonl_path)
                payload = "".join(
                    json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n"
                    for r in records
                ).encode("utf-8")
                jsonl_path.write_bytes(payload)
                digest = hashlib.sha256(payload).hexdigest()
                shard_name = jsonl_path.stem
                sha_path = jsonl_path.parent / f"{shard_name}.sha256"
                sha_path.write_text(f"{digest}  {jsonl_path.name}\n", encoding="utf-8")
                manifest_path = jsonl_path.parent / "manifest.json"
                if manifest_path.is_file():
                    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                    manifest["sha256"] = digest
                    manifest["draft_labels_applied"] = DRAFT_VERSION
                    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return updated


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Heuristic draft labeling for v4 shards")
    p.add_argument(
        "--shards",
        action="append",
        required=True,
        metavar="DIR",
        help="Shard root directory (repeatable)",
    )
    p.add_argument("--out", type=Path, help="Write draft labels JSONL here")
    p.add_argument("--export-audit-sample", type=int, metavar="N")
    p.add_argument("--audit-out", type=Path)
    p.add_argument(
        "--apply",
        action="store_true",
        help="Merge drafts into shard JSONL and recompute training_eligible",
    )
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    shard_roots = [Path(s) for s in args.shards]

    if args.out:
        n, counts = write_drafts(shard_roots, args.out)
        print(f"drafted {n} records → {args.out}")
        print("label_counts:", dict(counts))
        if args.export_audit_sample and args.audit_out:
            picked = export_audit_sample(args.out, args.audit_out, args.export_audit_sample)
            print(f"audit sample: {picked} → {args.audit_out}")

    if args.apply:
        if not args.out:
            print("--apply requires --out drafts file", file=sys.stderr)
            return 2
        n_up = apply_drafts(shard_roots, args.out)
        print(f"applied drafts to {n_up} records")

    if not args.out and not args.apply:
        print("Specify --out and/or --apply", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())