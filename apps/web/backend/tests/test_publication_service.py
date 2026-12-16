from __future__ import annotations

import json
import shutil
import sqlite3
from pathlib import Path

import pytest

from engineer_wiki_web.authorization import AuthorizationDenied, AuthorizationStore, Principal
from engineer_wiki_web.local_auth import LocalAuthStore
from engineer_wiki_web.models import KnowledgeBase
from engineer_wiki_web.production_artifacts import write_report
from engineer_wiki_web.production_models import ProductionJobCreateRequest
from engineer_wiki_web.production_store import ProductionJobStore
from engineer_wiki_web.publication_models import (
    PublishRequest,
    ReviewDecisionRequest,
    RollbackRequest,
)
from engineer_wiki_web.publication_service import PublicationService
from engineer_wiki_web.run_store import RunStateConflict, RunStore
from engineer_wiki_web.snapshot_service import (
    InitialImportRequest,
    SnapshotError,
    SnapshotService,
    _json_digest,
)


def _setup(
    tmp_path: Path,
    *,
    raw_sources: list[dict] | None = None,
    initial_raw_dependencies: bool = False,
):
    wiki = tmp_path / "knowledge" / "wiki"
    wiki.mkdir(parents=True)
    (wiki / "index.md").write_text("# Initial\n\nPublished version one.\n", encoding="utf-8")
    raw_sources = raw_sources or []
    for source in raw_sources:
        source_root = tmp_path / source["location"]
        source_root.mkdir(parents=True, exist_ok=True)
        (source_root / "README.md").write_text("source content\n", encoding="utf-8")

    knowledge_base = KnowledgeBase.model_validate({
        "knowledge_base_id": "demo",
        "display_name": "Demo Wiki",
        "path": "knowledge/wiki",
        "raw_sources": raw_sources,
    })
    store = RunStore(tmp_path / "runs.sqlite3")
    user = LocalAuthStore(store).create_initial_admin(
        "wiki.admin", "correct horse battery staple",
    )
    actor = Principal.from_user(user)
    acl = AuthorizationStore(store)
    acl.grant_role(actor, user["user_id"], "demo", "reviewer", "Publication service tests")
    acl.grant_role(actor, user["user_id"], "demo", "publisher", "Publication service tests")
    acl.grant_special_permission(
        actor, user["user_id"], "demo", "kb.declassify", "Publication service tests",
    )
    for source in raw_sources:
        acl.grant_raw_read(
            actor, user["user_id"], "demo", source["id"], "Publication service tests",
        )

    snapshot_service = SnapshotService(store, tmp_path)
    initial = snapshot_service.import_initial(
        knowledge_base,
        actor,
        InitialImportRequest(
            contract_version="1",
            idempotency_key="initial-publication-test",
            reason="Create initial published Head for publication tests",
            file_classifications={
                "index.md": ["source-a"] if initial_raw_dependencies else [],
            },
        ),
    )
    return store, knowledge_base, actor, user, acl, snapshot_service, initial


