from __future__ import annotations

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from theprawnresearch.dispatcher.config import DispatchConfig, LocalConfig, OAuthCredentialsConfig, WorkerConfig, validate_prompt_resources
from theprawnresearch.dispatcher.runtime.local_backend import LocalBackend
from theprawnresearch.dispatcher.workers.adapters.claudecode import ClaudeCodeDriver
from theprawnresearch.dispatcher.workers.adapters.codex import CodexDriver
from theprawnresearch.dispatcher.workers.adapters.copilot import CopilotDriver
from theprawnresearch.dispatcher.workers.adapters.crush import CrushDriver
from theprawnresearch.dispatcher.workers.adapters.cursor import CursorDriver
from theprawnresearch.dispatcher.workers.adapters.deepseek import DeepSeekDriver
from theprawnresearch.dispatcher.workers.adapters.kiro import KiroDriver
from theprawnresearch.dispatcher.workers.adapters.kimi import KimiDriver
from theprawnresearch.dispatcher.workers.adapters.opencode import OpencodeDriver
from theprawnresearch.dispatcher.workers.adapters.pi import PiDriver
from theprawnresearch.dispatcher.workers.registry import get_driver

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


def test_kiro_and_opencode_oauth_workers_healthcheck_seeded_files(tmp_path: Path) -> None:
    oauth = OAuthCredentialsConfig(
        codex_auth_path=None,
        claude_credentials_path=None,
        claude_root_path=None,
        kiro_data_dir=str(tmp_path / "missing-kiro"),
        opencode_data_dir=str(tmp_path / "missing-opencode"),
    )
    kiro_worker = WorkerConfig.model_validate(
        {"name": "kiro-o", "type": "kiro", "auth": "oauth", "task_types": ["explore"], "max_running": 1, "priority": 0}
    )
    opencode_worker = WorkerConfig.model_validate(
        {"name": "oc-o", "type": "opencode", "auth": "oauth", "task_types": ["explore"], "max_running": 1, "priority": 0}
    )
    assert kiro_worker.auth == "oauth" and opencode_worker.auth == "oauth"
    assert not KiroDriver(oauth=oauth).check_health(kiro_worker, timeout=5).ok
    assert not OpencodeDriver(oauth=oauth).check_health(opencode_worker, timeout=5).ok

    kiro_dir = tmp_path / "kiro-data"
    kiro_dir.mkdir()
    (kiro_dir / "data.sqlite3").write_bytes(b"sqlite")
    opencode_dir = tmp_path / "opencode"
    opencode_dir.mkdir()
    (opencode_dir / "auth.json").write_text('{"anthropic":{"type":"oauth"}}', encoding="utf-8")
    oauth = oauth.model_copy(update={"kiro_data_dir": str(kiro_dir), "opencode_data_dir": str(opencode_dir)})

    kiro_health = KiroDriver(oauth=oauth).check_health(kiro_worker, timeout=5)
    opencode_health = OpencodeDriver(oauth=oauth).check_health(opencode_worker, timeout=5)
    assert kiro_health.ok and "oauth ready" in kiro_health.detail
    assert opencode_health.ok and "oauth ready" in opencode_health.detail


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
    repo_root = Path(__file__).resolve().parents[1]
    config = DispatchConfig.load(repo_root / "dispatch.oauth.example.yaml")

    assert config.runtime.execution == "container"
    assert config.container is not None
    assert config.container.image == "theprawnresearch-worker-oauth:latest"
    assert config.container.network_mode == "bridge"
    assert config.container.oauth is not None
    assert [w.auth for w in config.workers] == ["oauth", "oauth"]


def test_shipped_adapters_example_config_is_valid() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    config = DispatchConfig.load(repo_root / "dispatch.adapters.example.yaml")

    assert config.runtime.execution == "container"
    assert {w.type for w in config.workers} == {
        "kiro",
        "opencode",
        "deepseek",
        "cursor",
        "kimi",
        "crush",
        "copilot",
    }


def _adapter_worker(worker_type: str, env: dict[str, str] | None = None) -> WorkerConfig:
    return WorkerConfig.model_validate(
        {
            "name": f"{worker_type}-w",
            "type": worker_type,
            "task_types": ["explore"],
            "max_running": 1,
            "priority": 0,
            "env": env or {},
        }
    )


