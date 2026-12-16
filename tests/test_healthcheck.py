from __future__ import annotations

from pathlib import Path

import requests

from theprawnresearch.dispatcher.config import DispatchConfig, OAuthCredentialsConfig, WorkerConfig
from theprawnresearch.dispatcher.runtime.startup_healthcheck import run_startup_healthchecks
from theprawnresearch.dispatcher.workers.adapters.claudecode import ClaudeCodeDriver
from theprawnresearch.dispatcher.workers.adapters.codex import CodexDriver
from theprawnresearch.dispatcher.workers.adapters.copilot import CopilotDriver
from theprawnresearch.dispatcher.workers.adapters.crush import CrushDriver
from theprawnresearch.dispatcher.workers.adapters.cursor import CursorDriver
from theprawnresearch.dispatcher.workers.adapters.deepseek import DeepSeekDriver
from theprawnresearch.dispatcher.workers.adapters.kiro import KiroDriver
from theprawnresearch.dispatcher.workers.adapters.kimi import KimiDriver
from theprawnresearch.dispatcher.workers.adapters.mock import MockDriver
from theprawnresearch.dispatcher.workers.adapters.opencode import OpencodeDriver
from theprawnresearch.dispatcher.workers.adapters.pi import PiDriver
from theprawnresearch.dispatcher.workers.health import http_ping, proxies_from_env


class _Resp:
    def __init__(self, status_code: int, text: str = "") -> None:
        self.status_code = status_code
        self.text = text


def _capture_post(monkeypatch, response: _Resp) -> dict:
    captured: dict = {}

    def fake_post(url, headers=None, json=None, timeout=None, proxies=None):
        captured.update(url=url, headers=headers, json=json, timeout=timeout, proxies=proxies)
        return response

    monkeypatch.setattr(requests, "post", fake_post)
    return captured


# --------------------------------------------------------------------------- http_ping


def test_http_ping_healthy_on_2xx(monkeypatch) -> None:
    _capture_post(monkeypatch, _Resp(200, "ok"))
    result = http_ping("http://api/v1/messages", headers={}, json_body={}, timeout=5)
    assert result.ok
    assert result.status == 200


def test_http_ping_unhealthy_on_4xx(monkeypatch) -> None:
    _capture_post(monkeypatch, _Resp(401, "unauthorized token"))
    result = http_ping("http://api/v1/messages", headers={}, json_body={}, timeout=5)
    assert not result.ok
    assert result.status == 401
    assert "unauthorized" in result.detail


def test_http_ping_unhealthy_on_connection_error(monkeypatch) -> None:
    def boom(*_a, **_k):
        raise requests.ConnectionError("no route")

    monkeypatch.setattr(requests, "post", boom)
    result = http_ping("http://api/v1/messages", headers={}, json_body={}, timeout=5)
    assert not result.ok
    assert result.status is None
    assert "no route" in result.detail


def test_proxies_from_env() -> None:
    assert proxies_from_env({"https_proxy": "http://p:7897"}) == {"https": "http://p:7897"}
    assert proxies_from_env({"all_proxy": "http://p:1"}) == {"http": "http://p:1", "https": "http://p:1"}
    assert proxies_from_env({}) is None


# --------------------------------------------------------------------------- driver requests


def _worker(worker_type: str, env: dict[str, str]) -> WorkerConfig:
    return WorkerConfig.model_validate(
        {"name": worker_type, "type": worker_type, "task_types": ["reason"], "max_running": 1, "priority": 0, "env": env}
    )


def test_claudecode_check_health_hits_messages_with_bearer(monkeypatch) -> None:
    captured = _capture_post(monkeypatch, _Resp(200))
    worker = _worker("claudecode", {"ANTHROPIC_BASE_URL": "http://api", "ANTHROPIC_AUTH_TOKEN": "tok", "ANTHROPIC_MODEL": "m"})

    result = ClaudeCodeDriver().check_health(worker, timeout=7)

    assert result.ok
    assert captured["url"] == "http://api/v1/messages"
    assert captured["headers"]["Authorization"] == "Bearer tok"
    assert captured["json"]["model"] == "m"
    assert captured["timeout"] == 7


def test_codex_check_health_hits_responses(monkeypatch) -> None:
    captured = _capture_post(monkeypatch, _Resp(200))
    worker = _worker("codex", {"CODEX_BASE_URL": "http://api/v1", "OPENAI_API_KEY": "k", "CODEX_MODEL": "m"})

    CodexDriver().check_health(worker, timeout=5)

    assert captured["url"] == "http://api/v1/responses"
    assert captured["headers"]["Authorization"] == "Bearer k"


