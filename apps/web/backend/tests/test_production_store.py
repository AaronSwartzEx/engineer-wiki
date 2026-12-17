from datetime import datetime, timedelta, timezone
import sqlite3

import pytest

from engineer_wiki_web.local_auth import LocalAuthStore
from engineer_wiki_web.production_models import ProductionJobCreateRequest
from engineer_wiki_web.production_store import ProductionJobStore
from engineer_wiki_web.run_store import (
    IdempotencyConflict,
    RunNotFound,
    RunStateConflict,
    RunStore,
)


def _store(tmp_path, *, stop_verifier=lambda job_id, attempt_id: True):
    run_store = RunStore(tmp_path / "runs.sqlite3")
    with run_store._connection() as connection:
        connection.execute(
            """INSERT INTO snapshots
               (knowledge_base_id,snapshot_id,snapshot_scheme,manifest_path,file_count,
                total_bytes,created_by,created_at,source_path)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            ("demo", "a" * 64, "wiki-inventory-v1", "runtime/artifacts/demo/manifest.json",
             0, 0, "principal_test", "2026-12-14T00:00:00Z", "knowledge/wiki"),
        )
        connection.execute(
            """INSERT INTO snapshot_dependency_manifests
               (dependency_manifest_id,knowledge_base_id,snapshot_id,manifest_path,
                classification_status,created_by,created_at)
               VALUES (?,?,?,?,?,?,?)""",
            ("c" * 64, "demo", "a" * 64, "runtime/artifacts/demo/dependency.json",
             "complete", "principal_test", "2026-12-14T00:00:00Z"),
        )
        connection.execute(
            """INSERT INTO snapshot_visibility_manifests
               (visibility_manifest_id,knowledge_base_id,snapshot_id,dependency_manifest_id,
                manifest_path,visibility_mode,classification_status,target_scope,policy_version,
                created_by,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            ("b" * 64, "demo", "a" * 64, "c" * 64, "runtime/artifacts/demo/visibility.json",
             "kb_readers", "complete", "all_kb_readers", "visibility-v1",
             "principal_test", "2026-12-14T00:00:00Z"),
        )
        connection.execute(
            """INSERT INTO knowledge_base_heads
               (knowledge_base_id,current_snapshot_id,current_visibility_manifest_id,
                release_sequence,status,updated_at,updated_by)
               VALUES (?,?,?,?,?,?,?)""",
            ("demo", "a" * 64, "b" * 64, 10, "published",
             "2026-12-14T00:00:00Z", "principal_test"),
        )
    return run_store, ProductionJobStore(run_store, stop_verifier=stop_verifier)


def _request(key="job-001", goal="更新启动流程", operation="update"):
    return ProductionJobCreateRequest.model_validate({
        "contract_version": "1",
        "idempotency_key": key,
        "knowledge_base_id": "demo",
        "operation": operation,
        "request": {"goal": goal, "selected_paths": ["processes/startup.md"]},
    })


def _create(jobs, key="job-001", goal="更新启动流程", owner="legacy"):
    return jobs.create_job(
        _request(key, goal),
        owner_id=owner,
        raw_source_ids=["source-a", "source-b"],
        job_input_revision_set_id="c" * 64,
        skill_fingerprint="d" * 64,
    )


def _lease(job, worker="worker-1"):
    attempt = job["active_attempt"]
    return {
        "job_id": job["job_id"],
        "attempt_id": attempt["attempt_id"],
        "worker_id": worker,
        "attempt_generation": attempt["attempt_generation"],
        "lease_generation": attempt["lease_generation"],
    }


def _reports(job, intent, *, source_status="BLOCKED", candidate_snapshot=None):
    candidate_snapshot = candidate_snapshot or intent["snapshot_id"]
    bindings = {
        "base_snapshot_id": job["base_snapshot_id"],
        "candidate_snapshot_id": candidate_snapshot,
        "job_input_revision_set_id": job["job_input_revision_set_id"],
        "candidate_evidence_revision_set_id": intent["candidate_evidence_revision_set_id"],
        "dependency_manifest_id": intent["dependency_manifest_id"],
        "visibility_manifest_id": intent["visibility_manifest_id"],
    }
    return [
        {
            "report_type": "lint",
            "status": "PASS",
            "report_path": "reports/candidate/lint.json",
            **bindings,
        },
        {
            "report_type": "source_verification",
            "status": source_status,
            "report_path": "reports/candidate/source-verification.json",
            **bindings,
        },
        {
            "report_type": "ai_review",
            "status": "PARTIAL",
            "report_path": "reports/candidate/ai-review.json",
            **bindings,
        },
        {
            "report_type": "agent_runtime",
            "status": "UNKNOWN",
            "agent_load_state": "unknown",
            "report_path": "reports/candidate/agent-runtime.json",
            **bindings,
        },
    ]


def _freeze(jobs, job):
    lease = _lease(job)
    jobs.mark_running(**lease)
    jobs.set_phase(**lease, phase="validating", message="开始验证候选内容。")
    intent = jobs.begin_freeze(**lease)
    frozen = jobs.mark_frozen(
        intent["intent_id"],
        job["job_id"],
        lease["attempt_id"],
        lease["worker_id"],
        attempt_generation=lease["attempt_generation"],
        lease_generation=lease["lease_generation"],
        snapshot_id="e" * 64,
        candidate_evidence_revision_set_id="f" * 64,
        dependency_manifest_id="1" * 64,
        visibility_manifest_id="2" * 64,
    )
    return lease, intent, frozen


def test_schema_v6_upgrade_adds_job_tables_without_rewriting_chat_data(tmp_path):
    database = tmp_path / "runs.sqlite3"
    store = RunStore(database)
    chat = store.create_chat("demo", "a" * 64)

    with sqlite3.connect(database) as connection:
        for table in (
            "review_decisions", "review_rounds",
            "principal_permissions", "raw_source_grants", "principal_kb_roles", "audit_events",
            "auth_sessions", "auth_login_attempts", "auth_login_rate_limits", "users",
            "validation_reports", "candidates", "freeze_intents",
            "job_events", "attempt_processes", "production_retry_requests",
            "job_attempts", "production_jobs",
            "initial_import_requests", "release_events", "knowledge_base_heads",
            "snapshot_visibility_manifests", "snapshot_dependency_manifests", "snapshots",
        ):
            connection.execute(f"DROP TABLE {table}")
        connection.execute("PRAGMA user_version=6")

    upgraded = RunStore(database)

    assert upgraded.get_chat(chat["chat_id"])["snapshot_id"] == "a" * 64
    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 15
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert {
            "production_jobs", "job_attempts", "job_events", "attempt_processes",
            "production_retry_requests", "freeze_intents", "candidates", "validation_reports",
            "snapshots", "snapshot_dependency_manifests",
            "snapshot_visibility_manifests", "knowledge_base_heads",
            "release_events", "initial_import_requests", "review_rounds", "review_decisions",
        } <= tables


def test_schema_v13_migration_adds_process_supervisor_tables(tmp_path):
    database = tmp_path / "runs.sqlite3"
    RunStore(database)
    with sqlite3.connect(database) as connection:
        connection.execute("DROP TABLE auth_login_rate_limits")
        connection.execute("DROP TABLE production_retry_requests")
        connection.execute("DROP TABLE attempt_processes")
        connection.execute("PRAGMA user_version=13")

    RunStore(database)
    with sqlite3.connect(database) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 15
        tables = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            )
        }
        assert {"attempt_processes", "production_retry_requests"} <= tables
        indexes = {
            row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='index'"
            )
        }
        assert "idx_attempt_processes_one_active_reconciler" in indexes
        assert not connection.execute("PRAGMA foreign_key_check").fetchall()


