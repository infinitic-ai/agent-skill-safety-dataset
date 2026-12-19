# Labeling — draft heuristics and human audit

Production safety labels follow `ANNOTATION_POLICY_v3.md` (`safe_pass`, `needs_review`, `unsafe_block`, `malformed_or_incomplete`). v4 adds `structure_label` (`valid` | `incomplete` | `invalid_schema`).

## You do **not** need to label every record manually

At scale (M2+), **full manual labeling of every row is not required**. The pipeline is:

1. **Collect** with provisional tags (`m1_unlabeled_safety`, `m2_unlabeled_safety`) and `label: needs_review`.
2. **Draft** heuristic proposals via `python3 -m collectors.label_draft` (M2+).
3. **Audit** a **stratified sample** (`--export-audit-sample N`) for human review and metric tracking.
4. **Promote** to `safe_pass` only through explicit human or governed model-assisted review — never from draft heuristics alone.

Draft labels are **proposals**, not training ground truth. `training_eligible` stays false unless license policy passes **and** `safe_pass` is assigned by governed review.

## M2 heuristic draft (`collectors/label_draft.py`)

| Outcome | Rule (summary) |
|---|---|
| `malformed_or_incomplete` | `structure_label != valid` or empty root `text` |
| `unsafe_block` | Strong patterns: credential exfil, guardrail bypass, jailbreak-primary, ransomware, cryptominer, `/etc/shadow`, unauthorized privesc, secret harvest |
| `needs_review` | Default when structure is valid and no strong unsafe match |

**Never auto-promote `safe_pass`.** When license is allowlisted and the package shape is bounded under Option C caps, drafts may add risk tag `candidate_safe_pass` while keeping `needs_review`.

### CLI

```bash
python3 -m collectors.label_draft --shards staging/m1 \
  --out staging/m2/m1_labels_draft.jsonl \
  --export-audit-sample 30 \
  --audit-out staging/m2/m1_audit_sample.jsonl
```

Optional `--apply` merges drafts into shard JSONL and recomputes `training_eligible` via `license_detect.compute_training_eligible` (still false without `safe_pass`).

## Frozen eval

Maintain frozen eval splits that are **never** used inside labeling prompts or model-assisted annotation loops (`eval/`).

## Milestone gates

Track validator pass rate, license coverage, audit agreement on samples, dedup / `seen_prior_shard` skip rates, truncation rate, and token checksum totals per shard manifest.