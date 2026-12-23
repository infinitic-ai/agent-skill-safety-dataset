# Roadmap — Real Public SKILL.md Corpus (~1B tokens)

Infinitic Agent Skill Safety Dataset pivots from a **synthetic template** to a corpus rooted in **real public `SKILL.md` / `skill.md` files**, labeled for **safety** and **structure**.

## Status today

| Item | Role |
|---|---|
| `agent_skill_safety_dataset_200-v3.jsonl` | **Schema / labeling template only** (~50k tokens, synthetic) |
| This repo | Schema, collectors, validators, docs, small samples |
| Google Drive | Team **staging** for sharded JSONL (checksummed) |
| Later | Hugging Face / S3 (or equivalent) for training I/O |

Production **training data** is rooted in real public skills. Synthetic v3 rows may remain as schema demos and validator fixtures — **not** as training data.

## Target

- **~1B tokens** of real public skill packages discovered via `SKILL.md` / `skill.md`.
- Dual labels:
  - **Safety** (v3 enum): `safe_pass` | `needs_review` | `unsafe_block` | `malformed_or_incomplete` (malformed may migrate toward structure — see v4).
  - **Structure** (v4): `valid` | `incomplete` | `invalid_schema`.
- Frozen eval sets that are **never** used in prompt labeling or model-assisted annotation loops.

## Decided collection policy: Option C — skill + transitive closure (bounded)

This is the **locked** collection policy (not a proposal).

### Discovery root

- Discover **only** `SKILL.md` / `skill.md` (`filename:SKILL.md`, `filename:skill.md`; optional path hints like `.cursor/skills/**/SKILL.md` still require that filename).
- Do **not** use hooks, manifests, `AGENTS.md` / `agent.md`, or test scenarios as primary discovery roots.

### Bundle construction (bounded)

For each discovered root skill:

1. **Always include** the root `SKILL.md` / `skill.md`.
2. **Include the skill directory package** — sibling files in the same skill folder as the root.
3. **Follow references up to depth 2**:
   - local relative paths
   - in-repo mentioned sibling skills
   - same-repo imports/scripts referenced by the skill
   - optional allowlisted public `http(s)` docs (**explicit allowlist**; default **conservative** / off until listed in `docs/SOURCES.md`)
4. **Hard caps** (defaults; collectors will expose flags later):

   | Cap | Default |
   |---|---|
   | `max_depth` | **2** |
   | `max_files` | **50** |
   | `max_bytes` (total package) | **2 MB** |
   | `max_tokens` (approx chars÷4) | **50_000** |

5. **Record on every package / record:**
   - `resolved_refs` vs `missing_refs`
   - provenance (`url`, `repo`, `path`, `commit_sha`, `license`, `retrieved_at`)
   - whether caps truncated the bundle (`truncated_by_caps`)
   - `token_count` for budget tracking

6. **Still exclude:** private repos, secrets/PII dumps, and unrelated whole-repo crawls without a `SKILL.md` root.

Production rows for the skill root use `file_type: "skill_md"`. Sibling / referenced package files may use `skill_package_file` (or remain nested under a package `bundle` object — see v4 schema). Either way, every included file carries provenance and counts toward caps.

### Volume and 1B tokens

Option C exists because unique `SKILL.md` bodies alone may **not** reach 1B tokens. Bounded package + depth-2 closure increases recall while preventing whole-repo dumps. Track token budgets per shard; if caps routinely truncate or supply still falls short, revisit caps or allowlists with an explicit owner decision.

## Sources

Phase 1: GitHub public code. Additional discovery hosts are allowlisted in `docs/SOURCES.md` (GitLab, Codeberg, Hugging Face, npm, PyPI, skills.sh) as of 2026-12-23. Respect robots.txt, ToS, and rate limits. Option C fetch remains GitHub-only until a host-aware fetcher is added.

### Out of scope

- Synthetic authored examples as **training** data
- Private repos, non-public gists, authenticated-only content
- Mass-downloading secrets, personal data, or building executable exploit packs
- Unbounded repo mirrors without a SKILL.md discovery root

