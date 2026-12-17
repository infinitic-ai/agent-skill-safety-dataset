# Governance

Soft repository settings and contribution norms for `infinitic-ai/agent-skill-safety-dataset`. Hard branch protection and rulesets on private repositories require a paid GitHub plan; until then this document plus `CONTRIBUTING.md`, `CODEOWNERS`, and squash-only merge settings are the control plane.

## Soft settings already applied on this repo

- Squash merge only (`allow_squash_merge: true`; merge commit and rebase merge disabled)
- Delete head branch on merge
- Auto-merge disabled
- Update branch enabled (when GitHub offers it)
- Repository remains **private** (do not flip visibility without an explicit owner decision)

## Org settings the owner should set in the GitHub UI

The current fine-grained PAT cannot change organization member privileges. An org owner should configure:

1. **Organization → Member privileges → Base permissions: Read**  
   Members get pull by default; write/admin stay explicit grants.

2. **Repository creation: restricted to owners** (or a selected allow-list)  
   Avoid unmanaged repos under the org.

3. **Forbid members from changing repository visibility and from deleting repositories** where the UI offers those toggles.

4. **Prefer Teams** (for example Maintainers vs Contributors) over granting personal write on every repository. Attach teams to repos with the least privilege needed.

5. **Branch protection / Rulesets**  
   Classic branch protection and repository rulesets on **private** repos require GitHub Team/Pro (or equivalent). Until the org upgrades (or a repo is intentionally made public), rely on:
   - PR discipline (`CONTRIBUTING.md`)
   - `CODEOWNERS`
   - Soft merge settings above

6. **Recommended collaborator roles**
   - **Read** or **Triage** for most outside collaborators
   - **Write** only when someone must push branches or manage issues/PRs day to day
   - **Admin** rare (billing/settings owners only)

## CODEOWNERS

`CODEOWNERS` requests review from `@HammadHARahim` on all paths. On Free/private plans this is advisory unless branch protection or rulesets can require reviews.

## Changing collaborator roles

Role changes (for example downgrading write → triage) are intentional owner actions. Do not change roles as part of routine content PRs.
