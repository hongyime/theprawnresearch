from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path

import requests

DETAIL_LIMIT = 200


@dataclass(slots=True)
class HealthResult:
    ok: bool
    status: int | None
    detail: str


def http_ping(
    url: str,
    *,
    headers: dict[str, str],
    json_body: dict,
    timeout: float,
    proxies: dict[str, str] | None = None,
) -> HealthResult:
    """POST a tiny request to an LLM endpoint and judge health by the HTTP status.

    Healthy = a 2xx response (endpoint reachable, key accepted, model callable). Any other
    status, or a connection/timeout error, is unhealthy. The dispatcher runs this in-process
    instead of shelling a curl into a container.
    """
    try:
        response = requests.post(url, headers=headers, json=json_body, timeout=timeout, proxies=proxies)
    except requests.RequestException as exc:
        return HealthResult(ok=False, status=None, detail=_clip(str(exc)))
    ok = 200 <= response.status_code < 300
    return HealthResult(ok=ok, status=response.status_code, detail="" if ok else _clip(response.text))


def proxies_from_env(env: dict[str, str]) -> dict[str, str] | None:
    """Build a requests proxies dict from the worker's env so the health check follows the
    same outbound proxy the worker would use (e.g. a common_env http(s)_proxy)."""
    all_proxy = env.get("all_proxy") or env.get("ALL_PROXY")
    http = env.get("http_proxy") or env.get("HTTP_PROXY") or all_proxy
    https = env.get("https_proxy") or env.get("HTTPS_PROXY") or all_proxy
    proxies: dict[str, str] = {}
    if http:
        proxies["http"] = http
    if https:
        proxies["https"] = https
    return proxies or None


def check_oauth_file(
    path: str | None,
    *,
    label: str,
    required_any_keys: tuple[str, ...] = (),
    optional_if_missing: bool = False,
) -> HealthResult:
    if path is None or not path.strip():
        return HealthResult(ok=False, status=None, detail=f"{label} path is not configured")
    file_path = Path(path)
    if not file_path.exists():
        if optional_if_missing:
            return HealthResult(ok=True, status=None, detail="")
        return HealthResult(ok=False, status=None, detail=f"missing {label}: {path}")
    if not file_path.is_file():
        return HealthResult(ok=False, status=None, detail=f"{label} is not a file: {path}")
    try:
        raw = file_path.read_text(encoding="utf-8")
    except OSError as exc:
        return HealthResult(ok=False, status=None, detail=_clip(f"unreadable {label} ({path}): {exc}"))
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        return HealthResult(ok=False, status=None, detail=_clip(f"invalid JSON in {label} ({path}): {exc}"))
    if not isinstance(data, dict):
        return HealthResult(ok=False, status=None, detail=f"invalid {label} ({path}): expected JSON object")
    if required_any_keys and not any(data.get(key) for key in required_any_keys):
        expected = "/".join(required_any_keys)
        return HealthResult(ok=False, status=None, detail=f"invalid {label} ({path}): missing expected OAuth key ({expected})")
    return HealthResult(ok=True, status=None, detail=f"oauth ready ({path})")


def _clip(text: str) -> str:
    compact = " ".join(text.split())
    return compact if len(compact) <= DETAIL_LIMIT else compact[:DETAIL_LIMIT] + "..."
