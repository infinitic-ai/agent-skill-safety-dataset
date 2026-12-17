# Contributing

Thanks for helping maintain the Infinitic Agent Skill Safety Dataset.

## Who does what

| Role | Who | Responsibility |
|---|---|---|
| Contributor | Outside collaborators (e.g. `@sultanbjan-bit`) | Open PRs from feature branches |
| Code owner / approver | `@HammadHARahim` | Review and **approve** PRs |
| Merger | Maintainers / repo admins (`@HammadHARahim`) | Squash-merge to `main` after approval |

**Normal path:** Sultan (or other collaborators) opens the PR → Hammad approves as code owner → Hammad (or another admin) merges.

Do **not** treat “contributor approves the code owner’s PR” as the normal workflow. Code owners should not depend on outside collaborators to unblock their own reviews.

## Branching and pull requests

- Prefer pull requests over pushing directly to `main`. Direct pushes to `main` should be rare.
- Do not rewrite history on `main` (no force-push, rebase, or amend of published commits).
- Do not delete or force-push shared branches that others may be using.
- Outside collaborators: **open PRs**; `@HammadHARahim` reviews/approves; only maintainers/admins **merge**.

## Dataset changes

- Any change to record labels needs a short justification in the PR description (what changed and why).
- Before merging data changes, run:

```bash
python validate_agent_skill_safety_v3.py agent_skill_safety_dataset_200-v3.jsonl --expect-200-balanced
```

- Do not include real credentials, secrets, or personally identifiable information in examples or fixtures.

## Reviews and merges

- `CODEOWNERS` requires review from `@HammadHARahim` on all paths (ruleset: require code owner review + 1 approving review).
- Prefer squash merges (repo merge settings enforce squash-only).
- Repository admins may bypass the ruleset when necessary (for example a self-authored PR that cannot receive a code-owner self-approval). Prefer the normal approve path whenever someone else authored the PR.
