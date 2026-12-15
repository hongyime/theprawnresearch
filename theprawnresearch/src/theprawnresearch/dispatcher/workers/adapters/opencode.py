from __future__ import annotations

from pathlib import Path

from theprawnresearch.dispatcher.config import OAuthCredentialsConfig, WorkerConfig
from theprawnresearch.dispatcher.workers.base import DriverResult, WorkerDriver, iter_jsonl
from theprawnresearch.dispatcher.workers.health import HealthResult, check_oauth_file, ping_provider_model


class OpencodeDriver(WorkerDriver):
    type_name = "opencode"

    def __init__(self, local: bool = False, oauth: OAuthCredentialsConfig | None = None):
        self.local = local
        self._oauth = oauth

    def _oauth_config(self) -> OAuthCredentialsConfig:
        return self._oauth or OAuthCredentialsConfig()

    def _oauth_auth_path(self) -> str | None:
        data_dir = self._oauth_config().opencode_data_dir
        return str(Path(data_dir) / "auth.json") if data_dir else None

    def local_binary(self) -> str | None:
        return "opencode"

    def check_health(self, worker: WorkerConfig, *, timeout: float) -> HealthResult:
        if worker.auth == "oauth":
            return check_oauth_file(self._oauth_auth_path(), label="OpenCode auth")
        model = worker.env.get("OPENCODE_MODEL", "").strip()
        if not model:
            return HealthResult(ok=True, status=None, detail="opencode host config (OPENCODE_MODEL unset)")
        return ping_provider_model(model, worker.env, timeout=timeout)

    def describe_health(self, worker: WorkerConfig) -> str:
        if worker.auth == "oauth":
            return f"OAuth file {self._oauth_auth_path() or '<unset>'}"
        return f"opencode provider ping (model={worker.env.get('OPENCODE_MODEL', '<host config>')})"

    def _argv(self, worker: WorkerConfig, prompt: str, session: str | None) -> list[str]:
        argv = ["opencode", "run", "--format", "json", "--auto"]
        if not self.local:
            argv.insert(2, "--standalone")
        model = worker.env.get("OPENCODE_MODEL", "").strip()
        if model:
            argv.extend(["--model", model])
        if session:
            argv.extend(["--session", session])
        else:
            argv.extend(["--title", "theprawnresearch task"])
        argv.append(prompt)
        return argv

    def build_execute(self, worker: WorkerConfig, prompt: str, session: str | None) -> DriverResult:
        return DriverResult(argv=self._argv(worker, prompt, session), session=session)

    def build_conclude(self, worker: WorkerConfig, prompt: str, session: str) -> list[str]:
        return self._argv(worker, prompt, session)

    def extract_session(self, session: str | None, stdout: str, stderr: str) -> str | None:
        if session:
            return session
        for event in iter_jsonl(stdout):
            for key in ("sessionID", "sessionId", "session_id"):
                value = event.get(key)
                if isinstance(value, str) and value:
                    return value
        return None

    def extract_response_text(self, stdout: str, stderr: str) -> str:
        parts: list[str] = []
        for event in iter_jsonl(stdout):
            if event.get("type") != "text":
                continue
            part = event.get("part")
            text = part.get("text") if isinstance(part, dict) else event.get("text")
            if isinstance(text, str) and text:
                parts.append(text)
        return "".join(parts).strip() or stdout