def test_job_creation_fails_closed_until_published_head_exists(tmp_path):
    run_store = RunStore(tmp_path / "runs.sqlite3")
    jobs = ProductionJobStore(run_store)

    with pytest.raises(RunStateConflict) as error:
        jobs.create_job(
            _request(),
            owner_id="legacy",
            raw_source_ids=["source-a"],
            job_input_revision_set_id="c" * 64,
            skill_fingerprint="d" * 64,
        )

    assert error.value.code == "KB_NOT_IMPORTED"


def test_job_pins_head_and_idempotency_is_owner_scoped(tmp_path):
    run_store, jobs = _store(tmp_path)
    first, created = _create(jobs)
    assert created is True
    assert first["status"] == "queued"
    assert first["base_snapshot_id"] == "a" * 64
    assert first["base_release_sequence"] == 10
    assert first["raw_source_ids"] == ["source-a", "source-b"]
    assert first["active_attempt"]["attempt_no"] == 1
    assert first["active_attempt"]["workspace_relpath"].endswith("/attempts/1/workspace")

    with sqlite3.connect(run_store.database_path) as connection:
        connection.execute(
            "UPDATE knowledge_base_heads SET current_snapshot_id=?,release_sequence=? WHERE knowledge_base_id=?",
            ("e" * 64, 11, "demo"),
        )

    repeated, repeated_created = _create(jobs)
    assert repeated_created is False
    assert repeated["job_id"] == first["job_id"]
    assert repeated["base_snapshot_id"] == "a" * 64
    assert repeated["base_release_sequence"] == 10

    next_job, next_created = _create(jobs, key="job-002")
    assert next_created is True
    assert next_job["base_snapshot_id"] == "e" * 64
    assert next_job["base_release_sequence"] == 11

    with pytest.raises(IdempotencyConflict):
        _create(jobs, goal="不同的更新目标")

    with pytest.raises(RunNotFound):
        jobs.get_job(first["job_id"], owner_id="another-owner")


