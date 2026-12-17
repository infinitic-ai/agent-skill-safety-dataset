# Sources — allowlist and exclusion policy

Rules for collecting **real public** agent skills and related artifacts into the Infinitic Agent Skill Safety Dataset.

This document is normative for collectors. If a source is not listed here (or explicitly approved in a dated amendment), **do not collect it**.

## Allowlisted source classes

### Phase 1 — GitHub (public only)

| Class | Examples | Notes |
|---|---|---|
| Skill markdown | `SKILL.md`, `skill.md` | Primary discovery targets |
| Cursor skill packages | `.cursor/skills/**` | Include package companions when referenced |
| Agent instruction packs | `AGENTS.md`, `agent.md` when skill-like | Capability / tool instruction docs |
| Hooks | hook scripts / hook configs tied to skills | Provenance must link to parent skill when possible |
| Manifests | skill / agent manifests (JSON, YAML, TOML) | Structure labeling critical |
| Package companions | scripts, configs referenced by the skill | Same repo + clear path; dedupe |

Discovery methods: GitHub code search, repository tree walks, shallow clones of **public** repos only. See `collectors/`.

### Later phases — explicit allowlist only

Add rows here **before** any collector points at them. Examples of *candidate* classes (not approved until filled in):

| Class | Host / registry | Robots / ToS reviewed | Owner sign-off | Date |
|---|---|---|---|---|
| _(none yet)_ | | | | |

Respect robots.txt, published Terms of Service, API rate limits, and crawl-delay norms. Prefer official APIs over HTML scraping.

## Exclusion rules

Do **not** ingest:

- Private repositories, internal mirrors, or content behind login
- Gists or repos marked private / embargoed
- Paths that look like secrets stores (`.env`, `credentials.json`, `*.pem`, key material)
- Personal data dumps, customer exports, chat logs with PII
- Paywalled or license-gated content without redistribution rights
- Malware corpora packaged as executable exploit kits (defensive **descriptions** / redactions only if ever needed)
- Synthetic rows generated for training (v3 template is schema demo only)

When uncertain, **skip** and log a quarantine reason — do not include in training shards.

## License policy (placeholder)

Default behavior until legal review finalizes redistribution terms:

1. **Record** SPDX identifier or license expression when detectable (`LICENSE`, `LICENSE.md`, package manifest, SPDX headers).
2. Store on every record under `provenance.license` (see v4 schema). Use `UNKNOWN` when undetectable; prefer quarantine over silent omit.
3. **Prefer OSI-permissive** licenses (MIT, Apache-2.0, BSD-2/3-Clause, ISC, etc.) for shards intended for redistribution or public training mirrors.
4. Copyleft / source-available / custom licenses: keep in a separate quarantine index until redistribution policy is decided; do not mix into permissive training shards by default.
5. “No license” public code: treat as **non-redistributable** for packaged dataset release unless counsel says otherwise; may still be used for internal research if ToS allows — flag explicitly.

This section is a **policy placeholder**, not legal advice. Update after Infinitic counsel / owner review.

## Provenance requirements

Every collected file must carry enough provenance to audit later:

- Source type (`github` | future allowlisted types)
- Canonical URL
- Repo (org/name) when applicable
- Path within repo
- Commit SHA (immutable reference)
- License string
- `retrieved_at` (UTC ISO-8601)

See `schemas/record_v4.schema.json`.

## Rate limits and politeness

- Use `GH_TOKEN` when present for higher GitHub API quotas; never log or commit the token.
- Back off on `403` / `429`; stop collectors on sustained limit errors.
- Cap concurrent clones; prefer Contents API for single-file hits during discovery.
- No unbounded “download everything” jobs from this repository’s default scripts.