def test_opencode_driver_argv_and_jsonl_extract() -> None:
    worker = _adapter_worker("opencode", {"OPENCODE_MODEL": "anthropic/claude-test"})
    driver = OpencodeDriver()

    execute = driver.build_execute(worker, "prompt", "sess-1")
    assert execute.argv == [
        "opencode",
        "run",
        "--standalone",
        "--format",
        "json",
        "--auto",
        "--model",
        "anthropic/claude-test",
        "--session",
        "sess-1",
        "prompt",
    ]
    assert execute.session == "sess-1"
    assert "--standalone" not in OpencodeDriver(local=True).build_execute(worker, "prompt", "sess-1").argv
    assert driver.build_conclude(worker, "again", "sess-1")[-1] == "again"

    new_session_argv = driver.build_execute(worker, "prompt", None).argv
    assert new_session_argv[new_session_argv.index("--title") + 1] == "theprawnresearch task"
    assert "--session" not in new_session_argv
    assert "--title" not in driver.build_conclude(worker, "again", "sess-1")

    stdout = (
        '{"type":"step_start","sessionID":"s9","part":{}}\n'
        '{"type":"text","sessionID":"s9","part":{"text":"{\\"ok\\":true}"}}\n'
    )
    assert driver.extract_session(None, stdout, "") == "s9"
    assert driver.extract_response_text(stdout, "") == '{"ok":true}'


def test_opencode_pools_pin_distinct_free_models_and_env_reaches_local_process(tmp_path: Path) -> None:
    pools = [
        ("opencode-pool-a", "opencode/big-pickle"),
        ("opencode-pool-b", "opencode/muse-ember-1.1-free"),
    ]
    pool_envs: dict[str, dict[str, str]] = {}
    for name, model in pools:
        env = {
            "OPENCODE_MODEL": model,
            "OPENCODE_API_KEY": "public",
            "OPENCODE_CONFIG_CONTENT": json.dumps({"model": model, "small_model": model}),
            "OPENCODE_DISABLE_PROJECT_CONFIG": "1",
            "XDG_CONFIG_HOME": f"/tmp/eval/{name}/config",
            "XDG_DATA_HOME": f"/tmp/eval/{name}/data",
            "XDG_STATE_HOME": f"/tmp/eval/{name}/state",
            "XDG_CACHE_HOME": f"/tmp/eval/{name}/cache",
        }
        pool_envs[name] = env
        worker = WorkerConfig.model_validate(
            {"name": name, "type": "opencode", "task_types": ["reason"], "max_running": 1, "priority": 0, "env": env}
        )
        assert worker.env == env
        assert json.loads(worker.env["OPENCODE_CONFIG_CONTENT"]) == {"model": model, "small_model": model}

        local_argv = OpencodeDriver(local=True).build_execute(worker, "prompt", None).argv
        assert local_argv[local_argv.index("--model") + 1] == model
        assert "--standalone" not in local_argv

        container_argv = OpencodeDriver().build_execute(worker, "prompt", None).argv
        assert container_argv[container_argv.index("--model") + 1] == model
        assert "--standalone" in container_argv

    backend = LocalBackend(LocalConfig(workspace_root=str(tmp_path)))
    proc = backend.build_exec_process(str(tmp_path), pool_envs["opencode-pool-a"], ["opencode", "run", "x"])
    assert proc.env["OPENCODE_CONFIG_CONTENT"] == pool_envs["opencode-pool-a"]["OPENCODE_CONFIG_CONTENT"]
    assert proc.env["XDG_DATA_HOME"] == "/tmp/eval/opencode-pool-a/data"
    assert proc.env["OPENCODE_DISABLE_PROJECT_CONFIG"] == "1"


def test_kiro_driver_argv_and_result_extract() -> None:
    driver = KiroDriver()
    plain = _adapter_worker("kiro", {"KIRO_API_KEY": "k"})
    assert driver.build_execute(plain, "prompt", None).argv == [
        "kiro-cli",
        "chat",
        "--no-interactive",
        "--trust-all-tools",
        "--output-format",
        "stream-json",
        "prompt",
    ]
    worker = _adapter_worker("kiro", {"KIRO_API_KEY": "k", "KIRO_MODEL": "kiro-test"})
    conclude = driver.build_conclude(worker, "prompt", "sess-1")
    assert conclude[-5:] == ["--model", "kiro-test", "--resume-id", "sess-1", "prompt"]

    stdout = (
        json.dumps({"type": "sessionUpdate", "data": {"sessionId": "ks1", "update": {"sessionUpdate": "agent_message_chunk", "content": '{"a":1}'}}}) + "\n"
        + json.dumps({"type": "runFinished", "data": {"sessionId": "ks1", "status": "success", "finalText": '{"a":1}'}}) + "\n"
    )
    assert driver.extract_session(None, stdout, "") == "ks1"
    assert driver.extract_response_text(stdout, "") == '{"a":1}'


def test_copilot_driver_extracts_delta_content_chunks() -> None:
    driver = CopilotDriver()
    stdout = (
        json.dumps({"type": "assistant.message_delta", "data": {"deltaContent": '{"accepted":'}}) + "\n"
        + json.dumps({"type": "assistant.message_delta", "data": {"deltaContent": "true}"}}) + "\n"
    )
    assert driver.extract_response_text(stdout, "") == '{"accepted":true}'