def test_pi_check_health_openai_completions_uses_chat_completions(monkeypatch) -> None:
    captured = _capture_post(monkeypatch, _Resp(200))
    worker = _worker(
        "pi",
        {"PI_BASE_URL": "http://api/v1", "PI_API_KEY": "k", "PI_MODEL": "m", "PI_PROVIDER_API": "openai-completions"},
    )

    PiDriver().check_health(worker, timeout=5)

    assert captured["url"] == "http://api/v1/chat/completions"


def test_pi_check_health_anthropic_uses_messages(monkeypatch) -> None:
    captured = _capture_post(monkeypatch, _Resp(200))
    worker = _worker(
        "pi",
        {"PI_BASE_URL": "http://api", "PI_API_KEY": "k", "PI_MODEL": "m", "PI_PROVIDER_API": "anthropic-messages"},
    )

    PiDriver().check_health(worker, timeout=5)

    assert captured["url"] == "http://api/v1/messages"
    assert captured["headers"]["anthropic-version"]


def test_check_health_uses_worker_proxy(monkeypatch) -> None:
    captured = _capture_post(monkeypatch, _Resp(200))
    worker = _worker(
        "claudecode",
        {"ANTHROPIC_BASE_URL": "http://api", "ANTHROPIC_AUTH_TOKEN": "t", "ANTHROPIC_MODEL": "m", "https_proxy": "http://127.0.0.1:7897"},
    )

    ClaudeCodeDriver().check_health(worker, timeout=5)

    assert captured["proxies"] == {"https": "http://127.0.0.1:7897"}


def test_mock_check_health_reflects_configured_outcome() -> None:
    ok = _worker("mock", {"MOCK_HEALTHCHECK": '{"delay":[0,0],"outcomes":{"ok":1.0,"fail":0.0}}'})
    fail = _worker("mock", {"MOCK_HEALTHCHECK": '{"delay":[0,0],"outcomes":{"ok":0.0,"fail":1.0}}'})

    assert MockDriver().check_health(ok, timeout=1).ok
    assert not MockDriver().check_health(fail, timeout=1).ok


# --------------------------------------------------------------------------- startup aggregation


def test_run_startup_healthchecks_reports_each_worker() -> None:
    config = DispatchConfig.model_validate(
        {
            "server": "http://127.0.0.1:8000",
            "runtime": {
                "interval": 3,
                "max_workers": 2,
                "max_running_projects": 1,
                "max_project_workers": 2,
                "healthcheck_timeout": 5,
                "prompt_group": "default",
            },
            "tasks": {
                "bootstrap": {"timeout": 10, "conclude_timeout": 5},
                "reason": {"timeout": 10, "max_intents": 3},
                "explore": {"timeout": 10, "conclude_timeout": 5},
            },
            "container": {"image": "img", "network_mode": "host", "completed_action": "stop"},
            "workers": [
                {"name": "ok-worker", "type": "mock", "task_types": ["reason"], "max_running": 1, "priority": 0,
                 "env": {"MOCK_HEALTHCHECK": '{"delay":[0,0],"outcomes":{"ok":1.0,"fail":0.0}}'}},
                {"name": "fail-worker", "type": "mock", "task_types": ["reason"], "max_running": 1, "priority": 0,
                 "env": {"MOCK_HEALTHCHECK": '{"delay":[0,0],"outcomes":{"ok":0.0,"fail":1.0}}'}},
            ],
        }
    )

    results = {r.worker_name: r for r in run_startup_healthchecks(config)}

    assert results["ok-worker"].ok
    assert not results["fail-worker"].ok


def _oauth_worker(worker_type: str) -> WorkerConfig:
    return WorkerConfig.model_validate(
        {
            "name": f"{worker_type}-oauth",
            "type": worker_type,
            "auth": "oauth",
            "task_types": ["reason"],
            "max_running": 1,
            "priority": 0,
        }
    )


