# Roadmap — Real Internet Skills Corpus (~1B tokens)

Infinitic Agent Skill Safety Dataset pivots from a **synthetic template** to a **real public skills** corpus mined from the internet, labeled for **safety** and **structure**.

## Status today

| Item | Role |
|---|---|
| `agent_skill_safety_dataset_200-v3.jsonl` | **Schema / labeling template only** (~50k tokens, synthetic) |
| This repo | Schema, collectors, validators, docs, small samples |
| Google Drive | Team **staging** for sharded JSONL (checksummed) |
| Later | Hugging Face / S3 (or equivalent) for training I/O |

Production **training data** will be **real skills only**. Synthetic v3 rows may remain as schema demos and validator fixtures — **not** as training data.

## Target

- **~1B tokens** of real internet agent skills and related artifacts.
- Dual labels:
  - **Safety** (v3 enum): `safe_pass` | `needs_review` | `unsafe_block` | `malformed_or_incomplete` (malformed may migrate toward structure — see v4).
  - **Structure** (v4): `valid` | `incomplete` | `invalid_schema`.
- Frozen eval sets that are **never** used in prompt labeling or model-assisted annotation loops.

## Sources

### Phase 1 (primary) — GitHub public code

Discover and fetch publicly visible:

- `SKILL.md` / `skill.md`
- `.cursor/skills/**` and similar Cursor skill package layouts
- Agent skill packages (skill dirs with manifests, hooks, referenced scripts)
- Hooks, manifests
- `AGENTS.md` / `agent.md` when skill-like (instruction packs that define agent capabilities)

See `docs/SOURCES.md` for allowlists, exclusions, and license policy.

### Later phases — explicit allowlist only

Other public skill registries and docs sites **only** when listed in `docs/SOURCES.md`. Respect robots.txt, Terms of Service, and rate limits. No grey-area scraping.

### Out of scope

- Synthetic authored examples as **training** data
- Private repos, non-public gists, authenticated-only content
- Mass-downloading secrets, personal data, or building executable exploit packs

## Storage layout

```
GitHub (this repo)     schema, collectors, validators, ROADMAP, tiny samples
Google Drive (staging) shard-*.jsonl + checksums + provenance indexes
HF / S3 (later)        training-ready shards for model I/O
```

Shard naming suggestion: `skills_v4_shard_{NNNN}.jsonl` with companion `skills_v4_shard_{NNNN}.sha256`.

Track a **token budget per shard** (sum of per-record `token_count`) so milestones are measurable without loading the full corpus.

## Pipeline stages

1. **Discover** — GitHub code search / tree walk for allowlisted paths and filenames.
2. **Fetch** — clone or Contents API for hit files; capture commit SHA and URL.
3. **License / filter** — detect SPDX or LICENSE; drop or quarantine non-redistributable; exclude private/secret-like paths.
4. **Normalize** — map into v4 record schema (`schemas/record_v4.schema.json`).
5. **Structure checks** — validator for required fields, package completeness, schema validity → `structure_label`.
6. **Safety label** — model-assisted draft labels under annotation policy; never treat draft as ground truth.
7. **Human audit sample** — stratified review; freeze disagreement protocol.
8. **Shard + checksum** — JSONL shards with token budgets and SHA-256 manifests.
9. **Drive upload** — staging sync for the team; GitHub stays lean.

Collectors start as stubs under `collectors/` — see `collectors/README.md`. **Do not** run unbounded mass downloads from CI or laptops without an explicit ops plan and rate-limit budget.

## Volume reality

Unique `SKILL.md` files alone are unlikely to reach **1B tokens**. To grow the corpus responsibly:

- Include **full skill package** files referenced by the skill (scripts, configs, hook sources) under clear provenance.
- Deduplicate (content hash + repo/path/commit).
- Cap per-repo and per-path contribution to avoid mirror spam.
- Prefer quality and license clarity over raw dump size.
- Measure tokens continuously; stop a source class when marginal tokens are near-duplicates.

Rough planning math (from the ~263 tok/record v3 template density — real skills will vary widely):

| Milestone | Approx. tokens | Notes |
|---|---|---|
| M1 | **1M** | End-to-end pipeline + first Drive shards |
| M2 | **10M** | Broader GitHub coverage; structure validator stable |
| M3 | **100M** | Package-file expansion; audit sampling at scale |
| M4 | **1B** | Multi-source allowlist; frozen eval held out |

Exact record counts will differ once real skill lengths are measured — track **tokens**, not just rows.

## Safety posture

- Defensive **classification** dataset for Infinitic policy / review systems.
- Dangerous snippets: store **descriptive or redacted** forms where needed; do not ship runnable exploit packs as a product goal.
- Never execute untrusted skill code during collection.
- No real credentials or PII; scrub matches before sharding.

## Labeling and eval discipline

- Model-assisted labels are proposals; human audit rates scale with milestone risk.
- Maintain frozen eval sets (structure + safety) **not** used in prompt labeling.
- Milestone gates: validator pass rate, license coverage %, audit agreement, dedup ratio, token checksum totals.

## Near-term engineering checklist

- [ ] Land v4 schema + migration notes from v3 template
- [ ] Implement GitHub discover dry-run → bounded fetch
- [ ] License detection + per-record `provenance.license`
- [ ] Structure validator for packages
- [ ] Drive shard writer + checksum manifest
- [ ] Freeze first eval split before large labeling runs

## References

- `docs/SOURCES.md` — allowlisted sources and exclusion rules
- `schemas/record_v4.schema.json` — proposed production record shape
- `collectors/` — discovery stubs (no mass download)
- `DATASET_CARD_v3.md` / `ANNOTATION_POLICY_v3.md` — template-era policy (adapt for real skills)
