from __future__ import annotations

from pathlib import Path

import yaml


def _configure_workspace(tmp_path, monkeypatch):
    import engineer_wiki_web.settings as settings_module

    monkeypatch.setattr(settings_module, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(settings_module, "DEFAULT_WORKSPACE_ROOT", Path("."))
    wiki = tmp_path / "knowledge" / "wiki"
    wiki.mkdir(parents=True)
    (wiki / "index.md").write_text("# Initial\n\nPublished content.\n", encoding="utf-8")
    config = {
        "schema_version": 1,
        "workspace_root": ".",
        "knowledge_bases": [{
            "knowledge_base_id": "demo",
            "display_name": "Demo Wiki",
            "path": "knowledge/wiki",
            "raw_sources": [],
        }],
    }
    (tmp_path / "config.yaml").write_text(
        yaml.safe_dump(config, sort_keys=False),
        encoding="utf-8",
    )


def test_review_and_release_routes_enforce_reviewer_and_publisher_roles(tmp_path, monkeypatch):
    _configure_workspace(tmp_path, monkeypatch)
    from test_auth_helpers import authenticated_client

    reviewer = authenticated_client(
        tmp_path,
        username="wiki.reviewer",
        role="reviewer",
        raw_access=False,
    )
    candidates = reviewer.get("/api/v1/knowledge-bases/demo/candidates")
    assert candidates.status_code == 200, candidates.text
    assert candidates.json()["candidates"] == []
    reviewer_publish_queue = reviewer.get(
        "/api/v1/knowledge-bases/demo/publishable-candidates"
    )
    assert reviewer_publish_queue.status_code == 403

    publisher = authenticated_client(
        tmp_path,
        username="wiki.publisher",
        role="publisher",
        raw_access=False,
    )
    publish_queue = publisher.get(
        "/api/v1/knowledge-bases/demo/publishable-candidates"
    )
    assert publish_queue.status_code == 200, publish_queue.text
    assert publish_queue.json()["candidates"] == []
    assert publisher.get("/api/v1/knowledge-bases/demo/candidates").status_code == 403

    releases = reviewer.get("/api/v1/knowledge-bases/demo/releases")
    assert releases.status_code == 200, releases.text
    release_list = releases.json()
    assert release_list["head"]["release_sequence"] == 1
    assert len(release_list["releases"]) == 1
    initial_release = release_list["releases"][0]

    rollback = reviewer.post(
        "/api/v1/knowledge-bases/demo/rollback",
        json={
            "contract_version": "1",
            "idempotency_key": "reviewer-rollback-001",
            "rollback_target_release_id": initial_release["release_id"],
            "expected_current_snapshot_id": release_list["head"]["current_snapshot_id"],
            "expected_current_release_sequence": 1,
            "reason": "Reviewer must not be able to publish or roll back.",
        },
    )
    assert rollback.status_code == 403, rollback.text

    reader = authenticated_client(
        tmp_path,
        username="wiki.reader",
        role="reader",
        raw_access=False,
    )
    denied_candidates = reader.get("/api/v1/knowledge-bases/demo/candidates")
    assert denied_candidates.status_code == 403
    reader_publish_queue = reader.get(
        "/api/v1/knowledge-bases/demo/publishable-candidates"
    )
    assert reader_publish_queue.status_code == 403
    reader_releases = reader.get("/api/v1/knowledge-bases/demo/releases")
    assert reader_releases.status_code == 200
