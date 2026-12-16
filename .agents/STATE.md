# STATE

Earlier history (2026-09-16 baseline review through 2026-12-13 deliverables 03-06) is in JOURNAL.md.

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

## 2026-12-14 - Deliverable 07 shipped (OpenCode free-usage tracking)
- Research: `docs/research/07-opencode-free-usage-tracking.md` (gitignored per fork workflow - copy manually to other machines). Hosted page: https://mlaj063am2jy.postplan.dev (local `artifacts/07-opencode-free-usage-tracking.html`, untracked; verified live 200 + title read-back).
- Verdict: signed-out free traffic sends literal `"public"` key; no device/install/MAC ID in client source. Legacy gateway buckets free by egress IP (+ own bucket for some models, e.g. Muse Ember); current prod counter is closed-source and live `Retry-After` behaved dynamic (3873->4282 over 10 min, implied reset moved later), not legacy UTC-midnight. CLI shows only Go upsell for `FreeUsageLimitError`, hiding the reset (Go errors humanize theirs).
- Next (Bryan/other machines): run the §8 discriminator table on all 4 machines - version, `auth list`, default model, egress IPv4 + IPv6 /64, same-model vs muse-ember prompt in `/new` - to close why one machine blocks alone. No commit made; owner review per Deliverables 03-05 pattern.

## 2026-12-14 - Deliverable 07 addendum (§10 worker-isolation blueprint)
- Scope as picked: isolate workers from main terminal + legitimate free throughput, free models split per worker, addendum to D07. No VPN/IP rotation researched (boundary §10.1).
- Blueprint: per-worker `XDG_*` dirs + `OPENCODE_CONFIG_CONTENT` pinning `model`+`small_model` (verified @v1.19.3 `e3c4eb2`; `OPENCODE_CONFIG_DIR` alone does NOT isolate). Assignment: main=muse (own bucket, never to workers incl. small_model) / Pool A=subq-savant (own bucket, beta) / Pools B-C=shared generic bucket. Repo gaps: `health.py` OPENCODE_API_KEY presence check fails signed-out free workers; local-mode small_model inherits host muse; container OpenCode version floats at build.
- Hosted page updated in place -> v2, same URL (postplan 0.0.6 re-upload 409 version-conflict; 0.0.15 succeeded - use latest CLI for future D07 updates). Markdown §10 in `docs/research/07-...`. No code/config changes applied; §10.6 checklist awaits owner go-ahead.

## 2026-12-14 - D07 §10.6 executed + fleet scanned
- Fleet scan (SSH read-only, all 4): identical synced profile (muse default+small, same disabled providers) - T14 1.19.3, L390 1.19.3 (0 credentials; `auth.json` is a root-owned directory - fix separately), 3410 1.19.3 (IPv4 egress differs / IPv6 /64 same as L390 - verify no-proxy), E14 1.19.5. Free-limit histories differ by workload era.
- Code (uncommitted): `health.py` free-opencode special-case (no key/no ping, paid still requires key); adapter `--title` on new sessions only (A/B measured 2 streams->1); eval two-pool fake-e2e + unit tests. Suite 126 passed/3 skipped; full eval 64 PASS/0 FAIL incl. image `opencode v2.5.1` and `opencode-pools`.
- Container pinned `OPENCODE_VERSION=2.5.1` (installer `VERSION` env via `sudo env` - single-quote expansion bug caught by first build); `theprawnresearch-worker-oauth` rebuilt on T14 (build prints v2.5.1). E14/other machines need copy/rebuild of new image + pull of new code when owner commits.
- Pool A enabled in machine-local `dispatch.yaml`: T14 prio 1, E14 prio 2 (backup `dispatch.yaml.bak-20261214-pool-a` beside E14 config; T14 backup in Temp). Config-load + health verified on both; E14 activates on next dispatcher restart (not restarted). Step 6 quota-cooldown deferred with scoped design (report §10.6.1). Hosted page v3, same URL.

## 2026-12-15 - OpenCode free-tier capacity threat model
- Deliverable: `docs/research/08-opencode-free-tier-capacity-threat-model.md` (gitignored per fork workflow - copy manually to other machines). Covers documented limits, observed keying (per-IP/per-model hypotheses; prod counter closed-source), abuse patterns (shared-bucket flooding, model-hopping, client-gate circumvention, reset abuse, identity cycling, enforcement avoidance), detection signals S1-S10 + log parsing, false positives, mitigations, compliant capacity-management recommendations (own-bucket model assignment, park on FreeUsageLimitError), and a TTP catalog (bypass, evasion, spoofing, IP-rotation, identity-cycling, enforcement-avoidance) in analysis form only - no operational evasion/rotation/spoofing steps by design (boundary 07 §7).
- Key decisions: cap numbers/reset rule/keying scope are unpublished or contradictory (legacy UTC-midnight vs dynamic live Retry-After; stuck-reset reports open) - stated as unknowns, not guessed. Budgets exclude free usage; Go free rows still rate-limited; `--title` reduces per-session title stream burn.
- Next: copy the doc to other fleet machines manually (docs/research is gitignored).

## 2026-12-15 - OAuth seeding for kiro/opencode; kiro worker live
- OAUTH_SUPPORTED_WORKER_TYPES now includes kiro + opencode. OAuthCredentialsConfig: kiro_data_dir (/theprawnresearch-oauth/kiro), opencode_data_dir (/theprawnresearch-oauth/opencode). ContainerManager seeds kiro-cli data.sqlite3 and opencode auth.json into project containers on create/start; compose mounts %LOCALAPPDATA%\kiro-cli and ~/.local/share/opencode read-only. Verified: seeded project container runs `kiro-cli whoami` logged in as Bryan (the ~/.aws/sso/cache token alone does NOT log kiro-cli in - the sqlite DB does).
- kiro_oauth worker enabled in local dispatch.yaml (priority 3, max 2); dispatcher healthcheck 4/4 (claudecode_oauth shown ready by file-parse only, token still dead until Bryan re-logins).
- Not seedable, keep API-key/env: copilot + cursor (tokens in OS keyring), kimi (device-code login), crush (providers.json holds all-provider keys - deliberate over-exposure refusal).
- pytest 125 passed / 3 skipped; eval 63 PASS / 5 WARN / 0 FAIL.

## 2026-12-16 - Repo flattened to root
- Python project moved from `theprawnresearch/` subdir to repo root (`pyproject.toml`, `uv.lock`, `src/`, `tests/`) with `git mv` (history preserved). Why: the nested `theprawnresearch/theprawnresearch` path (upstream Cairn layout) was confusing; one project per repo.
- Updated: Dockerfile (root context, copies src/tests), compose data mount `./datas/`, CI paths + `uv run` commands, eval script sys.path + usage, README, dispatch examples, spec doc, `.dockerignore` (+.venv/datas/artifacts), `.gitignore` (+artifacts), tests repo-root `parents[1]`.
- Runtime data moved: `datas/theprawnresearch/theprawnresearch.db` -> `datas/theprawnresearch.db` (backup `theprawnresearch.db.bak-preflatten-20261216` kept beside it). Container-internal paths (`/theprawnresearch` WORKDIR) unchanged.
- Verification: `uv run --group dev pytest -q` -> 128 passed / 3 skipped; stack rebuilt, `/projects` matches pre-move (proj_002/003/004).
- Upstream caveat: `sync-upstream.yml` merges oritera/Cairn daily; upstream still uses the nested layout, so expect conflicts on future syncs (resolve by keeping this flat layout).
