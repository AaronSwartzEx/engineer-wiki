from __future__ import annotations

from pathlib import Path

import json

import pytest

from engineer_wiki_web.authorization import AuthorizationStore, Principal
from engineer_wiki_web.local_auth import LocalAuthStore
from engineer_wiki_web.models import KnowledgeBase, RawSource
from engineer_wiki_web.run_store import IdempotencyConflict, RunStore
from engineer_wiki_web.snapshot_service import (
    InitialImportRequest,
    SnapshotError,
    SnapshotService,
)


def _service(tmp_path: Path, *, raw_sources: list[RawSource] | None = None):
    wiki = tmp_path / "knowledge" / "wiki"
    wiki.mkdir(parents=True)
    (wiki / "index.md").write_text("# Home\n\nPublished content.\n", encoding="utf-8")
    kb = KnowledgeBase(
        knowledge_base_id="demo",
        display_name="Demo",
        path="knowledge/wiki",
        raw_sources=raw_sources or [],
    )
    store = RunStore(tmp_path / "runs.sqlite3")
    admin_user = LocalAuthStore(store).create_initial_admin(
        "wiki.admin", "correct horse battery staple"
    )
    admin = Principal.from_user(admin_user)
    acl = AuthorizationStore(store)
    acl.grant_special_permission(
        admin, admin_user["user_id"], "demo", "kb.declassify",
        "Snapshot service test fixture",
    )
    for source in kb.raw_sources:
        acl.grant_raw_read(
            admin, admin_user["user_id"], "demo", source.id,
            "Snapshot service test fixture",
        )
    return SnapshotService(store, tmp_path), store, kb, admin, wiki


def _request(key: str, classifications: dict[str, list[str]] | None = None):
    return InitialImportRequest(
        contract_version="1",
        idempotency_key=key,
        reason="Initialize the published Wiki snapshot",
        file_classifications=classifications or {},
    )


@pytest.mark.parametrize("kb_id,snapshot_id", [
    ("../demo", "sha256:" + "a" * 64),
    ("demo", "sha256:../other"),
    ("demo", "sha256:" + "a" * 63),
])
def test_artifact_paths_require_canonical_ids(tmp_path, kb_id, snapshot_id):
    service, *_ = _service(tmp_path)
    with pytest.raises(SnapshotError) as caught:
        service._artifact_paths(kb_id, snapshot_id)
    assert caught.value.code == "ARTIFACT_PATH_UNSAFE"


def test_initial_import_creates_immutable_snapshot_and_published_head(tmp_path):
    service, store, kb, admin, source = _service(tmp_path)
    request = _request("initial-import-001", {"index.md": []})

    result = service.import_initial(kb, admin, request)

    assert result["created"] is True
    assert result["status"] == "published"
    assert result["release_sequence"] == 1
    assert result["visibility_mode"] == "kb_readers"
    assert result["lint"]["deterministic_status"] == "PASS"
    assert result["lint"]["evidence_content_status"] == "NOT_CHECKED"

    head = service.get_head("demo")
    assert head is not None
    assert head["current_snapshot_id"] == result["snapshot_id"]
    assert head["release_sequence"] == 1
    assert head["status"] == "published"

    wiki_path = tmp_path / service.wiki_relative_path("demo", result["snapshot_id"])
    assert (wiki_path / "index.md").read_text(encoding="utf-8") == "# Home\n\nPublished content.\n"

    repeated = service.import_initial(kb, admin, request)
    assert repeated["created"] is False
    assert repeated["no_op"] is True
    assert repeated["release_sequence"] == 1

    # Changes to the configured source directory do not mutate the published artifact.
    (source / "index.md").write_text("# Changed\n", encoding="utf-8")
    assert (wiki_path / "index.md").read_text(encoding="utf-8") == "# Home\n\nPublished content.\n"

    with store._connection() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM release_events WHERE knowledge_base_id='demo'"
        ).fetchone()[0] == 1


def test_initial_import_requires_explicit_declassification_for_kb_readers(tmp_path):
    service, store, kb, admin, _ = _service(tmp_path)
    AuthorizationStore(store).revoke_special_permission(
        admin, admin.user_id, "demo", "kb.declassify", "Verify default-deny declassification",
    )

    with pytest.raises(SnapshotError) as error:
        service.import_initial(kb, admin, _request("initial-import-no-declassify", {"index.md": []}))

    assert error.value.code == "KB_DECLASSIFY_REQUIRED"
    assert service.get_head("demo") is None


def test_initial_import_requires_raw_grants_for_raw_derived_snapshot(tmp_path):
    raw = [RawSource(id="source-a", adapter="git", location="raw/source-a")]
    service, store, kb, admin, source = _service(tmp_path, raw_sources=raw)
    (source / "index.md").write_text(
        "# Home\n\nClaim[^e1]\n\n"
        "[^e1]: source=source-a; revision=0123456789abcdef0123456789abcdef01234567; "
        "locator=git.line_range(src/main.c#L1-L2)\n",
        encoding="utf-8",
    )
    AuthorizationStore(store).revoke_raw_read(
        admin, admin.user_id, "demo", "source-a", "Verify Raw grant is mandatory",
    )

    with pytest.raises(SnapshotError) as error:
        service.import_initial(kb, admin, _request("initial-import-no-raw-grant", {"index.md": []}))

    assert error.value.code == "RAW_ACCESS_DENIED"
    assert service.get_head("demo") is None


