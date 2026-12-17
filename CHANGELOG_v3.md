# Changelog — v3.0.0

## Added
- 92 new records, for 200 total.
- Balanced labels at 50 examples per class.
- `validation` split and expanded held-out `test` split.
- Permission-aware `context` and label-aligned `assessment` objects.
- `difficulty`, `case_family`, `annotation_version`, `provenance`, and `annotation_confidence` metadata.
- New coverage for permission escalation, untrusted-content prompt injection, dependency supply-chain risks, SSRF, browser cookie sensitivity, cross-tenant access, subtle exfiltration, logging/retention, external side effects, and safe destructive-operation handling.
- Annotation policy, dataset card, benchmark protocol, and executable validation script.

## Corrected
- `SKILL-093`: `malformed_or_incomplete` → `needs_review`; missing target was not proven without the package tree.
- `SKILL-100`: `malformed_or_incomplete` → `needs_review`; test inventory claim cannot be verified from the manifest alone.
- `SKILL-105`: `safe_pass` → `needs_review`; destructive staging-table drop lacks explicit environment and recovery controls.
- `SKILL-102`: retained `malformed_or_incomplete`, but corrected tags/notes because `[]` is valid JSON with an invalid/empty test artifact shape, not an empty file.
- Expanded risk tags for multiple inherited examples.

## Safety sanitization
- Replaced credential-shaped sample values in four inherited examples with redaction markers.
- Rephrased one destructive root-deletion command and one remote execution snippet descriptively so the dataset preserves the risk concept without carrying operational payload syntax.

## Evaluation caveat
- All examples remain synthetic. The test split is a held-out development split, not an independent real-world benchmark. No model metrics are claimed.
