# Collectors

Scaffolding for **discovering** real public **`SKILL.md` / `skill.md`** files. These scripts are not a mass-download pipeline.

## Principles

- Phase 1 source: **GitHub public** `SKILL.md` / `skill.md` only (see `docs/SOURCES.md`).
- Prefer `--dry-run` during development; never write large corpora from a casual local run.
- Use `GH_TOKEN` when set for authenticated GitHub API access; **never print or commit the token**.
- Respect rate limits; stop on sustained `403` / `429`.
- Do **not** crawl hooks, manifests, `AGENTS.md`, or test scenarios by default.

## Layout

| Path | Purpose |
|---|---|
| `github_skills_search.py` | Stub: print planned SKILL.md queries; optional tiny live sample |

## Default discovery queries

- `filename:SKILL.md`
- `filename:skill.md`

Broader patterns (for example `path:.cursor/skills`) are **off by default**. Pass `--include-broader` only for experimentation; even then, collectors should still filter to files named `SKILL.md` / `skill.md`.

## Usage

```bash
# Print planned SKILL.md queries only (no network)
python collectors/github_skills_search.py --dry-run

# Optional: show broader experimental queries too (still no crawl of hooks/manifests)
python collectors/github_skills_search.py --dry-run --include-broader

# Optional: tiny live probe (capped hits, no corpus write)
python collectors/github_skills_search.py --live-sample --max-hits 5
```

Requires `GH_TOKEN` (or `gh` auth) for `--live-sample`.

## Out of scope here

- Writing Drive shards
- Safety / structure labeling
- Cloning thousands of repos
- Primary crawl of hooks, manifests, AGENTS.md, test scenarios
- Non-GitHub registries (wait for `docs/SOURCES.md` allowlist rows)
