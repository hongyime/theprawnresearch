from __future__ import annotations

from pathlib import PurePosixPath
from typing import Any

from theprawnresearch.dispatcher.config import WorkerConfig
from theprawnresearch.dispatcher.workers.base import DriverResult, SeedSessionDriver, iter_jsonl
from theprawnresearch.dispatcher.workers.health import HealthResult, check_env_keys

# Container mode: kimi reads API keys from ~/.kimi-code/config.toml (env vars alone are ignored
# unless referenced via api_key_env), so the wrapper writes a minimal provider config pointing
# at KIMI_API_KEY and relocates the data root under /tmp via KIMI_CODE_HOME.
_WRAPPER_SCRIPT = (
    'code_home="$1"\n'
    "shift\n"
    'mkdir -p "$code_home"\n'
    "printf '%s\\n' '[providers.kimi]' 'api_key_env = \"KIMI_API_KEY\"' > \"$code_home/config.toml\"\n"
    'exec env KIMI_CODE_HOME="$code_home" kimi "$@"\n'
)


class KimiDriver(SeedSessionDriver):
    type_name = "kimi"

    def __init__(self, local: bool = False):
        self.local = local

    def local_binary(self) -> str | None:
        return "kimi"

    def check_health(self, worker: WorkerConfig, *, timeout: float) -> HealthResult:
        if worker.env.get("KIMI_API_KEY", "").strip():
            return check_env_keys(worker.env, ("KIMI_API_KEY",), "Kimi")
        return HealthResult(ok=True, status=None, detail="kimi host config (KIMI_API_KEY unset)")

    def describe_health(self, worker: WorkerConfig) -> str:
        return "KIMI_API_KEY env present" if worker.env.get("KIMI_API_KEY") else "kimi host config"

    def _inner_argv(self, worker: WorkerConfig, prompt: str, session: str | None) -> list[str]:
        argv = ["-p", "--output-format", "stream-json", "--yolo"]
        model = worker.env.get("KIMI_MODEL", "").strip()
        if model:
            argv.extend(["-m", model])
        if session:
            argv.extend(["-S", session])
        argv.append(prompt)
        return argv

    def _argv(self, worker: WorkerConfig, prompt: str, session: str | None) -> list[str]:
        inner = self._inner_argv(worker, prompt, session)
        if self.local:
            return ["kimi", *inner]
        return [
            "/bin/sh",
            "-lc",
            _WRAPPER_SCRIPT,
            "--",
            str(PurePosixPath("/tmp/theprawnresearch-kimi") / worker.name),
            *inner,
        ]

    def build_execute(self, worker: WorkerConfig, prompt: str, session: str | None) -> DriverResult:
        return DriverResult(argv=self._argv(worker, prompt, session), session=session)

    def build_conclude(self, worker: WorkerConfig, prompt: str, session: str) -> list[str]:
        return self._argv(worker, prompt, session)

    def extract_response_text(self, stdout: str, stderr: str) -> str:
        parts: list[str] = []
        for event in iter_jsonl(stdout):
            if event.get("role") != "assistant" and not str(event.get("type", "")).startswith("assistant"):
                continue
            for key in ("content", "text"):
                value: Any = event.get(key)
                if isinstance(value, str) and value:
                    parts.append(value)
                elif isinstance(value, list):
                    for item in value:
                        if isinstance(item, dict) and isinstance(item.get("text"), str) and item["text"]:
                            parts.append(item["text"])
        return "".join(parts).strip() or stdout