def test_initial_import_idempotency_key_rejects_different_request(tmp_path):
    service, _, kb, admin, _ = _service(tmp_path)
    service.import_initial(kb, admin, _request("initial-import-002", {"index.md": []}))

    with pytest.raises(IdempotencyConflict):
        service.import_initial(
            kb,
            admin,
            InitialImportRequest(
                contract_version="1",
                idempotency_key="initial-import-002",
                reason="A different reason changes the request digest",
                file_classifications={"index.md": []},
            ),
        )


def test_initial_import_does_not_replace_an_existing_head(tmp_path):
    service, _, kb, admin, source = _service(tmp_path)
    first = service.import_initial(kb, admin, _request("initial-import-003", {"index.md": []}))
    (source / "index.md").write_text("# External edit\n", encoding="utf-8")

    with pytest.raises(SnapshotError) as error:
        service.import_initial(kb, admin, _request("initial-import-004", {"index.md": []}))

    assert error.value.code == "KB_ALREADY_IMPORTED"
    head = service.get_head("demo")
    assert head["current_snapshot_id"] == first["snapshot_id"]
    assert head["release_sequence"] == 1


def test_unclassified_files_quarantine_the_initial_head(tmp_path):
    service, _, kb, admin, source = _service(tmp_path)
    (source / "diagram.bin").write_bytes(b"opaque asset")

    result = service.import_initial(
        kb, admin, _request("initial-import-005", {"index.md": []})
    )

    assert result["status"] == "quarantined"
    assert result["visibility_mode"] == "quarantined"
    assert result["classification"] == {"raw_derived": 0, "declared_non_raw": 1, "unknown": 1}
    assert service.get_head("demo")["status"] == "quarantined"


def test_evidence_sources_are_automatically_included_in_raw_dependencies(tmp_path):
    raw = [RawSource(id="source-a", adapter="git", location="raw/source-a")]
    service, _, kb, admin, source = _service(tmp_path, raw_sources=raw)
    (source / "index.md").write_text(
        "# Home\n\nClaim[^e1]\n\n"
        "[^e1]: source=source-a; revision=0123456789abcdef0123456789abcdef01234567; "
        "locator=git.line_range(src/main.c#L1-L2)\n",
        encoding="utf-8",
    )

    result = service.import_initial(
        kb, admin, _request("initial-import-006", {"index.md": []})
    )

    assert result["visibility_mode"] == "source_intersection"
    assert result["status"] == "published"
    head = service.get_head("demo")
    assert head["dependency_manifest"]["raw_source_ids"] == ["source-a"]
    assert head["dependency_manifest"]["revision_set"] == [{
        "source_id": "source-a",
        "revision_id": "0123456789abcdef0123456789abcdef01234567",
    }]
    assert "source-a" in head["dependency_manifest"]["source_config_digests"]
    assert head["dependency_manifest"]["path_dependencies"][0]["classification"] == "raw_derived"
    assert head["dependency_manifest"]["path_dependencies"][0]["evidence_refs"] == [{
        "source_id": "source-a",
        "revision_id": "0123456789abcdef0123456789abcdef01234567",
        "locator": "git.line_range(src/main.c#L1-L2)",
    }]


def test_unknown_evidence_source_is_quarantined(tmp_path):
    service, _, kb, admin, source = _service(tmp_path)
    (source / "index.md").write_text(
        "# Home\n\nClaim[^e1]\n\n"
        "[^e1]: source=not-configured; revision=0123456789abcdef0123456789abcdef01234567; "
        "locator=git.line_range(src/main.c#L1-L2)\n",
        encoding="utf-8",
    )

    result = service.import_initial(
        kb, admin, _request("initial-import-007", {"index.md": []})
    )

    assert result["status"] == "quarantined"
    assert result["classification"]["unknown"] == 1


def test_lint_failure_does_not_create_a_head(tmp_path):
    service, _, kb, admin, source = _service(tmp_path)
    (source / "index.md").write_text("# Home\n\n[broken](missing.md)\n", encoding="utf-8")

    with pytest.raises(SnapshotError) as error:
        service.import_initial(kb, admin, _request("initial-import-008", {"index.md": []}))

    assert error.value.code == "IMPORT_LINT_BLOCKED"
    assert service.get_head("demo") is None


