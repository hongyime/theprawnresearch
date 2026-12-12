# STATE

## 2026-09-16 - baseline review batch-a
- Repo scope: prawn-family template repo. Provides scaffolding (AGENTS.md, .agents/STATE.template.md, README.md, SECURITY.md, dependabot/labeler workflows) for new hongyime repos.
- Health: main HEAD 76b3770 after fast-forward pull. Working tree had unrelated pre-existing local edits (.env.example, README.md, telemetry/{posthog,sentry}.js, .github/workflows/deploy.yml for Cloudflare Pages) — stashed as `pre-baseline-review-20260916-preserved-local-edits` for the owner to decide. NOT committed by this session.
- Open PRs: #3 (Dependabot: setup-python 6->7), #5 (Dependabot: labeler 6->7). Open issues: 0.
- Recent merged: #9 (Bun install fix for template builds).
- Free-tier surface: none (template only). No deploy.
- Next safe steps: owner review of stashed local edits (would add PostHog/Sentry/Cloudflare Pages workflow — evaluate before promoting; potential paid-service exposure violates $0 constraint if telemetry backends are paid).

## Privacy maintenance - 2026-09-27

Remove the optional personal security contact while retaining private vulnerability-reporting guidance. The narrow documentation patch is prepared from the current default branch; staged whitespace and the inherited identity hook are publication checks. Application behavior is unchanged.

## Repository standards manifest - 2026-09-27

Seed STANDARDS.md (authoritative fleet standards manifest) so new repos created from this template inherit it, plus opt-in GHCR packaging scaffolding under .github/optional/ (docker-publish.yml + ghcr-retention.cjs + README) for repos that publish containers. STANDARDS.md is also maintained in sourcerepo and propagated fleet-wide via the sync allowlist. Derived from a live 79-repo compliance audit.

## 2026-12-09 - STATE/JOURNAL git hooks added to template

- Ported generic `githooks/pre-commit` + `githooks/commit-msg` from
  theprawnskills (no skill-sync machinery): new repos now inherit the
  STATE.md-staging rule (files outside `.agents/` require a STATE.md update,
  12 KB cap) and the JOURNAL.md-line rule for feat/fix/refactor/perf/revert.
- AGENTS.md obligation 5 documents both hooks; enable per clone with
  `git config core.hooksPath githooks`.

## Fork workflow (2026-12-12)
- Trunk-based: commit directly to main, merge feature branches promptly and delete them. No long-lived branches.
- docs/research/ is GITIGNORED (private): exactly one MD per research topic, docs/research/NN-<slug>.md. Gitignored files do not travel with clone - copy manually between fleet machines. Never force-add.
- Upstream sync: GitHub Sync fork button (or enable Actions daily sync-upstream.yml).
- Rename theprawnresearch to theprawnresearch (package, CLI, docker, env, DB path) in progress; preserve data by copying DB files before switching.
