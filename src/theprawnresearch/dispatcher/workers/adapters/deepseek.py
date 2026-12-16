from __future__ import annotations

import sys
import tempfile
from pathlib import Path, PurePosixPath

from theprawnresearch.dispatcher.config import WorkerConfig
from theprawnresearch.dispatcher.workers.base import DriverResult, SeedSessionDriver
from theprawnresearch.dispatcher.workers.health import HealthResult, http_ping, proxies_from_env

# Stdlib-only chat client: drivers only build argv, so the API call itself runs as a
# `python3 -c` payload (same pattern as MockDriver). Conversation history is kept in a
# per-session JSON file under the state dir so conclude turns replay execute turns.
_SCRIPT = """
import json,os,sys,urllib.request,urllib.error

state_dir, session, prompt = sys.argv[1], sys.argv[2], sys.argv[3]
model = os.environ.get("DEEPSEEK_MODEL") or "deepseek-flash"
base = (os.environ.get("DEEPSEEK_BASE_URL") or "https://api.deepseek.com").rstrip("/")
key = os.environ.get("DEEPSEEK_API_KEY", "")
os.makedirs(state_dir, exist_ok=True)
path = os.path.join(state_dir, session + ".json")
try:
    with open(path, encoding="utf-8") as fh:
        history = json.load(fh)
except Exception:
    history = []
history.append({"role": "user", "content": prompt})
body = json.dumps({"model": model, "messages": history, "stream": False}).encode("utf-8")
req = urllib.request.Request(
    base + "/chat/completions",
    data=body,
    headers={"Authorization": "Bearer " + key, "content-type": "application/json"},
    method="POST",
)
try:
    with urllib.request.urlopen(req) as resp:
        payload = json.load(resp)
except Exception as exc:
    print(f"deepseek request failed: {exc}", file=sys.stderr)
    raise SystemExit(1)
text = payload["choices"][0]["message"]["content"]
history.append({"role": "assistant", "content": text})
with open(path, "w", encoding="utf-8") as fh:
    json.dump(history, fh)
print(text)
""".strip()


class DeepSeekDriver(SeedSessionDriver):
    type_name = "deepseek"

    def __init__(self, local: bool = False):
        self.local = local

    def local_binary(self) -> str | None:
        return sys.executable if self.local else "python3"

    def _base_url(self, worker: WorkerConfig) -> str:
        return worker.env.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")

    def check_health(self, worker: WorkerConfig, *, timeout: float) -> HealthResult:
        env = worker.env
        return http_ping(
            f"{self._base_url(worker)}/chat/completions",
            headers={
                "Authorization": f"Bearer {env.get('DEEPSEEK_API_KEY', '')}",
                "content-type": "application/json",
            },
            json_body={
                "model": env.get("DEEPSEEK_MODEL", "deepseek-flash"),
                "messages": [{"role": "user", "content": "ping"}],
                "max_tokens": 1,
                "stream": False,
            },
            timeout=timeout,
            proxies=proxies_from_env(env),
        )

    def describe_health(self, worker: WorkerConfig) -> str:
        return f"POST {self._base_url(worker)}/chat/completions (model={worker.env.get('DEEPSEEK_MODEL', 'deepseek-flash')})"

    def _state_dir(self, worker: WorkerConfig) -> str:
        if self.local:
            return str(Path(tempfile.gettempdir()) / "theprawnresearch-deepseek" / worker.name)
        return str(PurePosixPath("/tmp/theprawnresearch-deepseek") / worker.name)

    def _argv(self, worker: WorkerConfig, prompt: str, session: str) -> list[str]:
        python = sys.executable if self.local else "python3"
        return [python, "-c", _SCRIPT, self._state_dir(worker), session, prompt]

    def build_execute(self, worker: WorkerConfig, prompt: str, session: str | None) -> DriverResult:
        assert session is not None
        return DriverResult(argv=self._argv(worker, prompt, session), session=session)

    def build_conclude(self, worker: WorkerConfig, prompt: str, session: str) -> list[str]:
        return self._argv(worker, prompt, session)
