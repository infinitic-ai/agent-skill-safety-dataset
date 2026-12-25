# Discovery progress log

**Purpose:** This file records discovery status updates for collaborators. Append a new dated entry at the top whenever discovery status changes materially. Do not put tokens, credentials, or seed dumps in this file. Checkpoint seed counts are provisional until a platform finishes and writes its `*_seeds.json` file.

---

## 2026-12-25 — snapshot 2026-12-25T15:29:10Z

**Collection:** Not started. Option C collection is separate and still GitHub-only.

### skills.sh

Stopped by user request on 2026-12-25 because the scan was not producing a finished result. Checkpoint kept for resume reference; no new work on this platform unless explicitly restarted.

| Field | Value |
|---|---|
| processed | 6032 |
| seeds (checkpoint) | 4632 |
| updated_at | 2026-12-25T12:36:37.684775+00:00 |
| done | false |
| seed file | not written (scan did not finish) |

### npm

| Field | Value |
|---|---|
| status | running |
| processed | 463 |
| seeds (checkpoint) | 11970 |
| updated_at | 2026-12-25T15:29:06.971777+00:00 |
| done | false |
| seed file | not written yet |

### pypi

Not started (no checkpoint).

### huggingface

Not started (no checkpoint).

### gitlab

Not started (no checkpoint).

### codeberg

Not started (no checkpoint). Planned only if anonymous repo search returns HTTP 200.

### Next planned discovery order

After npm finishes: **pypi** → **huggingface** → **gitlab** → **codeberg** (one platform at a time). Codeberg runs only if `GET https://codeberg.org/api/v1/repos/search?q=SKILL.md&limit=1` returns 200.

**Driver:** `run_remaining_discovery.py` in tmux (`platform-discovery-remaining`); skills.sh excluded.