from __future__ import annotations

from theprawnresearch.dispatcher.config import OAuthCredentialsConfig, WorkerConfig
from theprawnresearch.dispatcher.workers.base import DriverResult, SeedSessionDriver
from theprawnresearch.dispatcher.workers.health import HealthResult, check_oauth_file, http_ping, proxies_from_env


ANTHROPIC_VERSION = "2023-06-01"


class ClaudeCodeDriver(SeedSessionDriver):
    type_name = "claudecode"

    def __init__(self, oauth: OAuthCredentialsConfig | None = None):
        self._oauth = oauth

    def _oauth_config(self) -> OAuthCredentialsConfig:
        return self._oauth or OAuthCredentialsConfig()

    def local_binary(self) -> str | None:
        return "claude"

    def check_health(self, worker: WorkerConfig, *, timeout: float) -> HealthResult:
        if worker.auth == "oauth":
            oauth = self._oauth_config()
            creds = check_oauth_file(
                oauth.claude_credentials_path,
                label="Claude OAuth credentials",
                required_any_keys=("claudeAiOauth",),
            )
            if not creds.ok:
                return creds
            if oauth.claude_root_path:
                root = check_oauth_file(
                    oauth.claude_root_path,
                    label="Claude onboarding config",
                    optional_if_missing=True,
                )
                if not root.ok:
                    return root
            return creds
        env = worker.env
        return http_ping(
            f"{env['ANTHROPIC_BASE_URL']}/v1/messages",
            headers={
                "Authorization": f"Bearer {env['ANTHROPIC_AUTH_TOKEN']}",
                "anthropic-version": ANTHROPIC_VERSION,
                "content-type": "application/json",
            },
            json_body={
                "model": env["ANTHROPIC_MODEL"],
                "max_tokens": 10,
                "messages": [{"role": "user", "content": "ping"}],
            },
            timeout=timeout,
            proxies=proxies_from_env(env),
        )

    def describe_health(self, worker: WorkerConfig) -> str:
        if worker.auth == "oauth":
            oauth = self._oauth_config()
            return f"OAuth file {oauth.claude_credentials_path or '<unset>'}"
        return f"POST {worker.env['ANTHROPIC_BASE_URL']}/v1/messages (model={worker.env['ANTHROPIC_MODEL']})"

    def build_execute(self, worker: WorkerConfig, prompt: str, session: str | None) -> DriverResult:
        assert session is not None
        return DriverResult(
            argv=[
                "claude",
                "--session-id",
                session,
                "--dangerously-skip-permissions",
                "-p",
                "--",
                prompt,
            ],
            session=session,
        )

    def build_conclude(self, worker: WorkerConfig, prompt: str, session: str) -> list[str]:
        return [
            "claude",
            "-r",
            session,
            "--dangerously-skip-permissions",
            "-p",
            "--",
            prompt,
        ]