def _make_candidate(
    tmp_path: Path,
    store: RunStore,
    knowledge_base: KnowledgeBase,
    actor: Principal,
    snapshot_service: SnapshotService,
    *,
    key: str,
    content_text: str,
    raw_evidence: bool = False,
) -> dict:
    base_head = snapshot_service.get_head("demo")
    assert base_head is not None
    candidate_source = tmp_path / ("candidate-source-" + key)
    candidate_source.mkdir()
    (candidate_source / "index.md").write_text(
        "# Candidate\n\n" + content_text + "\n", encoding="utf-8",
    )
    _, inventory, snapshot_id, _, total_bytes = snapshot_service._inventory(candidate_source)
    files = [
        {"path": relative, "size": source.stat().st_size, "sha256": digest}
        for relative, (source, digest) in sorted(inventory.items())
    ]

    job_request = ProductionJobCreateRequest.model_validate({
        "contract_version": "1",
        "idempotency_key": "job-" + key,
        "knowledge_base_id": "demo",
        "operation": "update",
        "request": {"goal": "Update the published Wiki", "selected_paths": ["index.md"]},
    })
    jobs = ProductionJobStore(store)
    job, created = jobs.create_job(
        job_request,
        owner_id="legacy",
        raw_source_ids=["source-a"] if raw_evidence else [],
        job_input_revision_set_id="c" * 64,
        skill_fingerprint="d" * 64,
    )
    assert created is True
    claimed = jobs.claim_next_job("publication-test-worker")
    assert claimed is not None
    attempt = claimed["active_attempt"]
    lease = {
        "job_id": claimed["job_id"],
        "attempt_id": attempt["attempt_id"],
        "worker_id": "publication-test-worker",
        "attempt_generation": attempt["attempt_generation"],
        "lease_generation": attempt["lease_generation"],
    }
    jobs.mark_running(**lease)
    jobs.set_phase(**lease, phase="validating", message="Candidate test artifacts are ready.")
    intent = jobs.begin_freeze(**lease)
    candidate_id = intent["candidate_id"]

    paths = snapshot_service._artifact_paths("demo", snapshot_id)
    for directory in (
        paths["snapshot"].parent,
        paths["dependency_dir"],
        paths["visibility_dir"],
        paths["kb_root"] / "candidates" / candidate_id / "reports",
    ):
        snapshot_service._ensure_directory(directory)
    snapshot_root = paths["snapshot"]
    snapshot_root.mkdir(parents=True, exist_ok=True)
    wiki_root = snapshot_root / "wiki"
    wiki_root.mkdir()
    shutil.copy2(candidate_source / "index.md", wiki_root / "index.md")
    snapshot_manifest = {
        "manifest_version": 1,
        "snapshot_scheme": "wiki-inventory-v1",
        "snapshot_id": snapshot_id,
        "file_count": len(files),
        "total_bytes": total_bytes,
        "files": files,
    }
    snapshot_service._write_json(snapshot_root / "manifest.json", snapshot_manifest)
    snapshot_service._make_read_only(snapshot_root)

    if raw_evidence:
        source = knowledge_base.raw_sources[0]
        revision = "sha256:" + "a" * 64
        evidence = [{
            "source_id": source.id,
            "adapter": source.adapter,
            "revision": revision,
            "catalog_manifest_sha256": "sha256:" + "b" * 64,
        }]
        path_dependency = {
            "path": "index.md",
            "classification": "raw_derived",
            "raw_source_ids": [source.id],
            "evidence_source_ids": [source.id],
            "evidence_refs": [{
                "source_id": source.id,
                "revision_id": revision,
                "locator": "filesystem.line_range(README.md#L1-L1)",
            }],
            "revision_refs": [{"source_id": source.id, "revision_id": revision}],
            "evidence_metadata_conflicts": [],
        }
        source_ids = [source.id]
        config_digests = {
            source.id: snapshot_service._raw_source_config_digest(source),
        }
        counts = {"raw_derived": 1, "declared_non_raw": 0, "unknown": 0}
        visibility_mode = "source_intersection"
        source_report = {
            "status": "BLOCKED",
            "summary": "One historical Raw Revision is unavailable.",
            "coverage": {"total": 1, "verified": 0, "unverified": 1, "contradicted": 0},
            "verified_count": 0,
            "unverified_count": 1,
            "contradicted_count": 0,
            "blocked_count": 1,
            "findings": [{
                "path": "index.md",
                "source_id": source.id,
                "adapter": source.adapter,
                "revision": revision,
                "locator": "filesystem.line_range(README.md#L1-L1)",
                "status": "unverified",
                "failure_code": "REVISION_UNAVAILABLE",
                "criticality": "unclassified",
                "reason": "The exact historical filesystem revision is no longer available.",
            }],
            "unknown_paths": [],
            "approval_blocked": True,
        }
    else:
        evidence = []
        path_dependency = {
            "path": "index.md",
            "classification": "declared_non_raw",
            "raw_source_ids": [],
            "evidence_source_ids": [],
            "evidence_refs": [],
            "revision_refs": [],
            "evidence_metadata_conflicts": [],
        }
        source_ids = []
        config_digests = {}
        counts = {"raw_derived": 0, "declared_non_raw": 1, "unknown": 0}
        visibility_mode = "kb_readers"
        source_report = {
            "status": "PASS",
            "summary": "No Raw Evidence is declared by this Candidate.",
            "coverage": {"total": 0, "verified": 0, "unverified": 0, "contradicted": 0},
            "verified_count": 0,
            "unverified_count": 0,
            "contradicted_count": 0,
            "blocked_count": 0,
            "findings": [],
            "unknown_paths": [],
            "approval_blocked": False,
        }

    evidence_set_id = _json_digest(evidence)
    dependency_payload = {
        "manifest_version": 1,
        "snapshot_id": snapshot_id,
        "path_dependencies": [path_dependency],
        "candidate_evidence_revision_set": evidence,
        "candidate_evidence_revision_set_id": evidence_set_id,
        "unknown_paths": [],
        "revision_set": [
            {"source_id": item["source_id"], "revision_id": item["revision"]}
            for item in evidence
        ],
        "source_config_digests": config_digests,
        "file_lineage": [{
            "path": "index.md",
            "base_snapshot_id": base_head["current_snapshot_id"],
            "base_path": "index.md",
            "relation": "same_path_modified",
        }],
        "dependency_reduction_approval_ids": [],
        "raw_source_ids": source_ids,
        "classification_status": "complete",
        "counts": counts,
    }
    dependency_id = _json_digest(dependency_payload)
    dependency_manifest = {**dependency_payload, "dependency_manifest_id": dependency_id}
    visibility_payload = {
        "manifest_version": 1,
        "visibility_mode": visibility_mode,
        "classification_status": "complete",
        "target_scope": (
            "kb_readers_with_all_raw_grants"
            if visibility_mode == "source_intersection" else "all_kb_readers"
        ),
        "policy_version": snapshot_service.POLICY_VERSION,
        "dependency_manifest_id": dependency_id,
        "snapshot_id": snapshot_id,
    }
    visibility_id = _json_digest(visibility_payload)
    visibility_manifest = {**visibility_payload, "visibility_manifest_id": visibility_id}
    dependency_path = paths["dependency_dir"] / f"{dependency_id.removeprefix('sha256:')}.json"
    visibility_path = paths["visibility_dir"] / f"{visibility_id.removeprefix('sha256:')}.json"
    snapshot_service._write_json(dependency_path, dependency_manifest)
    snapshot_service._write_json(visibility_path, visibility_manifest)

    now = "2026-12-15T00:00:00.000Z"
    with store._transaction() as connection:
        connection.execute(
            """INSERT INTO snapshots
               (knowledge_base_id,snapshot_id,snapshot_scheme,manifest_path,file_count,
                total_bytes,created_by,created_at,source_path)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                "demo", snapshot_id, "wiki-inventory-v1",
                (snapshot_root / "manifest.json").relative_to(tmp_path).as_posix(),
                len(files), total_bytes, actor.principal_id, now, knowledge_base.path,
            ),
        )
        connection.execute(
            """INSERT INTO snapshot_dependency_manifests
               (dependency_manifest_id,knowledge_base_id,snapshot_id,manifest_path,
                classification_status,created_by,created_at)
               VALUES (?,?,?,?,?,?,?)""",
            (
                dependency_id, "demo", snapshot_id,
                dependency_path.relative_to(tmp_path).as_posix(),
                "complete", actor.principal_id, now,
            ),
        )
        connection.execute(
            """INSERT INTO snapshot_visibility_manifests
               (visibility_manifest_id,knowledge_base_id,snapshot_id,dependency_manifest_id,
                manifest_path,visibility_mode,classification_status,target_scope,policy_version,
                created_by,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                visibility_id, "demo", snapshot_id, dependency_id,
                visibility_path.relative_to(tmp_path).as_posix(),
                visibility_mode, "complete", visibility_payload["target_scope"],
                snapshot_service.POLICY_VERSION, actor.principal_id, now,
            ),
        )

    frozen = jobs.mark_frozen(
        intent["intent_id"],
        job["job_id"],
        lease["attempt_id"],
        lease["worker_id"],
        attempt_generation=lease["attempt_generation"],
        lease_generation=lease["lease_generation"],
        snapshot_id=snapshot_id,
        candidate_evidence_revision_set_id=evidence_set_id,
        dependency_manifest_id=dependency_id,
        visibility_manifest_id=visibility_id,
    )
    bindings = {
        "base_snapshot_id": job["base_snapshot_id"],
        "candidate_snapshot_id": snapshot_id,
        "job_input_revision_set_id": job["job_input_revision_set_id"],
        "candidate_evidence_revision_set_id": evidence_set_id,
        "dependency_manifest_id": dependency_id,
        "visibility_manifest_id": visibility_id,
    }
    report_root = paths["kb_root"] / "candidates" / candidate_id / "reports"
    payloads = {
        "lint": {
            "report_type": "lint",
            "status": "PASS",
            **bindings,
            "deterministic_status": "PASS",
            "findings": [],
        },
        "source-verification": {
            "report_type": "source_verification",
            **bindings,
            **source_report,
        },
        "ai-review": {
            "report_type": "ai_review",
            "status": "PARTIAL",
            "outcome": "PASS",
            "summary": "Independent test review passed.",
            "findings": [],
            **bindings,
        },
        "agent-runtime": {
            "report_type": "agent_runtime",
            "status": "UNKNOWN",
            "agent_load_state": "unknown",
            "summary": "Agent load state is not observable.",
            **bindings,
        },
    }
    report_records = []
    for name, payload in payloads.items():
        report_path = write_report(snapshot_service, report_root / f"{name}.json", payload)
        report_records.append({
            "report_id": payload["report_id"],
            "report_type": payload["report_type"],
            "status": payload["status"],
            "report_path": report_path,
            "agent_load_state": payload.get("agent_load_state"),
            **bindings,
        })
    candidate = jobs.commit_frozen_intent(intent["intent_id"], report_records)
    return {
        "candidate": candidate,
        "snapshot_id": snapshot_id,
        "visibility_mode": visibility_mode,
        "frozen": frozen,
    }


