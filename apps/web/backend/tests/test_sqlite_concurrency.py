from __future__ import annotations

import multiprocessing
import sqlite3
import time
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from engineer_wiki_web import production_store, run_store
from engineer_wiki_web import database_maintenance
from engineer_wiki_web.database_maintenance import backup_database, database_status, set_journal_mode
from engineer_wiki_web.local_auth import LocalAuthStore
from engineer_wiki_web.production_store import ProductionJobStore
from engineer_wiki_web.run_store import RunStore, RunStoreError, wal_runtime_supported
from test_production_store import _create as create_job, _store as seed_production_store
from test_run_store import _deepquery_request, _request as run_request


@pytest.fixture(params=["delete", "wal"])
def journal_mode(request):
    if request.param == "wal" and not wal_runtime_supported():
        pytest.skip("SQLite runtime lacks verified WAL-reset fix")
    return request.param


@pytest.mark.parametrize("version,supported", [
    ((3, 40, 1), False), ((3, 44, 5), False), ((3, 44, 6), True),
    ((3, 50, 6), False), ((3, 50, 7), True), ((3, 51, 2), False),
    ((3, 51, 3), True), ((3, 55, 0), True),
])
def test_wal_runtime_version_guard(version, supported):
    assert wal_runtime_supported(version) is supported


def test_unverified_runtime_rejects_new_wal_mode(tmp_path, monkeypatch):
    store = RunStore(tmp_path / "runs.sqlite3")
    monkeypatch.setattr(sqlite3, "sqlite_version_info", (3, 51, 2))
    with pytest.raises(RunStoreError, match="WAL-reset"):
        set_journal_mode(store.database_path, "wal")
    assert database_status(store.database_path)["journal_mode"] == "delete"


def test_existing_wal_database_rejected_before_connection_on_unverified_runtime(tmp_path, monkeypatch):
    if not wal_runtime_supported():
        pytest.skip("Need patched runtime to prepare WAL fixture")
    store = RunStore(tmp_path / "runs.sqlite3")
    set_journal_mode(store.database_path, "wal")
    monkeypatch.setattr(sqlite3, "sqlite_version_info", (3, 51, 2))

    def unexpected_connect(*args, **kwargs):
        pytest.fail("Must reject unsupported WAL runtime before opening the database")

    monkeypatch.setattr(sqlite3, "connect", unexpected_connect)
    with pytest.raises(RunStoreError, match="WAL-reset"):
        RunStore(store.database_path)
    with pytest.raises(RunStoreError, match="WAL-reset"):
        database_status(store.database_path)


def test_database_backup_is_standalone_verified_and_never_overwrites(tmp_path, journal_mode):
    store = RunStore(tmp_path / "runs.sqlite3")
    assert database_status(store.database_path)["journal_mode"] == "delete"
    set_journal_mode(store.database_path, journal_mode)
    # Hold a connection open so WAL-mode committed changes remain in the WAL.
    with closing(sqlite3.connect(store.database_path)) as keeper:
        if journal_mode == "wal":
            keeper.execute("BEGIN")
            keeper.execute("SELECT COUNT(*) FROM chat_sessions").fetchone()
        chat = store.create_chat("demo", "a" * 64)
        if journal_mode == "wal":
            wal = Path(str(store.database_path) + "-wal")
            assert wal.stat().st_size > 32
        destination = tmp_path / "backup.sqlite3"
        assert backup_database(store.database_path, destination)["integrity"] == "ok"
        before = destination.read_bytes()
        with pytest.raises(FileExistsError):
            backup_database(store.database_path, destination)
        assert destination.read_bytes() == before
    assert database_status(destination)["journal_mode"] == "delete"
    restored = RunStore(destination)
    assert restored.get_chat(chat["chat_id"])["snapshot_id"] == "a" * 64
    assert database_status(destination)["schema_version"] == 15
    assert set_journal_mode(store.database_path, "delete") == "delete"
    assert store.get_chat(chat["chat_id"])


def test_maintenance_cli_requires_offline_and_local_confirmation(tmp_path, capsys):
    store = RunStore.for_workspace(tmp_path)
    args = ["--workspace-root", str(tmp_path)]
    with pytest.raises(SystemExit) as missing_offline:
        database_maintenance.main(args + ["journal-mode", "delete"])
    assert missing_offline.value.code == 2
    with pytest.raises(SystemExit) as missing_local:
        database_maintenance.main(args + ["journal-mode", "wal", "--offline-confirmed"])
    assert missing_local.value.code == 2
    assert database_maintenance.main(args + ["status"]) == 0
    assert '"schema_version": 15' in capsys.readouterr().out
    output = tmp_path / "backup.sqlite3"
    with pytest.raises(SystemExit):
        database_maintenance.main(args + ["backup", str(output)])
    assert not output.exists()
    assert database_maintenance.main(args + ["backup", str(output), "--offline-confirmed"]) == 0
    assert database_status(output)["schema_version"] == 15
    assert database_status(store.database_path)["journal_mode"] == "delete"


