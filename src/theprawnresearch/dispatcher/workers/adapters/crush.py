from __future__ import annotations

from theprawnresearch.dispatcher.config import WorkerConfig
from theprawnresearch.dispatcher.workers.base import DriverResult, SeedSessionDriver
from theprawnresearch.dispatcher.workers.health import HealthResult, ping_provider_model


class CrushDriver(SeedSessionDriver):
    type_name = "crush"

    def local_binary(self) -> str | None:
        return "crush"

    def check_health(self, worker: WorkerConfig, *, timeout: float) -> HealthResult:
        model = worker.env.get("CRUSH_MODEL", "").strip()
        if not model:
            return HealthResult(ok=True, status=None, detail="crush host config (CRUSH_MODEL unset)")
        return ping_provider_model(model, worker.env, timeout=timeout)

    def describe_health(self, worker: WorkerConfig) -> str:
        return f"crush provider ping (model={worker.env.get('CRUSH_MODEL', '<host config>')})"

    def _argv(self, worker: WorkerConfig, prompt: str, session: str) -> list[str]:
        argv = ["crush", "run", "--quiet"]
        model = worker.env.get("CRUSH_MODEL", "").strip()
        if model:
            argv.extend(["--model", model])
        argv.extend(["--reasoning-effort", "high", "--session", session, prompt])
        return argv

    def build_execute(self, worker: WorkerConfig, prompt: str, session: str | None) -> DriverResult:
        assert session is not None
        return DriverResult(argv=self._argv(worker, prompt, session), session=session)

    def build_conclude(self, worker: WorkerConfig, prompt: str, session: str) -> list[str]:
        return self._argv(worker, prompt, session)
