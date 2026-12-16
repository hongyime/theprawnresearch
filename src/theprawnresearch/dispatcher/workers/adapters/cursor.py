from __future__ import annotations

from theprawnresearch.dispatcher.config import WorkerConfig
from theprawnresearch.dispatcher.workers.base import DriverResult, WorkerDriver, iter_jsonl
from theprawnresearch.dispatcher.workers.health import HealthResult, check_env_keys


class CursorDriver(WorkerDriver):
    type_name = "cursor"

    def local_binary(self) -> str | None:
        return "agent"

    def check_health(self, worker: WorkerConfig, *, timeout: float) -> HealthResult:
        if worker.env.get("CURSOR_API_KEY", "").strip():
            return check_env_keys(worker.env, ("CURSOR_API_KEY",), "Cursor")
        return HealthResult(ok=True, status=None, detail="cursor host login (CURSOR_API_KEY unset)")

    def describe_health(self, worker: WorkerConfig) -> str:
        return "CURSOR_API_KEY env present" if worker.env.get("CURSOR_API_KEY") else "cursor host login"

    def _argv(self, worker: WorkerConfig, prompt: str, session: str | None) -> list[str]:
        argv = ["agent", "-p", "--output-format", "stream-json", "--force"]
        model = worker.env.get("CURSOR_MODEL", "").strip()
        if model:
            argv.extend(["--model", model])
        if session:
            argv.extend(["--resume", session])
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
            for key in ("session_id", "sessionId", "sessionID"):
                value = event.get(key)
                if isinstance(value, str) and value:
                    return value
        return None

    def extract_response_text(self, stdout: str, stderr: str) -> str:
        last_result: str | None = None
        parts: list[str] = []
        for event in iter_jsonl(stdout):
            if event.get("type") == "result" and isinstance(event.get("result"), str) and event["result"]:
                last_result = event["result"]
            for key in ("text", "content"):
                value = event.get(key)
                if isinstance(value, str) and value:
                    parts.append(value)
        if last_result:
            return last_result
        return "".join(parts).strip() or stdout