def test_maintenance_does_not_create_missing_database(tmp_path):
    absent = tmp_path / "missing.sqlite3"
    with pytest.raises(RunStoreError, match="数据库不存在"):
        database_status(absent)
    with pytest.raises(RunStoreError, match="数据库不存在"):
        backup_database(absent, tmp_path / "backup.sqlite3")
    assert not absent.exists()
    assert not (tmp_path / "backup.sqlite3").exists()


def test_v14_upgrade_and_backup_across_journal_modes(tmp_path, journal_mode):
    store = RunStore(tmp_path / "runs.sqlite3")
    auth = LocalAuthStore(store)
    auth.create_initial_admin("wiki.admin", "correct horse battery staple")
    token = auth.authenticate("wiki.admin", "correct horse battery staple", "local").session_token
    chat = store.create_chat("demo", "a" * 64)
    set_journal_mode(store.database_path, journal_mode)
    with store._transaction() as connection:
        connection.execute("DROP TABLE auth_login_rate_limits")
        connection.execute("DROP INDEX idx_auth_login_attempts_updated_at")
        connection.execute("PRAGMA user_version=14")
    backup = tmp_path / "v14-backup.sqlite3"
    assert backup_database(store.database_path, backup)["schema_version"] == 14
    upgraded = RunStore(store.database_path)
    assert database_status(upgraded.database_path)["journal_mode"] == journal_mode
    assert database_status(upgraded.database_path)["schema_version"] == 15
    assert upgraded.get_chat(chat["chat_id"])
    assert LocalAuthStore(upgraded).get_session(token)
    restored = RunStore(backup)
    assert restored.get_chat(chat["chat_id"])
    assert LocalAuthStore(restored).get_session(token)


def test_read_snapshot_refuses_writes_and_preserves_journal_mode(tmp_path, journal_mode):
    store = RunStore(tmp_path / "runs.sqlite3")
    set_journal_mode(store.database_path, journal_mode)
    reopened = RunStore(store.database_path)
    with reopened._read_transaction() as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == journal_mode
        assert connection.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        assert connection.execute("PRAGMA synchronous").fetchone()[0] == 2
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            connection.execute("DELETE FROM chat_sessions")
    assert database_status(store.database_path)["journal_mode"] == journal_mode


def test_wal_job_view_keeps_single_snapshot_when_writer_commits_between_queries(tmp_path, monkeypatch):
    if not wal_runtime_supported():
        pytest.skip("SQLite runtime lacks verified WAL-reset fix")
    store, jobs = seed_production_store(tmp_path)
    job, _ = create_job(jobs)
    set_journal_mode(store.database_path, "wal")
    other = ProductionJobStore(RunStore(store.database_path))
    original = jobs._job_with_attempt

    def concurrent_claim(connection, row):
        assert row["status"] == "queued"
        assert other.claim_next_job("worker-1")["job_id"] == job["job_id"]
        return original(connection, row)

    monkeypatch.setattr(jobs, "_job_with_attempt", concurrent_claim)
    view = jobs.get_job(job["job_id"], owner_id="legacy")
    assert view["status"] == view["active_attempt"]["status"] == "queued"
    assert other.get_job(job["job_id"], owner_id="legacy")["status"] == "claimed"