def test_claim_lease_expiry_and_retry_use_fencing_generations(tmp_path):
    stop_state = {"confirmed": False}
    _, jobs = _store(
        tmp_path,
        stop_verifier=lambda job_id, attempt_id: stop_state["confirmed"],
    )
    queued, _ = _create(jobs)
    claimed = jobs.claim_next_job("worker-1", lease_seconds=5)
    lease = _lease(claimed)
    assert claimed["status"] == "claimed"
    assert lease["lease_generation"] == 1

    running = jobs.mark_running(**lease)
    assert running["status"] == "running"

    future = datetime.now(timezone.utc) + timedelta(seconds=10)
    assert jobs.interrupt_expired_leases(now=future) == 1
    interrupted = jobs.get_job(queued["job_id"], owner_id="legacy")
    assert interrupted["status"] == "interrupted"
    assert interrupted["active_attempt"]["status"] == "interrupted"

    with pytest.raises(RunStateConflict) as error:
        jobs.heartbeat(**lease)
    assert error.value.code == "JOB_LEASE_LOST"

    with pytest.raises(RunStateConflict) as error:
        jobs.retry_job(queued["job_id"], owner_id="legacy")
    assert error.value.code == "AGENT_STOP_NOT_CONFIRMED"

    stop_state["confirmed"] = True
    retried = jobs.retry_job(queued["job_id"], owner_id="legacy")
    assert retried["status"] == "queued"
    assert retried["attempt_generation"] == 2
    assert retried["active_attempt"]["attempt_no"] == 2
    assert retried["active_attempt"]["status"] == "queued"

    second_claim = jobs.claim_next_job("worker-2")
    second_lease = _lease(second_claim, "worker-2")
    assert second_lease["attempt_generation"] == 2
    assert second_lease["lease_generation"] == 3

    with pytest.raises(RunStateConflict) as error:
        jobs.append_progress(**lease, message="旧 Worker 迟到写入")
    assert error.value.code == "JOB_LEASE_LOST"


def test_retry_fails_closed_without_process_supervisor(tmp_path):
    _, jobs = _store(tmp_path, stop_verifier=None)
    job, _ = _create(jobs)
    jobs.claim_next_job("worker-1", lease_seconds=5)
    jobs.interrupt_expired_leases(now=datetime.now(timezone.utc) + timedelta(seconds=10))

    with pytest.raises(RunStateConflict) as error:
        jobs.retry_job(job["job_id"], owner_id="legacy")
    assert error.value.code == "AGENT_STOP_NOT_CONFIRMED"


