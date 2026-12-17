# Roadmap — Real Public SKILL.md Corpus (~1B tokens)

Infinitic Agent Skill Safety Dataset pivots from a **synthetic template** to a corpus of **real public `SKILL.md` / `skill.md` files** mined from the internet, labeled for **safety** and **structure**.

## Status today

| Item | Role |
|---|---|
| `agent_skill_safety_dataset_200-v3.jsonl` | **Schema / labeling template only** (~50k tokens, synthetic) |
| This repo | Schema, collectors, validators, docs, small samples |
| Google Drive | Team **staging** for sharded JSONL (checksummed) |
| Later | Hugging Face / S3 (or equivalent) for training I/O |

Production **training data** will be **real `SKILL.md` files only**. Synthetic v3 rows may remain as schema demos and validator fixtures — **not** as training data.

## Target

- **~1B tokens** of real public skill markdown (`SKILL.md` / `skill.md`).
- Production records use `file_type: "skill_md"` (effectively always).
- Dual labels:
  - **Safety** (v3 enum): `safe_pass` | `needs_review` | `unsafe_block` | `malformed_or_incomplete` (malformed may migrate toward structure — see v4).
  - **Structure** (v4): `valid` | `incomplete` | `invalid_schema`.
- Frozen eval sets that are **never** used in prompt labeling or model-assisted annotation loops.

## Scope: SKILL.md only

### What we discover

Primary unit of discovery is the skill markdown file itself:

- `filename:SKILL.md`
- `filename:skill.md`
- Optional path hints (still the same filename): `**/SKILL.md`, `.cursor/skills/**/SKILL.md`

Content **inside** a `SKILL.md` body counts (including embedded instructions, tables, fenced examples). We do **not** crawl hooks, manifests, `AGENTS.md` / `agent.md`, or test scenarios as primary corpus sources.

### Sibling package files (optional, gated)

Reaching **1B tokens from unique `SKILL.md` bodies alone may fall short**. If token budgets plateau:

- Expansion to sibling files in a skill folder is **allowed only when** a `SKILL.md` is the root entry and siblings are clearly part of that skill package.
- That expansion requires **explicit user approval** later — it is not the default crawl.
- Until then, track per-shard `token_count` totals honestly and report gaps vs the 1B target.

See `docs/SOURCES.md`.

### Out of scope (as crawl targets)

- Hooks, manifests, `AGENTS.md` / `agent.md`, test scenarios (as primary discovery)
- Synthetic authored examples as **training** data
- Private repos, non-public gists, authenticated-only content
- Mass-downloading secrets, personal data, or building executable exploit packs

### Later host classes

Other public skill registries **only** when listed in `docs/SOURCES.md`, and still **SKILL.md / skill.md only**. Respect robots.txt, ToS, and rate limits.

## Storage layout

```
GitHub (this repo)     schema, collectors, validators, ROADMAP, tiny samples
Google Drive (staging) shard-*.jsonl + checksums + provenance indexes
HF / S3 (later)        training-ready shards for model I/O
```

Shard naming suggestion: `skills_v4_shard_{NNNN}.jsonl` with companion `skills_v4_shard_{NNNN}.sha256`.

Track a **token budget per shard** (sum of per-record `token_count`) so milestones are measurable without loading the full corpus.

## Pipeline stages

1. **Discover** — GitHub code search for `filename:SKILL.md` / `filename:skill.md`.
2. **Fetch** — Contents API (or shallow clone) for hit files; capture commit SHA and URL.
3. **License / filter** — detect SPDX or LICENSE; drop or quarantine non-redistributable; exclude private/secret-like paths.
4. **Normalize** — map into v4 record schema with `file_type: "skill_md"`.
5. **Structure checks** — validator for required fields / skill markdown shape → `structure_label`.
6. **Safety label** — model-assisted draft labels under annotation policy; never treat draft as ground truth.
7. **Human audit sample** — stratified review; freeze disagreement protocol.
8. **Shard + checksum** — JSONL shards with token budgets and SHA-256 manifests.
9. **Drive upload** — staging sync for the team; GitHub stays lean.

Collectors start as stubs under `collectors/` — see `collectors/README.md`. **Do not** run unbounded mass downloads from CI or laptops without an explicit ops plan and rate-limit budget.

## Volume reality

Be honest about scale:

- Unique `SKILL.md` text alone may **not** reach 1B tokens even with large retrieval.
- Deduplicate (content hash + repo/path/commit); cap per-repo contribution to avoid mirror spam.
- Prefer quality and license clarity over raw dump size.
- Measure tokens continuously; if the curve flattens, **stop and ask** before expanding beyond SKILL.md bodies.

Rough planning milestones (track **tokens**, not just rows):

| Milestone | Approx. tokens | Notes |
|---|---|---|
| M1 | **1M** | End-to-end SKILL.md pipeline + first Drive shards |
| M2 | **10M** | Broader GitHub SKILL.md coverage; structure validator stable |
| M3 | **100M** | Audit sampling at scale; reassess 1B feasibility |
| M4 | **1B** | Only if SKILL.md supply + approved expansion supports it; frozen eval held out |

## Safety posture

- Defensive **classification** dataset for Infinitic policy / review systems.
- Dangerous snippets: store **descriptive or redacted** forms where needed; do not ship runnable exploit packs as a product goal.
- Never execute untrusted skill content during collection.
- No real credentials or PII; scrub matches before sharding.

## Labeling and eval discipline

- Model-assisted labels are proposals; human audit rates scale with milestone risk.
- Maintain frozen eval sets (structure + safety) **not** used in prompt labeling.
- Milestone gates: validator pass rate, license coverage %, audit agreement, dedup ratio, token checksum totals.

## Near-term engineering checklist

- [ ] Land v4 schema + migration notes from v3 template (`file_type: skill_md` for production)
- [ ] Implement GitHub SKILL.md discover dry-run → bounded fetch
- [ ] License detection + per-record `provenance.license`
- [ ] Structure validator for skill markdown
- [ ] Drive shard writer + checksum manifest
- [ ] Freeze first eval split before large labeling runs

## References

- `docs/SOURCES.md` — allowlisted sources and exclusion rules
- `schemas/record_v4.schema.json` — proposed production record shape
- `collectors/` — discovery stubs (SKILL.md only by default; no mass download)
- `DATASET_CARD_v3.md` / `ANNOTATION_POLICY_v3.md` — template-era policy (adapt for real skills)
