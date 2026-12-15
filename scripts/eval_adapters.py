#!/usr/bin/env python3
"""Evaluate worker adapters without real API keys (see docs/specs/worker-adapters.md).

Sections:
  1. config   - every worker type loads in container+local mode with dummy env; missing-key rejection
  2. registry - DRIVERS/LOCAL_DRIVERS completeness + local_binary names
  3. argv     - build_execute/build_conclude + extractor fixtures parse to an accepted payload
  4. host     - local binaries present on this host (WARN only)
  5. image    - binaries present + runnable in theprawnresearch-worker-oauth (docker)
  6. fake-e2e - fake CLIs on PATH inside theprawnresearch-app run execute+conclude; deepseek via stub server

Usage: uv run --project theprawnresearch python scripts/eval_adapters.py [--skip-docker]
Exit code 1 if any FAIL (WARN does not fail).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "theprawnresearch" / "src"))

from pydantic import ValidationError  # noqa: E402

from theprawnresearch.dispatcher.config import WORKER_ENV_KEYS, DispatchConfig, WorkerConfig, WorkerType  # noqa: E402
from theprawnresearch.dispatcher.contracts import parse_json_output  # noqa: E402
from theprawnresearch.dispatcher.workers.registry import DRIVERS, LOCAL_DRIVERS, get_driver  # noqa: E402

ALL_TYPES = ["claudecode", "codex", "pi", "mock", "kiro", "opencode", "deepseek", "cursor", "kimi", "crush", "copilot"]
NEW_TYPES = ["kiro", "opencode", "deepseek", "cursor", "kimi", "crush", "copilot"]
EXPECTED_BINARY = {
    "kiro": "kiro-cli",
    "opencode": "opencode",
    "cursor": "agent",
    "kimi": "kimi",
    "crush": "crush",
    "copilot": "copilot",
}
PAYLOAD = '{"accepted": true, "data": {"complete": {"from": ["f1"], "description": "eval complete"}}}'
FIXTURES = {
    "opencode": (
        '{"type":"step_start","sessionID":"eval-sess","part":{}}\n'
        + json.dumps({"type": "text", "sessionID": "eval-sess", "part": {"text": PAYLOAD}})
        + "\n"
    ),
    "kiro": (
        json.dumps({"type": "sessionUpdate", "data": {"sessionId": "eval-sess", "update": {"sessionUpdate": "agent_message_chunk", "content": PAYLOAD}}})
        + "\n"
        + json.dumps({"type": "runFinished", "data": {"sessionId": "eval-sess", "status": "success", "finalText": PAYLOAD}})
        + "\n"
    ),
    "cursor": json.dumps({"type": "result", "result": PAYLOAD, "session_id": "eval-sess"}) + "\n",
    "kimi": json.dumps({"role": "assistant", "content": PAYLOAD}) + "\n",
    "copilot": (
        json.dumps({"type": "assistant.message_delta", "data": {"deltaContent": PAYLOAD[:40]}})
        + "\n"
        + json.dumps({"type": "assistant.message_delta", "data": {"deltaContent": PAYLOAD[40:]}})
        + "\n"
    ),
    "crush": PAYLOAD + "\n",
    "deepseek": PAYLOAD + "\n",
}
EXTRA_ENV = {
    "opencode": {"OPENCODE_MODEL": "anthropic/claude-test", "ANTHROPIC_API_KEY": "eval-dummy"},
    "crush": {"CRUSH_MODEL": "anthropic/claude-test", "ANTHROPIC_API_KEY": "eval-dummy"},
    "deepseek": {"DEEPSEEK_MODEL": "deepseek-flash"},
}

RESULTS: list[tuple[str, str, str, str]] = []


def record(section: str, name: str, status: str, detail: str = "") -> None:
    RESULTS.append((section, name, status, detail))
    suffix = f" — {detail[:160]}" if detail else ""
    print(f"[{status}] {section} :: {name}{suffix}")


def dummy_env(worker_type: str) -> dict[str, str]:
    env = {key: "eval-dummy" for key in WORKER_ENV_KEYS[worker_type]}  # type: ignore[index]
    env.update(EXTRA_ENV.get(worker_type, {}))
    return env


def worker_dict(worker_type: str, env: dict[str, str]) -> dict:
    return {
        "name": f"{worker_type}-eval",
        "type": worker_type,
        "task_types": ["reason"],
        "max_running": 1,
        "priority": 0,
        "env": env,
    }


def config_payload(execution: str, workers: list[dict]) -> dict:
    payload: dict = {
        "server": "http://127.0.0.1:8000",
        "runtime": {
            "interval": 3,
            "max_workers": 4,
            "max_running_projects": 1,
            "max_project_workers": 2,
            "healthcheck_timeout": 5,
            "prompt_group": "default",
            "execution": execution,
        },
        "tasks": {
            "bootstrap": {"timeout": 10, "conclude_timeout": 5},
            "reason": {"timeout": 10, "max_intents": 3},
            "explore": {"timeout": 10, "conclude_timeout": 5},
        },
        "workers": workers,
    }
    if execution == "container":
        payload["container"] = {"image": "img", "network_mode": "bridge", "completed_action": "stop"}
    else:
        payload["local"] = {}
    return payload


def check_config() -> None:
    for worker_type in ALL_TYPES:
        for execution in ("container", "local"):
            env = dummy_env(worker_type) if execution == "container" else {}
            try:
                DispatchConfig.model_validate(config_payload(execution, [worker_dict(worker_type, env)]))
                record("config", f"{worker_type}/{execution} loads", "PASS")
            except Exception as exc:  # noqa: BLE001
                record("config", f"{worker_type}/{execution} loads", "FAIL", repr(exc))
    try:
        DispatchConfig.model_validate(config_payload("container", [worker_dict("deepseek", {})]))
        record("config", "deepseek container without keys rejected", "FAIL", "config accepted missing env")
    except ValidationError:
        record("config", "deepseek container without keys rejected", "PASS")


def check_registry() -> None:
    type_set = set(ALL_TYPES)
    record("registry", "DRIVERS covers all types", "PASS" if set(DRIVERS) == type_set else "FAIL", str(sorted(DRIVERS)))
    record(
        "registry",
        "LOCAL_DRIVERS covers all types",
        "PASS" if set(LOCAL_DRIVERS) == type_set else "FAIL",
        str(sorted(LOCAL_DRIVERS)),
    )
    for worker_type, binary in EXPECTED_BINARY.items():
        got = get_driver(worker_type, "local").local_binary()
        record("registry", f"{worker_type} local_binary={binary}", "PASS" if got == binary else "FAIL", str(got))
    deepseek_bin = get_driver("deepseek", "local").local_binary() or ""
    record("registry", "deepseek local_binary is python", "PASS" if "python" in deepseek_bin.lower() else "FAIL", deepseek_bin)


def check_argv_extract() -> None:
    for worker_type in NEW_TYPES:
        name = f"{worker_type} argv+extract"
        try:
            worker = WorkerConfig.model_validate(worker_dict(worker_type, dummy_env(worker_type)))
            driver = get_driver(worker_type)
            session = driver.prepare_session()
            result = driver.build_execute(worker, "eval prompt", session)
            assert "eval prompt" in result.argv, f"prompt missing from argv: {result.argv}"
            conclude = driver.build_conclude(worker, "again", session or "eval-sess")
            assert isinstance(conclude, list) and "again" in conclude, "conclude argv malformed"
            text = driver.extract_response_text(FIXTURES[worker_type], "")
            payload = parse_json_output(text)
            assert payload.get("accepted") is True, f"payload not accepted: {text[:200]!r}"
            record("argv", name, "PASS", f"argv0={result.argv[0]}")
        except Exception as exc:  # noqa: BLE001
            record("argv", name, "FAIL", repr(exc))


def check_host_binaries() -> None:
    for worker_type, binary in EXPECTED_BINARY.items():
        found = shutil.which(binary)
        record("host", f"{worker_type} binary {binary}", "PASS" if found else "WARN", found or "not on PATH (expected on most hosts)")


BINARIES = ["agent", "kimi", "opencode", "kiro-cli", "crush", "copilot", "pi", "codex", "claude", "python3"]
EXPECTED_IMAGE_VERSIONS = {"agent": "2026.12.10", "kimi": "2.10.0", "opencode": "v2.5.1", "kiro-cli": "3.10.2", "crush": "v1.0.0", "copilot": "1.0.125", "pi": "1.10.0", "codex": "0.173.0", "claude": "2.1.346", "python3": "3.13"}


def check_container_binaries() -> None:
    script = "; ".join(
        f'command -v {b} >/dev/null && echo "{b} OK $(timeout 10 {b} --version 2>&1 | head -1)" || echo "{b} MISSING"'
        for b in BINARIES
    )
    try:
        proc = subprocess.run(
            ["docker", "run", "--rm", "theprawnresearch-worker-oauth", "bash", "-c", script],
            capture_output=True,
            text=True,
            timeout=300,
        )
    except Exception as exc:  # noqa: BLE001
        record("image", "docker binary check", "FAIL", repr(exc))
        return
    seen = set()
    for line in proc.stdout.splitlines():
        parts = line.split(" ", 1)
        if len(parts) == 2 and parts[0] in BINARIES:
            seen.add(parts[0])
            record("image", parts[0], "PASS" if parts[1].startswith("OK") else "FAIL", parts[1][:120])
            expected = EXPECTED_IMAGE_VERSIONS.get(parts[0], "")
            if parts[1].startswith("OK") and expected and expected not in parts[1]:
                record("image", f"{parts[0]} version drift", "WARN", f"expected {expected}, got {parts[1][:80]}")
    for binary in BINARIES:
        if binary not in seen:
            record("image", binary, "FAIL", "no report line (docker run failed?)")


FAKE_CLI_SRC = '''#!/usr/bin/env python3
import json, os, sys
name = os.path.basename(sys.argv[0].removesuffix(".py"))
fixtures = json.load(open("/eval/fixtures.json", encoding="utf-8"))
sys.stdout.write(fixtures.get(name, fixtures.get("crush", "")))
'''

RUNNER_SRC = '''import json, os, shutil, subprocess, sys, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, "/theprawnresearch/src")
from theprawnresearch.dispatcher.config import WORKER_ENV_KEYS, WorkerConfig
from theprawnresearch.dispatcher.contracts import parse_json_output
from theprawnresearch.dispatcher.workers.registry import get_driver

PAYLOAD = open("/eval/payload.txt", encoding="utf-8").read().strip()
EXTRA = {
    "opencode": {"OPENCODE_MODEL": "anthropic/claude-test", "ANTHROPIC_API_KEY": "eval-dummy"},
    "crush": {"CRUSH_MODEL": "anthropic/claude-test", "ANTHROPIC_API_KEY": "eval-dummy"},
}

class Stub(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        body = json.dumps({"choices": [{"message": {"content": PAYLOAD}}]}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *args):
        pass

server = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
threading.Thread(target=server.serve_forever, daemon=True).start()
stub_url = f"http://127.0.0.1:{server.server_address[1]}"

fails = 0
for worker_type in ["kiro", "opencode", "deepseek", "cursor", "kimi", "crush", "copilot"]:
    try:
        env = {k: "eval-dummy" for k in WORKER_ENV_KEYS[worker_type]}
        env.update(EXTRA.get(worker_type, {}))
        if worker_type == "deepseek":
            env["DEEPSEEK_BASE_URL"] = stub_url
            env["DEEPSEEK_MODEL"] = "deepseek-flash"
        worker = WorkerConfig.model_validate({
            "name": f"{worker_type}-eval", "type": worker_type,
            "task_types": ["reason"], "max_running": 1, "priority": 0, "env": env,
        })
        driver = get_driver(worker_type, "local")
        session = driver.prepare_session()
        result = driver.build_execute(worker, "eval prompt", session)
        run_env = {**os.environ, **env}
        cp = subprocess.run(result.argv, capture_output=True, text=True, timeout=30, env=run_env)
        assert cp.returncode == 0, f"exit={cp.returncode} stderr={cp.stderr[:300]}"
        payload = parse_json_output(driver.extract_response_text(cp.stdout, cp.stderr))
        assert payload.get("accepted") is True, f"execute payload: {payload!r}"
        sess2 = driver.extract_session(result.session, cp.stdout, cp.stderr) or result.session or "eval-sess"
        cp2 = subprocess.run(driver.build_conclude(worker, "again", sess2), capture_output=True, text=True, timeout=30, env=run_env)
        assert cp2.returncode == 0, f"conclude exit={cp2.returncode} stderr={cp2.stderr[:300]}"
        payload2 = parse_json_output(driver.extract_response_text(cp2.stdout, cp2.stderr))
        assert payload2.get("accepted") is True, f"conclude payload: {payload2!r}"
        print(f"RESULT {worker_type} PASS")
    except Exception as exc:
        fails += 1
        print(f"RESULT {worker_type} FAIL {exc!r}"[:400])

try:
    kimi_env = {"KIMI_API_KEY": "eval-dummy", "KIMI_MODEL": "kimi-model"}
    worker_c = WorkerConfig.model_validate({
        "name": "kimi-container-eval", "type": "kimi",
        "task_types": ["reason"], "max_running": 1, "priority": 0, "env": kimi_env,
    })
    driver_c = get_driver("kimi", "container")
    session_c = driver_c.prepare_session()
    result_c = driver_c.build_execute(worker_c, "eval prompt", session_c)
    shutil.copy("/eval/fakebin/kimi", "/usr/local/bin/kimi")
    os.chmod("/usr/local/bin/kimi", 0o755)
    cp = subprocess.run(result_c.argv, capture_output=True, text=True, timeout=30, env={**os.environ, **kimi_env})
    assert cp.returncode == 0, f"exit={cp.returncode} stderr={cp.stderr[:300]}"
    payload_c = parse_json_output(driver_c.extract_response_text(cp.stdout, cp.stderr))
    assert payload_c.get("accepted") is True, f"payload: {payload_c!r}"
    print("RESULT kimi-container PASS")
except Exception as exc:
    fails += 1
    print(f"RESULT kimi-container FAIL {exc!r}"[:400])

try:
    pools = [
        ("opencode-pool-a", "opencode/subq-savant-1.4-free", "container"),
        ("opencode-pool-b", "opencode/big-pickle", "local"),
    ]
    for pool_name, model, mode in pools:
        content = json.dumps({"model": model, "small_model": model})
        env = {
            "OPENCODE_MODEL": model,
            "OPENCODE_API_KEY": "public",
            "OPENCODE_CONFIG_CONTENT": content,
            "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
            "XDG_CONFIG_HOME": f"/tmp/eval-{pool_name}/config",
            "XDG_DATA_HOME": f"/tmp/eval-{pool_name}/data",
            "XDG_STATE_HOME": f"/tmp/eval-{pool_name}/state",
            "XDG_CACHE_HOME": f"/tmp/eval-{pool_name}/cache",
        }
        worker = WorkerConfig.model_validate({
            "name": pool_name, "type": "opencode",
            "task_types": ["reason"], "max_running": 1, "priority": 0, "env": env,
        })
        driver = get_driver("opencode", mode)
        result = driver.build_execute(worker, "eval prompt", None)
        argv = result.argv
        assert argv[argv.index("--model") + 1] == model, argv
        assert ("--standalone" in argv) == (mode == "container"), argv
        assert json.loads(env["OPENCODE_CONFIG_CONTENT"])["small_model"] == model
        cp = subprocess.run(argv, capture_output=True, text=True, timeout=30, env={**os.environ, **env})
        assert cp.returncode == 0, f"exit={cp.returncode} stderr={cp.stderr[:300]}"
        payload = parse_json_output(driver.extract_response_text(cp.stdout, cp.stderr))
        assert payload.get("accepted") is True, f"payload: {payload!r}"
    print("RESULT opencode-pools PASS")
except Exception as exc:
    fails += 1
    print(f"RESULT opencode-pools FAIL {exc!r}"[:400])

sys.exit(1 if fails else 0)
'''


def check_fake_e2e() -> None:
    with tempfile.TemporaryDirectory(prefix="adapter-eval-") as tmp:
        root = Path(tmp)
        fakebin = root / "fakebin"
        fakebin.mkdir()
        (root / "fake_cli.py").write_text(FAKE_CLI_SRC, encoding="utf-8")
        aliased = {**FIXTURES, "kiro-cli": FIXTURES["kiro"], "agent": FIXTURES["cursor"]}
        (root / "fixtures.json").write_text(json.dumps(aliased), encoding="utf-8")
        (root / "payload.txt").write_text(PAYLOAD, encoding="utf-8")
        (root / "fake_e2e.py").write_text(RUNNER_SRC, encoding="utf-8")
        for name in ("opencode", "kiro-cli", "agent", "kimi", "copilot", "crush"):
            shim = fakebin / name
            shim.write_bytes(
                f'#!/bin/sh\nexec python3 -c "import runpy,sys; sys.argv=[\'{name}\']; runpy.run_path(\'/eval/fake_cli.py\')" "$@"\n'.encode()
            )
            os.chmod(shim, 0o755)
        mount = str(root).replace("\\", "/")
        try:
            proc = subprocess.run(
                [
                    "docker", "run", "--rm",
                    "-v", f"{mount}:/eval",
                    "-e", "PATH=/eval/fakebin:/usr/local/bin:/usr/bin:/bin",
                    "theprawnresearch-app",
                    "uv", "run", "python", "/eval/fake_e2e.py",
                ],
                capture_output=True,
                text=True,
                timeout=600,
            )
        except Exception as exc:  # noqa: BLE001
            record("fake-e2e", "container run", "FAIL", repr(exc))
            return
        seen = set()
        for line in proc.stdout.splitlines():
            if line.startswith("RESULT "):
                _, worker_type, status, *rest = line.split(" ", 3)
                seen.add(worker_type)
                record("fake-e2e", worker_type, "PASS" if status == "PASS" else "FAIL", " ".join(rest)[:160])
        for worker_type in NEW_TYPES:
            if worker_type not in seen:
                record("fake-e2e", worker_type, "FAIL", f"no RESULT line; stderr tail: {proc.stderr.strip()[-300:]}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip-docker", action="store_true", help="skip container sections 5-6")
    args = parser.parse_args()

    check_config()
    check_registry()
    check_argv_extract()
    check_host_binaries()
    if args.skip_docker:
        record("image", "docker sections", "WARN", "skipped via --skip-docker")
    else:
        check_container_binaries()
        check_fake_e2e()

    print("\n=== SUMMARY ===")
    fails = [r for r in RESULTS if r[2] == "FAIL"]
    warns = [r for r in RESULTS if r[2] == "WARN"]
    passes = [r for r in RESULTS if r[2] == "PASS"]
    print(f"PASS={len(passes)} WARN={len(warns)} FAIL={len(fails)}")
    for section, name, status, detail in fails:
        print(f"  FAIL {section} :: {name} — {detail[:200]}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
