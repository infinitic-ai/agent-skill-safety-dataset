# Collectors

Scaffolding for **discovering** real public **`SKILL.md` / `skill.md`** roots and (later) building **Option C** bounded packages. These scripts are not a mass-download pipeline.

## Decided policy: Option C (bounded)

1. Discover root: `SKILL.md` / `skill.md` only.
2. Include skill-folder siblings.
3. Follow references to **depth 2** (local relative paths, in-repo sibling skills, same-repo imports/scripts; optional allowlisted http(s) docs — conservative default).
4. Enforce hard caps per package (defaults below).
5. Record `resolved_refs`, `missing_refs`, provenance, `truncated_by_caps`, `token_count`.

See `ROADMAP.md` and `docs/SOURCES.md`.

## Principles

- Prefer `--dry-run` during development; never write large corpora from a casual local run.
- Use `GH_TOKEN` when set; **never print or commit the token**.
- Respect rate limits; stop on sustained `403` / `429`.
- Do **not** crawl whole repos without a SKILL.md root.

## Layout

| Path | Purpose |
|---|---|
| `github_skills_search.py` | Stub: print planned SKILL.md queries; optional tiny live sample. Package-bundle fetch is **not** implemented yet. |

## Default discovery queries

- `filename:SKILL.md`
- `filename:skill.md`

Broader SKILL.md path hints: `--include-broader` (default **OFF**).

## Planned package-bundle flags (future; not implemented)

When the Option C fetcher lands, expect configurable caps such as:

```bash
python collectors/github_skills_bundle.py \   # future
  --max-depth 2 \
  --max-files 50 \
  --max-bytes 2097152 \
  --max-tokens 50000
```

| Flag | Default | Meaning |
|---|---|---|
| `--max-depth` | `2` | Reference follow depth from root |
| `--max-files` | `50` | Max files per skill package |
| `--max-bytes` | `2097152` (2 MB) | Max total uncompressed bytes |
| `--max-tokens` | `50000` | Max approx tokens (chars÷4) |

Today’s stub only discovers roots; it does **not** fetch siblings or follow references.

## Usage (current stub)

```bash
# Print planned SKILL.md queries only (no network)
python collectors/github_skills_search.py --dry-run

# Optional: experimental SKILL.md path queries
python collectors/github_skills_search.py --dry-run --include-broader

# Optional: tiny live probe (capped hits, no corpus write)
python collectors/github_skills_search.py --live-sample --max-hits 5
```

Requires `GH_TOKEN` (or `gh` auth) for `--live-sample`.

## Out of scope here

- Writing Drive shards
- Safety / structure labeling
- Implementing full Option C fetch (depth/caps) — document only until built
- Cloning thousands of repos
- Primary crawl of hooks/manifests/AGENTS.md as discovery roots