def test_candidate_evidence_finding_includes_the_citing_markdown_statement(tmp_path):
    store, kb, actor, _, _, snapshot_service, _ = _setup(
        tmp_path,
        raw_sources=[{
            "id": "source-a",
            "adapter": "filesystem",
            "location": "raw/source-a",
        }],
    )
    revision = "sha256:" + "a" * 64
    locator = "filesystem.line_range(README.md#L1-L1)"
    statement = "The startup manager initializes the service graph.[^startup]"
    footnote = (
        "[^startup]: source=source-a; revision=" + revision
        + "; locator=" + locator
    )
    created = _make_candidate(
        tmp_path, store, kb, actor, snapshot_service,
        key="evidence-statement",
        content_text=statement + "\n\n" + footnote,
        raw_evidence=True,
    )

    detail = PublicationService(store, tmp_path, kb).get_candidate(
        created["candidate"]["candidate_id"], actor,
    )
    finding = detail["reports"]["source_verification"]["findings"][0]
    assert finding["path"] == "index.md"
    assert finding["source_id"] == "source-a"
    assert finding["revision"] == revision
    assert finding["locator"] == locator
    assert finding["footnote_id"] == "startup"
    assert finding["statement_excerpt"] == statement


def _approve(service, candidate_id: str, actor: Principal, *, key: str = "approve-0001", extra=None):
    detail = service.get_candidate(candidate_id, actor)
    scope = (
        "source_intersection"
        if detail["visibility_manifest"]["visibility_mode"] == "source_intersection"
        else "kb_readers"
    )
    payload = {
        "contract_version": "1",
        "idempotency_key": key,
        "decision": "approve",
        "reason": "Reviewed Candidate reports and publication scope.",
        "target_visibility_scope": scope,
    }
    if extra:
        payload.update(extra)
    return service.submit_review_decision(
        candidate_id, actor, ReviewDecisionRequest.model_validate(payload),
    )