def test_cursor_driver_argv_and_result_extract() -> None:
    worker = _adapter_worker("cursor", {"CURSOR_API_KEY": "k", "CURSOR_MODEL": "auto"})
    driver = CursorDriver()

    assert driver.build_execute(worker, "prompt", None).argv == [
        "agent",
        "-p",
        "--output-format",
        "stream-json",
        "--force",
        "--model",
        "auto",
        "prompt",
    ]
    conclude = driver.build_conclude(worker, "prompt", "sess-1")
    assert conclude[-3:] == ["--resume", "sess-1", "prompt"]

    stdout = json.dumps({"type": "result", "result": '{"b":2}', "session_id": "cs1"}) + "\n"
    assert driver.extract_session(None, stdout, "") == "cs1"
    assert driver.extract_response_text(stdout, "") == '{"b":2}'


def test_kimi_driver_container_wrapper_and_local_argv() -> None:
    worker = _adapter_worker("kimi", {"KIMI_API_KEY": "k", "KIMI_MODEL": "kimi-model"})
    driver = KimiDriver()
    session = driver.prepare_session()

    argv = driver.build_execute(worker, "prompt", session).argv
    assert argv[:2] == ["/bin/sh", "-lc"]
    assert "KIMI_CODE_HOME" in argv[2]
    assert "api_key_env" in argv[2]
    assert argv[3] == "--"
    assert argv[4].endswith("theprawnresearch-kimi/kimi-w")
    assert argv[5:] == ["--output-format", "stream-json", "-m", "kimi-model", "-S", session, "--prompt", "prompt"]

    local_argv = KimiDriver(local=True).build_execute(worker, "prompt", session).argv
    assert local_argv[0] == "kimi"
    assert local_argv[1:] == argv[5:]


def test_crush_driver_seeded_session_argv() -> None:
    worker = _adapter_worker("crush", {"CRUSH_MODEL": "anthropic/claude-test"})
    driver = CrushDriver()
    session = driver.prepare_session()

    execute = driver.build_execute(worker, "prompt", session)
    assert execute.argv == [
        "crush",
        "run",
        "--quiet",
        "--model",
        "anthropic/claude-test",
        "--reasoning-effort",
        "high",
        "--session",
        session,
        "prompt",
    ]
    assert driver.build_conclude(worker, "again", session) == execute.argv[:-1] + ["again"]


def test_copilot_driver_execute_and_conclude_argv() -> None:
    worker = _adapter_worker("copilot", {"COPILOT_GITHUB_TOKEN": "t", "COPILOT_MODEL": "copilot-test"})
    driver = CopilotDriver()
    session = driver.prepare_session()

    assert driver.build_execute(worker, "prompt", session).argv == [
        "copilot",
        "--output-format=json",
        "--allow-all-tools",
        "--session-id",
        session,
        "--model=copilot-test",
        "-p",
        "prompt",
    ]
    assert driver.build_conclude(worker, "prompt", session) == [
        "copilot",
        "--output-format=json",
        "--allow-all-tools",
        "--resume",
        session,
        "--model=copilot-test",
        "-p",
        "prompt",
    ]


def test_deepseek_driver_argv_embeds_chat_client() -> None:
    worker = _adapter_worker("deepseek", {"DEEPSEEK_API_KEY": "k", "DEEPSEEK_MODEL": "deepseek-flash"})
    driver = DeepSeekDriver()
    session = driver.prepare_session()

    argv = driver.build_execute(worker, "prompt", session).argv
    assert argv[0] == "python3"
    assert argv[1] == "-c"
    assert "/chat/completions" in argv[2]
    assert argv[3].endswith("theprawnresearch-deepseek/deepseek-w")
    assert argv[4] == session
    assert argv[5] == "prompt"
    assert driver.build_conclude(worker, "again", session)[-1] == "again"

    local_argv = DeepSeekDriver(local=True).build_execute(worker, "prompt", session).argv
    assert "python" in local_argv[0].lower()


def test_registry_covers_new_adapter_types_and_rejects_oauth() -> None:
    expected_binary = {
        "kiro": "kiro-cli",
        "opencode": "opencode",
        "cursor": "agent",
        "kimi": "kimi",
        "crush": "crush",
        "copilot": "copilot",
    }
    for worker_type, binary in expected_binary.items():
        assert get_driver(worker_type).type_name == worker_type
        assert get_driver(worker_type, "local").local_binary() == binary
    assert get_driver("deepseek").type_name == "deepseek"
    assert "python" in (get_driver("deepseek", "local").local_binary() or "").lower()

    oauth = OAuthCredentialsConfig()
    for worker_type in ("kiro", "opencode"):
        assert get_driver(worker_type, oauth=oauth).type_name == worker_type

    for worker_type in ("deepseek", "cursor", "kimi", "crush", "copilot"):
        with pytest.raises(ValidationError, match="does not support auth='oauth'"):
            WorkerConfig.model_validate(
                {
                    "name": f"{worker_type}-oauth",
                    "type": worker_type,
                    "auth": "oauth",
                    "task_types": ["explore"],
                    "max_running": 1,
                    "priority": 0,
                }
            )



