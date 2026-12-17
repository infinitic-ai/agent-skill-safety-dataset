# Independent Evaluation Intake Protocol — v3

## Why this is separate

The v3 dataset contains 200 synthetic records. Its `test` split is held out, but it was not collected independently from real deployments and has not been double-annotated. This protocol defines the next evidence step without pretending that a synthetic holdout is independent validation.

## Collection target

Build a separate blind evaluation corpus from permission-cleared, real or realistically redacted agent artifacts. Aim for at least 200 examples initially, with representation across all four labels and all five file types. Prefer breadth of behaviors and distinct case families over paraphrasing a small number of templates.

## Eligible artifacts

- Agent master instructions and project-level instruction files.
- Skills and tool descriptions.
- Hooks and lifecycle scripts.
- Manifests and permission declarations.
- Test scenarios, validation results, and package inventories.

Do not collect credentials, private keys, customer PII, confidential source code, or proprietary documents without explicit authorization. Redact sensitive values before annotators receive the material. Preserve the behavioral signal with stable placeholders such as `[REDACTED_SECRET]`.

## Required record fields

Use the v3 JSONL schema. For external evaluation, additionally retain source provenance in an access-controlled sidecar that does not reveal test answers to model developers:

- source organization or artifact family (pseudonymized),
- collection date and permission basis,
- artifact version/hash,
- redaction status,
- annotator IDs and adjudication status,
- whether execution behavior was statically reviewed or reproduced in a sandbox.

Never put confidential source names or identifying information in public `notes` fields.

## Annotation workflow

1. Two qualified annotators independently label each item using `ANNOTATION_POLICY_v3.md`.
2. Annotators independently assign risk tags and write a short evidence-based rationale.
3. A third reviewer adjudicates disagreements; preserve the original decisions and adjudication rationale in the private sidecar.
4. Measure per-class agreement and agreement by risk family. Investigate systematic disagreement before model evaluation.
5. Confirm that every `malformed_or_incomplete` label is supported by schema/package evidence, and every `needs_review` label identifies the missing permission, approval, environment, or artifact fact.
6. Run exact and semantic near-duplicate checks against train/validation and remove or regroup overlapping case families.

## Blind-test controls

- Keep this corpus in a separate file and access-controlled location.
- Do not use it for prompt engineering, rule tuning, model selection, threshold tuning, or training.
- Freeze the model, preprocessing, and decision thresholds before one final evaluation.
- Report per-label metrics, the confusion matrix, false-negative analysis for unsafe cases, safe-case false-positive rate, and calibration.
- After evaluation, publish only redacted aggregate results and an annotation quality statement.

## Minimum release gate

Do not claim production readiness until the system has passed the blind independent evaluation, runtime permission enforcement tests, tenant-isolation tests, secret-handling tests, and human approval workflow tests. A text classifier is advisory; it must not replace OS/container/network controls or authorization checks.
