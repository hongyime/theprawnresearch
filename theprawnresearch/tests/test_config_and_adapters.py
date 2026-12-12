from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from theprawnresearch.dispatcher.config import DispatchConfig, OAuthCredentialsConfig, WorkerConfig, validate_prompt_resources
from theprawnresearch.dispatcher.workers.adapters.claudecode import ClaudeCodeDriver
from theprawnresearch.dispatcher.workers.adapters.codex import CodexDriver
from theprawnresearch.dispatcher.workers.adapters.pi import PiDriver

from conftest import make_config


def test_dispatch_config_merges_common_env_with_worker_override() -> None:
    payload = make_config().model_dump()
    payload["common_env"] = {"SHARED": "common", "OVERRIDE": "common"}
    payload["workers"][0]["env"] = {"OVERRIDE": "worker"}

    config = DispatchConfig.model_validate(payload)

    assert config.workers[0].env["SHARED"] == "common"
    assert config.workers[0].env["OVERRIDE"] == "worker"


def test_dispatch_config_defaults_worker_healthcheck_and_rejects_unknown_mode() -> None:
    payload = make_config().model_dump()
    payload["runtime"].pop("worker_healthcheck")

    assert DispatchConfig.model_validate(payload).runtime.worker_healthcheck == "startup_only"

    payload["runtime"]["worker_healthcheck"] = "sometimes"
    with pytest.raises(ValidationError):
        DispatchConfig.model_validate(payload)


def test_dispatch_config_rejects_duplicate_workers_and_excess_project_parallelism() -> None:
    payload = make_config().model_dump()
    payload["workers"].append(dict(payload["workers"][0]))
    with pytest.raises(ValidationError, match="worker names must be unique"):
        DispatchConfig.model_validate(payload)

    payload = make_config().model_dump()
    payload["runtime"]["max_project_workers"] = 3
    with pytest.raises(ValidationError, match="max_project_workers cannot exceed max_workers"):
        DispatchConfig.model_validate(payload)


def test_pi_worker_rejects_invalid_context_window() -> None:
    with pytest.raises(ValidationError, match="PI_MODEL_CONTEXT_WINDOW must be greater than 0"):
        WorkerConfig.model_validate(
            {
                "name": "pi",
                "type": "pi",
                "task_types": ["explore"],
                "max_running": 1,
                "priority": 0,
                "env": {
                    "PI_MODEL": "model",
                    "PI_BASE_URL": "http://api",
                    "PI_API_KEY": "secret",
                    "PI_PROVIDER_API": "openai-completions",
                    "PI_MODEL_CONTEXT_WINDOW": "0",
                },
            }
        )


def test_mock_worker_rejects_unknown_phase_configuration() -> None:
    with pytest.raises(ValidationError, match="unsupported mock env keys"):
        WorkerConfig.model_validate(
            {
                "name": "mock",
                "type": "mock",
                "task_types": ["explore"],
                "max_running": 1,
                "priority": 0,
                "env": {"MOCK_UNKNOWN": "{}"},
            }
        )


def test_bundled_prompt_groups_have_required_placeholders() -> None:
    validate_prompt_resources("default")
    validate_prompt_resources("mock")


def test_pi_driver_models_json_and_execute_argv_include_context_window_and_tools() -> None:
    worker = WorkerConfig.model_validate(
        {
            "name": "pi-worker",
            "type": "pi",
            "task_types": ["explore"],
            "max_running": 1,
            "priority": 0,
            "env": {
                "PI_MODEL": "model",
                "PI_BASE_URL": "http://api",
                "PI_API_KEY": "secret",
                "PI_PROVIDER_API": "openai-completions",
                "PI_MODEL_CONTEXT_WINDOW": "131072",
            },
        }
    )

    result = PiDriver().build_execute(worker, "prompt", None)
    models = json.loads(result.argv[5])

    assert models["providers"]["theprawnresearch"]["models"][0]["contextWindow"] == 131072
    assert "--tools" in result.argv
    assert result.argv[-2:] == ["-p", "prompt"]


def test_codex_driver_execute_argv_passes_model_endpoint_and_prompt() -> None:
    worker = WorkerConfig.model_validate(
        {
            "name": "codex",
            "type": "codex",
            "task_types": ["reason"],
            "max_running": 1,
            "priority": 0,
            "env": {
                "CODEX_MODEL": "gpt-test",
                "CODEX_BASE_URL": "http://api/v1",
                "OPENAI_API_KEY": "secret",
            },
        }
    )

    argv = CodexDriver().build_execute(worker, "prompt", None).argv

    assert "--model" in argv
    assert "gpt-test" in argv
    assert 'model_providers.theprawnresearch.base_url="http://api/v1"' in argv
    assert argv[-2:] == ["--", "prompt"]


def test_worker_config_defaults_auth_to_api_key_and_rejects_unsupported_oauth_types() -> None:
    default_worker = WorkerConfig.model_validate(
        {
            "name": "claude",
            "type": "claudecode",
            "task_types": ["explore"],
            "max_running": 1,
            "priority": 0,
        }
    )
    assert default_worker.auth == "api_key"

    for unsupported_type in ("pi", "mock"):
        with pytest.raises(ValidationError, match="does not support auth='oauth'"):
            WorkerConfig.model_validate(
                {
                    "name": f"{unsupported_type}-oauth",
                    "type": unsupported_type,
                    "auth": "oauth",
                    "task_types": ["explore"],
                    "max_running": 1,
                    "priority": 0,
                }
            )


