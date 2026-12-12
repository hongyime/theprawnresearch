from __future__ import annotations

from theprawnresearch.dispatcher.config import OAuthCredentialsConfig
from theprawnresearch.dispatcher.workers.adapters import ClaudeCodeDriver, CodexDriver, MockDriver, PiDriver
from theprawnresearch.dispatcher.workers.base import WorkerDriver


_CLAUDE = ClaudeCodeDriver()
_MOCK = MockDriver()

DRIVERS: dict[str, WorkerDriver] = {
    "claudecode": _CLAUDE,
    "codex": CodexDriver(),
    "pi": PiDriver(),
    "mock": _MOCK,
}

# Local variants invoke the host CLIs in their native configuration (no theprawnresearch provider
# injection). claudecode and mock build identical commands in both modes, so they are shared.
LOCAL_DRIVERS: dict[str, WorkerDriver] = {
    "claudecode": _CLAUDE,
    "codex": CodexDriver(local=True),
    "pi": PiDriver(local=True),
    "mock": _MOCK,
}


def get_driver(
    name: str,
    execution: str = "container",
    oauth: OAuthCredentialsConfig | None = None,
) -> WorkerDriver:
    if execution == "local":
        return LOCAL_DRIVERS[name]
    if oauth is not None:
        if name == "claudecode":
            return ClaudeCodeDriver(oauth=oauth)
        if name == "codex":
            return CodexDriver(oauth=oauth)
    return DRIVERS[name]