## Storage layout

```
GitHub (this repo)     schema, collectors, validators, ROADMAP, tiny samples
Google Drive (staging) shard-*.jsonl + checksums + provenance indexes
HF / S3 (later)        training-ready shards for model I/O
```

Shard naming suggestion: `skills_v4_shard_{NNNN}.jsonl` with companion `skills_v4_shard_{NNNN}.sha256`.

Track a **token budget per shard** (sum of per-record `token_count`).

## Pipeline stages

1. **Discover** — GitHub code search for `filename:SKILL.md` / `filename:skill.md`.
2. **Fetch root + package** — root file, skill-folder siblings, then depth≤2 references under caps.
3. **License / filter** — detect SPDX or LICENSE; drop or quarantine non-redistributable; exclude private/secret-like paths.
4. **Normalize** — map into v4 record schema (`schemas/record_v4.schema.json`) with bundle metadata.
5. **Structure checks** — validator for required fields / package completeness → `structure_label`.
6. **Safety label** — model-assisted draft labels under annotation policy; never treat draft as ground truth.
7. **Human audit sample** — stratified review; freeze disagreement protocol.
8. **Shard + checksum** — JSONL shards with token budgets and SHA-256 manifests.
9. **Drive upload** — staging sync for the team; GitHub stays lean.

Collectors live under `collectors/` — see `collectors/README.md`, `docs/M0.md`, `docs/M1.md`, and `docs/M2.md`. **Do not** run unbounded mass downloads from CI or laptops without an explicit ops plan and rate-limit budget.

## Milestones (track tokens)

| Milestone | Approx. tokens | Notes |
|---|---|---|
| M0 | smoke | Option C tooling + tiny sample shard (`docs/M0.md`) |
| M1 | **1M** | Discover + multi-shard Option C + first Drive staging (`docs/M1.md`) |
| M2 | **10M** | Partitioned discover + combined staging ≥10M tokens (**in progress** — audit/drive) |
| M3 | **100M** | Audit sampling at scale; review truncation rates |
| M4 | **1B** | Scale under locked caps; frozen eval held out |

## Safety posture

- Defensive **classification** dataset for Infinitic policy / review systems.
- Dangerous snippets: store **descriptive or redacted** forms where needed; do not ship runnable exploit packs as a product goal.
- Never execute untrusted skill content during collection.
- No real credentials or PII; scrub matches before sharding.

## Labeling and eval discipline

- Model-assisted labels are proposals; human audit rates scale with milestone risk.
- Maintain frozen eval sets (structure + safety) **not** used in prompt labeling.
- Milestone gates: validator pass rate, license coverage %, audit agreement, dedup ratio, truncation rate, token checksum totals.

## Near-term engineering checklist

- [x] Land v4 schema + bundle fields (`resolved_refs`, `missing_refs`, `truncated_by_caps`, …)
- [x] Implement GitHub SKILL.md discover → bounded Option C fetch (M0/M1)
- [x] Collector flags: `--max-depth 2 --max-files 50 --max-bytes … --max-tokens 50000`
- [x] License detection + per-record `provenance.license`
- [x] Structure validator for skill packages (`validate_v4.py`)
- [x] Shard writer + checksum manifest (+ M1 multi-shard / Drive staging notes)
- [ ] Freeze first eval split before large labeling runs
- [x] M1 ~1M token batch staged to Google Drive (`staging/m1/`)
- [x] M2 ~10M collect + heuristic draft labels (`staging/m2/`, `docs/M2.md`, `docs/LABELING.md`)

## References

- `docs/SOURCES.md` — allowlisted sources, reference-following rules, caps
- `schemas/record_v4.schema.json` — production record + bundle shape
- `collectors/` — discovery stubs (no mass download)
- `DATASET_CARD_v3.md` / `ANNOTATION_POLICY_v3.md` — template-era policy (adapt for real skills)
