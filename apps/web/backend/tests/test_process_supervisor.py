from __future__ import annotations

import asyncio
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

import psutil
import pytest

from engineer_wiki_web.production_store import ProductionJobStore
from engineer_wiki_web.process_supervisor import ProductionProcessSupervisor
from engineer_wiki_web.acp_process import AgentProcess

from test_production_store import _create, _lease, _store


def _spawn_process_group(*, child_new_session=False):
    options = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        if os.name == "nt" else {"start_new_session": True}
    )
    child_code = "import time; time.sleep(120)"
    if child_new_session and os.name != "nt":
        child_code = "import os,time; os.setsid(); time.sleep(120)"
    script = (
        "import subprocess,sys,time; "
        f"child=subprocess.Popen([sys.executable,'-c',{child_code!r}]); "
        "print(child.pid, flush=True); time.sleep(120)"
    )
    process = subprocess.Popen(
        [sys.executable, "-c", script],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        **options,
    )
    assert process.stdout is not None
    process.child_pid = int(process.stdout.readline().strip())
    return process


def _not_running(pid):
    try:
        process = psutil.Process(pid)
        return process.status() == psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:
        return True


def _register_process(jobs, lease, kind, process):
    identity = psutil.Process(process.pid)
    group_id = None if os.name == "nt" else os.getpgid(process.pid)
    return jobs.register_attempt_process(
        **lease,
        process_kind=kind,
        pid=process.pid,
        process_group_id=group_id,
        process_start_time=identity.create_time(),
    )


def test_supervisor_stops_worker_and_agent_process_trees_before_retry(tmp_path):
    run_store, _ = _store(tmp_path)
    jobs = ProductionJobStore(run_store, stop_verifier=None)
    queued, _ = _create(jobs)
    worker = _spawn_process_group()
    reconciler = _spawn_process_group()
    agent = _spawn_process_group()
    try:
        worker_identity = psutil.Process(worker.pid)
        claimed = jobs.claim_next_job(
            "worker-supervised",
            lease_seconds=5,
            process_identity={
                "pid": worker.pid,
                "process_group_id": None if os.name == "nt" else os.getpgid(worker.pid),
                "process_start_time": worker_identity.create_time(),
            },
        )
        lease = _lease(claimed, "worker-supervised")
        jobs.mark_running(**lease)
        _register_process(jobs, lease, "reconciler", reconciler)
        _register_process(jobs, lease, "agent", agent)
        future = datetime.now(timezone.utc) + timedelta(seconds=10)
        assert jobs.interrupt_expired_leases(now=future) == 1

        supervisor = ProductionProcessSupervisor(run_store)
        # A second Worker must not kill an already active Reconciler.
        assert supervisor.stop_attempt(
            queued["job_id"], lease["attempt_id"], preserve_reconciler=True,
        ) is False
        assert worker.poll() is None
        assert reconciler.poll() is None
        assert agent.poll() is None

        assert supervisor.stop_attempt(queued["job_id"], lease["attempt_id"]) is True
        assert jobs.list_attempt_processes(
            queued["job_id"], lease["attempt_id"], active_only=True,
        ) == []

        # Popen.poll() reaps child-process zombies on POSIX after stop confirmation.
        worker.poll()
        reconciler.poll()
        agent.poll()
        assert worker.returncode is not None
        assert reconciler.returncode is not None
        assert agent.returncode is not None
        assert _not_running(worker.child_pid)
        assert _not_running(reconciler.child_pid)
        assert _not_running(agent.child_pid)
    finally:
        for process in (worker, reconciler, agent):
            if process.poll() is None:
                process.kill()
                process.wait(timeout=5)
            child_pid = getattr(process, "child_pid", None)
            if child_pid is not None and psutil.pid_exists(child_pid):
                try:
                    psutil.Process(child_pid).kill()
                except psutil.NoSuchProcess:
                    pass


@pytest.mark.skipif(os.name == "nt", reason="POSIX process-group descendant isolation")
def test_supervisor_stops_unregistered_worker_child_in_a_separate_session(tmp_path):
    run_store, _ = _store(tmp_path)
    jobs = ProductionJobStore(run_store, stop_verifier=None)
    queued, _ = _create(jobs)
    worker = _spawn_process_group(child_new_session=True)
    try:
        worker_identity = psutil.Process(worker.pid)
        claimed = jobs.claim_next_job(
            "worker-descendant",
            lease_seconds=5,
            process_identity={
                "pid": worker.pid,
                "process_group_id": os.getpgid(worker.pid),
                "process_start_time": worker_identity.create_time(),
            },
        )
        lease = _lease(claimed, "worker-descendant")
        jobs.mark_running(**lease)
        jobs.interrupt_expired_leases(
            now=datetime.now(timezone.utc) + timedelta(seconds=10),
        )

        assert ProductionProcessSupervisor(run_store).stop_attempt(
            queued["job_id"], lease["attempt_id"],
        ) is True
        worker.poll()
        assert worker.returncode is not None
        assert _not_running(worker.child_pid)
    finally:
        if worker.poll() is None:
            worker.kill()
            worker.wait(timeout=5)
        if psutil.pid_exists(worker.child_pid):
            try:
                psutil.Process(worker.child_pid).kill()
            except psutil.NoSuchProcess:
                pass


def test_supervisor_fails_closed_when_attempt_has_no_registered_worker(tmp_path):
    run_store, _ = _store(tmp_path)
    jobs = ProductionJobStore(run_store, stop_verifier=None)
    queued, _ = _create(jobs)
    claimed = jobs.claim_next_job("worker-unregistered", lease_seconds=5)
    lease = _lease(claimed, "worker-unregistered")
    jobs.mark_running(**lease)
    jobs.interrupt_expired_leases(
        now=datetime.now(timezone.utc) + timedelta(seconds=10),
    )

    assert ProductionProcessSupervisor(run_store).stop_attempt(
        queued["job_id"], lease["attempt_id"],
    ) is False


def test_supervisor_rejects_reused_pid_identity_without_terminating_process(tmp_path):
    run_store, _ = _store(tmp_path)
    supervisor = ProductionProcessSupervisor(run_store)
    process = psutil.Process(os.getpid())
    record = {
        "pid": os.getpid(),
        "process_group_id": None if os.name == "nt" else os.getpgrp(),
        "process_start_time": process.create_time() - 10,
    }

    assert supervisor._stop_record(record) is False
    assert psutil.pid_exists(os.getpid())

def test_agent_launch_gate_never_executes_before_identity_registration(tmp_path):
    marker = tmp_path / "agent-started"

    def reject_registration(pid, process_group_id, process_start_time):
        raise RuntimeError("simulated registry failure")

    async def start_agent():
        command = [
            sys.executable,
            "-c",
            f"from pathlib import Path; Path({str(marker)!r}).write_text('started')",
        ]
        with pytest.raises(RuntimeError, match="simulated registry failure"):
            await AgentProcess.start(
                command,
                cwd=tmp_path,
                env=os.environ.copy(),
                on_started=reject_registration,
            )

    asyncio.run(start_agent())
    assert not marker.exists()

