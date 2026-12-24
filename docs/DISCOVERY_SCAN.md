# Full-scale discovery scan

The pagination and checkpoint path is implemented. Do not start the scan until asked.

Discovery keeps a seed only when the file basename is exactly `SKILL.md` or `skill.md`. This covers discovery. Option C collection stays a separate step. GitHub-resolved seeds can be collected later with the current fetcher. GitLab, Hugging Face, Codeberg, npm-hosted, and PyPI-hosted seeds still need a host-aware fetcher before collection.

`collectors/platform_discover.py --discover --max-results 50` remains a capped sample. A full scan is one platform at a time:

```bash
python3 collectors/platform_discover.py --discover --full \
  --platform skills_sh \
  --out /tmp/skills_sh_seeds.json \
  --checkpoint /tmp/skills_sh.checkpoint.json
```

`--full` requires exactly one `--platform`, `--out`, and `--checkpoint`. The checkpoint records processed candidates and confirmed seeds so a stopped scan can resume. Sample runs without `--full` keep the earlier caps.

Measured on 2026-12-23, unless noted:

| Platform | Candidate pool seen today | What the current CLI does |
|---|---|---|
| skills.sh | `sitemap-skills-1.xml` and `sitemap-skills-2.xml`, 10,000 `<loc>` entries each | Sample stops at the cap. `--full` reads every skill sitemap and caches GitHub trees. |
| npm | `SKILL.md` registry search `total` 13,021 | Sample reads the first page, `size` at most 20. `--full` pages `SKILL.md` and `skill.md` with `size=250`. |
| PyPI | Simple index 975,964 projects; 1,557 names contain `skill` | Sample stops at the cap. `--full` checks every name that contains `skill`. |
| Hugging Face | Full-text `SKILL.md` estimate 899 | Sample reads the first page. `--full` pages with `limit` and `skip`. |
| GitLab | Project search `SKILL.md` 42, `skill.md` 42, `agent skills` 552 | Sample reads at most 5 pages per query. `--full` follows `x-next-page` and switches to keyset if the offset limit is hit. |
| Codeberg | Anonymous `GET /api/v1/repos/search` returns HTTP 429 | Sample falls back to a bounded owner walk. `--full` pages repo search only and stays pending while search is blocked. |

## Shared rules

- Use the official APIs and public sitemaps already allowlisted in `docs/SOURCES.md`.
- Honor robots.txt, crawl-delay, and rate limits. Do not scrape HTML search pages or follow bot-challenge redirects.
- Keep `GH_TOKEN` on the collector for GitHub tree confirmation. Never print tokens.
- Write one seed file per platform, plus a checkpoint of the last page, offset, or sitemap URL.
- Dedupe by `host`, `repo`, and `path`.
- Run one platform at a time. Stop a platform on a sustained 403 or 429 after backoff.
- Do not collect, label, or upload during the discovery scan.

## Order

1. skills.sh, because the sitemap is enumerable and confirmation lands on GitHub.
2. npm, then PyPI. Many packages resolve to a public GitHub repo.
3. Hugging Face.
4. GitLab.
5. Codeberg, only after repo search responds.

## skills.sh

Read `https://www.skills.sh/sitemap.xml`, then every `sitemap-skills-*.xml`. Confirm each sitemap slug against the GitHub tree and keep the matching `SKILL.md` path.

The two skill sitemaps currently list 20,000 URLs. Many URLs share a repository, so `--full` caches each GitHub tree. Use `GH_TOKEN`. Skip sitemap rows that are not `owner/repo/slug`. Do not call `/api/` or `/search`.

Output host is `github` when the file is confirmed there.

## npm

`--full` pages `GET https://registry.npmjs.org/-/v1/search` with `text=SKILL.md` and `text=skill.md`, `size=250`, and increasing `from`, until a page is empty or the API rejects the offset. The 2026-12-23 `SKILL.md` search reported `total` 13,021.

For each package, read the packument, confirm a public source repo when the URL is GitHub, GitLab, or Codeberg, and otherwise list the tarball. Keep a seed only after the skill filename is confirmed.

## PyPI

`--full` downloads `https://pypi.org/simple/` once with the Simple JSON Accept header. The 2026-12-23 index was about 48 MB and listed 975,964 projects. Keep the 1,557 names that contain `skill`. For each name, read `/pypi/{name}/json`, confirm a source repo when possible, and otherwise inspect the sdist.

This name filter misses packages whose names do not contain `skill`. PyPI HTML search stays out of scope. Record that recall limit in the scan summary.

## Hugging Face

`--full` pages `GET https://huggingface.co/api/search/full-text` for `SKILL.md` and `skill.md` with `limit` and `skip`. `skip=2` returned later hits on 2026-12-23, and the `SKILL.md` estimate was 899.

Full-text hits include README and dataset-card mentions. Open each public repo tree and keep the hit only when a `SKILL.md` or `skill.md` file is present. Skip private and gated repos. Do not treat a card mention as a root.

## GitLab

GitLab.com has no usable global filename search for this collector. `--full` pages public project search for `SKILL.md`, `skill.md`, and `agent skills`, then reads each candidate tree to exhaustion.

On 2026-12-23 those searches reported 42, 42, and 552 projects. Follow `x-next-page`. If an unauthenticated offset passes GitLab's project-list limit, continue with keyset pagination.

A project whose name, path, and description omit those query strings will not appear. Tree confirmation is still required, because a metadata match is not a skill root.

## Codeberg

`--full` uses `GET /api/v1/repos/search` and pages it, with `limit` at most 50. Send `CODEBERG_TOKEN`, `FORGEJO_TOKEN`, or `GITEA_TOKEN` when one is set. Wait 2 seconds between Codeberg calls. A full Codeberg scan does not fall back to the owner walk.

On 2026-12-23, anonymous search returned HTTP 429 with the Codeberg search-block message, while repo metadata, owner repo lists, user search, org listing, and git trees still returned 200. The baseline rate-limit header was nearly unused, so retrying the same anonymous search does not clear the block. No Codeberg token was set on the collector.

The bounded owner walk is a fallback for a sample. It is not the full scan. Codeberg listed 28,086 organizations, and a one-letter user search already reported more than 100,000 matching users. At crawl-delay 2, listing those owners and then reading trees is not a practical substitute for repo search. Organization pages 6 through 10 had no repository whose name, description, or topics contained `skill`. A tiny live sample after the fallback returned 0 confirmed seeds.

Start the Codeberg full scan only when repo search returns 200. If search is still blocked and no token is available, leave Codeberg pending and scan the other platforms.

## Implemented before any scan

These changes are in `collectors/platform_discover.py`. They do not start the scan:

- `--full` removes the sample caps and pages each platform to exhaustion or to a recorded API limit.
- `--checkpoint` records processed candidates and confirmed seeds so a stopped scan can resume.
- GitLab tree paging continues until the tree ends when `--full` is set.
- Codeberg git trees page while a recursive tree is truncated or a page is full, up to 50 pages.
- A truncated GitHub recursive tree is walked one directory at a time.
- GitHub confirmation still sends `GH_TOKEN` when it is set.

## What this scan does not do

- It does not start Option C collection.
- It does not make GitLab, Hugging Face, or Codeberg seeds collectable.
- It does not replace GitHub code search, which remains the main discovery path for GitHub itself.
