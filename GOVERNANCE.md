# Governance

Repository settings and contribution norms for `infinitic-ai/agent-skill-safety-dataset`.

## Review and merge policy (locked)

1. **Collaborators / contributors** (e.g. `@sultanbjan-bit` at **triage**) open pull requests and may **Approve**.
2. **Code owner `@HammadHARahim`** reviews and **approves**.
3. **Only repository admins may merge to `main`** (Hammad). Non-admins cannot merge.
4. **Admins may open PRs.** Hammad has admin + push, so he can open PRs freely. Rules require a PR to land on `main`; they do **not** forbid admins from opening PRs. For self-authored PRs, admin **ruleset bypass** allows merge when code-owner self-approve would deadlock.
5. Normal workflow: **Sultan opens → Hammad approves → Hammad merges.** Not the reverse as the default path.

`CODEOWNERS` lists `@HammadHARahim` for all paths. Ruleset **Protect main** requires a pull request, one approving review, code owner review, dismisses stale reviews on push, blocks force-pushes and branch deletion, and requires linear history.

**Admin bypass:** repository **Admin** role (`bypass_actors` RepositoryRole id `5`, `bypass_mode: always`) so admins can merge when needed. Prefer collaborator-authored PRs for routine work.

**Collaborator roles on this repo:** `@sultanbjan-bit` is **triage** (can pull, triage, comment, approve reviews — **not** push/maintain/admin, **cannot merge**). `@HammadHARahim` is **admin**.

## Soft merge settings

- Squash merge only (`allow_squash_merge: true`; merge commit and rebase merge disabled)
- Delete head branch on merge
- Auto-merge disabled
- Update branch enabled (when GitHub offers it)
- Repository is **public** (visibility changes need an explicit owner decision)

## Org settings the owner should set in the GitHub UI

The fine-grained PAT may not change organization member privileges. An org owner should configure:

1. **Organization → Member privileges → Base permissions: Read**
2. **Repository creation: restricted to owners** (or a selected allow-list)
3. **Forbid members from changing repository visibility and from deleting repositories** where available
4. **Prefer Teams** (Maintainers vs Contributors) over personal grants on every repository
5. **Recommended collaborator roles**
   - **Triage** for day-to-day contributors who open PRs (via fork) and approve — **no merge**
   - **Write** only if they must push branches directly to this repo (still cannot merge if not admin; prefer triage + fork unless write is required)
   - **Admin** rare (Hammad / settings owners) — **only role that merges**

## Changing collaborator roles

Role changes are intentional owner actions. Do not change roles as part of routine content PRs.