@pytest.mark.parametrize("kind", ["query", "production"])
def test_worker_claim_and_heartbeat_lease_start_after_write_lock(tmp_path, monkeypatch, kind):
    store, jobs = seed_production_store(tmp_path)
    instant = datetime(2026, 1, 1, tzinfo=timezone.utc)
    monkeypatch.setattr(run_store, "_now", lambda: instant)
    monkeypatch.setattr(production_store, "_now", lambda: instant)
    if kind == "query":
        run, _ = store.create_run(run_request(store), config_snapshot={})
        key = run["run_id"]
    else:
        job, _ = create_job(jobs)
        key = job["job_id"]
    transaction = store._transaction

    @contextmanager
    def delayed():
        nonlocal instant
        with transaction() as connection:
            instant += timedelta(seconds=3)
            yield connection

    monkeypatch.setattr(store, "_transaction", delayed)
    if kind == "query":
        store.claim_next_run("worker-1", lease_seconds=5)
        with store._connection() as connection:
            expiry = connection.execute("SELECT lease_expires_at FROM runs WHERE run_id=?", (key,)).fetchone()[0]
        assert expiry == run_store._timestamp(instant + timedelta(seconds=5))
        store.heartbeat(key, "worker-1", lease_seconds=5)
        with store._connection() as connection:
            expiry = connection.execute("SELECT lease_expires_at FROM runs WHERE run_id=?", (key,)).fetchone()[0]
    else:
        claimed = jobs.claim_next_job("worker-1", lease_seconds=5)
        attempt = claimed["active_attempt"]
        assert attempt["lease_expires_at"] == run_store._timestamp(instant + timedelta(seconds=5))
        touched = jobs.heartbeat(
            key, attempt["attempt_id"], "worker-1",
            attempt_generation=attempt["attempt_generation"], lease_generation=attempt["lease_generation"],
            lease_seconds=5,
        )
        expiry = touched["active_attempt"]["lease_expires_at"]
    assert expiry == run_store._timestamp(instant + timedelta(seconds=5))


def test_busy_write_admission_retries_before_body_and_restores_timeout(tmp_path, monkeypatch):
    store = RunStore(tmp_path / "runs.sqlite3")
    monkeypatch.setattr(run_store, "_WRITE_LOCK_ATTEMPT_MS", 10)
    monkeypatch.setattr(run_store, "_WRITE_LOCK_TIMEOUT_SECONDS", 1)
    with closing(sqlite3.connect(store.database_path, isolation_level=None)) as blocker:
        blocker.execute("BEGIN IMMEDIATE")
        retries = []

        def release_after_busy(delay):
            retries.append(delay)
            blocker.rollback()

        monkeypatch.setattr(run_store.time, "sleep", release_after_busy)
        bodies = []
        with store._transaction() as connection:
            bodies.append(1)
            assert connection.execute("PRAGMA busy_timeout").fetchone()[0] == 5000
            connection.execute("CREATE TABLE lock_retry_probe (value INTEGER)")
            connection.execute("INSERT INTO lock_retry_probe VALUES (1)")
        assert len(retries) == 1
        assert bodies == [1]
        with store._connection() as connection:
            assert connection.execute("SELECT value FROM lock_retry_probe").fetchone()[0] == 1


def test_busy_write_admission_exhausts_budget_without_entering_body(tmp_path, monkeypatch):
    store = RunStore(tmp_path / "runs.sqlite3")
    monkeypatch.setattr(run_store, "_WRITE_LOCK_ATTEMPT_MS", 10)
    monkeypatch.setattr(run_store, "_WRITE_LOCK_TIMEOUT_SECONDS", 0.05)
    with closing(sqlite3.connect(store.database_path, isolation_level=None)) as blocker:
        blocker.execute("BEGIN IMMEDIATE")
        with pytest.raises(sqlite3.OperationalError) as caught:
            with store._transaction():
                pytest.fail("Write body must not execute without the lock")
        assert caught.value.sqlite_errorcode == sqlite3.SQLITE_BUSY
        blocker.rollback()
    assert store.create_chat("demo", "a" * 64)


def test_nonbusy_admission_error_and_transaction_body_are_not_retried(tmp_path, monkeypatch):
    store = RunStore(tmp_path / "runs.sqlite3")

    def unexpected_retry(delay):
        pytest.fail("Only SQLITE_BUSY during write admission may retry")

    monkeypatch.setattr(run_store.time, "sleep", unexpected_retry)
    with store._connection() as connection:
        connection.execute("BEGIN")
        with pytest.raises(sqlite3.OperationalError) as caught:
            store._begin_write(connection)
        assert caught.value.sqlite_errorcode == sqlite3.SQLITE_ERROR
        connection.rollback()
    bodies = []
    with pytest.raises(sqlite3.OperationalError):
        with store._transaction() as connection:
            bodies.append(1)
            connection.execute("CREATE TABLE rollback_probe (value INTEGER)")
            connection.execute("INSERT INTO nonexisting_table VALUES (1)")
    assert bodies == [1]
    with store._connection() as connection:
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE name='rollback_probe'"
        ).fetchone() is None


_start_barrier = None


def _init_process(barrier):
    global _start_barrier
    _start_barrier = barrier


