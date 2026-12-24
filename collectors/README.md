# Collectors

**M0** smoke test, **M1** (~1M tokens), and **M2** (~10M tokens) discovery + multi-shard Option C fetch for real public **`SKILL.md` / `skill.md`** roots.

Prefer seeded / budgeted runs with rate-limit backoff — not an unbounded crawl.

## Decided policy: Option C (bounded)

1. Discover root: `SKILL.md` / `skill.md` only.
2. Include skill-folder siblings (text-like files; skip secrets/binaries).
3. Follow references to **depth 2** (markdown links + explicit `./` / `../` paths; http docs off by default).
4. Enforce hard caps per package.
5. Record `resolved_refs`, `missing_refs`, provenance, `truncated_by_caps`, `token_count`.

See `ROADMAP.md`, `docs/SOURCES.md`, `docs/M0.md`, `docs/M1.md`, and `docs/M2.md`.

## Layout

| Path | Purpose |
|---|---|
| `github_skills_search.py` | GitHub discovery (`--dry-run` / `--live-sample` / `--discover` → seeds JSON) |
| `platform_discover.py` | GitLab, Codeberg, Hugging Face, npm, PyPI, and skills.sh discovery. Keeps only confirmed `SKILL.md` / `skill.md` roots |
| `option_c_fetch.py` | Root + siblings + depth≤2 refs with caps (+ rate-limit backoff) |
| `normalize_v4.py` | Build v4 records from fetch results |
| `filters.py` | Secret / binary path heuristics + dedupe |
| `license_detect.py` | LICENSE / SPDX heuristics |
| `tokens.py` | `approx_tokens = len(text) // 4` |
| `shard_writer.py` | JSONL + `.sha256` + `manifest.json` |
| `run_m0.py` | M0 CLI (tiny seeded smoke) |
| `run_m1.py` | M1 CLI (multi-shard, `--target-tokens`) |
| `batch_collect.py` | Shared multi-shard engine (`load_seeds`, `load_seen_keys`, `run_batch`) |
| `run_m2.py` | M2 CLI (default 10M tokens, `--seen-shards`) |
| `label_draft.py` | Heuristic draft safety labels + audit sample export |
| `fixtures/m0_seeds.json` | 3–5 pinned public SKILL.md seeds |
| `fixtures/m1_seeds.json` | Discovery output for M1 (generated) |
| `fixtures/m2_seeds.json` | Broader discovery output for M2 (generated) |

## M0 end-to-end (smoke test)

```bash
# Requires GH_TOKEN in the environment (never print it)
python3 -m collectors.run_m0 \
  --seeds collectors/fixtures/m0_seeds.json \
  --out-dir /tmp/m0_out

python3 validate_v4.py /tmp/m0_out/skills_v4_shard_m0.jsonl
```

## M1 discover + batch collect (~1M tokens)

```bash
python3 collectors/github_skills_search.py --discover \
  --out collectors/fixtures/m1_seeds.json --max-results 500

python3 -m collectors.run_m1 \
  --seeds collectors/fixtures/m1_seeds.json \
  --out-dir /tmp/m1_out \
  --target-tokens 1000000 \
  --shard-max-tokens 40000 \
  --shard-max-records 50 \
  --sleep 0.5
```

See `docs/M1.md` for Drive staging under `staging/m1/`.

## M2 discover + batch collect (~10M tokens)

```bash
python3 collectors/github_skills_search.py --discover \
  --out collectors/fixtures/m2_seeds.json \
  --max-results 2000 --include-broader --sleep 2.0

python3 -m collectors.run_m2 \
  --seeds collectors/fixtures/m2_seeds.json \
  --out-dir /tmp/m2_out \
  --seen-shards staging/m1 \
  --target-tokens 10000000 \
  --shard-max-tokens 40000 \
  --shard-max-records 50 \
  --sleep 0.5
```

Draft labeling: `docs/LABELING.md`, `docs/M2.md`.

### Caps / flags

| Flag | Default | Meaning |
|---|---|---|
| `--max-depth` | `2` | Reference follow depth from root |
| `--max-files` | `50` | Max files per skill package |
| `--max-bytes` | `2000000` | Max total uncompressed bytes |
| `--max-tokens` | `50000` | Max approx tokens (chars÷4) per package |
| `--target-tokens` | `1000000` | M1 run stop budget (sum of record tokens) |
| `--shard-max-tokens` | `40000` | Flush shard when buffer hits this |
| `--shard-max-records` | `50` | Flush shard when buffer hits this |

## Discovery

```bash
python collectors/github_skills_search.py --dry-run
python collectors/github_skills_search.py --dry-run --include-broader
python collectors/github_skills_search.py --live-sample --max-hits 5
python collectors/github_skills_search.py --discover --out collectors/fixtures/m1_seeds.json --max-results 500
```

Default queries: `filename:SKILL.md`, `filename:skill.md`.

Other allowlisted hosts (`docs/SOURCES.md`):

```bash
python3 collectors/platform_discover.py --dry-run
python3 collectors/platform_discover.py --live-sample --max-hits 2
# Full discovery is a separate run; start it only when asked.
# The per-platform plan is docs/DISCOVERY_SCAN.md.
# python3 collectors/platform_discover.py --discover --out /tmp/platform_seeds.json --max-results 50
# python3 collectors/platform_discover.py --discover --full --platform npm \
#   --out /tmp/npm_seeds.json --checkpoint /tmp/npm.checkpoint.json
```

Non-GitHub seeds are discovery output. Option C fetch still accepts GitHub seeds only.

Codeberg repo search currently returns HTTP 429 for anonymous clients. `platform_discover.py` sends `CODEBERG_TOKEN`, `FORGEJO_TOKEN`, or `GITEA_TOKEN` when one is set, and otherwise falls back to a bounded owner listing for a sample. `--full` pages repo search only and leaves Codeberg pending while search is blocked. Do not start that scan unless asked.

## Principles

- Use `GH_TOKEN` when set; **never print or commit the token**.
- Respect rate limits; collectors back off on `403` / `429` and may finish with partial progress.
- Do **not** crawl whole repos without a SKILL.md root.
- M2 adds `label_draft.py` for heuristic drafts; human audit is sample-based (`docs/LABELING.md`).