def test_retry_request_is_idempotent_and_creates_only_one_new_attempt(tmp_path):
    run_store, _ = _store(tmp_path)
    jobs = ProductionJobStore(run_store, stop_verifier=lambda job_id, attempt_id: True)
    job, _ = _create(jobs)
    claimed = jobs.claim_next_job("worker-retry-idempotent", lease_seconds=5)
    lease = _lease(claimed, "worker-retry-idempotent")
    jobs.mark_running(**lease)
    jobs.interrupt_expired_leases(
        now=datetime.now(timezone.utc) + timedelta(seconds=10),
    )

    first = jobs.retry_job(
        job["job_id"],
        owner_id="legacy",
        idempotency_key="retry-key-001",
    )
    repeated = jobs.retry_job(
        job["job_id"],
        owner_id="legacy",
        idempotency_key="retry-key-001",
    )

    assert first["status"] == "queued"
    assert first["active_attempt"]["attempt_no"] == 2
    assert repeated["active_attempt"]["attempt_id"] == first["active_attempt"]["attempt_id"]
    with run_store._connection() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM job_attempts WHERE job_id=?",
            (job["job_id"],),
        ).fetchone()[0] == 2
        assert connection.execute(
            "SELECT COUNT(*) FROM production_retry_requests WHERE job_id=?",
            (job["job_id"],),
        ).fetchone()[0] == 1
        assert connection.execute(
            "SELECT COUNT(*) FROM job_events WHERE job_id=? AND event_type='job.retried'",
            (job["job_id"],),
        ).fetchone()[0] == 1


def test_attempt_process_registration_is_lease_fenced_and_not_public(tmp_path):
    run_store, jobs = _store(tmp_path)
    job, _ = _create(jobs)
    claimed = jobs.claim_next_job("worker-process-registry")
    lease = _lease(claimed, "worker-process-registry")
    process_id = jobs.register_attempt_process(
        **lease,
        process_kind="worker",
        pid=12345,
        process_group_id=12345,
        process_start_time=123.5,
    )
    assert process_id.startswith("process_")
    current = jobs.list_attempt_processes(job["job_id"], lease["attempt_id"])
    assert len(current) == 1
    assert current[0]["pid"] == 12345
    assert "processes" not in jobs.get_job(job["job_id"], owner_id="legacy")["active_attempt"]

    jobs.interrupt_expired_leases(
        now=datetime.now(timezone.utc) + timedelta(seconds=130),
    )
    with pytest.raises(RunStateConflict) as error:
        jobs.register_attempt_process(
            **lease,
            process_kind="agent",
            pid=12346,
            process_group_id=12346,
            process_start_time=124.5,
        )
    assert error.value.code == "JOB_LEASE_LOST"


def test_production_worker_never_claims_import_jobs(tmp_path):
    _, jobs = _store(tmp_path)
    job, _ = _create(jobs)
    with sqlite3.connect(jobs.run_store.database_path) as connection:
        connection.execute(
            "UPDATE production_jobs SET operation='import' WHERE job_id=?",
            (job["job_id"],),
        )

    assert jobs.claim_next_job("worker-1") is None


def test_queued_cancel_is_idempotent_and_never_claimed(tmp_path):
    _, jobs = _store(tmp_path)
    job, _ = _create(jobs)

    cancelled = jobs.request_cancel(job["job_id"], owner_id="legacy")
    repeated = jobs.request_cancel(job["job_id"], owner_id="legacy")

    assert cancelled["status"] == "cancelled"
    assert repeated["status"] == "cancelled"
    assert jobs.claim_next_job("worker-1") is None


def test_running_cancel_requires_worker_acknowledgement(tmp_path):
    _, jobs = _store(tmp_path)
    job, _ = _create(jobs)
    claimed = jobs.claim_next_job("worker-1")
    lease = _lease(claimed)
    jobs.mark_running(**lease)

    requested = jobs.request_cancel(job["job_id"], owner_id="legacy")
    assert requested["status"] == "cancel_requested"

    cancelled = jobs.acknowledge_cancel(**lease)
    assert cancelled["status"] == "cancelled"
    assert cancelled["active_attempt"]["status"] == "cancelled"


