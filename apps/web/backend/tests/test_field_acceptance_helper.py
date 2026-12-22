"""Unit tests for apps/web/scripts/field_acceptance_helper.py."""

from __future__ import annotations

import importlib.util
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[4]
HELPER_PATH = REPO_ROOT / "apps" / "web" / "scripts" / "field_acceptance_helper.py"


def _load_helper():
    spec = importlib.util.spec_from_file_location("field_acceptance_helper", HELPER_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_compare_configs_detects_relative_workspace_root_drift(tmp_path: Path):
    helper = _load_helper()

    workspace = tmp_path / "shared-workspace"
    (workspace / "wiki").mkdir(parents=True)
    (workspace / "raw-docs").mkdir(parents=True)

    legacy_dir = tmp_path / "legacy-web"
    legacy_dir.mkdir()
    old_cfg = legacy_dir / "config.yaml"
    old_cfg.write_text(
        f"""
schema_version: 1
workspace_root: "{workspace.as_posix()}"
knowledge_bases:
  - knowledge_base_id: demo
    display_name: Demo KB
    path: wiki
    raw_sources:
      - id: docs
        adapter: filesystem
        location: raw-docs
""".strip()
        + "\n",
        encoding="utf-8",
    )

    nested_monorepo_web = tmp_path / "monorepo" / "apps" / "web"
    nested_monorepo_web.mkdir(parents=True)
    drifted_cfg = nested_monorepo_web / "config.yaml"
    drifted_cfg.write_text(
        """
schema_version: 1
workspace_root: ".."
knowledge_bases:
  - knowledge_base_id: demo
    display_name: Demo KB
    path: wiki
    raw_sources:
      - id: docs
        adapter: filesystem
        location: raw-docs
""".strip()
        + "\n",
        encoding="utf-8",
    )

    drifted = helper.compare_configs(old_cfg, drifted_cfg)
    assert drifted["matched"] is False
    assert any("workspace_root" in msg for msg in drifted["mismatches"])

    aligned_cfg = nested_monorepo_web / "config.aligned.yaml"
    aligned_cfg.write_text(old_cfg.read_text(encoding="utf-8"), encoding="utf-8")
    aligned = helper.compare_configs(old_cfg, aligned_cfg)
    assert aligned["matched"] is True
    assert aligned["mismatches"] == []

    example_info = helper.resolve_config_paths(REPO_ROOT / "apps" / "web" / "config.example.yaml")
    assert example_info["exists"] is True
    assert "demo" in example_info["knowledge_bases"]
    assert example_info["knowledge_bases"]["demo"]["exists"] is True


def test_rehearse_backup_restore_verifies_counts_and_refuses_overwrite(tmp_path: Path):
    helper = _load_helper()

    db_path = tmp_path / "runtime" / "state" / "runs.sqlite3"
    db_path.parent.mkdir(parents=True)
    with closing(sqlite3.connect(db_path)) as conn:
        conn.execute("PRAGMA user_version = 6")
        conn.execute("CREATE TABLE chat_sessions (id TEXT PRIMARY KEY)")
        conn.execute("CREATE TABLE chat_turns (id TEXT PRIMARY KEY)")
        conn.execute("CREATE TABLE runs (id TEXT PRIMARY KEY)")
        conn.execute("CREATE TABLE run_events (id TEXT PRIMARY KEY)")
        conn.execute("CREATE TABLE browser_identities (id TEXT PRIMARY KEY)")
        conn.execute("INSERT INTO chat_sessions VALUES ('s1'), ('s2')")
        conn.execute("INSERT INTO chat_turns VALUES ('t1'), ('t2'), ('t3')")
        conn.execute("INSERT INTO runs VALUES ('r1')")
        conn.commit()

    backup_out = tmp_path / "backups" / "runs.backup.sqlite3"
    report = helper.rehearse_backup_restore(db_path, backup_out)
    assert report["status"] == "PASS"
    assert report["schema_version"] == 6
    assert report["restored_integrity_check"] == "ok"
    assert report["restored_counts_match"] is True
    assert len(report["backup_sha256"]) == 64
    assert report["source_table_counts"]["chat_sessions"] == 2
    assert report["source_table_counts"]["chat_turns"] == 3
    assert report["source_table_counts"]["runs"] == 1
    assert report["source_table_counts"]["knowledge_base_heads"] is None

    with pytest.raises(FileExistsError):
        helper.rehearse_backup_restore(db_path, backup_out)


def test_preflight_and_render_report_keep_manual_items_not_run(tmp_path: Path):
    helper = _load_helper()

    cfg_path = tmp_path / "config.yaml"
    cfg_path.write_text(
        f"""
schema_version: 1
workspace_root: "{tmp_path.as_posix()}"
knowledge_bases:
  - knowledge_base_id: sample
    display_name: Sample KB
    path: wiki
""".strip()
        + "\n",
        encoding="utf-8",
    )

    preflight = helper.collect_preflight(config_path=cfg_path, home=tmp_path)
    assert preflight["skills"]["agent_load_state"] == "UNKNOWN"
    assert preflight["traecli"]["acp_probe_status"] == "NOT_RUN"
    assert "sample" in preflight["config"]["knowledge_bases"]
    assert all(
        status == "NOT_RUN"
        for status in preflight["manual_acceptance_status"].values()
    )

    markdown = helper.render_acceptance_markdown(preflight)
    assert "NOT_RUN" in markdown
    assert "UNKNOWN" in markdown
    assert "Issue #2" in markdown
    assert "Issue #4" in markdown
    assert "Issue #5" in markdown
    assert "Agent Runtime 保持 `UNKNOWN`" in markdown