def test_codex_oauth_check_health_validates_file_without_http(tmp_path: Path, monkeypatch) -> None:
    def boom(*_a, **_k):
        raise AssertionError("http_ping must not be called for OAuth workers")

    monkeypatch.setattr(requests, "post", boom)
    auth_file = tmp_path / "auth.json"
    driver = CodexDriver(oauth=OAuthCredentialsConfig(codex_auth_path=str(auth_file)))
    worker = _oauth_worker("codex")

    missing = driver.check_health(worker, timeout=5)
    assert not missing.ok
    assert missing.status is None
    assert "missing" in missing.detail

    auth_file.write_text("{not-json", encoding="utf-8")
    malformed = driver.check_health(worker, timeout=5)
    assert not malformed.ok
    assert malformed.status is None
    assert "invalid JSON" in malformed.detail

    auth_file.write_text('{"unrelated": 1}', encoding="utf-8")
    wrong_shape = driver.check_health(worker, timeout=5)
    assert not wrong_shape.ok
    assert wrong_shape.status is None
    assert "missing expected OAuth key" in wrong_shape.detail

    auth_file.write_text('{"auth_mode": "chatgpt", "tokens": {"access_token": "tok"}}', encoding="utf-8")
    valid = driver.check_health(worker, timeout=5)
    assert valid.ok
    assert valid.status is None
    assert str(auth_file) in driver.describe_health(worker)


def test_claudecode_oauth_check_health_validates_credentials_and_optional_root(tmp_path: Path, monkeypatch) -> None:
    def boom(*_a, **_k):
        raise AssertionError("http_ping must not be called for OAuth workers")

    monkeypatch.setattr(requests, "post", boom)
    creds_file = tmp_path / ".credentials.json"
    root_file = tmp_path / ".claude.json"
    driver = ClaudeCodeDriver(
        oauth=OAuthCredentialsConfig(
            claude_credentials_path=str(creds_file),
            claude_root_path=str(root_file),
        )
    )
    worker = _oauth_worker("claudecode")

    assert not driver.check_health(worker, timeout=5).ok

    unset_driver = ClaudeCodeDriver(oauth=OAuthCredentialsConfig(claude_credentials_path=None))
    unset_res = unset_driver.check_health(worker, timeout=5)
    assert not unset_res.ok
    assert "not configured" in unset_res.detail

    dir_driver = ClaudeCodeDriver(oauth=OAuthCredentialsConfig(claude_credentials_path=str(tmp_path)))
    dir_res = dir_driver.check_health(worker, timeout=5)
    assert not dir_res.ok
    assert "not a file" in dir_res.detail

    creds_file.write_text('{"mcpOAuth": {}}', encoding="utf-8")
    missing_key = driver.check_health(worker, timeout=5)
    assert not missing_key.ok
    assert "claudeAiOauth" in missing_key.detail

    creds_file.write_text('{"claudeAiOauth": {"accessToken": "tok"}}', encoding="utf-8")
    assert driver.check_health(worker, timeout=5).ok

    root_file.write_text("{broken", encoding="utf-8")
    bad_root = driver.check_health(worker, timeout=5)
    assert not bad_root.ok
    assert "invalid JSON" in bad_root.detail

    root_file.write_text('{"hasCompletedOnboarding": true}', encoding="utf-8")
    assert driver.check_health(worker, timeout=5).ok
    assert str(creds_file) in driver.describe_health(worker)


def test_run_startup_healthchecks_supports_mixed_oauth_and_api_or_mock_workers(tmp_path: Path, monkeypatch) -> None:
    codex_auth = tmp_path / "codex-auth.json"
    codex_auth.write_text('{"tokens": {"access_token": "tok"}}', encoding="utf-8")
    claude_creds = tmp_path / "claude-creds.json"
    claude_creds.write_text('{"claudeAiOauth": {"accessToken": "tok"}}', encoding="utf-8")

    captured = _capture_post(monkeypatch, _Resp(200))
    config = DispatchConfig.model_validate(
        {
            "server": "http://127.0.0.1:8000",
            "runtime": {
                "interval": 3,
                "max_workers": 4,
                "max_running_projects": 1,
                "max_project_workers": 2,
                "healthcheck_timeout": 5,
                "prompt_group": "default",
            },
            "tasks": {
                "bootstrap": {"timeout": 10, "conclude_timeout": 5},
                "reason": {"timeout": 10, "max_intents": 3},
                "explore": {"timeout": 10, "conclude_timeout": 5},
            },
            "container": {
                "image": "img",
                "network_mode": "bridge",
                "completed_action": "stop",
                "oauth": {
                    "codex_auth_path": str(codex_auth),
                    "claude_credentials_path": str(claude_creds),
                    "claude_root_path": None,
                },
            },
            "workers": [
                {"name": "codex-oauth", "type": "codex", "auth": "oauth", "task_types": ["reason"], "max_running": 1, "priority": 0},
                {"name": "claude-oauth", "type": "claudecode", "auth": "oauth", "task_types": ["explore"], "max_running": 1, "priority": 1},
                {
                    "name": "claude-api",
                    "type": "claudecode",
                    "auth": "api_key",
                    "task_types": ["bootstrap"],
                    "max_running": 1,
                    "priority": 2,
                    "env": {
                        "ANTHROPIC_MODEL": "m",
                        "ANTHROPIC_BASE_URL": "http://api",
                        "ANTHROPIC_AUTH_TOKEN": "tok",
                    },
                },
            ],
        }
    )

    results = {r.worker_name: r for r in run_startup_healthchecks(config)}

    assert results["codex-oauth"].ok
    assert results["claude-oauth"].ok
    assert results["claude-api"].ok
    assert captured["url"] == "http://api/v1/messages"