def test_cancelled_after_expiry_requires_supervisor_stop_confirmation(tmp_path):
    stop_state = {"confirmed": False}
    _, jobs = _store(
        tmp_path,
        stop_verifier=lambda job_id, attempt_id: stop_state["confirmed"],
    )
    job, _ = _create(jobs)
    claimed = jobs.claim_next_job("worker-1", lease_seconds=5)
    lease = _lease(claimed)
    jobs.mark_running(**lease)
    jobs.request_cancel(job["job_id"], owner_id="legacy")
    jobs.interrupt_expired_leases(now=datetime.now(timezone.utc) + timedelta(seconds=10))

    with pytest.raises(RunStateConflict):
        jobs.finalize_cancel_after_stop(job["job_id"], owner_id="legacy")

    stop_state["confirmed"] = True
    cancelled = jobs.finalize_cancel_after_stop(job["job_id"], owner_id="legacy")
    assert cancelled["status"] == "cancelled"


def test_frozen_candidate_is_delivered_once_even_when_source_verification_is_blocked(tmp_path):
    _, jobs = _store(tmp_path)
    job, _ = _create(jobs)
    claimed = jobs.claim_next_job("worker-1")
    lease, intent, frozen = _freeze(jobs, claimed)

    assert frozen["state"] == "FROZEN"
    jobs.interrupt_expired_leases(now=datetime.now(timezone.utc) + timedelta(minutes=5))

    with pytest.raises(RunStateConflict) as error:
        jobs.retry_job(job["job_id"], owner_id="legacy")
    assert error.value.code == "FROZEN_INTENT_PENDING"

    candidate = jobs.commit_frozen_intent(
        intent["intent_id"], _reports(claimed, frozen, source_status="BLOCKED")
    )
    assert candidate["status"] == "pending_review"
    assert candidate["job_id"] == job["job_id"]

    repeated = jobs.commit_frozen_intent(
        intent["intent_id"], _reports(claimed, frozen, source_status="BLOCKED")
    )
    assert repeated["candidate_id"] == candidate["candidate_id"]

    delivered = jobs.get_job(job["job_id"], owner_id="legacy")
    assert delivered["status"] == "delivered"
    assert delivered["active_attempt"]["status"] == "succeeded"

    detail = jobs.get_candidate(candidate["candidate_id"], owner_id="legacy")
    assert len(detail["reports"]) == 4
    source_report = next(
        item for item in detail["reports"] if item["report_type"] == "source_verification"
    )
    runtime_report = next(
        item for item in detail["reports"] if item["report_type"] == "agent_runtime"
    )
    assert source_report["status"] == "BLOCKED"
    assert runtime_report["status"] == "UNKNOWN"
    assert runtime_report["agent_load_state"] == "unknown"
    with sqlite3.connect(jobs.run_store.database_path) as connection:
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "UPDATE validation_reports SET status='PASS' WHERE candidate_id=?",
                (candidate["candidate_id"],),
            )


