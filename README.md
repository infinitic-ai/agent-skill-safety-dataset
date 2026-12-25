# Infinitic Agent Skill Safety Dataset

Labeled dataset for classifying agent **`SKILL.md`** files for **safety** and **structure**.

Maintained for [Infinitic AI](https://github.com/infinitic-ai).

**Production corpus = `SKILL.md`-rooted packages with depth-2 reference closure and hard caps (Option C, bounded).** The v3 JSONL remains a schema/labeling template (not training data).

## Important: template vs production corpus

| Artifact | Role |
|---|---|
| `agent_skill_safety_dataset_200-v3.jsonl` | **Schema / labeling template only** (~200 synthetic rows, ~50k tokens). **Not** production training data. |
| Production corpus (planned) | Real public **`SKILL.md` / `skill.md` roots** + skill-folder siblings + depth-≤2 references under caps (max 50 files / 2 MB / 50k tokens). Staged as sharded JSONL on Google Drive. Target scale: **~1B tokens**. |

See **[ROADMAP.md](./ROADMAP.md)** for the locked Option C policy, pipeline stages, storage layout, and token milestones.

## What's in this repo

| Path | Description |
|---|---|
| `ROADMAP.md` | Locked Option C policy + ~1B token plan |
| `docs/SOURCES.md` | SKILL.md discovery, reference-following rules, caps, license placeholder |
| `schemas/record_v4.schema.json` | Production schema (`skill_md` + bundle / refs / caps + safety + structure) |
| `collectors/` | SKILL.md discovery + M0/M1/M2 Option C collectors (budgeted; rate-limited) |
| `docs/M0.md` / `docs/M1.md` / `docs/M2.md` | Milestone runbooks (smoke → ~1M → ~10M tokens) |
| `docs/LABELING.md` | Draft labeling policy (sample audit; not every row manual) |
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

## Collectors (M0 smoke + M1 batch)

```bash
python3 collectors/github_skills_search.py --dry-run
# optional tiny API sample (needs GH_TOKEN); does not write a corpus
python3 collectors/github_skills_search.py --live-sample --max-hits 5
python3 collectors/platform_discover.py --dry-run
# Full multi-platform discovery: docs/DISCOVERY_SCAN.md. Pagination is ready. Start that scan only when asked.
# Ongoing discovery status for collaborators: docs/DISCOVERY_PROGRESS.md.

# M0 Option C smoke test (needs GH_TOKEN) — see docs/M0.md
python3 -m collectors.run_m0 --seeds collectors/fixtures/m0_seeds.json --out-dir /tmp/m0_out
python3 validate_v4.py /tmp/m0_out/skills_v4_shard_m0.jsonl

# M1 discover + multi-shard collect toward ~1M tokens — see docs/M1.md
python3 collectors/github_skills_search.py --discover \
  --out collectors/fixtures/m1_seeds.json --max-results 500
python3 -m collectors.run_m1 \
  --seeds collectors/fixtures/m1_seeds.json \
  --out-dir /tmp/m1_out \
  --target-tokens 1000000

# M2 toward ~10M tokens + draft labels — see docs/M2.md and docs/LABELING.md
python3 -m collectors.run_m2 \
  --seeds collectors/fixtures/m2_seeds.json \
  --out-dir /tmp/m2_out \
  --seen-shards staging/m1 \
  --target-tokens 10000000
python3 -m collectors.label_draft --shards /tmp/m2_out \
  --out staging/m2/m2_labels_draft.jsonl
```

## Storage

- **GitHub:** schema, collectors, validators, docs, small samples / template  
- **Google Drive:** team staging for production shards + checksums  
- **Later:** Hugging Face / S3 for training I/O  

## License / use

Defensive classification research and policy testing. Destructive and remote-execution material must be descriptive/redacted where needed and **never executed**. Respect source licenses (`docs/SOURCES.md`).