def test_publish_keeps_old_head_when_snapshot_index_preparation_fails(tmp_path, monkeypatch):
    store, kb, actor, _, _, snapshot_service, initial = _setup(tmp_path)
    created = _make_candidate(
        tmp_path, store, kb, actor, snapshot_service,
        key="index-failure", content_text="Candidate index failure.",
    )
    service = PublicationService(store, tmp_path, kb)
    approval = _approve(service, created["candidate"]["candidate_id"], actor)

    def fail_index(_snapshot_id):
        raise SnapshotError("search index preparation failed", "SEARCH_INDEX_UNAVAILABLE", 503)

    monkeypatch.setattr(service, "_prepare_snapshot_search_index", fail_index)
    with pytest.raises(SnapshotError, match="search index preparation failed"):
        service.publish(
            created["candidate"]["candidate_id"],
            actor,
            PublishRequest(
                contract_version="1",
                idempotency_key="publish-index-failure",
                approval_id=approval["approval_id"],
                expected_current_snapshot_id=initial["snapshot_id"],
                expected_current_release_sequence=1,
                reason="Do not publish before the Search index is ready",
            ),
        )

    head = snapshot_service.get_head("demo")
    assert head["current_snapshot_id"] == initial["snapshot_id"]
    assert head["current_visibility_manifest_id"] == initial["visibility_manifest_id"]
    assert head["release_sequence"] == 1


