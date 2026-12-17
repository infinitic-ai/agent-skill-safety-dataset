# Governance

Repository settings and contribution norms for `infinitic-ai/agent-skill-safety-dataset`.

## Review and merge policy (locked)

1. **Outside collaborators** (for example `@sultanbjan-bit`) open pull requests.
2. **Code owner `@HammadHARahim`** reviews and **approves**.
3. **Only maintainers / repository admins** merge to `main` (normally after that approval).
4. The normal path is **not** “contributor approves code owner’s PR.” Hammad approves Sultan’s work; not the reverse.

`CODEOWNERS` lists `@HammadHARahim` for all paths. The active branch ruleset **Protect main** requires a pull request, one approving review, code owner review, dismisses stale reviews on push, blocks force-pushes and branch deletion, and requires linear history.

**Admin bypass:** repository **Admin** role may bypass the ruleset (`bypass_mode: always`) so an admin can merge when stuck (for example a self-authored PR that cannot be self-approved as code owner). Use bypass sparingly; prefer collaborator-authored PRs for routine work.

## Soft merge settings

- Squash merge only (`allow_squash_merge: true`; merge commit and rebase merge disabled)
- Delete head branch on merge
- Auto-merge disabled
- Update branch enabled (when GitHub offers it)
- Repository is **public** (visibility changes need an explicit owner decision)

## Org settings the owner should set in the GitHub UI

The fine-grained PAT may not change organization member privileges. An org owner should configure:

1. **Organization → Member privileges → Base permissions: Read**  
   Members get pull by default; write/admin stay explicit grants.

2. **Repository creation: restricted to owners** (or a selected allow-list).

3. **Forbid members from changing repository visibility and from deleting repositories** where the UI offers those toggles.

4. **Prefer Teams** (Maintainers vs Contributors) over granting personal write on every repository.

5. **Recommended collaborator roles**
   - **Read** or **Triage** for most outside collaborators
   - **Write** when someone must push branches or open PRs day to day (e.g. Sultan)
   - **Admin** rare (settings owners / Hammad)

## Changing collaborator roles

Role changes are intentional owner actions. Do not change roles as part of routine content PRs.
