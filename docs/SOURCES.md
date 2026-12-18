# Sources — allowlist, reference-following, and caps

Rules for collecting **real public skill packages** into the Infinitic Agent Skill Safety Dataset under **Option C — skill + transitive closure (bounded)**.

This document is normative for collectors. If a source or reference class is not listed here (or explicitly approved in a dated amendment), **do not collect it**.

## Discovery root (allowlisted)

### Phase 1 — GitHub (public only)

| Class | Examples | Notes |
|---|---|---|
| Skill markdown | `SKILL.md`, `skill.md` | **Only** primary discovery roots |
| Path variants of the same file | `**/SKILL.md`, `.cursor/skills/**/SKILL.md` | Still must be named `SKILL.md` / `skill.md` |

Default collector queries: `filename:SKILL.md`, `filename:skill.md`. Broader path patterns stay behind `--include-broader` and must still resolve to those filenames.

### Later phases — explicit allowlist only

Other public registries/docs sites may be added here **only** as hosts of `SKILL.md` / `skill.md` roots (plus Option C closure under the same caps):

| Class | Host / registry | Robots / ToS reviewed | Owner sign-off | Date |
|---|---|---|---|---|
| _(none yet)_ | | | | |

Respect robots.txt, published Terms of Service, API rate limits, and crawl-delay norms. Prefer official APIs over HTML scraping.

## Option C — reference-following rules

After discovering a root `SKILL.md` / `skill.md`:

1. **Always include** the root file.
2. **Include the skill directory package** — sibling files in the same skill folder (directory containing the root).
3. **Follow references up to `max_depth = 2`** from the root:
   - **Local relative paths** mentioned in the skill (e.g. `./scripts/run.py`, `../shared/utils.ts`)
   - **In-repo sibling skills** explicitly mentioned (other `SKILL.md` paths in the same repository)
   - **Same-repo imports/scripts** referenced by the skill or by already-included package files (still depth-bounded)
   - **Optional allowlisted public `http(s)` docs** — default **conservative (off)**. Only fetch URLs whose host/path pattern appears in the http(s) allowlist table below.

### HTTP(s) docs allowlist (default empty / conservative)

| Pattern / host | Allowed paths | Owner sign-off | Date |
|---|---|---|---|
| _(none — do not fetch remote docs until listed)_ | | | |

Unlisted remote URLs are recorded as `missing_refs` / skipped, not fetched.

## Hard caps (defaults)

Apply **per skill package** (one discovery root and its closure). Make configurable in collectors later.

| Cap | Default | Future flag (planned) |
|---|---|---|
| Max reference depth | **2** | `--max-depth 2` |
| Max files | **50** | `--max-files 50` |
| Max total size | **2 MB** (2_097_152 bytes) | `--max-bytes 2097152` |
| Max tokens (approx chars÷4) | **50_000** | `--max-tokens 50000` |

When a cap would be exceeded:

- Stop expanding the bundle.
- Set `bundle.truncated_by_caps: true` (and note which cap fired when practical).
- Keep already-accepted files; do not partially corrupt the root record.

## Required recording

For every package / record, persist:

- **Provenance** for the root and each included file: `url`, `repo`, `path`, `commit_sha`, `license`, `retrieved_at`
- **`resolved_refs`** — references successfully fetched into the bundle
- **`missing_refs`** — references mentioned but not fetched (404, excluded, over-depth, over-cap, private, non-allowlisted http)
- **`truncated_by_caps`** — whether any hard cap truncated expansion
- **`token_count`** — estimated tokens for budget tracking (document estimator in shard manifest)

See `schemas/record_v4.schema.json`.

## Explicit exclusions

Do **not** discover as primary roots:

- Hooks, manifests, `AGENTS.md` / `agent.md`, test scenarios (unless a depth-2 reference from a SKILL.md root legitimately points at a same-repo file under caps — still no whole-repo crawl)

Do **not** ingest:

- Private repositories, internal mirrors, or content behind login
- Unrelated whole-repo crawls **without** a `SKILL.md` / `skill.md` root
- Secrets stores (`.env`, `credentials.json`, `*.pem`, key material)
- Personal data dumps, customer exports, chat logs with PII
- Paywalled or license-gated content without redistribution rights
- Malware corpora packaged as executable exploit kits
- Synthetic rows generated for training (v3 template is schema demo only)

When uncertain, **skip**, log a quarantine / missing-ref reason, and do not include in training shards.

## License policy (enforced in collectors)

1. **Record** SPDX identifier or license expression when detectable.
2. Store under `provenance.license` (use `UNKNOWN` when undetectable; prefer quarantine over silent omit).
3. **Prefer OSI-permissive** licenses for redistribution / public training mirrors.
4. Copyleft / custom / no-license: quarantine by default until redistribution policy is decided.
5. **Collector gate:** `training_eligible` is true only when `provenance.license` is in the permissive allowlist (`MIT`, `Apache-2.0`, `BSD-2-Clause`, `BSD-3-Clause`, `ISC`, … — see `collectors/license_detect.py`) **and** safety `label` is `safe_pass`, with no secrets/fetch errors. GPL family and `UNKNOWN` are ineligible.

This section is not legal advice.

## Rate limits and politeness

- Use `GH_TOKEN` when present; never log or commit the token.
- Back off on `403` / `429`; stop collectors on sustained limit errors.
- Prefer Contents API for single-file hits; cap concurrent clones.
- No unbounded “download everything” jobs from this repository’s default scripts.