def test_review_publish_and_rollback_are_idempotent_and_release_sequence_is_monotonic(tmp_path):
    store, kb, actor, _, _, snapshot_service, initial = _setup(tmp_path)
    created = _make_candidate(
        tmp_path, store, kb, actor, snapshot_service,
        key="one", content_text="Published version two.",
    )
    service = PublicationService(store, tmp_path, kb)
    detail = service.get_candidate(created["candidate"]["candidate_id"], actor)
    assert detail["diff"]["summary"]["modified"] == 1
    assert "Published version two" in detail["diff"]["files"][0]["diff"]
    approval = _approve(service, created["candidate"]["candidate_id"], actor)
    with store._connection() as connection:
        decision = connection.execute(
            "SELECT report_summary_json,base_dependency_manifest_id,base_visibility_manifest_id FROM review_decisions WHERE approval_id=?",
            (approval["approval_id"],),
        ).fetchone()
    summary = json.loads(decision["report_summary_json"])
    assert summary["lint"]["status"] == "PASS"
    assert decision["base_dependency_manifest_id"] == detail["candidate"]["base_dependency_manifest_id"]
    assert decision["base_visibility_manifest_id"] == detail["candidate"]["base_visibility_manifest_id"]
    with pytest.raises(sqlite3.IntegrityError):
        with store._transaction() as connection:
            connection.execute(
                "UPDATE review_decisions SET reason='tampered' WHERE approval_id=?",
                (approval["approval_id"],),
            )

    published = service.publish(
        created["candidate"]["candidate_id"],
        actor,
        PublishRequest(
            contract_version="1",
            idempotency_key="publish-0001",
            approval_id=approval["approval_id"],
            expected_current_snapshot_id=initial["snapshot_id"],
            expected_current_release_sequence=1,
            reason="Publish approved Candidate",
        ),
    )
    assert published["created"] is True
    assert published["head"]["current_snapshot_id"] == created["snapshot_id"]
    assert published["head"]["release_sequence"] == 2
    assert created["candidate"]["status"] == "pending_review"
    assert snapshot_service.get_head("demo")["current_visibility_manifest_id"] == (
        created["candidate"]["visibility_manifest_id"]
    )
    with pytest.raises(sqlite3.IntegrityError):
        with store._transaction() as connection:
            connection.execute(
                "UPDATE release_events SET reason='tampered' WHERE release_id=?",
                (published["release"]["release_id"],),
            )

    repeated_publish = service.publish(
        created["candidate"]["candidate_id"],
        actor,
        PublishRequest(
            contract_version="1",
            idempotency_key="publish-0001",
            approval_id=approval["approval_id"],
            expected_current_snapshot_id=initial["snapshot_id"],
            expected_current_release_sequence=1,
            reason="Publish approved Candidate",
        ),
    )
    assert repeated_publish["created"] is False
    assert repeated_publish["release"]["release_id"] == published["release"]["release_id"]

    with store._connection() as connection:
        initial_release = connection.execute(
            """SELECT release_id FROM release_events
               WHERE knowledge_base_id='demo' AND sequence=1"""
        ).fetchone()["release_id"]
    rollback_request = RollbackRequest(
        contract_version="1",
        idempotency_key="rollback-0001",
        rollback_target_release_id=initial_release,
        expected_current_snapshot_id=created["snapshot_id"],
        expected_current_release_sequence=2,
        reason="Restore the initial published Wiki",
    )
    rolled_back = service.rollback(actor, rollback_request)
    assert rolled_back["created"] is True
    assert rolled_back["head"]["current_snapshot_id"] == initial["snapshot_id"]
    assert rolled_back["head"]["release_sequence"] == 3
    assert snapshot_service.get_head("demo")["current_visibility_manifest_id"] == (
        initial["visibility_manifest_id"]
    )

    repeated_rollback = service.rollback(actor, rollback_request)
    assert repeated_rollback["created"] is False
    assert repeated_rollback["release"]["release_id"] == rolled_back["release"]["release_id"]
    assert [item["sequence"] for item in service.list_releases()["releases"]] == [3, 2, 1]


def test_candidate_from_old_base_is_stale_after_another_candidate_publishes(tmp_path):
    store, kb, actor, _, _, snapshot_service, initial = _setup(tmp_path)
    first = _make_candidate(
        tmp_path, store, kb, actor, snapshot_service,
        key="first", content_text="Candidate A.",
    )
    second = _make_candidate(
        tmp_path, store, kb, actor, snapshot_service,
        key="second", content_text="Candidate B.",
    )
    service = PublicationService(store, tmp_path, kb)
    approval_a = _approve(service, first["candidate"]["candidate_id"], actor, key="approve-a")
    approval_b = _approve(service, second["candidate"]["candidate_id"], actor, key="approve-b")

    service.publish(
        first["candidate"]["candidate_id"],
        actor,
        PublishRequest(
            contract_version="1",
            idempotency_key="publish-a",
            approval_id=approval_a["approval_id"],
            expected_current_snapshot_id=initial["snapshot_id"],
            expected_current_release_sequence=1,
            reason="Publish A first",
        ),
    )
    with pytest.raises(RunStateConflict) as error:
        service.publish(
            second["candidate"]["candidate_id"],
            actor,
            PublishRequest(
                contract_version="1",
                idempotency_key="publish-b",
                approval_id=approval_b["approval_id"],
                expected_current_snapshot_id=initial["snapshot_id"],
                expected_current_release_sequence=1,
                reason="Attempt stale B",
            ),
        )
    assert error.value.code == "BASE_RELEASE_SEQUENCE_MISMATCH"
    with store._connection() as connection:
        status = connection.execute(
            "SELECT status FROM candidates WHERE candidate_id=?",
            (second["candidate"]["candidate_id"],),
        ).fetchone()["status"]
    assert status == "stale"