def _mixed_worker(database, kind, number, token, chat_id):
    store = RunStore(Path(database))
    jobs = ProductionJobStore(store)
    auth = LocalAuthStore(store)
    worker_id = f"{kind}-{number}"
    _start_barrier.wait(timeout=60)
    started = time.monotonic()
    claimed = []
    if kind in {"query", "deepquery"}:
        if kind == "query":
            store.announce_query_worker(worker_id)
        else:
            store.announce_deepquery_worker(worker_id)
        while run := store.claim_next_run(worker_id, lease_seconds=120, operation=kind):
            run_id = run["run_id"]
            store.mark_running(run_id, worker_id)
            store.heartbeat(run_id, worker_id, lease_seconds=120)
            for i in range(3):
                store.append_progress(run_id, worker_id, stage="querying", message=f"progress {i}")
            claimed.append(run_id)
    elif kind == "production":
        jobs.announce_worker(worker_id)
        while job := jobs.claim_next_job(worker_id):
            attempt = job["active_attempt"]
            lease = dict(
                job_id=job["job_id"], attempt_id=attempt["attempt_id"], worker_id=worker_id,
                attempt_generation=attempt["attempt_generation"], lease_generation=attempt["lease_generation"],
            )
            jobs.mark_running(**lease)
            jobs.heartbeat(**lease)
            for i in range(3):
                jobs.append_progress(**lease, message=f"progress {i}")
            claimed.append(job["job_id"])
    else:
        for _ in range(100):
            assert auth.get_session(token) is not None
            assert store.get_chat(chat_id)["turn_count"] == 1
            for job in jobs.list_jobs("demo", owner_id="legacy"):
                assert job["status"] == job["active_attempt"]["status"]
                assert job["lease_generation"] == job["active_attempt"]["lease_generation"]
    return kind, claimed, time.monotonic() - started


def test_multiprocess_query_production_and_api_reads(tmp_path, journal_mode):
    store, jobs = seed_production_store(tmp_path)
    set_journal_mode(store.database_path, journal_mode)
    auth = LocalAuthStore(store)
    auth.create_initial_admin("wiki.admin", "correct horse battery staple")
    token = auth.authenticate("wiki.admin", "correct horse battery staple", "local").session_token
    runs, deepquery_ids, job_ids = {}, [], []
    for i in range(30):
        request = run_request(store, idempotency_key=f"query-{i:03d}")
        run, _ = store.create_run(request, config_snapshot={})
        runs[run["run_id"]] = request.input.chat_id
        job, _ = create_job(jobs, key=f"job-{i:03d}")
        job_ids.append(job["job_id"])
    for i in range(15):
        run, _ = store.create_deepquery_run(_deepquery_request(key=f"deepquery-{i:03d}"), config_snapshot={})
        deepquery_ids.append(run["run_id"])

    roles = ["query", "query", "deepquery", "production", "production", "reader"]
    ctx = multiprocessing.get_context("spawn")
    barrier = ctx.Barrier(len(roles))
    with ProcessPoolExecutor(
        max_workers=len(roles), mp_context=ctx, initializer=_init_process, initargs=(barrier,),
    ) as pool:
        futures = [
            pool.submit(_mixed_worker, str(store.database_path), kind, i, token, next(iter(runs.values())))
            for i, kind in enumerate(roles)
        ]
        results = [future.result(timeout=90) for future in futures]
    print(f"{journal_mode} mixed workload: max worker duration {max(r[2] for r in results):.3f}s")
    for kind, expected in (
        ("query", set(runs)), ("deepquery", set(deepquery_ids)), ("production", set(job_ids)),
    ):
        claimed = [key for role, ids, _ in results if role == kind for key in ids]
        assert len(claimed) == len(expected)
        assert set(claimed) == expected
    for run_id in [*runs, *deepquery_ids]:
        events = store.list_events(run_id)["events"]
        assert [event["cursor"] for event in events] == list(range(1, len(events) + 1))
        assert sum(event["event_type"] == "run.claimed" for event in events) == 1
        assert sum(event["event_type"] == "run.progress" for event in events) == 3
    for job_id in job_ids:
        events = jobs.list_events(job_id, owner_id="legacy")["events"]
        assert [event["cursor"] for event in events] == list(range(1, len(events) + 1))
        assert sum(event["event_type"] == "job.claimed" for event in events) == 1
        assert sum(event["event_type"] == "job.progress" for event in events) == 3
    backup = tmp_path / "stress-backup.sqlite3"
    backup_database(store.database_path, backup)
    restored = RunStore(backup)
    assert all(
        restored.get_run(run_id)["execution_status"] == "running" for run_id in [*runs, *deepquery_ids]
    )
    restored_jobs = ProductionJobStore(restored)
    assert all(restored_jobs.get_job(job_id, owner_id="legacy")["status"] == "running" for job_id in job_ids)
    assert LocalAuthStore(restored).get_session(token)
    with restored._connection() as connection:
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
