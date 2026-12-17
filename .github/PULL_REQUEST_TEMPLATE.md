## Summary

<!-- What changed and why. For label changes, include a short justification. -->

## Checklist

- [ ] Validator passed:
  ```bash
  python validate_agent_skill_safety_v3.py agent_skill_safety_dataset_200-v3.jsonl --expect-200-balanced
  ```
  (or N/A — no dataset / schema data changes)
- [ ] No secrets, real credentials, or PII in examples or diffs
- [ ] Label or annotation changes are justified in this PR description
- [ ] Docs updated if the schema, splits, or label definitions changed (`DATASET_CARD_v3.md`, `ANNOTATION_POLICY_v3.md`, `CHANGELOG_v3.md`, etc.)