def test_source_change_during_copy_does_not_create_a_head(tmp_path, monkeypatch):
    service, _, kb, admin, source = _service(tmp_path)
    original_copy = SnapshotService._copy_verified

    def copy_then_mutate(source_path, destination, expected_digest):
        result = original_copy(source_path, destination, expected_digest)
        source_path.write_text("# Changed during import\n", encoding="utf-8")
        return result

    monkeypatch.setattr(service, "_copy_verified", copy_then_mutate)
    with pytest.raises(SnapshotError) as error:
        service.import_initial(kb, admin, _request("initial-import-race", {"index.md": []}))

    assert error.value.code == "IMPORT_SOURCE_CHANGED"
    assert service.get_head("demo") is None


def test_symlinked_configured_import_root_is_rejected(tmp_path):
    service, _, kb, admin, _ = _service(tmp_path)
    outside = tmp_path / "outside-wiki"
    outside.mkdir()
    (outside / "index.md").write_text("# Outside\n", encoding="utf-8")
    link = tmp_path / "knowledge" / "linked-wiki"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is unavailable on this runner")
    linked_kb = kb.model_copy(update={"path": "knowledge/linked-wiki"})

    with pytest.raises(SnapshotError) as error:
        service.import_initial(linked_kb, admin, _request("initial-import-root-link", {"index.md": []}))

    assert error.value.code == "IMPORT_PATH_UNSAFE"
    assert service.get_head("demo") is None


def test_symlink_in_import_source_is_rejected(tmp_path):
    service, _, kb, admin, source = _service(tmp_path)
    target = tmp_path / "outside.txt"
    target.write_text("outside", encoding="utf-8")
    try:
        (source / "escape.txt").symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlink creation is unavailable on this runner")

    with pytest.raises(SnapshotError) as error:
        service.import_initial(kb, admin, _request("initial-import-009", {"index.md": []}))

    assert error.value.code == "IMPORT_PATH_UNSAFE"
    assert service.get_head("demo") is None


def test_kb_readers_head_requires_initial_declassification_record_bound_to_exact_manifest(tmp_path):
    service, store, kb, admin, _ = _service(tmp_path)
    result = service.import_initial(kb, admin, _request("initial-import-binding", {"index.md": []}))

    with store._transaction() as connection:
        row = connection.execute(
            """SELECT result_json FROM initial_import_requests
               WHERE knowledge_base_id='demo' AND idempotency_key='initial-import-binding'"""
        ).fetchone()
        payload = json.loads(row["result_json"])
        payload["visibility_manifest_id"] = "f" * 64
        connection.execute(
            """UPDATE initial_import_requests SET result_json=?
               WHERE knowledge_base_id='demo' AND idempotency_key='initial-import-binding'""",
            (json.dumps(payload, ensure_ascii=False, sort_keys=True),),
        )

    with pytest.raises(SnapshotError) as error:
        service.get_head("demo")

    assert result["visibility_mode"] == "kb_readers"
    assert error.value.code == "VISIBILITY_APPROVAL_INVALID"


def test_source_intersection_head_does_not_require_declassification_approval(tmp_path):
    source = RawSource(id="source-a", adapter="git", location="raw/source-a")
    service, store, kb, admin, wiki = _service(tmp_path, raw_sources=[source])
    (wiki / "index.md").write_text(
        "# Home\n\nClaim[^e1]\n\n"
        "[^e1]: source=source-a; revision=0123456789abcdef0123456789abcdef01234567; "
        "locator=git.line_range(src/main.c#L1-L2)\n",
        encoding="utf-8",
    )
    AuthorizationStore(store).revoke_special_permission(
        admin, admin.user_id, "demo", "kb.declassify",
        "Source-intersection readers rely on their Raw grants.",
    )

    result = service.import_initial(kb, admin, _request("initial-source-intersection"))
    head = service.get_head("demo")

    assert result["visibility_mode"] == "source_intersection"
    assert head is not None
    assert head["visibility_manifest"]["visibility_mode"] == "source_intersection"



def test_historical_visibility_bundle_requires_exact_snapshot_pair(tmp_path):
    service, _, kb, admin, _ = _service(tmp_path)
    imported = service.import_initial(
        kb, admin, _request("historical-binding-001", {"index.md": []})
    )

    bundle = service.get_visibility_bundle(
        "demo", imported["snapshot_id"], imported["visibility_manifest_id"]
    )
    assert bundle["visibility_manifest"]["visibility_manifest_id"] == imported["visibility_manifest_id"]
    assert bundle["dependency_manifest"]["snapshot_id"] == imported["snapshot_id"]

    with pytest.raises(SnapshotError) as error:
        service.get_visibility_bundle(
            "demo", "f" * 64, imported["visibility_manifest_id"]
        )
    assert error.value.code == "HISTORICAL_VISIBILITY_INVALID"



def test_initial_import_prepares_snapshot_scoped_search_index(tmp_path):
    service, _, kb, admin, _ = _service(tmp_path)
    imported = service.import_initial(
        kb, admin, _request("initial-search-index-001", {"index.md": []})
    )
    from engineer_wiki_web.search import _ensure_index_directory

    index_path = _ensure_index_directory(
        tmp_path, "demo", imported["snapshot_id"]
    )
    assert index_path.is_file()
