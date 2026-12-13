# Spec: Worker adapters (11 backends)

Date: 2026-12-13 · Author: Sisyphus (from grill with Bryan) · Status: REVIEW
(implementation landed 2026-12-13 retroactively; this spec formalizes the contract and the eval plan)

## Problem

The dispatcher originally supported only Claude Code, Codex and Pi workers. Adding seven more
agent backends (kiro, opencode, deepseek, cursor, kimi, crush, copilot) without a written
contract risks silent drift across config schema, registry wiring, healthchecks and the worker
container image — each adapter failing differently at runtime, with no way to evaluate a new
CLI's output format before wiring it in.

## Goal

Eleven worker types (`claudecode`, `codex`, `pi`, `mock`, `kiro`, `opencode`, `deepseek`,
`cursor`, `kimi`, `crush`, `copilot`) configurable via `dispatch.yaml` in container and local
modes, each with: a headless invocation, an auth path, a startup healthcheck, session handling
for execute/conclude turns, and a binary present in the worker image. Evaluable end-to-end
without real API keys via `scripts/eval_adapters.py`.

## Non-Goals

- Host-OAuth credential seeding for new types (stays claudecode/codex-only; new types are API-key or host-login).
- Live-account evaluation (needs real keys; covered by manual smoke steps in Verification).
- Provider quality/cost benchmarking.
- Server/ACP long-lived modes (opencode serve, crush server, pi RPC) — adapters spawn one CLI process per turn.

## Design

Drivers are pure argv builders (`workers/base.py`): `build_execute`/`build_conclude` return
argv (prompt as final positional or after `--`), `extract_session`/`extract_response_text`
adapt CLI-specific output. Execution, JSON payload parsing (`contracts.parse_json_output`) and
timeouts stay generic in `tasks/` + `runtime/`. Registration per type: `config.WorkerType` +
`WORKER_ENV_KEYS`, `workers/registry.py` (`DRIVERS`/`LOCAL_DRIVERS`), `adapters/__init__.py`,
`container/Dockerfile.oauth` installs, tests.

| Type | Pattern | Invocation (execute) | Container env (required) | Healthcheck |
|---|---|---|---|---|
| kiro | CLI stream-json | `kiro-cli chat --no-interactive --trust-all-tools --output-format stream-json [--model M] [--resume-id S] <prompt>` | `KIRO_API_KEY` | env presence |
| opencode | CLI JSONL | `opencode run --standalone --format json --auto [--model P/M] [--session S] <prompt>` | `OPENCODE_MODEL` (+ provider key) | provider ping from `P/M` |
| deepseek | embedded API client | `python3 -c <script> <state_dir> <session> <prompt>` POSTs `/chat/completions`, history in `<state_dir>/<session>.json` | `DEEPSEEK_API_KEY`, `DEEPSEEK_MODEL` | POST ping (1 token) |
| cursor | CLI stream-json | `agent -p --output-format stream-json --force [--model M] [--resume S] <prompt>` | `CURSOR_API_KEY`, `CURSOR_MODEL` | env presence |
| kimi | CLI stream-json (+ container config wrapper) | `kimi -p --output-format stream-json --yolo [-m M] [-S S] <prompt>` | `KIMI_API_KEY`, `KIMI_MODEL` | env presence |
| crush | CLI plain text | `crush run --quiet [--model P/M] --reasoning-effort high --session S <prompt>` | `CRUSH_MODEL` (+ provider key) | provider ping from `P/M` |
| copilot | CLI JSONL | `copilot --output-format=json --allow-all-tools --session-id S [--model=M] -p <prompt>` | `COPILOT_GITHUB_TOKEN` | token presence |

Rejected alternatives: API-direct for all (breaks the argv/process architecture and local mode);
DeepSeek's `dsh` harness (developer preview, breaking changes expected); Crush server HTTP API
(plain-text `crush run` suffices since the reply payload is JSON text); OAuth seeding for new
types (credential file locations unverified for cursor/kimi; config rejects `auth: oauth`).

