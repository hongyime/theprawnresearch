from __future__ import annotations

from cairn.dispatcher.config import OAuthCredentialsConfig, WorkerConfig
from cairn.dispatcher.workers.base import DriverResult, RegexSessionDriver
from cairn.dispatcher.workers.health import HealthResult, check_oauth_file, http_ping, proxies_from_env


class CodexDriver(RegexSessionDriver):
    type_name = "codex"

    def __init__(self, local: bool = False, oauth: OAuthCredentialsConfig | None = None):
        self.local = local
        self._oauth = oauth

    def _oauth_config(self) -> OAuthCredentialsConfig:
        return self._oauth or OAuthCredentialsConfig()

    def local_binary(self) -> str | None:
        return "codex"

    def check_health(self, worker: WorkerConfig, *, timeout: float) -> HealthResult:
        if worker.auth == "oauth":
            oauth = self._oauth_config()
            return check_oauth_file(
                oauth.codex_auth_path,
                label="Codex OAuth credentials",
                required_any_keys=("tokens", "auth_mode"),
            )
        env = worker.env
        return http_ping(
            f"{env['CODEX_BASE_URL']}/responses",
            headers={
                "Authorization": f"Bearer {env['OPENAI_API_KEY']}",
                "content-type": "application/json",
            },
            json_body={
                "model": env["CODEX_MODEL"],
                "input": [{"role": "user", "content": "ping"}],
                "stream": False,
            },
            timeout=timeout,
            proxies=proxies_from_env(env),
        )

    def describe_health(self, worker: WorkerConfig) -> str:
        if worker.auth == "oauth":
            oauth = self._oauth_config()
            return f"OAuth file {oauth.codex_auth_path or '<unset>'}"
        return f"POST {worker.env['CODEX_BASE_URL']}/responses (model={worker.env['CODEX_MODEL']})"

    def build_execute(self, worker: WorkerConfig, prompt: str, session: str | None) -> DriverResult:
        if self.local or worker.auth == "oauth":
            argv = ["codex", "exec", "--dangerously-bypass-approvals-and-sandbox"]
            model = worker.env.get("CODEX_MODEL", "").strip()
            if worker.auth == "oauth" and not self.local and model:
                argv.extend(["--model", model])
            argv.extend(["--", prompt])
            return DriverResult(argv=argv)
        env = worker.env
        return DriverResult(
            argv=[
                "codex",
                "exec",
                "--dangerously-bypass-approvals-and-sandbox",
                "--model",
                env["CODEX_MODEL"],
                "-c",
                'model_provider="cairn"',
                "-c",
                'model_providers.cairn.name="cairn"',
                "-c",
                'model_providers.cairn.wire_api="responses"',
                "-c",
                'model_reasoning_effort="high"',
                "-c",
                f'model_providers.cairn.base_url="{env["CODEX_BASE_URL"]}"',
                "-c",
                'model_providers.cairn.env_key="OPENAI_API_KEY"',
                "--",
                prompt,
            ]
        )

    def build_conclude(self, worker: WorkerConfig, prompt: str, session: str) -> list[str]:
        if self.local or worker.auth == "oauth":
            argv = ["codex", "exec", "resume", session, "--dangerously-bypass-approvals-and-sandbox"]
            model = worker.env.get("CODEX_MODEL", "").strip()
            if worker.auth == "oauth" and not self.local and model:
                argv.extend(["--model", model])
            argv.extend(["--", prompt])
            return argv
        env = worker.env
        return [
            "codex",
            "exec",
            "resume",
            session,
            "--dangerously-bypass-approvals-and-sandbox",
            "--model",
            env["CODEX_MODEL"],
            "-c",
            'model_provider="cairn"',
            "-c",
            'model_providers.cairn.name="cairn"',
            "-c",
            'model_providers.cairn.wire_api="responses"',
            "-c",
            'model_reasoning_effort="high"',
            "-c",
            f'model_providers.cairn.base_url="{env["CODEX_BASE_URL"]}"',
            "-c",
            'model_providers.cairn.env_key="OPENAI_API_KEY"',
            "--",
            prompt,
        ]
