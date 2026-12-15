from __future__ import annotations

import io
import json
import logging
from pathlib import Path, PurePosixPath
import tarfile
import threading

import docker
from docker.errors import APIError, DockerException, NotFound
from docker.models.containers import Container

from theprawnresearch.dispatcher.config import ContainerConfig, OAuthCredentialsConfig
from theprawnresearch.dispatcher.runtime.process import ManagedProcess

LOG = logging.getLogger(__name__)
WORKER_HOME = "/home/kali"
WORKER_UID = 1000
WORKER_GID = 1000
WORKER_UNAME = "kali"
WORKER_GNAME = "kali"


def sanitize_claude_root_json(raw: str) -> str:
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise ValueError("claude.json must be a JSON object")
    sanitized: dict[str, object] = {"hasCompletedOnboarding": True}
    if data.get("oauthAccount") is not None:
        sanitized["oauthAccount"] = data["oauthAccount"]
    return json.dumps(sanitized, ensure_ascii=False, separators=(",", ":"))


class ContainerManager:
    _PREFIX = "theprawnresearch-dispatch-"

    def __init__(self, config: ContainerConfig):
        self._config = config
        self._client = docker.from_env()
        self._ensure_running_locks: dict[str, threading.Lock] = {}
        self._ensure_running_locks_guard = threading.Lock()

    def close(self) -> None:
        self._client.close()

    def container_name(self, project_id: str) -> str:
        sanitized = project_id.replace("/", "-")
        return f"{self._PREFIX}{sanitized}"

    def ensure_running(self, project_id: str) -> str:
        name = self.container_name(project_id)
        with self._ensure_running_lock(name):
            return self._ensure_running_locked(project_id, name)

    def _ensure_running_locked(self, project_id: str, name: str) -> str:
        state = self.inspect_state(name)
        if state == "running":
            LOG.debug("container already running project=%s container=%s", project_id, name)
            return name
        if state is not None:
            LOG.info("starting existing container project=%s container=%s state=%s", project_id, name, state)
            self._start_existing(name)
            return name
        LOG.info("creating container project=%s container=%s image=%s", project_id, name, self._config.image)
        try:
            self._client.containers.run(
                self._config.image,
                ["sleep", "infinity"],
                detach=True,
                name=name,
                network_mode=self._config.network_mode,
                cap_add=self._config.cap_add or None,
            )
            self._seed_oauth_credentials(name)
            LOG.info("created container project=%s container=%s", project_id, name)
            return name
        except APIError as exc:
            if not self._is_name_conflict(exc):
                raise RuntimeError(f"failed to create container {name}: {exc}") from exc
        LOG.info("container name conflict, reusing existing container project=%s container=%s", project_id, name)
        state = self.inspect_state(name)
        if state == "running":
            return name
        if state is not None:
            LOG.info("starting conflicted existing container project=%s container=%s state=%s", project_id, name, state)
            self._start_existing(name)
            return name
        raise RuntimeError(f"failed to create container {name}")

    def _ensure_running_lock(self, name: str) -> threading.Lock:
        with self._ensure_running_locks_guard:
            lock = self._ensure_running_locks.get(name)
            if lock is None:
                lock = threading.Lock()
                self._ensure_running_locks[name] = lock
            return lock

    def inspect_state(self, name: str) -> str | None:
        container = self._get_container(name)
        if container is None:
            return None
        try:
            container.reload()
        except DockerException as exc:
            raise RuntimeError(f"failed to inspect container {name}: {exc}") from exc
        state = container.attrs.get("State", {}).get("Status")
        return str(state) if state else None

    def cleanup_completed(self, project_id: str) -> bool:
        name = self.container_name(project_id)
        state = self.inspect_state(name)
        if state is None:
            return True
        container = self._require_container(name)
        if self._config.completed_action == "remove":
            LOG.info("removing completed project container project=%s container=%s", project_id, name)
            try:
                container.remove(force=True)
            except NotFound:
                return True
            except DockerException as exc:
                LOG.warning("failed to remove container=%s error=%s", name, exc)
                return False
            return self.inspect_state(name) is None
        elif state == "running":
            LOG.info("stopping completed project container project=%s container=%s", project_id, name)
            try:
                container.stop(timeout=1)
            except NotFound:
                return True
            except DockerException as exc:
                LOG.warning("failed to stop container=%s error=%s", name, exc)
                return False
            return self.inspect_state(name) != "running"
        return True

    def cleanup_stopped(self, project_id: str) -> bool:
        name = self.container_name(project_id)
        state = self.inspect_state(name)
        if state != "running":
            return True
        LOG.info("stopping stopped project container project=%s container=%s", project_id, name)
        container = self._require_container(name)
        try:
            container.stop(timeout=1)
        except NotFound:
            return True
        except DockerException as exc:
            LOG.warning("failed to stop stopped project container=%s error=%s", name, exc)
            return False
        return self.inspect_state(name) != "running"

    def cleanup_orphan(self, name: str) -> bool:
        state = self.inspect_state(name)
        if state is None:
            return True
        LOG.info("removing orphan project container container=%s state=%s", name, state)
        container = self._require_container(name)
        try:
            container.remove(force=True)
        except NotFound:
            return True
        except DockerException as exc:
            LOG.warning("failed to remove orphan container=%s error=%s", name, exc)
            return False
        return self.inspect_state(name) is None

    def managed_container_names(self) -> list[str]:
        try:
            containers = self._client.containers.list(all=True)
        except DockerException as exc:
            LOG.warning("failed to list managed containers error=%s", exc)
            return []
        return sorted(container.name for container in containers if container.name.startswith(self._PREFIX))

    def needs_completed_cleanup(self, project_id: str) -> bool:
        name = self.container_name(project_id)
        state = self.inspect_state(name)
        if state is None:
            return False
        if self._config.completed_action == "remove":
            return True
        return state == "running"

    def needs_orphan_cleanup(self, name: str) -> bool:
        return self.inspect_state(name) is not None

    def needs_stopped_cleanup(self, project_id: str) -> bool:
        return self.inspect_state(self.container_name(project_id)) == "running"

    def build_exec_process(
        self,
        container_name: str,
        env: dict[str, str],
        command: list[str],
        timeout_seconds: int | None = None,
        kill_after_seconds: int = 5,
    ) -> ManagedProcess:
        container = self._require_container(container_name)
        argv: list[str] = []
        if timeout_seconds is not None:
            argv.extend(
                [
                    "timeout",
                    "-k",
                    f"{kill_after_seconds}s",
                    f"{timeout_seconds}s",
                ]
            )
        argv.extend(command)
        return ManagedProcess(container, argv, env)

    def write_text_file(self, container_name: str, path: str, content: str) -> None:
        archive_path, archive = self._text_file_archive(path, content)
        container = self._require_container(container_name)
        self._put_archive(container, archive_path, archive, label=f"container file {path}")

    def _seed_oauth_credentials(self, container_name: str) -> None:
        if self._config.oauth is None:
            return
        archive_spec = self._oauth_credentials_archive(self._config.oauth)
        if archive_spec is None:
            return
        archive_path, archive = archive_spec
        container = self._require_container(container_name)
        self._put_archive(container, archive_path, archive, label=f"oauth credentials into {container_name}")

    @staticmethod
    def _put_archive(container: Container, archive_path: str, archive: bytes, *, label: str) -> None:
        try:
            ok = container.put_archive(archive_path, archive)
        except DockerException as exc:
            raise RuntimeError(f"failed to write {label}: {exc}") from exc
        if not ok:
            raise RuntimeError(f"failed to write {label}")

    def _start_existing(self, name: str) -> None:
        LOG.debug("starting container=%s", name)
        container = self._require_container(name)
        try:
            container.start()
            self._seed_oauth_credentials(name)
            return
        except DockerException as exc:
            if self.inspect_state(name) == "running":
                return
            raise RuntimeError(f"failed to start container {name}: {exc}") from exc

    def _get_container(self, name: str) -> Container | None:
        try:
            return self._client.containers.get(name)
        except NotFound:
            return None
        except DockerException as exc:
            raise RuntimeError(f"failed to get container {name}: {exc}") from exc

    def _require_container(self, name: str) -> Container:
        container = self._get_container(name)
        if container is None:
            raise RuntimeError(f"container not found: {name}")
        return container

    @staticmethod
    def _is_name_conflict(exc: APIError) -> bool:
        status_code = getattr(getattr(exc, "response", None), "status_code", None)
        explanation = str(getattr(exc, "explanation", "") or exc)
        return status_code == 409 or "is already in use" in explanation

    @classmethod
    def _oauth_credentials_archive(cls, oauth: OAuthCredentialsConfig) -> tuple[str, bytes] | None:
        entries: list[tuple[str, bytes | None, int]] = []
        if oauth.codex_auth_path:
            codex_path = Path(oauth.codex_auth_path)
            if codex_path.is_file():
                entries.append((".codex", None, 0o700))
                entries.append((".codex/auth.json", codex_path.read_bytes(), 0o600))
        if oauth.claude_credentials_path:
            claude_creds_path = Path(oauth.claude_credentials_path)
            if claude_creds_path.is_file():
                entries.append((".claude", None, 0o700))
                entries.append((".claude/.credentials.json", claude_creds_path.read_bytes(), 0o600))
        if oauth.claude_root_path:
            claude_root_path = Path(oauth.claude_root_path)
            if claude_root_path.is_file():
                sanitized = sanitize_claude_root_json(claude_root_path.read_text(encoding="utf-8"))
                entries.append((".claude.json", sanitized.encode("utf-8"), 0o600))
        if oauth.kiro_data_dir:
            kiro_dir = Path(oauth.kiro_data_dir)
            kiro_db = kiro_dir / "data.sqlite3"
            if kiro_db.is_file():
                entries.append((".local/share/kiro-cli", None, 0o700))
                for sidecar in sorted(kiro_dir.glob("data.sqlite3*")):
                    entries.append((f".local/share/kiro-cli/{sidecar.name}", sidecar.read_bytes(), 0o600))
        if oauth.opencode_data_dir:
            opencode_auth = Path(oauth.opencode_data_dir) / "auth.json"
            if opencode_auth.is_file():
                entries.append((".local", None, 0o700))
                entries.append((".local/share", None, 0o700))
                entries.append((".local/share/opencode", None, 0o700))
                entries.append((".local/share/opencode/auth.json", opencode_auth.read_bytes(), 0o600))
        if not entries:
            return None

        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w") as archive:
            for name, payload, mode in entries:
                if payload is None:
                    cls._add_dir_entry(
                        archive,
                        name,
                        mode=mode,
                        uid=WORKER_UID,
                        gid=WORKER_GID,
                        uname=WORKER_UNAME,
                        gname=WORKER_GNAME,
                    )
                else:
                    cls._add_file_entry(
                        archive,
                        name,
                        payload,
                        mode=mode,
                        uid=WORKER_UID,
                        gid=WORKER_GID,
                        uname=WORKER_UNAME,
                        gname=WORKER_GNAME,
                    )
        return WORKER_HOME, stream.getvalue()

    @classmethod
    def _text_file_archive(cls, path: str, content: str) -> tuple[str, bytes]:
        target = PurePosixPath(path)
        if not target.is_absolute() or target.name in ("", ".", ".."):
            raise ValueError(f"container file path must be absolute: {path}")
        parts = target.parts[1:]
        if not parts or any(part in ("", ".", "..") for part in parts):
            raise ValueError(f"invalid container file path: {path}")
        if len(parts) == 1:
            archive_path = "/"
            archive_parts = parts
        else:
            archive_path = f"/{parts[0]}"
            archive_parts = parts[1:]

        payload = content.encode("utf-8")
        stream = io.BytesIO()
        with tarfile.open(fileobj=stream, mode="w") as archive:
            parent = ""
            for part in archive_parts[:-1]:
                parent = f"{parent}/{part}" if parent else part
                cls._add_dir_entry(archive, parent, mode=0o755)
            cls._add_file_entry(archive, "/".join(archive_parts), payload, mode=0o644)
        return archive_path, stream.getvalue()

    @staticmethod
    def _add_dir_entry(
        archive: tarfile.TarFile,
        name: str,
        *,
        mode: int,
        uid: int = 0,
        gid: int = 0,
        uname: str = "",
        gname: str = "",
    ) -> None:
        info = tarfile.TarInfo(name)
        info.type = tarfile.DIRTYPE
        info.mode = mode
        info.uid = uid
        info.gid = gid
        info.uname = uname
        info.gname = gname
        archive.addfile(info)

    @staticmethod
    def _add_file_entry(
        archive: tarfile.TarFile,
        name: str,
        payload: bytes,
        *,
        mode: int,
        uid: int = 0,
        gid: int = 0,
        uname: str = "",
        gname: str = "",
    ) -> None:
        info = tarfile.TarInfo(name)
        info.size = len(payload)
        info.mode = mode
        info.uid = uid
        info.gid = gid
        info.uname = uname
        info.gname = gname
        archive.addfile(info, io.BytesIO(payload))
