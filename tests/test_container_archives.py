from __future__ import annotations

import io
import json
from pathlib import Path
import tarfile

import pytest

from theprawnresearch.dispatcher.config import OAuthCredentialsConfig
from theprawnresearch.dispatcher.runtime.containers import (
    WORKER_GID,
    WORKER_HOME,
    WORKER_UID,
    ContainerManager,
    sanitize_claude_root_json,
)


def test_text_file_archive_extracts_below_existing_top_level_directory() -> None:
    archive_path, payload = ContainerManager._text_file_archive(
        "/tmp/theprawnresearch-prompts/reason_execute-123/graph.yaml",
        "facts:\n- id: f001\n",
    )

    assert archive_path == "/tmp"
    with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
        names = archive.getnames()
        assert names == [
            "theprawnresearch-prompts",
            "theprawnresearch-prompts/reason_execute-123",
            "theprawnresearch-prompts/reason_execute-123/graph.yaml",
        ]
        assert "tmp" not in names
        graph = archive.extractfile("theprawnresearch-prompts/reason_execute-123/graph.yaml")
        assert graph is not None
        assert graph.read() == b"facts:\n- id: f001\n"


@pytest.mark.parametrize("path", ["relative.txt", "/", "/tmp/../escape.txt"])
def test_text_file_archive_rejects_unsafe_paths(path: str) -> None:
    with pytest.raises(ValueError):
        ContainerManager._text_file_archive(path, "content")


def test_sanitize_claude_root_json_keeps_onboarding_and_oauth_account_only() -> None:
    raw = json.dumps(
        {
            "hasCompletedOnboarding": False,
            "oauthAccount": {"emailAddress": "dev@example.com", "accountUuid": "uuid-1"},
            "projects": {"C:\\Users\\bryan\\secret": {}},
            "tipsHistory": {"foo": 1},
        }
    )

    sanitized = json.loads(sanitize_claude_root_json(raw))

    assert sanitized == {
        "hasCompletedOnboarding": True,
        "oauthAccount": {"emailAddress": "dev@example.com", "accountUuid": "uuid-1"},
    }
    assert json.loads(sanitize_claude_root_json("{}")) == {"hasCompletedOnboarding": True}
    with pytest.raises(ValueError, match="JSON object"):
        sanitize_claude_root_json("[]")


def test_oauth_credentials_archive_sets_permissions_ownership_and_partial_providers(tmp_path: Path) -> None:
    codex_auth = tmp_path / "auth.json"
    codex_auth.write_text('{"tokens":{"access_token":"cx"}}', encoding="utf-8")
    claude_creds = tmp_path / ".credentials.json"
    claude_creds.write_text('{"claudeAiOauth":{"accessToken":"cl"}}', encoding="utf-8")
    claude_root = tmp_path / ".claude.json"
    claude_root.write_text(
        '{"hasCompletedOnboarding":true,"oauthAccount":{"emailAddress":"a@b.c"},"history":[1]}',
        encoding="utf-8",
    )

    result = ContainerManager._oauth_credentials_archive(
        OAuthCredentialsConfig(
            codex_auth_path=str(codex_auth),
            claude_credentials_path=str(claude_creds),
            claude_root_path=str(claude_root),
        )
    )
    assert result is not None
    archive_root, payload = result
    assert archive_root == WORKER_HOME

    with tarfile.open(fileobj=io.BytesIO(payload)) as archive:
        members = {m.name: m for m in archive.getmembers()}
        assert set(members) == {
            ".codex",
            ".codex/auth.json",
            ".claude",
            ".claude/.credentials.json",
            ".claude.json",
        }
        for dir_name in (".codex", ".claude"):
            assert members[dir_name].isdir()
            assert members[dir_name].mode == 0o700
            assert members[dir_name].uid == WORKER_UID
            assert members[dir_name].gid == WORKER_GID
        for file_name in (".codex/auth.json", ".claude/.credentials.json", ".claude.json"):
            assert members[file_name].isfile()
            assert members[file_name].mode == 0o600
            assert members[file_name].uid == WORKER_UID
            assert members[file_name].gid == WORKER_GID
        root_payload = json.loads(archive.extractfile(".claude.json").read().decode("utf-8"))
        assert root_payload == {
            "hasCompletedOnboarding": True,
            "oauthAccount": {"emailAddress": "a@b.c"},
        }

    # Partial provider: only Codex present on disk
    only_codex = ContainerManager._oauth_credentials_archive(
        OAuthCredentialsConfig(
            codex_auth_path=str(codex_auth),
            claude_credentials_path=str(tmp_path / "missing-creds.json"),
            claude_root_path=None,
        )
    )
    assert only_codex is not None
    with tarfile.open(fileobj=io.BytesIO(only_codex[1])) as archive:
        assert archive.getnames() == [".codex", ".codex/auth.json"]

    # Nothing present on disk -> None
    assert (
        ContainerManager._oauth_credentials_archive(
            OAuthCredentialsConfig(
                codex_auth_path=str(tmp_path / "none1"),
                claude_credentials_path=str(tmp_path / "none2"),
                claude_root_path=str(tmp_path / "none3"),
            )
        )
        is None
    )


def test_oauth_credentials_archive_seeds_kiro_and_opencode(tmp_path: Path) -> None:
    kiro_dir = tmp_path / "kiro-data"
    kiro_dir.mkdir()
    (kiro_dir / "data.sqlite3").write_bytes(b"sqlite")
    opencode_dir = tmp_path / "opencode"
    opencode_dir.mkdir()
    (opencode_dir / "auth.json").write_text('{"anthropic":{"type":"oauth"}}', encoding="utf-8")

    result = ContainerManager._oauth_credentials_archive(
        OAuthCredentialsConfig(
            codex_auth_path=None,
            claude_credentials_path=None,
            claude_root_path=None,
            kiro_data_dir=str(kiro_dir),
            opencode_data_dir=str(opencode_dir),
        )
    )
    assert result is not None
    with tarfile.open(fileobj=io.BytesIO(result[1])) as archive:
        members = {m.name: m for m in archive.getmembers()}
        assert set(members) == {
            ".local",
            ".local/share",
            ".local/share/kiro-cli",
            ".local/share/kiro-cli/data.sqlite3",
            ".local/share/opencode",
            ".local/share/opencode/auth.json",
        }
        for name in (".local/share/kiro-cli/data.sqlite3", ".local/share/opencode/auth.json"):
            assert members[name].isfile()
            assert members[name].mode == 0o600
            assert members[name].uid == WORKER_UID


