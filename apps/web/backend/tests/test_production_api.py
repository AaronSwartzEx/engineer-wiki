from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import yaml

from engineer_wiki_web.deepquery_snapshot import RawSnapshotError
from engineer_wiki_web.main import app


def _configure_production_workspace(tmp_path, monkeypatch):
    import engineer_wiki_web.settings as settings_module

    monkeypatch.setattr(settings_module, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(settings_module, "DEFAULT_WORKSPACE_ROOT", Path("."))

    raw_root = tmp_path / "raw" / "source-a"
    raw_root.mkdir(parents=True)
    (raw_root / "README.md").write_text("# Raw Source\n", encoding="utf-8")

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
        yaml.safe_dump(config, sort_keys=False),
        encoding="utf-8",
    )


def _fake_production_preflight(monkeypatch):
    import engineer_wiki_web.main as main_module

    monkeypatch.setattr(
        main_module,
        "discover_skill",
        lambda name: {
            "name": name,
            "status": "available",
            "installed": True,
            "scopes": ["trae-cn-global"],
            "fingerprint": "b" * 64,
            "description": "生产 Skill",
            "message": "available",
        },
    )

    def build_catalog(knowledge_base, workspace_root, destination_root, **kwargs):
        return SimpleNamespace(
            root=Path(destination_root),
            manifest={"snapshot_id": "a" * 64},
            sources={"source-a": object()},
        )

    monkeypatch.setattr(main_module, "build_raw_catalog", build_catalog)
    monkeypatch.setattr(main_module, "cleanup_raw_snapshot", lambda _path: None)


def _create_payload(key="production-job-001", operation="ingest"):
    return {
        "contract_version": "1",
        "idempotency_key": key,
        "knowledge_base_id": "demo",
        "operation": operation,
        "request": {
            "goal": "梳理系统启动主流程",
            "selected_paths": ["startup.md"],
        },
    }


