from __future__ import annotations

import hashlib
from pathlib import Path
import subprocess

import yaml

from engineer_wiki_web.deepquery_snapshot import build_raw_catalog, cleanup_raw_snapshot
from engineer_wiki_web.models import KnowledgeBase, RawSource
from test_auth_helpers import authenticated_client


def _configure_project_root(tmp_path: Path, monkeypatch) -> None:
    import engineer_wiki_web.settings as settings_module

    monkeypatch.setattr(settings_module, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(settings_module, "DEFAULT_WORKSPACE_ROOT", Path("."))


def _test_username(tmp_path: Path) -> str:
    suffix = hashlib.sha256(str(tmp_path).encode("utf-8")).hexdigest()[:10]
    return "impact." + suffix


def _git(repo: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return result.stdout.strip()


def _configure_git_workspace(tmp_path: Path, monkeypatch) -> tuple[Path, str]:
    _configure_project_root(tmp_path, monkeypatch)
    source = tmp_path / "raw" / "source-a"
    (source / "src").mkdir(parents=True)
    subprocess.run(["git", "init", "-q", str(source)], check=True)
    _git(source, "config", "user.name", "Source Impact Test")
    _git(source, "config", "user.email", "source-impact@example.invalid")
    _git(source, "branch", "-M", "main")
    (source / "src" / "boot.cpp").write_text(
        "int boot() {\n  return 0;\n}\n", encoding="utf-8",
    )
    _git(source, "add", ".")
    _git(source, "commit", "-qm", "source v1")
    revision = _git(source, "rev-parse", "HEAD")

    wiki = tmp_path / "knowledge" / "wiki"
    wiki.mkdir(parents=True)
    (wiki / "index.md").write_text(
        "# Startup\n\nThe startup manager initializes the service graph\n"
        "and coordinates lifecycle hooks.[^boot]\n\n"
        f"[^boot]: source=source-a; revision={revision}; "
        "locator=git.line_range(src/boot.cpp#L1-L3)\n",
        encoding="utf-8",
    )
    config = {
        "schema_version": 1,
        "workspace_root": ".",
        "knowledge_bases": [{
            "knowledge_base_id": "demo",
            "display_name": "Demo Wiki",
            "path": "knowledge/wiki",
            "raw_sources": [{
                "id": "source-a",
                "adapter": "git",
                "location": "raw/source-a",
                "ref": "main",
            }],
        }],
    }
    (tmp_path / "config.yaml").write_text(
        yaml.safe_dump(config, sort_keys=False), encoding="utf-8",
    )
    return source, revision


def _configure_filesystem_workspace(
    tmp_path: Path, monkeypatch, *, include_file_sha256: bool,
) -> tuple[Path, str]:
    _configure_project_root(tmp_path, monkeypatch)
    source = tmp_path / "raw" / "source-a"
    source.mkdir(parents=True)
    raw_file = source / "README.md"
    raw_file.write_text("historical source line\n", encoding="utf-8")
    knowledge_base = KnowledgeBase(
        knowledge_base_id="demo",
        display_name="Demo Wiki",
        path="knowledge/wiki",
        raw_sources=[RawSource(
            id="source-a", adapter="filesystem", location="raw/source-a",
        )],
    )
    catalog = build_raw_catalog(knowledge_base, tmp_path, tmp_path / "baseline-catalog")
    revision = catalog.sources["source-a"].revision
    cleanup_raw_snapshot(catalog.root)
    file_digest = hashlib.sha256(raw_file.read_bytes()).hexdigest()

    wiki = tmp_path / "knowledge" / "wiki"
    wiki.mkdir(parents=True)
    evidence = (
        f"[^source]: source=source-a; revision={revision}; "
        "locator=filesystem.line_range(README.md#L1-L1)"
    )
    if include_file_sha256:
        evidence += f"; file_sha256={file_digest}"
    (wiki / "index.md").write_text(
        "# Filesystem evidence\n\nA source-backed statement.[^source]\n\n"
        + evidence + "\n",
        encoding="utf-8",
    )
    config = {
        "schema_version": 1,
        "workspace_root": ".",
        "knowledge_bases": [{
            "knowledge_base_id": "demo",
            "display_name": "Demo Wiki",
            "path": "knowledge/wiki",
            "raw_sources": [{
                "id": "source-a",
                "adapter": "filesystem",
                "location": "raw/source-a",
            }],
        }],
    }
    (tmp_path / "config.yaml").write_text(
        yaml.safe_dump(config, sort_keys=False), encoding="utf-8",
    )
    return raw_file, revision


def test_git_revision_change_maps_to_the_published_statement_and_page(tmp_path, monkeypatch):
    source, old_revision = _configure_git_workspace(tmp_path, monkeypatch)
    client = authenticated_client(
        tmp_path, username=_test_username(tmp_path), role="producer", raw_access=True,
    )

    (source / "src" / "boot.cpp").write_text(
        "int boot() {\n  return 1;\n}\n", encoding="utf-8",
    )
    _git(source, "add", ".")
    _git(source, "commit", "-qm", "source v2")

    response = client.get("/api/v1/knowledge-bases/demo/raw-impact")

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "changes_detected"
    assert result["snapshot_id"]
    assert result["summary"]["affected_page_count"] == 1
    assert result["pages"][0]["path"] == "index.md"
    assert result["pages"][0]["status"] == "affected"
    reference = result["pages"][0]["references"][0]
    assert reference["source_id"] == "source-a"
    assert reference["previous_revision"] == old_revision
    assert reference["current_revision"] != old_revision
    assert reference["raw_path"] == "src/boot.cpp"
    assert "startup manager initializes" in reference["statement_excerpt"].lower()
    assert "coordinates lifecycle hooks" in reference["statement_excerpt"].lower()
    assert "发生变化" in reference["reason"]


def test_git_revision_change_does_not_mark_unreferenced_files_as_page_impact(tmp_path, monkeypatch):
    source, old_revision = _configure_git_workspace(tmp_path, monkeypatch)
    client = authenticated_client(
        tmp_path, username="wiki.maintainer", role="producer", raw_access=True,
    )

    (source / "src" / "unreferenced.cpp").write_text(
        "int helper() { return 7; }\n", encoding="utf-8",
    )
    _git(source, "add", ".")
    _git(source, "commit", "-qm", "add unrelated helper")

    response = client.get("/api/v1/knowledge-bases/demo/raw-impact")

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "no_linked_evidence_changed"
    assert result["pages"] == []
    assert result["sources"][0]["status"] == "changed_unreferenced"
    assert result["sources"][0]["previous_revisions"] == [old_revision]


def test_filesystem_revision_without_file_hash_is_reported_as_unknown(tmp_path, monkeypatch):
    raw_file, old_revision = _configure_filesystem_workspace(
        tmp_path, monkeypatch, include_file_sha256=False,
    )
    client = authenticated_client(
        tmp_path, username="wiki.maintainer", role="producer", raw_access=True,
    )
    raw_file.write_text("new source content\n", encoding="utf-8")

    response = client.get("/api/v1/knowledge-bases/demo/raw-impact")

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "impact_unknown"
    assert result["summary"]["unknown_page_count"] == 1
    reference = result["pages"][0]["references"][0]
    assert reference["previous_revision"] == old_revision
    assert reference["status"] == "unknown"
    assert "file_sha256" in reference["reason"]


def test_filesystem_revision_with_file_hash_detects_changed_evidence_file(tmp_path, monkeypatch):
    raw_file, old_revision = _configure_filesystem_workspace(
        tmp_path, monkeypatch, include_file_sha256=True,
    )
    client = authenticated_client(
        tmp_path, username="wiki.maintainer", role="producer", raw_access=True,
    )
    raw_file.write_text("changed source content\n", encoding="utf-8")

    response = client.get("/api/v1/knowledge-bases/demo/raw-impact")

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "changes_detected"
    assert result["summary"]["affected_page_count"] == 1
    reference = result["pages"][0]["references"][0]
    assert reference["previous_revision"] == old_revision
    assert reference["status"] == "affected"
    assert "SHA-256" in reference["reason"]


def test_raw_revision_impact_requires_producer_permission(tmp_path, monkeypatch):
    _configure_git_workspace(tmp_path, monkeypatch)
    client = authenticated_client(
        tmp_path, username=_test_username(tmp_path), role="reader", raw_access=True,
    )

    response = client.get("/api/v1/knowledge-bases/demo/raw-impact")

    assert response.status_code == 403


def test_update_job_rejects_a_stale_impact_snapshot_and_release_sequence(tmp_path, monkeypatch):
    from types import SimpleNamespace

    _configure_git_workspace(tmp_path, monkeypatch)
    client = authenticated_client(
        tmp_path, username=_test_username(tmp_path), role="producer", raw_access=True,
    )
    import engineer_wiki_web.main as main_module

    monkeypatch.setattr(
        main_module,
        "discover_skill",
        lambda _name: {
            "name": "wiki-update",
            "status": "available",
            "fingerprint": "b" * 64,
            "message": "available",
        },
    )
    monkeypatch.setattr(
        main_module,
        "build_raw_catalog",
        lambda _knowledge_base, _workspace, destination: SimpleNamespace(
            root=Path(destination),
            manifest={"snapshot_id": "a" * 64, "sources": []},
            sources={"source-a": object()},
        ),
    )
    monkeypatch.setattr(main_module, "cleanup_raw_snapshot", lambda _root: None)
    monkeypatch.setattr(
        main_module,
        "job_input_revision_set_id",
        lambda *_args: "c" * 64,
    )

    response = client.post(
        "/api/v1/production-jobs",
        json={
            "contract_version": "1",
            "idempotency_key": "stale-impact-job-001",
            "knowledge_base_id": "demo",
            "operation": "update",
            "expected_base_snapshot_id": "0" * 64,
            "expected_base_release_sequence": 1,
            "request": {
                "goal": "更新受 Raw Revision 影响的页面",
                "selected_paths": ["index.md"],
            },
        },
    )

    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == "HEAD_CHANGED"


def test_update_job_rejects_raw_revision_drift_since_impact_analysis(tmp_path, monkeypatch):
    source, analyzed_revision = _configure_git_workspace(tmp_path, monkeypatch)
    client = authenticated_client(
        tmp_path, username=_test_username(tmp_path), role="producer", raw_access=True,
    )
    from engineer_wiki_web.snapshot_service import SnapshotService
    import engineer_wiki_web.main as main_module

    head = SnapshotService(client._test_store, tmp_path).get_head("demo")
    (source / "src" / "boot.cpp").write_text(
        "int boot() {\n  return 2;\n}\n", encoding="utf-8",
    )
    _git(source, "add", ".")
    _git(source, "commit", "-qm", "source changed after impact analysis")
    monkeypatch.setattr(
        main_module,
        "discover_skill",
        lambda _name: {
            "name": "wiki-update",
            "status": "available",
            "fingerprint": "b" * 64,
            "message": "available",
        },
    )

    response = client.post(
        "/api/v1/production-jobs",
        json={
            "contract_version": "1",
            "idempotency_key": "stale-impact-revision-001",
            "knowledge_base_id": "demo",
            "operation": "update",
            "expected_base_snapshot_id": head["current_snapshot_id"],
            "expected_base_release_sequence": head["release_sequence"],
            "expected_raw_revisions": {"source-a": analyzed_revision},
            "request": {
                "goal": "更新受 Raw Revision 影响的页面",
                "selected_paths": ["index.md"],
            },
        },
    )

    assert response.status_code == 409, response.text
    assert response.json()["detail"]["code"] == "RAW_REVISION_CHANGED"
    assert response.json()["detail"]["source_ids"] == ["source-a"]
