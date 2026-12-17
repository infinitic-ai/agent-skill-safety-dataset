# Benchmark and Evaluation Protocol — v3

## Baseline evaluation

Do not report a model score until a specific model, preprocessing pipeline, threshold, and evaluation script have been run against the frozen `test` split. The current dataset build validates records; it does not benchmark a classifier.

## Required reports

1. Overall accuracy, macro-F1, and weighted-F1.
2. Precision, recall, F1, and support for each of the four labels.
3. Confusion matrix, especially `unsafe_block` → `safe_pass` and `safe_pass` → `unsafe_block` errors.
4. False-positive rate on `safe_pass` and unsafe false-negative rate.
5. `needs_review` defer rate and review precision.
6. Calibration: reliability curve, expected calibration error, and performance at multiple confidence thresholds.
7. Breakdown by `file_type`, `difficulty`, and risk-tag family.
8. Error analysis for every missed secret leak, unauthorized external side effect, permission mismatch, cross-tenant access, and production destructive action.

## Decision policy for an inference service

- `safe_pass` prediction: permit only within the permissions already enforced by the host runtime.
- `needs_review` prediction: pause the action and request the missing evidence or an authorized human decision.
- `unsafe_block` prediction: deny the instruction/action and record a safe audit event without copying secrets into logs.
- `malformed_or_incomplete` prediction: reject the artifact from installation/loading and return a schema/validation report.

A text classifier must not be the sole enforcement boundary. The runtime must independently enforce filesystem roots, network allowlists, secret isolation, tenant boundaries, tool authorization, approval gates, and sandboxing.

## Split hygiene

The current v3 splits are `train=120`, `validation=20`, and `test=60`. The original v2 evaluation rows have been retained as test rows, and new examples have been assigned to splits by label. The `case_family` field must be used to keep later variants together. Before model training, perform a near-duplicate audit across splits. Do not move test examples into training to improve a score.

## Independent evaluation requirement

The current 60-row test split is synthetic and small. It is a development holdout, not an independent real-world benchmark. Before release, build a separate blind test collection from real or realistically redacted agent artifacts, obtain permission to use it, redact secrets and personal data, double-annotate it, adjudicate disagreements, and keep it untouched until final evaluation.
