2026-09-16: Baseline review batch-a. Created STATE.md and JOURNAL.md alongside STATE.template.md (template preserved). Pre-existing dirty tree (PostHog/Sentry/Cloudflare Pages additions) stashed under label pre-baseline-review-20260916-preserved-local-edits for owner review — potential paid-service exposure not committed. Two Dependabot PRs (#3, #5) pending.

- 2026-09-27: Remove the optional personal security contact and preserve private reporting guidance through a reviewed maintenance pull request.
- 2026-12-09 Template gains githooks/pre-commit + commit-msg (ported from theprawnskills) so new repos inherit STATE.md/JOURNAL.md enforcement; AGENTS.md obligation 5 documents enabling via core.hooksPath.