def test_production_job_api_pins_server_side_inputs_and_supports_status(tmp_path, monkeypatch):
    _configure_production_workspace(tmp_path, monkeypatch)
    _fake_production_preflight(monkeypatch)

    from test_auth_helpers import authenticated_client

    client = authenticated_client(
        tmp_path,
        username="wiki.producer",
        role="producer",
        raw_access=True,
    )
    created = client.post("/api/v1/production-jobs", json=_create_payload())

    assert created.status_code == 202, created.text
    job = created.json()
    assert job["status"] == "queued"
    assert job["base_release_sequence"] == 1
    from engineer_wiki_web.models import KnowledgeBase
    from engineer_wiki_web.production_inputs import job_input_revision_set_id

    expected_revision_set = job_input_revision_set_id(
        KnowledgeBase.model_validate({
            "knowledge_base_id": "demo",
            "display_name": "Demo Wiki",
            "path": "knowledge/wiki",
            "raw_sources": [{
                "id": "source-a",
                "adapter": "filesystem",
                "location": "raw/source-a",
            }],
        }),
        {"snapshot_id": "a" * 64},
        tmp_path,
    )
    assert job["job_input_revision_set_id"] == expected_revision_set
    assert job["skill_fingerprint"] == "b" * 64
    assert job["raw_source_ids"] == ["source-a"]
    assert job["runner_available"] is False
    assert "不会自动执行" in job["message"]

    job_id = job["job_id"]
    listed = client.get("/api/v1/knowledge-bases/demo/production-jobs")
    assert listed.status_code == 200
    assert [item["job_id"] for item in listed.json()["jobs"]] == [job_id]

    detail = client.get(f"/api/v1/production-jobs/{job_id}")
    assert detail.status_code == 200
    assert detail.json()["base_snapshot_id"] == job["base_snapshot_id"]

    from engineer_wiki_web.production_store import ProductionJobStore
    from engineer_wiki_web.run_store import RunStore

    production_jobs = ProductionJobStore(RunStore.for_workspace(tmp_path))
    production_jobs.announce_worker("production-test")
    detail_with_worker = client.get(f"/api/v1/production-jobs/{job_id}")
    assert detail_with_worker.json()["runner_available"] is True

    events = client.get(f"/api/v1/production-jobs/{job_id}/events")
    assert events.status_code == 200
    assert events.json()["events"][0]["event_type"] == "job.queued"

    cancelled = client.post(f"/api/v1/production-jobs/{job_id}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"


def test_production_job_api_requires_producer_role(tmp_path, monkeypatch):
    _configure_production_workspace(tmp_path, monkeypatch)
    _fake_production_preflight(monkeypatch)

    from test_auth_helpers import authenticated_client

    client = authenticated_client(
        tmp_path,
        username="wiki.reader",
        role="reader",
        raw_access=True,
    )
    response = client.post("/api/v1/production-jobs", json=_create_payload())

    assert response.status_code == 403
    assert response.json()["detail"]["permission"] == "kb.produce"


def test_production_job_api_requires_explicit_raw_grants(tmp_path, monkeypatch):
    _configure_production_workspace(tmp_path, monkeypatch)
    _fake_production_preflight(monkeypatch)

    from test_auth_helpers import authenticated_client

    client = authenticated_client(
        tmp_path,
        username="wiki.producer",
        role="producer",
        raw_access=False,
    )
    response = client.post("/api/v1/production-jobs", json=_create_payload())

    assert response.status_code == 403
    assert response.json()["detail"]["permission"] == "raw.read"


def test_production_job_api_fails_closed_when_skill_is_missing(tmp_path, monkeypatch):
    _configure_production_workspace(tmp_path, monkeypatch)
    _fake_production_preflight(monkeypatch)

    import engineer_wiki_web.main as main_module
    from test_auth_helpers import authenticated_client

    monkeypatch.setattr(
        main_module,
        "discover_skill",
        lambda name: {
            "name": name,
            "status": "missing",
            "installed": False,
            "scopes": [],
            "fingerprint": None,
            "description": None,
            "message": "未发现全局安装的 Skill",
        },
    )
    client = authenticated_client(
        tmp_path,
        username="wiki.producer",
        role="producer",
        raw_access=True,
    )
    response = client.post("/api/v1/production-jobs", json=_create_payload())

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "PRODUCTION_SKILL_UNAVAILABLE"


def test_production_job_api_does_not_queue_when_raw_revision_cannot_be_pinned(tmp_path, monkeypatch):
    _configure_production_workspace(tmp_path, monkeypatch)
    _fake_production_preflight(monkeypatch)

    import engineer_wiki_web.main as main_module
    from test_auth_helpers import authenticated_client

    def fail_catalog(*_args, **_kwargs):
        raise RawSnapshotError("source changed while indexing")

    monkeypatch.setattr(main_module, "build_raw_catalog", fail_catalog)
    client = authenticated_client(
        tmp_path,
        username="wiki.producer",
        role="producer",
        raw_access=True,
    )
    response = client.post("/api/v1/production-jobs", json=_create_payload())

    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "RAW_SOURCE_SNAPSHOT_FAILED"
    assert client.get("/api/v1/knowledge-bases/demo/production-jobs").json()["jobs"] == []


def test_production_job_is_not_visible_to_another_owner(tmp_path, monkeypatch):
    _configure_production_workspace(tmp_path, monkeypatch)
    _fake_production_preflight(monkeypatch)

    from test_auth_helpers import authenticated_client

    owner = authenticated_client(
        tmp_path,
        username="wiki.producer",
        role="producer",
        raw_access=True,
    )
    other = authenticated_client(
        tmp_path,
        username="wiki.other",
        role="producer",
        raw_access=True,
    )
    created = owner.post("/api/v1/production-jobs", json=_create_payload())
    assert created.status_code == 202

    response = other.get(f"/api/v1/production-jobs/{created.json()['job_id']}")
    assert response.status_code == 404