Local mode: host CLIs run in native configuration (no provider injection). Only kimi (config
wrapper) and deepseek (interpreter path) need distinct local driver instances; others share.

Worker image (`container/Dockerfile.oauth`): npm globals (codex, claude-code, copilot, crush,
pi `--force` — base already ships pi) + curl installers run as `kali` via `sudo -u kali`
(plain `su` fails auth in-image) + symlinks into `/usr/local/bin` (installers land in
`~/.local/bin`, `~/.kimi-code/bin`, `~/.opencode/bin`, none on non-interactive PATH).

## Invariants

- V1: Every `WorkerType` literal has an entry in both `DRIVERS` and `LOCAL_DRIVERS` and in `WORKER_ENV_KEYS`.
- V2: Container-mode config validation rejects api_key workers missing any `WORKER_ENV_KEYS` entry (enforced by `DispatchConfig.validate_execution_mode`).
- V3: `build_conclude` returns a plain argv list; `build_execute` returns `DriverResult`.
- V4: Every `extract_response_text` falls back to raw stdout when no structured text is found (payload JSON must survive).
- V5: `local_binary()` names match binaries on PATH in both host (local mode) and worker image (container mode).
- V6: `auth: oauth` is rejected by config for every type outside `OAUTH_SUPPORTED_WORKER_TYPES` (claudecode, codex).
- V7: `check_health` never raises on missing env in local mode (host-config fallback returns ok with detail).
- V8: Seeded-session drivers (crush, copilot, kimi, deepseek) round-trip the same session id through execute → conclude.

## Tasks

- T1: Driver modules for 7 new types — `workers/adapters/{kiro,opencode,deepseek,cursor,kimi,crush,copilot}.py` (done)
- T2: Config + registry + exports wiring — `config.py`, `workers/registry.py`, `workers/adapters/__init__.py`, `workers/base.py` (`iter_jsonl`), `workers/health.py` (`check_env_keys`, `ping_provider_model`) (done)
- T3: Worker image installs + PATH symlinks — `container/Dockerfile.oauth` (done, smoke-verified versions: agent 2026.12.10, kimi 2.10.0, opencode v2.5.1, kiro-cli 3.10.2)
- T4: Unit tests (argv, extractors, healthchecks, registry, OAuth rejection) — `tests/test_config_and_adapters.py`, `tests/test_healthcheck.py` (done, 121 passed)
- T5: Evaluation harness — `scripts/eval_adapters.py` (config load per type, registry/binary checks host+container, fake-CLI e2e in container, deepseek stub-server e2e)
- T6: Live smoke per adapter with a real key: `--startup-healthcheck-only` against a test project (manual, future)

## Verification

| Check | How |
|---|---|
| Unit/functional tests | `uv run --project theprawnresearch --group dev pytest -q` (expect all pass) |
| Config contract | eval §1: every type loads in container mode with dummy env; deepseek without key is rejected |
| Registry/binary contract | eval §2+§4+§5: registry completeness; `which` + `--version` on host (WARN) and in worker image (FAIL if missing) |
| Output-format contract | eval §3: fixture JSONL per driver → `extract_response_text` → `contracts.parse_json_output` yields `accepted: true` |
| Fake-CLI e2e | eval §6: fake binaries on PATH inside `theprawnresearch-app`, execute+conclude per type parse to accepted payload; deepseek via loopback stub server |
| Manual live smoke | T6: per adapter, dispatch with real key + `--startup-healthcheck-only`, then one explore task on a scratch project |

### Live smoke results (2026-12-13, host CLIs, tiny prompt in empty dirs)

