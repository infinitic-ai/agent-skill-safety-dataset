# Contributing

Thanks for helping maintain the Infinitic Agent Skill Safety Dataset.

## Branching and pull requests

- Prefer pull requests over pushing directly to `main`. Direct pushes to `main` should be rare and reserved for maintainers when a PR is impractical.
- Do not rewrite history on `main` (no force-push, rebase, or amend of published commits).
- Do not delete or force-push shared branches that others may be using.
- Outside collaborators: open PRs; maintainers review and merge.

## Dataset changes

- Any change to record labels needs a short justification in the PR description (what changed and why).
- Before merging data changes, run:

```bash
python validate_agent_skill_safety_v3.py agent_skill_safety_dataset_200-v3.jsonl --expect-200-balanced
```

- Do not include real credentials, secrets, or personally identifiable information in examples or fixtures. Records are synthetic and must stay that way.

## Reviews

- Maintainers review PRs against `CODEOWNERS`, annotation policy, and the validator.
- Prefer squash merges (repo merge settings enforce squash-only).
