from __future__ import annotations

from typing import Any

from theprawnresearch.dispatcher.config import WorkerConfig
from theprawnresearch.dispatcher.workers.base import DriverResult, SeedSessionDriver, iter_jsonl
from theprawnresearch.dispatcher.workers.health import HealthResult


class CopilotDriver(SeedSessionDriver):
    type_name = "copilot"

    def local_binary(self) -> str | None:
        return "copilot"

    def check_health(self, worker: WorkerConfig, *, timeout: float) -> HealthResult:
        env = worker.env
        if env.get("COPILOT_GITHUB_TOKEN", "").strip() or env.get("COPILOT_PROVIDER_API_KEY", "").strip():
            return HealthResult(ok=True, status=None, detail="copilot token env present")
        return HealthResult(ok=True, status=None, detail="copilot host login (token env unset)")

    def describe_health(self, worker: WorkerConfig) -> str:
        return "COPILOT_GITHUB_TOKEN env present" if worker.env.get("COPILOT_GITHUB_TOKEN") else "copilot host login"

    def _argv(self, worker: WorkerConfig, prompt: str, session: str, *, conclude: bool) -> list[str]:
        argv = ["copilot", "--output-format=json", "--allow-all-tools"]
        if conclude:
            argv.extend(["--resume", session])
        else:
            argv.extend(["--session-id", session])
        model = worker.env.get("COPILOT_MODEL", "").strip()
        if model:
            argv.append(f"--model={model}")
        argv.extend(["-p", prompt])
        return argv

    def build_execute(self, worker: WorkerConfig, prompt: str, session: str | None) -> DriverResult:
        assert session is not None
        return DriverResult(argv=self._argv(worker, prompt, session, conclude=False), session=session)

    def build_conclude(self, worker: WorkerConfig, prompt: str, session: str) -> list[str]:
        return self._argv(worker, prompt, session, conclude=True)

    @staticmethod
    def _event_texts(event: dict[str, Any]) -> list[str]:
        texts: list[str] = []
        sources: list[Any] = [event]
        data = event.get("data")
        if isinstance(data, dict):
            sources.append(data)
        for source in sources:
            for key in ("content", "text", "deltaContent", "delta"):
                value = source.get(key)
                if isinstance(value, str) and value:
                    texts.append(value)
        return texts

    def extract_response_text(self, stdout: str, stderr: str) -> str:
        parts: list[str] = []
        for event in iter_jsonl(stdout):
            event_type = str(event.get("type", ""))
            if event.get("role") == "assistant" or "assistant" in event_type or "message" in event_type:
                parts.extend(self._event_texts(event))
        return "".join(parts).strip() or stdout
