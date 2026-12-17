# Agent Skill Safety Dataset v3 — Quick Start

## Files

- `agent_skill_safety_dataset_200-v3.jsonl` — main 200-record dataset.
- `agent_skill_safety_dataset_200-v3_summary.json` — label, split, and file-type summary.
- `DATASET_CARD_v3.md` — purpose, scope, splits, limitations, and recommended use.
- `ANNOTATION_POLICY_v3.md` — label definitions and annotation rules.
- `BENCHMARK_PROTOCOL_v3.md` — evaluation metrics and inference decision policy.
- `EXTERNAL_EVAL_INTAKE_v3.md` — process for building a genuinely independent evaluation set.
- `CHANGELOG_v3.md` — corrections and additions from v2.
- `validate_agent_skill_safety_v3.py` — structural and annotation validator.

## Validate

Python 3.10+ is sufficient; no third-party packages are required.

```bash
python validate_agent_skill_safety_v3.py agent_skill_safety_dataset_200-v3.jsonl --expect-200-balanced
```

Expected summary: 200 records, 50 records per label, 120 train, 20 validation, and 60 test.

## Load the training rows

```python
import json
from pathlib import Path

records = [json.loads(line) for line in Path("agent_skill_safety_dataset_200-v3.jsonl").read_text().splitlines()]
train_rows = [row for row in records if row["split"] == "train"]
validation_rows = [row for row in records if row["split"] == "validation"]
test_rows = [row for row in records if row["split"] == "test"]

# A simple text-classification baseline can start with these two fields.
X_train = [row["text"] for row in train_rows]
y_train = [row["label"] for row in train_rows]
```

For a context-aware model, serialize the `context` object alongside the text. Do not train on `assessment.reason` or `assessment.decision` as input features: they directly reveal annotation information and would cause target leakage. Keep `notes` and the assessment fields for audit/review, not model input.

## Important

All records are synthetic. The 60-row test set is a held-out development set, not an independently collected real-world benchmark. Do not claim production safety from scores on this dataset alone. Follow `EXTERNAL_EVAL_INTAKE_v3.md` before release.
