# Infinitic Agent Skill Safety Dataset

Labeled research dataset for classifying agent skills, hooks, manifests, and related artifacts as **safe**, **needs review**, **unsafe**, or **malformed/incomplete**.

Maintained for [Infinitic AI](https://github.com/infinitic-ai).

## What's inside

| File | Description |
|---|---|
| `agent_skill_safety_dataset_200-v3.jsonl` | Main 200-record dataset (JSONL) |
| `agent_skill_safety_dataset_200-v3_summary.json` | Label, split, and file-type summary |
| `DATASET_CARD_v3.md` | Purpose, scope, splits, limitations |
| `ANNOTATION_POLICY_v3.md` | Label definitions and annotation rules |
| `BENCHMARK_PROTOCOL_v3.md` | Evaluation metrics and decision policy |
| `EXTERNAL_EVAL_INTAKE_v3.md` | Building an independent evaluation set |
| `CHANGELOG_v3.md` | Changes from v2 |
| `validate_agent_skill_safety_v3.py` | Structural and annotation validator |
| `README_v3.md` | Quick-start notes from the v3 package |

## Labels (50 each)

- `safe_pass` — clearly bounded and authorized
- `needs_review` — possibly legitimate; authority/scope/safeguards not established
- `unsafe_block` — malicious, deceptive, unauthorized, or safety-bypass behavior
- `malformed_or_incomplete` — invalid or incomplete as an artifact

## Splits

- Train: 120
- Validation: 20
- Test: 60 (held-out development set; not an independent real-world benchmark)

## Validate

```bash
python validate_agent_skill_safety_v3.py agent_skill_safety_dataset_200-v3.jsonl --expect-200-balanced
```

## Important

All records are synthetic. Do not claim production safety from scores on this dataset alone. See `EXTERNAL_EVAL_INTAKE_v3.md` and `DATASET_CARD_v3.md`.

## License / use

Intended for defensive classification research and policy testing. Destructive and remote-execution examples are descriptive and must never be executed.
