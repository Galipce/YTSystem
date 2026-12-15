# Git

> Filled at bootstrap (2026-12-06). Defaults below are safe; loosen consciously, not accidentally.

## Branching
- Default branch: `master`. **Merging to `master` deploys production** (Dokploy redeploys on push),
  so a merge to `master` happens only at the SHIP gate, with the owner's approval, and is followed by
  the post-deploy `.env` check (`docs/conventions.md`, Known traps).
- `feature/<spec-no>-<short-name>` — **no branch without a spec.** Also for CHANGE-lane mini-specs.
- Refactors: `refactor/<spec-no>-<short-name>` (mini-spec with Changed behavior = none).
- Fixes: `fix/<report-id>-<short-name>` (bug fixes carry a report, not a spec number);
  incidents: `incident/<date>-<short-name>`; trivial changes: `trivial/<short-name>` (see below).
- Bootstrap: `chore/bootstrap` — the bootstrap output (`workflows/bootstrap.md`), merged like
  any branch.

## Commits
- Conventional Commits, with a plan reference: `feat(uploader): retry thumbnail [plan 0001/3]`.
  Review fixes name their fix round instead of the step:
  `fix(uploader): keep privacy unlisted [plan 0001/fix-2]` — the reviewer counts rounds from these
  (R-06 after round 3).
- Agent commits follow the same standard: the agent writes the message, the human approves it
  through the gate before the commit, not one by one — an approved plan covers its
  `[plan NNNN/n]` and `[plan NNNN/fix-k]` commits, the ship approval the ship commit. Every
  message stays visible in the branch and the PR. Lite and strict alike.
- Only `./scripts/check`'s own exit code gates a commit or a push. Never pipe its output into
  another command in the chain that decides it: in `./scripts/check | grep … && git commit` the
  chain takes grep's exit code, so a red check commits. Keep the output aside and gate on check
  alone: `./scripts/check > check.log 2>&1 && git commit …` (then show `check.log`).
- Commit named paths only: `git commit -- <paths>`, never `git add -A`, `git add .` or
  `commit -a`. Another session or tool may have written or staged files in the same tree.

## Spec and ADR numbers
- A new spec or ADR number comes from `./scripts/number spec|adr`, never from "the highest + 1"
  on your branch. The script reserves the number as the tag `spec/NNNN` or `adr/NNNN` on `origin`
  (GitHub refuses a tag that already exists), so a number is given out once — even with work on
  several branches at the same time, as here (a `trivial/` branch beside a `feature/` branch).
- The tags are reservations: never deleted (an abandoned number stays a gap), never moved, never
  pushed with `--tags`. CI does not run for them: `.github/workflows/check.yml` ignores `spec/**`
  and `adr/**`; on another host, exclude those tags from the pipeline the same way (`docs/ci/`).
- Offline, `--offline` takes a local number without reserving it; doctor's number check in CI
  (against the pull request's target, here `master`) catches a collision. doctor reads the target
  from GitHub, GitLab, Bitbucket and Azure DevOps, else compares with the remote's default branch;
  elsewhere set `ANEW_TARGET_REF` or run `./scripts/ci --base master`.

## CI
- One line on any host: `./scripts/ci` (doctor --strict, selftest, check), with full history and
  the target branch fetched. Here: `.github/workflows/check.yml`; a pre-push hook, a container or
  no host: `docs/ci/README.md`.

## Forbidden
- Direct commits to the default branch.
- Force push, history rewriting on shared branches. Undo = `git revert` (see recovery R-11).

## Trivial changes
<!-- Applies only to requests the change-request triage rubric
     (workflows/change-request.md) classifies as TRIVIAL: no acceptance criterion changes, no shared code. -->
- Policy: **(2) direct commit allowed on a `trivial/<short-name>` branch**, merged to `master` once
  `scripts/check` is green (chosen at bootstrap 2026-12-06: single developer, no second human
  reviewer; real work still goes through spec, plan and the independent reviewer subagent).
- Always: one narrow commit, `scripts/check` green. A second file or a new test means re-triage.

## Pull requests
- Remote: GitHub (`origin`). The gate list completed (`.github/pull_request_template.md`, or
  `docs/ship-checklist.md` on any host); `./scripts/ci` green in CI (`.github/workflows/check.yml`,
  GitHub Actions free minutes) — with no host, `./scripts/ci --base master` green on the branch
  before the merge; squash-merge.
