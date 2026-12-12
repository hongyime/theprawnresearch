from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import threading

from theprawnresearch.dispatcher.config import ContainerConfig, OAuthCredentialsConfig
from theprawnresearch.dispatcher.protocol.client import ApiResult
from theprawnresearch.dispatcher.runtime.cancellation import TaskCancellation
from theprawnresearch.dispatcher.runtime.containers import ContainerManager
from theprawnresearch.dispatcher.runtime.heartbeat import HeartbeatLease


@dataclass
class FakeProcess:
    cancelled: list[str] = field(default_factory=list)
    kill_count: int = 0

    def cancel(self, reason: str) -> None:
        self.cancelled.append(reason)

    def kill(self) -> None:
        self.kill_count += 1


class FakeContainer:
    def __init__(self) -> None:
        self.client = type("Client", (), {"api": object()})()
        self.stop_count = 0
        self.start_count = 0
        self.archives: list[tuple[str, bytes]] = []
        self.archive_result = True

    def start(self) -> None:
        self.start_count += 1

    def stop(self, timeout: int) -> None:
        assert timeout == 1
        self.stop_count += 1

    def put_archive(self, path: str, archive: bytes) -> bool:
        self.archives.append((path, archive))
        return self.archive_result


def _manager(*, completed_action: str = "stop", oauth: OAuthCredentialsConfig | None = None) -> ContainerManager:
    manager = ContainerManager.__new__(ContainerManager)
    manager._config = ContainerConfig(
        image="image",
        network_mode="host",
        completed_action=completed_action,
        oauth=oauth,
    )
    return manager


def test_task_cancellation_keeps_first_reason_and_cancels_late_process() -> None:
    cancellation = TaskCancellation()

    assert cancellation.cancel("project stopped")
    assert not cancellation.cancel("second reason")
    assert cancellation.reason == "project stopped"

    process = FakeProcess()
    cancellation.attach_process(process)
    assert process.cancelled == ["project stopped"]


def test_heartbeat_conflict_failure_kills_attached_process() -> None:
    process = FakeProcess()
    lease = HeartbeatLease(lambda: ApiResult(409, text="lost"), "intent", "worker", interval=60)
    lease.attach_process(process)

    lease._fail(409, "lost")

    assert lease.failure is not None
    assert lease.failure.status_code == 409
    assert process.kill_count == 1


def test_container_manager_build_exec_process_wraps_command_with_timeout() -> None:
    manager = _manager()
    container = FakeContainer()
    manager._require_container = lambda _name: container

    process = manager.build_exec_process("container", {"A": "B"}, ["agent", "-p", "prompt"], timeout_seconds=300)

    assert process.command == ["timeout", "-k", "5s", "300s", "agent", "-p", "prompt"]
    assert process.env == {"A": "B"}


def test_completed_container_stop_action_only_stops_running_container() -> None:
    manager = _manager()
    container = FakeContainer()
    states = iter(["running", "exited"])
    manager.inspect_state = lambda _name: next(states)
    manager._require_container = lambda _name: container

    assert manager.cleanup_completed("proj/001")
    assert manager.container_name("proj/001") == "theprawnresearch-dispatch-proj-001"
    assert container.stop_count == 1


def test_stopped_container_cleanup_is_noop_after_container_has_already_stopped() -> None:
    manager = _manager()
    manager.inspect_state = lambda _name: "exited"

    assert manager.cleanup_stopped("proj_001")


def test_write_text_file_uses_archive_api_and_rejects_false_result() -> None:
    manager = _manager()
    container = FakeContainer()
    manager._require_container = lambda _name: container

    manager.write_text_file("container", "/tmp/graph.yaml", "facts: []\n")
    assert container.archives[0][0] == "/tmp"

    container.archive_result = False
    try:
        manager.write_text_file("container", "/tmp/graph.yaml", "facts: []\n")
    except RuntimeError as exc:
        assert "failed to write container file" in str(exc)
    else:
        raise AssertionError("expected failed put_archive result to raise")


def test_ensure_running_seeds_oauth_credentials_on_create_and_restart(tmp_path: Path) -> None:
    codex_auth = tmp_path / "auth.json"
    codex_auth.write_text('{"tokens":{"access_token":"tok"}}', encoding="utf-8")
    oauth = OAuthCredentialsConfig(
        codex_auth_path=str(codex_auth),
        claude_credentials_path=None,
        claude_root_path=None,
    )
    manager = _manager(oauth=oauth)
    container = FakeContainer()
    created_calls: list[tuple] = []

    class FakeContainers:
        def run(self, *args, **kwargs):
            created_calls.append((args, kwargs))
            return container

    manager._client = type("Client", (), {"containers": FakeContainers()})()
    manager._ensure_running_locks = {}
    manager._ensure_running_locks_guard = threading.Lock()
    manager._require_container = lambda _name: container

    # Case 1: New container created -> seeds archive
    manager.inspect_state = lambda _name: None
    assert manager.ensure_running("proj_001") == "theprawnresearch-dispatch-proj_001"
    assert len(created_calls) == 1
    assert len(container.archives) == 1
    assert container.archives[0][0] == "/home/kali"

    # Case 2: Existing exited container -> starts and refreshes credentials
    manager.inspect_state = lambda _name: "exited"
    assert manager.ensure_running("proj_001") == "theprawnresearch-dispatch-proj_001"
    assert container.start_count == 1
    assert len(container.archives) == 2

    # Case 3: Already running -> does not overwrite mid-flight
    manager.inspect_state = lambda _name: "running"
    assert manager.ensure_running("proj_001") == "theprawnresearch-dispatch-proj_001"
    assert len(container.archives) == 2

