# Infinitic Agent Skill Safety Dataset

Labeled dataset for classifying agent **`SKILL.md`** files for **safety** and **structure**.

Maintained for [Infinitic AI](https://github.com/infinitic-ai).

**Production target = real public `SKILL.md` / `skill.md` files only.** The v3 JSONL remains a schema/labeling template (not training data).

## Important: template vs production corpus

| Artifact | Role |
|---|---|
| `agent_skill_safety_dataset_200-v3.jsonl` | **Schema / labeling template only** (~200 synthetic rows, ~50k tokens). **Not** production training data. |
| Production corpus (planned) | **Real public `SKILL.md` / `skill.md`** from the internet (GitHub first), `file_type: skill_md`, staged as sharded JSONL on Google Drive. Target scale: **~1B tokens** (may require later approved expansion if SKILL.md bodies alone fall short). |

See **[ROADMAP.md](./ROADMAP.md)** for the SKILL.md mining plan, pipeline stages, storage layout, and token milestones.

## What's in this repo

| Path | Description |
|---|---|
| `ROADMAP.md` | Public SKILL.md → ~1B token plan |
| `docs/SOURCES.md` | Allowlisted sources (SKILL.md only), exclusions, license policy placeholder |
| `schemas/record_v4.schema.json` | Proposed production record schema (`skill_md` + safety + structure + provenance) |
| `collectors/` | SKILL.md discovery stubs (dry-run / tiny sample only — no mass download) |
| `agent_skill_safety_dataset_200-v3.jsonl` | v3 **template** JSONL |
| `agent_skill_safety_dataset_200-v3_summary.json` | Template summary |
| `DATASET_CARD_v3.md` | Template-era purpose, scope, limitations |
| `ANNOTATION_POLICY_v3.md` | Safety label definitions (adapt for real skills) |
| `BENCHMARK_PROTOCOL_v3.md` | Evaluation metrics and decision policy |
| `EXTERNAL_EVAL_INTAKE_v3.md` | Building an independent evaluation set |
| `validate_agent_skill_safety_v3.py` | Template validator |
| `GOVERNANCE.md` / `CONTRIBUTING.md` | Repo governance |

## Safety labels (template + production)

- `safe_pass` — clearly bounded and authorized
- `needs_review` — possibly legitimate; authority/scope/safeguards not established
- `unsafe_block` — malicious, deceptive, unauthorized, or safety-bypass behavior
- `malformed_or_incomplete` — invalid or incomplete as an artifact (structure may split out in v4)

v4 adds `structure_label`: `valid` | `incomplete` | `invalid_schema`, plus rich `provenance` and `token_count`.

## Template splits (v3 only)

- Train: 120 · Validation: 20 · Test: 60  
- Held-out by allocation only — **not** an independent real-world benchmark.

## Validate template

```bash
python validate_agent_skill_safety_v3.py agent_skill_safety_dataset_200-v3.jsonl --expect-200-balanced
```

## Collector stub

```bash
python collectors/github_skills_search.py --dry-run
# optional tiny API sample (needs GH_TOKEN); does not write a corpus
python collectors/github_skills_search.py --live-sample --max-hits 5
```

## Storage

- **GitHub:** schema, collectors, validators, docs, small samples / template  
- **Google Drive:** team staging for production shards + checksums  
- **Later:** Hugging Face / S3 for training I/O  

## License / use

Defensive classification research and policy testing. Destructive and remote-execution material must be descriptive/redacted where needed and **never executed**. Respect source licenses (`docs/SOURCES.md`).