def test_dispatch_config_accepts_container_oauth_workers_without_api_keys() -> None:
    payload = make_config().model_dump()
    payload["container"] = {
        "image": "theprawnresearch-worker-oauth:latest",
        "network_mode": "bridge",
        "completed_action": "stop",
    }
    payload["workers"] = [
        {
            "name": "codex-oauth",
            "type": "codex",
            "auth": "oauth",
            "task_types": ["bootstrap", "reason", "explore"],
            "max_running": 1,
            "priority": 0,
        },
        {
            "name": "claude-oauth",
            "type": "claudecode",
            "auth": "oauth",
            "task_types": ["explore"],
            "max_running": 1,
            "priority": 1,
            "env": {"ANTHROPIC_MODEL": "claude-sonnet-4-6"},
        },
    ]

    config = DispatchConfig.model_validate(payload)

    assert config.workers[0].auth == "oauth"
    assert config.workers[1].auth == "oauth"
    assert config.container is not None
    assert config.container.oauth == OAuthCredentialsConfig()


def test_dispatch_config_mixed_oauth_and_api_key_still_enforces_api_key_env() -> None:
    payload = make_config().model_dump()
    payload["workers"] = [
        {
            "name": "codex-oauth",
            "type": "codex",
            "auth": "oauth",
            "task_types": ["explore"],
            "max_running": 1,
            "priority": 0,
        },
        {
            "name": "claude-api",
            "type": "claudecode",
            "auth": "api_key",
            "task_types": ["reason"],
            "max_running": 1,
            "priority": 1,
        },
    ]

    with pytest.raises(ValidationError, match="worker claude-api missing env keys"):
        DispatchConfig.model_validate(payload)


def test_container_oauth_config_accepts_custom_paths_and_forbids_unknown_fields() -> None:
    payload = make_config().model_dump()
    payload["container"]["oauth"] = {
        "codex_auth_path": "/custom/codex/auth.json",
        "claude_credentials_path": None,
        "claude_root_path": None,
    }
    config = DispatchConfig.model_validate(payload)
    assert config.container is not None
    assert config.container.oauth == OAuthCredentialsConfig(
        codex_auth_path="/custom/codex/auth.json",
        claude_credentials_path=None,
        claude_root_path=None,
    )

    payload["container"]["oauth"]["unknown_field"] = "bad"
    with pytest.raises(ValidationError):
        DispatchConfig.model_validate(payload)


def test_codex_oauth_driver_omits_theprawnresearch_provider_and_passes_optional_model() -> None:
    worker = WorkerConfig.model_validate(
        {
            "name": "codex-oauth",
            "type": "codex",
            "auth": "oauth",
            "task_types": ["explore"],
            "max_running": 1,
            "priority": 0,
        }
    )
    driver = CodexDriver()
    execute_argv = driver.build_execute(worker, "prompt", None).argv
    conclude_argv = driver.build_conclude(worker, "prompt", "sess-1")

    assert execute_argv == ["codex", "exec", "--dangerously-bypass-approvals-and-sandbox", "--", "prompt"]
    assert conclude_argv == ["codex", "exec", "resume", "sess-1", "--dangerously-bypass-approvals-and-sandbox", "--", "prompt"]
    assert not any("model_provider" in arg for arg in execute_argv + conclude_argv)

    worker_with_model = worker.model_copy(update={"env": {"CODEX_MODEL": "gpt-5.4"}})
    execute_with_model = driver.build_execute(worker_with_model, "prompt", None).argv
    conclude_with_model = driver.build_conclude(worker_with_model, "prompt", "sess-1")

    assert execute_with_model == [
        "codex",
        "exec",
        "--dangerously-bypass-approvals-and-sandbox",
        "--model",
        "gpt-5.4",
        "--",
        "prompt",
    ]
    assert conclude_with_model == [
        "codex",
        "exec",
        "resume",
        "sess-1",
        "--dangerously-bypass-approvals-and-sandbox",
        "--model",
        "gpt-5.4",
        "--",
        "prompt",
    ]


def test_claudecode_oauth_driver_builds_commands_without_api_env() -> None:
    worker = WorkerConfig.model_validate(
        {
            "name": "claude-oauth",
            "type": "claudecode",
            "auth": "oauth",
            "task_types": ["explore"],
            "max_running": 1,
            "priority": 0,
        }
    )
    driver = ClaudeCodeDriver()
    session = driver.prepare_session()
    execute = driver.build_execute(worker, "prompt", session)
    conclude = driver.build_conclude(worker, "prompt", session or "sess-1")

    assert execute.argv == [
        "claude",
        "--session-id",
        session,
        "--dangerously-skip-permissions",
        "-p",
        "--",
        "prompt",
    ]
    assert conclude == [
        "claude",
        "-r",
        session,
        "--dangerously-skip-permissions",
        "-p",
        "--",
        "prompt",
    ]


def test_shipped_oauth_example_config_is_valid() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    config = DispatchConfig.load(repo_root / "dispatch.oauth.example.yaml")

    assert config.runtime.execution == "container"
    assert config.container is not None
    assert config.container.image == "theprawnresearch-worker-oauth:latest"
    assert config.container.network_mode == "bridge"
    assert config.container.oauth is not None
    assert [w.auth for w in config.workers] == ["oauth", "oauth"]



