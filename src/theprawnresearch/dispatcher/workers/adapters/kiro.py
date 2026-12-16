from __future__ import annotations

from pathlib import Path
from typing import Any

from theprawnresearch.dispatcher.config import OAuthCredentialsConfig, WorkerConfig
from theprawnresearch.dispatcher.workers.base import DriverResult, WorkerDriver, iter_jsonl
from theprawnresearch.dispatcher.workers.health import HealthResult, check_env_keys, check_oauth_file


class KiroDriver(WorkerDriver):
    type_name = "kiro"

    def __init__(self, oauth: OAuthCredentialsConfig | None = None):
        self._oauth = oauth

    def _oauth_config(self) -> OAuthCredentialsConfig:
        return self._oauth or OAuthCredentialsConfig()

    def _oauth_db_path(self) -> str | None:
        data_dir = self._oauth_config().kiro_data_dir
        return str(Path(data_dir) / "data.sqlite3") if data_dir else None

    def local_binary(self) -> str | None:
        return "kiro-cli"

    def check_health(self, worker: WorkerConfig, *, timeout: float) -> HealthResult:
        if worker.auth == "oauth":
            db_path = self._oauth_db_path()
            if db_path is None:
                return HealthResult(ok=False, status=None, detail="kiro data dir is not configured")
            if not Path(db_path).is_file():
                return HealthResult(ok=False, status=None, detail=f"missing Kiro auth database: {db_path}")
            return HealthResult(ok=True, status=None, detail=f"oauth ready ({db_path})")
        if worker.env.get("KIRO_API_KEY", "").strip():
            return check_env_keys(worker.env, ("KIRO_API_KEY",), "Kiro")
        return HealthResult(ok=True, status=None, detail="kiro host login (KIRO_API_KEY unset)")

    def describe_health(self, worker: WorkerConfig) -> str:
        if worker.auth == "oauth":
            return f"OAuth database {self._oauth_db_path() or '<unset>'}"
        return "KIRO_API_KEY env present" if worker.env.get("KIRO_API_KEY") else "kiro host login"

    def _argv(self, worker: WorkerConfig, prompt: str, session: str | None) -> list[str]:
        argv = [
            "kiro-cli",
            "chat",
            "--no-interactive",
            "--trust-all-tools",
            "--output-format",
            "stream-json",
        ]
        model = worker.env.get("KIRO_MODEL", "").strip()
        if model:
            argv.extend(["--model", model])
        if session:
            argv.extend(["--resume-id", session])
        argv.append(prompt)
        return argv

    def build_execute(self, worker: WorkerConfig, prompt: str, session: str | None) -> DriverResult:
        return DriverResult(argv=self._argv(worker, prompt, session), session=session)

    def build_conclude(self, worker: WorkerConfig, prompt: str, session: str) -> list[str]:
        return self._argv(worker, prompt, session)

    @staticmethod
    def _session_id(event: dict[str, Any]) -> str | None:
        for key in ("sessionId", "session_id", "sessionID"):
            value = event.get(key)
            if isinstance(value, str) and value:
                return value
        data = event.get("data")
        if isinstance(data, dict):
            value = data.get("sessionId")
            if isinstance(value, str) and value:
                return value
        nested = event.get("session")
        if isinstance(nested, dict):
            value = nested.get("id")
            if isinstance(value, str) and value:
                return value
        return None

    def extract_session(self, session: str | None, stdout: str, stderr: str) -> str | None:
        if session:
            return session
        for event in iter_jsonl(stdout):
            session_id = self._session_id(event)
            if session_id:
                return session_id
        return None

    def extract_response_text(self, stdout: str, stderr: str) -> str:
        final_text: str | None = None
        parts: list[str] = []
        for event in iter_jsonl(stdout):
            data = event.get("data")
            if event.get("type") == "runFinished" and isinstance(data, dict):
                value = data.get("finalText")
                if isinstance(value, str) and value:
                    final_text = value
            result = event.get("result")
            if isinstance(result, str) and result:
                final_text = result
            for key in ("text", "content"):
                value = event.get(key)
                if isinstance(value, str) and value:
                    parts.append(value)
        return final_text or "".join(parts).strip() or stdout