def test_noncritical_unavailable_evidence_requires_current_raw_grant_and_explicit_waiver(tmp_path):
    raw_sources = [{
        "id": "source-a",
        "adapter": "filesystem",
        "location": "raw/source-a",
    }]
    store, kb, actor, _, acl, snapshot_service, _ = _setup(
        tmp_path, raw_sources=raw_sources,
    )
    created = _make_candidate(
        tmp_path, store, kb, actor, snapshot_service,
        key="raw", content_text="Raw-derived Candidate content.",
        raw_evidence=True,
    )
    service = PublicationService(store, tmp_path, kb)
    detail = service.get_candidate(created["candidate"]["candidate_id"], actor)
    finding = detail["reports"]["source_verification"]["findings"][0]
    with pytest.raises(RunStateConflict) as blocked:
        _approve(
            service, created["candidate"]["candidate_id"], actor,
            key="approve-no-waiver",
            extra={
                "evidence_classifications": [{
                    "finding_id": finding["finding_id"],
                    "criticality": "non_critical",
                }],
            },
        )
    assert blocked.value.code == "REVIEW_BLOCKED"

    approved = _approve(
        service, created["candidate"]["candidate_id"], actor,
        key="approve-with-waiver",
        extra={
            "evidence_classifications": [{
                "finding_id": finding["finding_id"],
                "criticality": "non_critical",
            }],
            "waivers": [{
                "finding_id": finding["finding_id"],
                "reason": "The exact historical filesystem revision is unavailable; keep Raw-A scope.",
            }],
        },
    )
    assert approved["decision"] == "approve"
    with store._connection() as connection:
        decision = connection.execute(
            "SELECT waivers_json FROM review_decisions WHERE approval_id=?",
            (approved["approval_id"],),
        ).fetchone()
    waiver = json.loads(decision["waivers_json"])[0]
    assert waiver["failure_code"] == "REVISION_UNAVAILABLE"
    assert waiver["raw_grant_checked"] is True
    assert waiver["principal_id"] == actor.principal_id

    acl.revoke_raw_read(
        actor, actor.user_id, "demo", "source-a",
        "Verify revocation blocks later Candidate review access",
    )
    with pytest.raises(AuthorizationDenied):
        service.get_candidate(created["candidate"]["candidate_id"], actor)



def test_publisher_discovers_minimal_approved_candidate_without_review_or_raw_access(tmp_path, monkeypatch):
    raw_sources = [{
        "id": "source-a",
        "adapter": "filesystem",
        "location": "raw/source-a",
    }]
    store, kb, actor, _, acl, snapshot_service, _ = _setup(
        tmp_path, raw_sources=raw_sources,
    )
    created = _make_candidate(
        tmp_path, store, kb, actor, snapshot_service,
        key="publisher-discovery", content_text="Publisher-only Candidate.", raw_evidence=True,
    )

    auth = LocalAuthStore(store)
    reviewer_user = auth.create_user(
        "wiki.discovery-reviewer", "correct horse battery staple",
        actor_principal_id=actor.principal_id, reason="Publisher discovery test",
    )
    reviewer = Principal.from_user(reviewer_user)
    acl.grant_role(
        actor, reviewer_user["user_id"], "demo", "reviewer",
        "Publisher discovery test",
    )
    acl.grant_raw_read(
        actor, reviewer_user["user_id"], "demo", "source-a",
        "Reviewer needs the Candidate Raw Evidence scope",
    )

    publisher_user = auth.create_user(
        "wiki.discovery-publisher", "correct horse battery staple",
        actor_principal_id=actor.principal_id, reason="Publisher discovery test",
    )
    publisher = Principal.from_user(publisher_user)
    acl.grant_role(
        actor, publisher_user["user_id"], "demo", "publisher",
        "Publisher discovery test",
    )

    service = PublicationService(store, tmp_path, kb)
    detail = service.get_candidate(created["candidate"]["candidate_id"], reviewer)
    finding = detail["reports"]["source_verification"]["findings"][0]
    approval = _approve(
        service,
        created["candidate"]["candidate_id"],
        reviewer,
        key="publisher-discovery-approval",
        extra={
            "evidence_classifications": [{
                "finding_id": finding["finding_id"],
                "criticality": "non_critical",
            }],
            "waivers": [{
                "finding_id": finding["finding_id"],
                "reason": "The exact historical filesystem revision is unavailable; retain its Raw scope.",
            }],
        },
    )

    assert acl.has_kb_permission(publisher, "demo", "kb.publish")
    assert not acl.has_kb_permission(publisher, "demo", "kb.review")
    assert not acl.has_raw_read(publisher, "demo", "source-a")

    def fail_if_candidate_bundle_is_loaded(_candidate_id):
        pytest.fail("Publisher discovery must not load Candidate artifacts, Evidence, or Raw manifests.")

    monkeypatch.setattr(service, "_load_candidate_bundle", fail_if_candidate_bundle_is_loaded)
    summaries = service.list_publishable_candidates(publisher)
    assert len(summaries) == 1
    summary = summaries[0]
    assert set(summary) == {
        "candidate_id",
        "operation",
        "status",
        "base_snapshot_id",
        "base_release_sequence",
        "approval_id",
        "approved_at",
        "created_at",
    }
    assert summary["candidate_id"] == created["candidate"]["candidate_id"]
    assert summary["status"] == "approved"
    assert summary["approval_id"] == approval["approval_id"]
    with pytest.raises(AuthorizationDenied):
        service.get_candidate(summary["candidate_id"], publisher)

    monkeypatch.setattr(service, "_load_candidate_bundle", PublicationService._load_candidate_bundle.__get__(service))
    published = service.publish(
        summary["candidate_id"],
        publisher,
        PublishRequest(
            contract_version="1",
            idempotency_key="publisher-discovery-publish",
            approval_id=summary["approval_id"],
            expected_current_snapshot_id=summary["base_snapshot_id"],
            expected_current_release_sequence=summary["base_release_sequence"],
            reason="Publish the independently approved Candidate.",
        ),
    )
    assert published["head"]["release_sequence"] == 2
    assert service.list_publishable_candidates(publisher) == []


