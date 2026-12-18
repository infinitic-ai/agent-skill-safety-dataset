#!/usr/bin/env python3
"""Validate v4 JSONL records against schemas/record_v4.schema.json."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

REQUIRED = [
    "id",
    "schema_version",
    "file_type",
    "text",
    "label",
    "structure_label",
    "provenance",
    "token_count",
    "training_eligible",
]

LABELS = {"safe_pass", "needs_review", "unsafe_block", "malformed_or_incomplete"}
STRUCTURE = {"valid", "incomplete", "invalid_schema"}
PROVENANCE_REQUIRED = {"source_type", "url", "retrieved_at"}


def hand_validate(record: dict[str, Any], idx: int) -> list[str]:
    errs: list[str] = []
    for key in REQUIRED:
        if key not in record:
            errs.append(f"[{idx}] missing required field: {key}")
    if record.get("schema_version") != "agent-skill-safety-record-v4":
        errs.append(f"[{idx}] bad schema_version: {record.get('schema_version')}")
    if record.get("label") not in LABELS:
        errs.append(f"[{idx}] bad label: {record.get('label')}")
    if record.get("structure_label") not in STRUCTURE:
        errs.append(f"[{idx}] bad structure_label: {record.get('structure_label')}")
    if not isinstance(record.get("token_count"), int) or record["token_count"] < 0:
        errs.append(f"[{idx}] bad token_count")
    if not isinstance(record.get("training_eligible"), bool):
        errs.append(f"[{idx}] training_eligible must be bool")
    prov = record.get("provenance")
    if not isinstance(prov, dict):
        errs.append(f"[{idx}] provenance must be object")
    else:
        for k in PROVENANCE_REQUIRED:
            if k not in prov:
                errs.append(f"[{idx}] provenance missing {k}")
    bundle = record.get("bundle")
    if bundle is not None:
        if not isinstance(bundle, dict):
            errs.append(f"[{idx}] bundle must be object")
        else:
            for k in ("resolved_refs", "missing_refs", "truncated_by_caps"):
                if k not in bundle:
                    errs.append(f"[{idx}] bundle missing {k}")
    return errs


def validate_path(path: Path, schema_path: Path | None) -> int:
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    records = [json.loads(ln) for ln in lines]
    errors: list[str] = []

    schema = None
    validator = None
    if schema_path and schema_path.exists():
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        try:
            import jsonschema  # type: ignore

            validator = jsonschema.Draft202012Validator(schema)
        except Exception:
            validator = None

    for i, rec in enumerate(records):
        if validator is not None:
            for err in sorted(validator.iter_errors(rec), key=lambda e: list(e.path)):
                errors.append(f"[{i}] jsonschema: {err.message}")
        else:
            errors.extend(hand_validate(rec, i))

    mode = "jsonschema" if validator is not None else "hand-checks"
    print(f"validated {len(records)} records with {mode}")
    if errors:
        print(f"FAILED: {len(errors)} error(s)")
        for e in errors[:40]:
            print(" ", e)
        if len(errors) > 40:
            print(f"  … {len(errors) - 40} more")
        return 1
    print("OK")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Validate v4 JSONL shard")
    p.add_argument("jsonl", help="Path to JSONL shard")
    p.add_argument(
        "--schema",
        default="schemas/record_v4.schema.json",
        help="Path to record_v4.schema.json",
    )
    args = p.parse_args(argv)
    return validate_path(Path(args.jsonl), Path(args.schema))


if __name__ == "__main__":
    raise SystemExit(main())
