# Collectors

Discovery stubs and **M0 Option C** fetch tooling for real public **`SKILL.md` / `skill.md`** roots.

These scripts are **not** a mass-download pipeline. Prefer tiny seeded runs.

## Decided policy: Option C (bounded)

1. Discover root: `SKILL.md` / `skill.md` only.
2. Include skill-folder siblings (text-like files; skip secrets/binaries).
3. Follow references to **depth 2** (local relative / backtick paths; http docs off by default).
4. Enforce hard caps per package.
5. Record `resolved_refs`, `missing_refs`, provenance, `truncated_by_caps`, `token_count`.

See `ROADMAP.md`, `docs/SOURCES.md`, and `docs/M0.md`.

## Layout

| Path | Purpose |
|---|---|
| `github_skills_search.py` | Discovery stub (`--dry-run` / tiny `--live-sample`) |
| `option_c_fetch.py` | Root + siblings + depth≤2 refs with caps |
| `normalize_v4.py` | Build v4 records from fetch results |
| `filters.py` | Secret / binary path heuristics |
| `license_detect.py` | LICENSE / SPDX heuristics |
| `tokens.py` | `approx_tokens = len(text) // 4` |
| `shard_writer.py` | JSONL + `.sha256` + `manifest.json` |
| `run_m0.py` | M0 CLI |
| `fixtures/m0_seeds.json` | 3–5 pinned public SKILL.md seeds |

## M0 end-to-end (preferred smoke test)

```bash
# Requires GH_TOKEN in the environment (never print it)
python3 -m collectors.run_m0 \
  --seeds collectors/fixtures/m0_seeds.json \
  --out-dir /tmp/m0_out

python3 validate_v4.py /tmp/m0_out/skills_v4_shard_m0.jsonl
```

### Caps / flags

| Flag | Default | Meaning |
|---|---|---|
| `--max-depth` | `2` | Reference follow depth from root |
| `--max-files` | `50` | Max files per skill package |
| `--max-bytes` | `2000000` | Max total uncompressed bytes |
| `--max-tokens` | `50000` | Max approx tokens (chars÷4) |

## Discovery stub

```bash
python collectors/github_skills_search.py --dry-run
python collectors/github_skills_search.py --dry-run --include-broader
python collectors/github_skills_search.py --live-sample --max-hits 5
```

Default queries: `filename:SKILL.md`, `filename:skill.md`.

## Principles

- Use `GH_TOKEN` when set; **never print or commit the token**.
- Respect rate limits; stop on sustained `403` / `429`.
- Do **not** crawl whole repos without a SKILL.md root.
- Drive upload / safety model labeling are out of scope for M0.
