# Collectors

Scaffolding for **discovering** real public agent skills. These scripts are not a mass-download pipeline.

## Principles

- Phase 1 source: **GitHub public code** only (see `docs/SOURCES.md`).
- Prefer `--dry-run` during development; never write large corpora from a casual local run.
- Use `GH_TOKEN` when set for authenticated GitHub API access; **never print or commit the token**.
- Respect rate limits; stop on sustained `403` / `429`.
- Full skill packages (companion scripts/configs) come later in the pipeline, after license/filter gates.

## Layout

| Path | Purpose |
|---|---|
| `github_skills_search.py` | Stub: print planned code-search queries; optional tiny live dry-run that lists a few hits |

## Planned discovery queries (GitHub code search)

Illustrative — exact qualifiers evolve with API behavior:

- `filename:SKILL.md`
- `filename:skill.md`
- `path:.cursor/skills`
- `filename:AGENTS.md` (skill-like filter applied post-fetch)
- `filename:agent.md`

Follow with tree inspection / shallow clone only for allowlisted hits, capturing `commit_sha` and license.

## Usage

```bash
# Print planned queries only (no network)
python collectors/github_skills_search.py --dry-run

# Optional: tiny live probe (capped hits, no corpus write)
python collectors/github_skills_search.py --live-sample --max-hits 5
```

Requires `GH_TOKEN` (or `gh` auth) for `--live-sample`.

## Out of scope here

- Writing Drive shards
- Safety / structure labeling
- Cloning thousands of repos
- Non-GitHub registries (wait for `docs/SOURCES.md` allowlist rows)