- **kiro: PASS** — logged in, stream-json exit 0; final text is `runFinished.data.finalText`, session id is `data.sessionId` (extractor hardened to match; golden test added).
- **opencode: PASS** (host 1.19.3, without `--standalone` which is v2/image-only; JSONL `text` event `part.text` confirmed live; first `--format json` attempt hit a transient server error, retry passed).
- **copilot: PASS** — exit 0; text streams as `assistant.message_delta` `data.deltaContent` chunks (extractor hardened; golden test added).
- **cursor: PASS (round 2, 2026-12-13)** — after `agent login`, `agent status` shows logged in and a stream-json tiny run exits 0. Container mode still needs `CURSOR_API_KEY` (or future seeding); local mode uses the host login directly.
- **crush: BLOCKED quota/model** — `crush login copilot` done; copilot Claude models return "not supported" on this plan, `copilot/gpt-4o-mini` returns quota-exceeded, and the default Bedrock config 403s. Login itself works; a usable model/quota is pending.
- **kimi: BLOCKED subscription** — host kimi is Kimi Code CLI 0.39.1 (same product, older build than image 2.10.0). Live runs exposed a driver bug: bare `-p` swallows the next flag, and `--yolo` conflicts with prompt mode — driver fixed to `--output-format stream-json ... --prompt <prompt>` with no `--yolo`. Stream then parses but fails authz: current subscription has no Kimi Code access (403 upgrade gate).
- **deepseek: BLOCKED no key** — `/models` returns 401 unauthenticated; stub-server e2e (eval §6) PASS.

Remaining live gaps: Cursor container-mode key/seeding; Kimi plan upgrade or platform key; Crush quota/model entitlement; DeepSeek key.

### P3 outcomes (2026-12-13)

- **T11 OAuth seeding for copilot/cursor: evaluated, deferred.** Copilot host auth lives in `~/.copilot/config.json` and/or the OS keyring (format unverified — deliberately not inspected); Cursor's agent CLI is not even logged in on the host (`~/.cursor/cli-config.json` present, `agent status` logged-out). Blind file-seeding would be guesswork. Subscription auth already works today via token env (`COPILOT_GITHUB_TOKEN`, `CURSOR_API_KEY`) in api_key mode. Revisit once token locations are verified on a logged-in host.
- **T12 DeepSeek `dsh`: evaluated, keep embedded client.** Upstream `deepseek-ai/deepseek-harness` is active (pushed 2026-12-12) but npm `@deepseek-ai/dsh` is at `0.2.2-rc.5` — still release-candidate. Swap when it reaches 1.0.
- **T13 mini benchmark** (task: "create hello.txt containing exactly `benchmark-ok`", fresh empty dir, host CLIs): kiro PASS (123.8 s, file correct), copilot PASS (105.6 s, file correct), opencode host-config FAIL (173.3 s, exit 0 but no file written — host runs a custom agent config, not the vanilla image 2.5.1 behaviour; treat as host-config artefact, not a driver defect). Cursor/kimi/crush/deepseek not benchmarked (blocked above).

Run all automated checks: `uv run --project theprawnresearch python scripts/eval_adapters.py`
(add `--skip-docker` for host-only sections 1–4; exit code non-zero on any FAIL).

## Risks

- JSONL event shapes (kiro/cursor/kimi/copilot) parsed defensively from documented formats, not yet live-verified: mitigation — extractors fall back to stdout (V4), failure mode is invalid-payload task rejection, not crash; T6 closes the gap per adapter.
- Kimi container auth assumes documented `api_key_env` config shape: if wrong, container workers fail auth while local works; T6 container-mode smoke catches it.
- Cursor upstream docs now redirect to Grok Build (rebrand churn): pin behaviour by the image smoke test (§5 of eval), revisit on next image rebuild.
- Licences: kiro-cli proprietary, crush FSL-1.1-MIT — acceptable for internal use, check before redistributing the worker image.
- CLI auto-update drift: image pins codex only; other CLIs float to latest at image build time. Rebuild + eval §5 on a schedule catches breakage.
