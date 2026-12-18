"""Write JSONL shards, sha256 checksums, and manifests."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .tokens import ESTIMATOR_DESCRIPTION, ESTIMATOR_NAME


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_shard(
    records: list[dict[str, Any]],
    out_dir: str | Path,
    *,
    shard_name: str = "skills_v4_shard_m0",
    extra_manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    jsonl_path = out / f"{shard_name}.jsonl"
    lines = [(json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n") for r in records]
    payload = "".join(lines).encode("utf-8")
    jsonl_path.write_bytes(payload)

    digest = _sha256_bytes(payload)
    sha_path = out / f"{shard_name}.sha256"
    sha_path.write_text(f"{digest}  {jsonl_path.name}\n", encoding="utf-8")

    license_unknown = sum(
        1 for r in records if (r.get("provenance") or {}).get("license") == "UNKNOWN"
    )
    truncated = sum(1 for r in records if r.get("truncated_by_caps"))
    total_tokens = sum(int(r.get("token_count") or 0) for r in records)

    manifest: dict[str, Any] = {
        "shard_name": shard_name,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "n_records": len(records),
        "total_token_count": total_tokens,
        "truncated_count": truncated,
        "license_unknown_count": license_unknown,
        "jsonl_file": jsonl_path.name,
        "sha256_file": sha_path.name,
        "sha256": digest,
        "token_estimator": ESTIMATOR_NAME,
        "token_estimator_description": ESTIMATOR_DESCRIPTION,
        "record_ids": [r.get("id") for r in records],
    }
    if extra_manifest:
        manifest.update(extra_manifest)

    manifest_path = out / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    return {
        "jsonl_path": str(jsonl_path),
        "sha256_path": str(sha_path),
        "manifest_path": str(manifest_path),
        "manifest": manifest,
    }
