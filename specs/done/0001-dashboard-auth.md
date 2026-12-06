# Spec 0001 — Dashboard authentication

- Status: Shipped
- Mode: lite
- Plan: `specs/plans/0001-plan.md`
- Self-critique: done

## Intent

The channel owner wants the dashboard's irreversible actions — approving or rejecting a video,
uploading to YouTube, sending a file to VidPulse — to be usable only by them. Today anyone who
reaches the dashboard's address can approve a video and have it uploaded, and can watch unlisted,
unpublished videos: a channel risk and a policy risk. Success: nobody without the operator's
credentials can trigger any action or see internal pages, while the owner keeps working as before
with a single password, at zero cost. Multi-user accounts, roles and external login services are
deliberately not part of this work (backlog B-2).

## Requirements

- R-1 The whole dashboard requires the operator's credentials, except the public pages: the
  channel about and privacy pages (general and per channel), which Google's OAuth verification
  requires to be publicly reachable, the stylesheets and scripts those pages load (no data), and
  the health endpoint used for liveness checks. Everything else is protected by default, including
  addresses that do not exist (an unauthenticated request learns nothing about which pages exist).
- R-2 Protected means every kind of content: pages, data endpoints, actions, and the served media
  files (videos, thumbnails).
- R-3 There is exactly one operator identity (a username and a password), configured through the
  environment like every other secret; `.env.example` lists both settings without values.
- R-4 Without valid credentials, a protected request is refused with an authentication challenge
  that makes the browser ask for the username and password; nothing of the protected content is
  returned, and no action takes effect.
- R-5 With valid credentials, every page and action behaves exactly as before.
- R-6 Fail closed: when the credentials are not configured (missing or empty), every protected
  request is refused and the dashboard logs why; the dashboard never becomes open because
  configuration is missing. Public pages keep working.
- R-7 Credentials are compared in a way that does not reveal how much of a wrong value matched
  (constant-time); both are case-sensitive exact matches; they never appear in logs, error pages
  or alerts.

## User experience

- Flow: the operator opens any dashboard page → the browser's own sign-in prompt asks for username
  and password → on success the page loads and the browser keeps sending the credentials for the
  rest of the session → actions (approve, reject, upload, VidPulse) work as before.
- States:
  - Not signed in → browser sign-in prompt; cancelling it shows a plain "authentication required"
    response with no dashboard content.
  - Wrong credentials → the prompt appears again; no content.
  - Signed in → the dashboard as today.
  - Not configured (fail closed) → every protected page answers "authentication required", sign-in
    cannot succeed; public pages unaffected.
  - Public pages → load without any prompt.
- Design reference: none — the flow above is the design (the browser's native prompt; no new screens).
- Accessibility: unchanged pages; the browser's native prompt is keyboard-operable.

## Constraints & out of scope

- Sensitive area: YouTube credentials & upload — the protected actions include the manual upload
  triggers and the review gate (`docs/domain.md`).
- Zero cost: no paid service, no new external dependency beyond the standard library and the
  installed web framework.
- Precondition (owner, at deploy): the dashboard is reached only over HTTPS; basic credentials are
  sent with every request and must not travel in clear text. Verifying HTTPS on the VPS is the
  owner's deploy check, not a criterion of this spec.
- The password is a random string of at least 20 characters (operator practice, documented in
  `.env.example`; not enforced by code).
- Existing dashboard tests that call protected routes send valid credentials from now on; none of
  their expectations is removed or loosened (`docs/testing.md`, Protected-tests rule).
- Out of scope: multiple users, roles, a login/logout screen, sessions, rate limiting or lockout
  after failed attempts, VidPulse's own interface (separate repository), changing what any page or
  action does.

## Acceptance criteria

- [x] AC-1 — With credentials configured, a request without credentials to a protected page, a
  data endpoint, a media file and an address that does not exist is refused with an
  authentication challenge and returns none of the protected content (the non-existent address is
  indistinguishable from a protected one).
- [x] AC-2 — With credentials configured, each state-changing action (approve, reject, upload,
  upload Shorts, VidPulse analyze) called without credentials or with wrong credentials is refused
  and has no effect (no state change, no upload, no submission).
- [x] AC-3 — Wrong username with the right password, right username with a wrong password, and a
  username or password differing only in letter case are each refused.
- [x] AC-4 — With valid credentials, a protected page renders as before and an action succeeds as
  before (e.g. approving a pending video changes its state).
- [x] AC-5 — The public pages (about, privacy, per-channel about and privacy), the stylesheet
  they load, and the health endpoint answer without credentials, also when credentials are not
  configured.
- [x] AC-6 — With the username or password missing or empty, every protected request is refused
  (even one that sends some credentials), and the dashboard logs that authentication is not
  configured.
- [x] AC-7 — The configured password does not appear in any response body or log line produced by
  a refused or accepted request.
- [x] AC-8 — `.env.example` lists the two new settings without values.

## Definition of Done
- [x] Every acceptance criterion mapped to proof (test or reproducible observation)
- [x] `scripts/check` green
- [x] Independent review done; real findings fixed, noise rejected with written rationale, deferred ones in `specs/backlog.md`
- [x] Docs / ADRs updated if behavior or architecture changed
- [x] Spec moved to `specs/done/` (it becomes immutable there)

## Scorecard (fill at ship — honest numbers make the process improvable)
| Metric | Value |
|---|---|
| Spec revisions | 0 (self-critique G1–G4 folded in before approval) |
| Fix rounds | 2 (fix-1 after review round 1; fix-2 documents only, from VERIFY) |
| Review findings: real / noise / deferred | 4 / 3 / 0 (review r1: 3/2/0, r2: clean, VERIFY: 1/1/0) |
| Regressions introduced | 0 |
| Bugs escaped to production | — (not deployed yet) |

## Evidence (VERIFY, independent QA session, 2026-12-06)
Full green: `CHECK GREEN (full, 2 steps, 64 s) @901b747` (480 passed, 12 skipped). Tests in
`tests/test_dashboard_auth.py`; reproduce with `./scripts/check` or `sh tests/run.sh tests/test_dashboard_auth.py -k <test>`.
Sensitive area: every criterion proven red by a deliberate in-memory break (B1–B15, plan ## Triage / VERIFY).

| Acceptance criterion | Evidence | Status |
|---|---|---|
| AC-1 | `test_protected_content_requires_credentials`, `test_only_the_stylesheet_public_pages_load_is_public_under_static` — breaks: `/media/` public; unknown paths skip the check | PASS |
| AC-2 | `test_actions_without_or_with_wrong_credentials_have_no_effect` (10 cases) — breaks: action routes public; handler run before the refusal | PASS |
| AC-3 | `test_near_miss_credentials_are_refused`, `test_malformed_authorization_is_refused` — breaks: password-only check; case-insensitive compare | PASS |
| AC-4 | `test_valid_credentials_render_pages_and_run_actions` — break: every request refused | PASS |
| AC-5 | `test_public_pages_need_no_credentials` (6 paths × configured/unconfigured) — breaks: prefixes removed; stylesheet removed | PASS |
| AC-6 | `test_unconfigured_dashboard_fails_closed` (3 × 3) — breaks: fail open; warning silenced | PASS |
| AC-7 | `test_password_never_appears_in_responses_or_logs` — breaks: password logged; password in refusal body | PASS |
| AC-8 | `test_env_example_lists_dashboard_credentials_without_values` — breaks: value present; line missing | PASS |

UI: no new screens; the browser's native sign-in prompt cannot be captured headless — no screenshot gallery.