def test_report_binding_mismatch_keeps_frozen_intent_uncommitted(tmp_path):
    _, jobs = _store(tmp_path)
    job, _ = _create(jobs)
    claimed = jobs.claim_next_job("worker-1")
    _, intent, frozen = _freeze(jobs, claimed)
    reports = _reports(claimed, frozen, candidate_snapshot="9" * 64)

    with pytest.raises(RunStateConflict) as error:
        jobs.commit_frozen_intent(intent["intent_id"], reports)
    assert error.value.code == "REPORT_BINDING_MISMATCH"

    current = jobs.get_job(job["job_id"], owner_id="legacy")
    assert current["status"] == "freezing"
    with sqlite3.connect(jobs.run_store.database_path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM candidates").fetchone()[0] == 0
        assert connection.execute(
            "SELECT state FROM freeze_intents WHERE intent_id=?",
            (intent["intent_id"],),
        ).fetchone()[0] == "FROZEN"


def test_retry_supersedes_preparing_intent_and_old_attempt_cannot_freeze(tmp_path):
    _, jobs = _store(tmp_path)
    job, _ = _create(jobs)
    claimed = jobs.claim_next_job("worker-1", lease_seconds=5)
    lease = _lease(claimed)
    jobs.mark_running(**lease)
    jobs.set_phase(**lease, phase="validating", message="验证完成。")
    intent = jobs.begin_freeze(**lease)
    jobs.interrupt_expired_leases(now=datetime.now(timezone.utc) + timedelta(seconds=10))

    retried = jobs.retry_job(job["job_id"], owner_id="legacy")
    assert retried["active_attempt"]["attempt_no"] == 2

    with pytest.raises(RunStateConflict) as error:
        jobs.mark_frozen(
            intent["intent_id"],
            job["job_id"],
            lease["attempt_id"],
            lease["worker_id"],
            attempt_generation=lease["attempt_generation"],
            lease_generation=lease["lease_generation"],
            snapshot_id="e" * 64,
            candidate_evidence_revision_set_id="f" * 64,
            dependency_manifest_id="1" * 64,
            visibility_manifest_id="2" * 64,
        )
    assert error.value.code == "JOB_LEASE_LOST"

    with sqlite3.connect(jobs.run_store.database_path) as connection:
        assert connection.execute(
            "SELECT state FROM freeze_intents WHERE intent_id=?",
            (intent["intent_id"],),
        ).fetchone()[0] == "SUPERSEDED"


def test_selected_paths_reject_traversal_and_duplicates():
    for invalid_path in ("../outside.md", ".", "C:/outside.md", "/etc/passwd"):
        with pytest.raises(ValueError):
            ProductionJobCreateRequest.model_validate({
                "contract_version": "1",
                "idempotency_key": "bad-path",
                "knowledge_base_id": "demo",
                "operation": "update",
                "request": {"goal": "bad", "selected_paths": [invalid_path]},
            })
    with pytest.raises(ValueError):
        ProductionJobCreateRequest.model_validate({
            "contract_version": "1",
            "idempotency_key": "duplicate-path",
            "knowledge_base_id": "demo",
            "operation": "update",
            "request": {"goal": "bad", "selected_paths": ["a.md", "a.md"]},
        })


def test_job_creation_rejects_head_changed_after_input_preflight(tmp_path):
    _, jobs = _store(tmp_path)

    with pytest.raises(RunStateConflict) as error:
        jobs.create_job(
            _request(),
            owner_id="legacy",
            raw_source_ids=["source-a"],
            job_input_revision_set_id="c" * 64,
            skill_fingerprint="d" * 64,
            expected_base_snapshot_id="a" * 64,
            expected_base_release_sequence=9,
        )

    assert error.value.code == "HEAD_CHANGED"


def test_job_creation_requires_expected_head_fields_as_a_pair(tmp_path):
    _, jobs = _store(tmp_path)

    with pytest.raises(ValueError, match="必须同时提供"):
        jobs.create_job(
            _request(),
            owner_id="legacy",
            raw_source_ids=["source-a"],
            job_input_revision_set_id="c" * 64,
            skill_fingerprint="d" * 64,
            expected_base_snapshot_id="a" * 64,
        )


def test_production_worker_heartbeat_registration_and_withdrawal(tmp_path):
    _, jobs = _store(tmp_path)

    assert jobs.worker_available() is False
    jobs.announce_worker("production-test", ttl_seconds=5)
    assert jobs.worker_available() is True
    assert jobs.worker_available("production-test") is True

    jobs.withdraw_worker("production-test")
    assert jobs.worker_available("production-test") is False


def test_claimed_job_includes_trusted_owner_context_for_worker(tmp_path):
    run_store, jobs = _store(tmp_path)
    user = LocalAuthStore(run_store).create_initial_admin(
        "wiki.worker", "correct horse battery staple"
    )
    owner_id = "principal_" + user["user_id"].removeprefix("user_")
    _create(jobs, owner=owner_id)
    claimed = jobs.claim_next_job("production-test")

    assert claimed is not None
    assert claimed["owner_id"] == owner_id
    assert claimed["active_attempt"]["worker_id"] == "production-test"


def test_worker_can_fail_job_before_a_frozen_intent_is_committed(tmp_path):
    _, jobs = _store(tmp_path)
    _create(jobs)
    claimed = jobs.claim_next_job("worker-1")
    lease = _lease(claimed)
    jobs.mark_running(**lease)
    jobs.set_phase(**lease, phase="validating", message="准备冻结")
    jobs.begin_freeze(**lease)

    failed = jobs.fail_job(**lease, message="候选冻结失败")

    assert failed["status"] == "failed"
    with jobs.run_store._connection() as connection:
        state = connection.execute(
            "SELECT state FROM freeze_intents WHERE job_id=?",
            (claimed["job_id"],),
        ).fetchone()["state"]
    assert state == "ABORTED"
