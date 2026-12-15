from __future__ import annotations

from theprawnresearch.dispatcher.config import OAuthCredentialsConfig
from theprawnresearch.dispatcher.workers.adapters import (
    ClaudeCodeDriver,
    CodexDriver,
    CopilotDriver,
    CrushDriver,
    CursorDriver,
    DeepSeekDriver,
    KiroDriver,
    KimiDriver,
    MockDriver,
    OpencodeDriver,
    PiDriver,
)
from theprawnresearch.dispatcher.workers.base import WorkerDriver


_CLAUDE = ClaudeCodeDriver()
_MOCK = MockDriver()
_KIRO = KiroDriver()
_OPENCODE = OpencodeDriver()
_CURSOR = CursorDriver()
_CRUSH = CrushDriver()
_COPILOT = CopilotDriver()

DRIVERS: dict[str, WorkerDriver] = {
    "claudecode": _CLAUDE,
    "codex": CodexDriver(),
    "pi": PiDriver(),
    "mock": _MOCK,
    "kiro": _KIRO,
    "opencode": _OPENCODE,
    "deepseek": DeepSeekDriver(),
    "cursor": _CURSOR,
    "kimi": KimiDriver(),
    "crush": _CRUSH,
    "copilot": _COPILOT,
}

# Local variants invoke the host CLIs in their native configuration (no theprawnresearch provider
# injection). Drivers whose argv is identical in both modes are shared; deepseek (python path)
# and kimi (config wrapper) need mode-specific instances.
LOCAL_DRIVERS: dict[str, WorkerDriver] = {
    "claudecode": _CLAUDE,
    "codex": CodexDriver(local=True),
    "pi": PiDriver(local=True),
    "mock": _MOCK,
    "kiro": _KIRO,
    "opencode": OpencodeDriver(local=True),
    "deepseek": DeepSeekDriver(local=True),
    "cursor": _CURSOR,
    "kimi": KimiDriver(local=True),
    "crush": _CRUSH,
    "copilot": _COPILOT,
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
        if name == "kiro":
            return KiroDriver(oauth=oauth)
        if name == "opencode":
            return OpencodeDriver(oauth=oauth)
    return DRIVERS[name]