def test_deepseek_check_health_hits_chat_completions(monkeypatch) -> None:
    captured = _capture_post(monkeypatch, _Resp(200))
    worker = _worker("deepseek", {"DEEPSEEK_API_KEY": "k", "DEEPSEEK_MODEL": "deepseek-flash"})

    result = DeepSeekDriver().check_health(worker, timeout=5)

    assert result.ok
    assert captured["url"] == "https://api.deepseek.com/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer k"
    assert captured["json"]["model"] == "deepseek-flash"


def test_opencode_check_health_pings_provider_from_model(monkeypatch) -> None:
    captured = _capture_post(monkeypatch, _Resp(200))
    worker = _worker("opencode", {"OPENCODE_MODEL": "anthropic/claude-test", "ANTHROPIC_API_KEY": "k"})

    result = OpencodeDriver().check_health(worker, timeout=5)

    assert result.ok
    assert captured["url"] == "https://api.anthropic.com/v1/messages"
    assert captured["json"]["model"] == "claude-test"


def test_opencode_free_model_check_health_ok_without_key_or_ping(monkeypatch) -> None:
    def boom(*_a, **_k):
        raise AssertionError("no ping expected for signed-out free opencode models")

    monkeypatch.setattr(requests, "post", boom)
    for model in ("opencode/big-pickle", "opencode/muse-ember-1.1-free"):
        worker = _worker("opencode", {"OPENCODE_MODEL": model})
        result = OpencodeDriver().check_health(worker, timeout=5)
        assert result.ok, model
        assert result.status is None
        assert "free" in result.detail


def test_opencode_paid_model_check_health_requires_key_but_never_pings(monkeypatch) -> None:
    def boom(*_a, **_k):
        raise AssertionError("no ping expected for opencode provider models")

    monkeypatch.setattr(requests, "post", boom)
    missing = _worker("opencode", {"OPENCODE_MODEL": "opencode/claude-sonnet-4-5"})
    result = OpencodeDriver().check_health(missing, timeout=5)
    assert not result.ok
    assert "missing OPENCODE_API_KEY" in result.detail

    present = _worker("opencode", {"OPENCODE_MODEL": "opencode/claude-sonnet-4-5", "OPENCODE_API_KEY": "k"})
    assert OpencodeDriver().check_health(present, timeout=5).ok


def test_crush_check_health_pings_openai_provider(monkeypatch) -> None:
    captured = _capture_post(monkeypatch, _Resp(200))
    worker = _worker("crush", {"CRUSH_MODEL": "openai/gpt-test", "OPENAI_API_KEY": "k"})

    result = CrushDriver().check_health(worker, timeout=5)

    assert result.ok
    assert captured["url"] == "https://api.openai.com/v1/chat/completions"
    assert captured["json"]["model"] == "gpt-test"


def test_kimi_cursor_kiro_copilot_check_health_env_presence() -> None:
    assert KimiDriver().check_health(_worker("kimi", {"KIMI_API_KEY": "k", "KIMI_MODEL": "m"}), timeout=5).ok
    assert CursorDriver().check_health(_worker("cursor", {"CURSOR_API_KEY": "k", "CURSOR_MODEL": "auto"}), timeout=5).ok
    assert KiroDriver().check_health(_worker("kiro", {"KIRO_API_KEY": "k"}), timeout=5).ok
    assert CopilotDriver().check_health(_worker("copilot", {"COPILOT_GITHUB_TOKEN": "t"}), timeout=5).ok