def test_review_and_publish_require_separate_explicit_roles(tmp_path, monkeypatch):
    store, kb, actor, _, _, snapshot_service, _ = _setup(tmp_path)
    created = _make_candidate(
        tmp_path, store, kb, actor, snapshot_service,
        key="roles", content_text="Role-gated Candidate.",
    )
    auth = LocalAuthStore(store)
    reviewer_user = auth.create_user(
        "wiki.reviewer", "correct horse battery staple",
        actor_principal_id=actor.principal_id, reason="Publication role test",
    )
    reviewer = Principal.from_user(reviewer_user)
    acl = AuthorizationStore(store)
    acl.grant_role(actor, reviewer_user["user_id"], "demo", "reviewer", "Publication role test")
    acl.grant_special_permission(
        actor, reviewer_user["user_id"], "demo", "kb.declassify", "Publication role test",
    )
    publisher_user = auth.create_user(
        "wiki.publisher", "correct horse battery staple",
        actor_principal_id=actor.principal_id, reason="Publication role test",
    )
    publisher = Principal.from_user(publisher_user)
    acl.grant_role(actor, publisher_user["user_id"], "demo", "publisher", "Publication role test")

    service = PublicationService(store, tmp_path, kb)
    approval = _approve(service, created["candidate"]["candidate_id"], reviewer)

    def fail_if_candidate_bundle_is_loaded(_candidate_id):
        pytest.fail("A Reviewer without kb.publish must be rejected before Candidate artifacts are loaded.")

    monkeypatch.setattr(service, "_load_candidate_bundle", fail_if_candidate_bundle_is_loaded)
    with pytest.raises(AuthorizationDenied):
        service.publish(
            created["candidate"]["candidate_id"],
            reviewer,
            PublishRequest(
                contract_version="1",
                idempotency_key="publish-role-denied",
                approval_id=approval["approval_id"],
                expected_current_snapshot_id=created["candidate"]["base_snapshot_id"],
                expected_current_release_sequence=1,
                reason="Reviewer cannot publish",
            ),
        )
    monkeypatch.setattr(
        service, "_load_candidate_bundle",
        PublicationService._load_candidate_bundle.__get__(service),
    )
    published = service.publish(
        created["candidate"]["candidate_id"],
        publisher,
        PublishRequest(
            contract_version="1",
            idempotency_key="publish-role-allowed",
            approval_id=approval["approval_id"],
            expected_current_snapshot_id=created["candidate"]["base_snapshot_id"],
            expected_current_release_sequence=1,
            reason="Publisher publishes approved Candidate",
        ),
    )
    assert published["head"]["release_sequence"] == 2


def test_base_raw_visibility_is_enforced_and_dependency_reduction_fails_closed(tmp_path, monkeypatch):
    raw_sources = [{
        "id": "source-a",
        "adapter": "filesystem",
        "location": "raw/source-a",
    }]
    store, kb, actor, _, acl, snapshot_service, _ = _setup(
        tmp_path,
        raw_sources=raw_sources,
        initial_raw_dependencies=True,
    )
    service = PublicationService(store, tmp_path, kb)
    reduced = _make_candidate(
        tmp_path, store, kb, actor, snapshot_service,
        key="reduce", content_text="Attempt to remove inherited Raw dependency.",
        raw_evidence=False,
    )
    with pytest.raises(SnapshotError) as blocked:
        service.get_candidate(reduced["candidate"]["candidate_id"], actor)
    assert blocked.value.code == "DEPENDENCY_REDUCTION_DENIED"

    preserved = _make_candidate(
        tmp_path, store, kb, actor, snapshot_service,
        key="preserve", content_text="Keep the inherited Raw dependency.",
        raw_evidence=True,
    )
    reviewer_user = LocalAuthStore(store).create_user(
        "wiki.no-raw-reviewer", "correct horse battery staple",
        actor_principal_id=actor.principal_id, reason="Base Raw visibility test",
    )
    reviewer = Principal.from_user(reviewer_user)
    acl.grant_role(
        actor, reviewer_user["user_id"], "demo", "reviewer",
        "Base Raw visibility test",
    )
    original_inventory = service.snapshot._inventory

    def fail_if_raw_inventory_is_read(*args, **kwargs):
        pytest.fail("Raw snapshot content was read before current raw.read authorization.")

    monkeypatch.setattr(service.snapshot, "_inventory", fail_if_raw_inventory_is_read)
    with pytest.raises(AuthorizationDenied):
        service.get_candidate(preserved["candidate"]["candidate_id"], reviewer)
    monkeypatch.setattr(service.snapshot, "_inventory", original_inventory)

    acl.grant_raw_read(
        actor, reviewer_user["user_id"], "demo", "source-a",
        "Grant exact Base and Candidate Raw visibility",
    )
    detail = service.get_candidate(preserved["candidate"]["candidate_id"], reviewer)
    assert detail["diff"]["summary"]["modified"] == 1


