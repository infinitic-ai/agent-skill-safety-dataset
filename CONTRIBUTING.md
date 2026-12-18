# Contributing

Thanks for helping maintain the Infinitic Agent Skill Safety Dataset.

## Who does what

| Role | Who | Responsibility |
|---|---|---|
| Contributor | Collaborators (e.g. `@sultanbjan-bit`, **triage**) | Open PRs (from a fork or an allowed branch), comment, **Approve** reviews |
| Code owner / approver | `@HammadHARahim` | Review and **approve** PRs |
| Merger | **Repository admins only** (`@HammadHARahim`) | Squash-merge to `main` |

**Normal path:** Sultan opens the PR → Hammad approves as code owner → **Hammad merges**.

**Only repository admins may merge to `main`.** Contributors may Approve; they cannot merge (collaborator role is triage / non-admin).

Admins (**Hammad**) **are allowed to open PRs**. When a self-authored PR cannot receive a code-owner self-approval, the admin may merge via **admin ruleset bypass**. Prefer collaborator-authored PRs for routine work so Hammad approves someone else’s change.

Do **not** treat “contributor approves the code owner’s PR” as the required unblock path for Hammad’s own PRs.

## Branching and pull requests

- Prefer pull requests over pushing directly to `main`.
- Do not rewrite history on `main` (no force-push, rebase, or amend of published commits).
- Do not delete or force-push shared branches that others may be using.
- Collaborators: **open PRs** and may **Approve**; `@HammadHARahim` reviews/approves as code owner; **only admins merge**.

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
- Ruleset **Protect main** allows repository **Admin** bypass so Hammad can open and merge his own PRs when needed. Use bypass sparingly.
