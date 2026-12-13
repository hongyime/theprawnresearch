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

## Deliverables 03–05 (2026-12-13)
- 03 adapters: implemented kiro/opencode/deepseek/cursor/kimi/crush/copilot (pi already existed) — hybrid CLI-first, API keys via worker env, DeepSeek as embedded stdlib API client. Tests 121 passed. `container/Dockerfile.oauth` installs all CLIs (symlinked to /usr/local/bin); image rebuilt + smoke-verified. Research: `docs/research/03-worker-adapters.md`. NOT committed yet — owner to review/commit. Eval harness `scripts/eval_adapters.py` green 2026-12-13 (62 PASS: config/registry/argv/host/image/fake-e2e incl. DeepSeek stub); spec `docs/specs/worker-adapters.md` at REVIEW.
- Full-send execution 2026-12-13 on branch `feat/worker-adapters-eval`: P2 hygiene (CI, examples, image pins, storage-safe GHCR rename) + P1 live smoke in progress — statuses in the spec Verification table.
- Slice 2: pinned npm CLIs in Dockerfile.oauth (curl installers version-printed at build); GHCR publish manual/opt-in only, renamed theprawnresearch-worker-container (no routine pushes of 25-30 GB images).
- Slice 3: adapter spec (docs/specs/worker-adapters.md, REVIEW) + dispatch.adapters.example.yaml + dispatcher-design enumeration drift fix.
- Slice 4: CI workflow runs pytest + adapter eval host sections on PR/push (python paths). Cold-start verified on rebuilt images (healthy, 3 projects, oauth healthcheck PASS), stack left down. Pre-merge review follow-ups applied: opencode local variant, anthropic x-api-key ping, kimi container fake-e2e, GHCR gha cache-to, Dockerfile missing-binary failure.
- Post-merge live-login round (2026-12-13): cursor login PASS via driver path; kimi argv bug fixed from live flag errors (`--prompt` order, no `--yolo`), blocked on subscription; crush copilot login works, blocked quota/model. Windows local-mode fix: LocalProcess resolves argv[0] via shutil.which on nt (npm .CMD shims like agent/kimi/copilot/opencode are missed by bare-name CreateProcess); verified live with cursor through LocalProcess.
- Deliverable 06 sgbustimings shipped (2026-12-13): repo hongyime/sgbustimings (all-stops 15-min Actions collector, Postgres/Redis/backend, teal frontend w/ map+history, tiered retention), doc in its docs/research/06 + local copy here; cloned to L390 ~/Projects/sgbustimings for continuation.
- 04 UniQlo SG: live-probed Commerce API (curl_cffi works; Akamai TLS gate), catalogue 2,009 listings, packshot = image entries without `model[]` (main, else sub). Per-store stock endpoint still unresolved. Doc: `docs/research/04-uniqlo-sg-product-tracker.md`. Scaffold repo created + pushed: hongyime/uniqlosgproducts (daily cron, scraper proof 20/20 packshots, 30 stores).
- 05 Xiaomi C400: capability map + software-only path verdict — no SW-only custom firmware (OpenIPC/Thingino need opening, no C400 profiles); TASZK WiFi RCE + cloud jailbreak is the SW-only local path. Doc: `docs/research/05-xiaomi-c400-local-firmware.md`. Check installed fw version before any attempt (patch status unknown).
- Docker host pruned same day (~42 GB reclaimed); theprawnresearch stack rebuilt healthy on :8000 with 3 projects intact.
## 2026-12-13 - E14 stack up (Prawn-E14)
- `docker compose up -d --build` done interactively on E14 (SSH sessions can't use the Docker Desktop credential helper: `credsStore: desktop` needs the interactive logon session). Server healthy on :8000, `GET /projects` = `[]`. Dispatcher idle (no active projects).
- dispatch.yaml (machine-local): workers `codex_oauth` + `claudecode_oauth`, both startup-healthcheck healthy 2026-12-13 (oauth ready, 0 tokens). Host logins: Codex via ChatGPT, Claude via claude.ai (expires 2027-01-01).
- `.dockerignore` added (`**/.pytest_cache`): local `theprawnresearch/.pytest_cache` has broken ACLs (Access denied) and killed the first build context.
- Worker image `theprawnresearch-worker-oauth` built 2026-12-13 (7.63 GB; Codex 0.173.0 + Claude Code 2.1.346 verified inside the image).
- Next: create first project on E14 (origin + goal via API), monitor the graph. E14 is primary run host; other machines for code/tests. Pull --rebase before pushing from either machine.

## 2026-12-13 - models pinned; Claude login broken
- proj_001 (MusicStream), proj_002 (unifiedcollector), proj_003 (other agents) all completed on E14. Dispatcher idle, no active projects.
- Models pinned in dispatch.yaml, dispatcher reloaded: `codex_oauth` CODEX_MODEL=gpt-5.6-terra (tested OK; gpt-5.6-luna also OK; sol/5.5/5.4/5.3-codex unsupported on ChatGPT account), `claudecode_oauth` ANTHROPIC_MODEL=claude-sonnet-4-6 UNTESTED per Bryan pick.
- Claude host login BROKEN: `claude auth status` loggedIn:false, OAuth refresh failed in non-interactive tests; claudecode_oauth has never run a task (all completed work was codex_oauth). Bryan: interactive `claude` -> /login on E14, then retest Claude models + restart dispatcher. claudecode_oauth re-added to dispatch.yaml 2026-12-13 with ANTHROPIC_MODEL=claude-sonnet-4-6 per Bryan (login-and-go: after interactive re-login, fresh creds mount live into the dispatcher and seed new project containers - no config step or restart needed; until then, any task actually assigned to claudecode_oauth would fail auth and reclaim, but Codex priority 0/max_running 4 means Claude only engages under load).

