from __future__ import annotations

import sqlite3
from pathlib import Path

from engineer_wiki_web.run_models import RunCreateRequest
from engineer_wiki_web.run_store import RunStore, _workspace_store_path
from engineer_wiki_web.settings import PROJECT_ROOT, Settings


def test_web_project_root_tracks_apps_web_after_monorepo_move():
    assert PROJECT_ROOT == Path(__file__).resolve().parents[2]
    assert (PROJECT_ROOT / "frontend" / "package.json").is_file()
    assert (PROJECT_ROOT / "config.example.yaml").is_file()


def test_workspace_run_store_path_remains_under_workspace_root(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()

    assert _workspace_store_path(workspace) == workspace / "runtime" / "state" / "runs.sqlite3"


def test_schema_v7_chat_sessions_survive_backup_and_restore(tmp_path: Path):
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    database = _workspace_store_path(workspace)
    original = RunStore(database)
    chat = original.create_chat("demo", "a" * 64)
    request = RunCreateRequest.model_validate({
        "contract_version": "1",
        "idempotency_key": "migration-check-001",
        "knowledge_base_id": "demo",
        "operation": "query",
        "input": {
            "question": "migration history check",
            "chat_id": chat["chat_id"],
            "snapshot_id": "a" * 64,
        },
    })
    run, created = original.create_run(request, config_snapshot={"path": "knowledge/wiki"})
    assert created is True

    backup = tmp_path / "runs.backup.sqlite3"
    with sqlite3.connect(database) as source:
        with sqlite3.connect(backup) as destination:
            source.backup(destination)

    with sqlite3.connect(backup) as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 15

    restored = RunStore(backup)
    reopened_chat = restored.get_chat(chat["chat_id"])
    assert reopened_chat["knowledge_base_id"] == "demo"
    assert reopened_chat["snapshot_id"] == "a" * 64
    assert reopened_chat["turn_count"] == 1
    assert reopened_chat["turns"][0]["run_id"] == run["run_id"]


def test_settings_default_config_remains_inside_apps_web():
    settings = Settings.from_project()
    assert settings.config_path == PROJECT_ROOT / "config.yaml"
    assert settings.workspace_root == (PROJECT_ROOT / "../..").resolve()