def test_kb_readers_head_rejects_publish_release_with_wrong_approval_binding(tmp_path):
    store, kb, actor, _, _, snapshot_service, initial = _setup(tmp_path)
    created = _make_candidate(
        tmp_path, store, kb, actor, snapshot_service,
        key="forged-visibility-approval", content_text="Approved public candidate.",
    )
    service = PublicationService(store, tmp_path, kb)
    approval = _approve(service, created["candidate"]["candidate_id"], actor, key="approve-forged-test")
    published = service.publish(
        created["candidate"]["candidate_id"],
        actor,
        PublishRequest(
            contract_version="1",
            idempotency_key="publish-forged-test",
            approval_id=approval["approval_id"],
            expected_current_snapshot_id=initial["snapshot_id"],
            expected_current_release_sequence=1,
            reason="Publish the correctly approved candidate",
        ),
    )
    assert snapshot_service.get_head("demo") is not None

    with store._transaction() as connection:
        connection.execute(
            """INSERT INTO release_events (
                release_id,knowledge_base_id,sequence,action,from_snapshot_id,to_snapshot_id,
                target_visibility_manifest_id,rollback_target_release_id,base_release_sequence,
                candidate_id,approval_id,idempotency_key,actor_principal_id,reason,created_at
            ) VALUES (?,?,3,'publish',?,?,?,NULL,2,?,'approval_missing','forged-release-key',?,?,?)""",
            (
                "release_forged_visibility_approval",
                "demo",
                initial["snapshot_id"],
                published["release"]["to_snapshot_id"],
                published["release"]["target_visibility_manifest_id"],
                created["candidate"]["candidate_id"],
                actor.principal_id,
                "Forged approval binding",
                published["release"]["created_at"],
            ),
        )
        connection.execute(
            """UPDATE knowledge_base_heads SET release_sequence=3,updated_by=?
               WHERE knowledge_base_id='demo'""",
            (actor.principal_id,),
        )

    with pytest.raises(SnapshotError) as error:
        snapshot_service.get_head("demo")

    assert error.value.code == "VISIBILITY_APPROVAL_INVALID"


def test_kb_readers_rollback_traces_the_target_publish_approval(tmp_path):
    store, kb, actor, _, _, snapshot_service, initial = _setup(tmp_path)
    service = PublicationService(store, tmp_path, kb)
    first = _make_candidate(
        tmp_path, store, kb, actor, snapshot_service,
        key="rollback-approved-first", content_text="First approved public version.",
    )
    first_approval = _approve(
        service, first["candidate"]["candidate_id"], actor, key="approve-first-public",
    )
    first_release = service.publish(
        first["candidate"]["candidate_id"],
        actor,
        PublishRequest(
            contract_version="1",
            idempotency_key="publish-first-public",
            approval_id=first_approval["approval_id"],
            expected_current_snapshot_id=initial["snapshot_id"],
            expected_current_release_sequence=1,
            reason="Publish first public version",
        ),
    )["release"]

    second = _make_candidate(
        tmp_path, store, kb, actor, snapshot_service,
        key="rollback-approved-second", content_text="Second approved public version.",
    )
    second_approval = _approve(
        service, second["candidate"]["candidate_id"], actor, key="approve-second-public",
    )
    service.publish(
        second["candidate"]["candidate_id"],
        actor,
        PublishRequest(
            contract_version="1",
            idempotency_key="publish-second-public",
            approval_id=second_approval["approval_id"],
            expected_current_snapshot_id=first["snapshot_id"],
            expected_current_release_sequence=2,
            reason="Publish second public version",
        ),
    )

    rolled_back = service.rollback(
        actor,
        RollbackRequest(
            contract_version="1",
            idempotency_key="rollback-to-first-public",
            rollback_target_release_id=first_release["release_id"],
            expected_current_snapshot_id=second["snapshot_id"],
            expected_current_release_sequence=3,
            reason="Restore the first approved public version",
        ),
    )

    assert rolled_back["head"]["release_sequence"] == 4
    assert snapshot_service.get_head("demo")["current_visibility_manifest_id"] == (
        first["candidate"]["visibility_manifest_id"]
    )
