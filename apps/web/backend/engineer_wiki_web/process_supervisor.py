"""Independent process-tree stop verification for Production Attempt retries."""
from __future__ import annotations

import os
import signal
import time

import psutil

from .production_store import ProductionJobStore
from .run_store import RunStore


class ProductionProcessSupervisor:
    """Stop and verify every registered process tree before an Attempt can be retried.

    POSIX workers and ACP sessions each own a dedicated session/process group. Windows
    ACP sessions are additionally protected by the existing KILL_ON_JOB_CLOSE Job Object;
    terminating the Worker closes those handles, while psutil verifies remaining PIDs.
    """

    def __init__(
        self,
        run_store: RunStore,
        *,
        terminate_timeout: float = 3.0,
        kill_timeout: float = 5.0,
    ) -> None:
        self.jobs = ProductionJobStore(run_store)
        self.terminate_timeout = terminate_timeout
        self.kill_timeout = kill_timeout

    @staticmethod
    def capture_current_process() -> dict:
        process = psutil.Process(os.getpid())
        group_id = None if os.name == "nt" else os.getpgid(process.pid)
        if os.name != "nt" and group_id != process.pid:
            raise RuntimeError(
                "Production Worker 必须由启动器放入独立 Session，拒绝登记共享进程组"
            )
        return {
            "pid": process.pid,
            "process_group_id": group_id,
            "process_start_time": process.create_time(),
        }

    @staticmethod
    def _same_process(pid: int, expected_start_time: float) -> bool | None:
        try:
            process = psutil.Process(pid)
            return abs(process.create_time() - expected_start_time) <= 0.01
        except psutil.NoSuchProcess:
            return None
        except (psutil.AccessDenied, OSError):
            return False

    @staticmethod
    def _group_exists(group_id: int) -> bool:
        try:
            os.killpg(group_id, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return True

    @staticmethod
    def _group_active(group_id: int) -> bool:
        """Return true only while a process in the group can still execute."""
        inaccessible = False
        try:
            for process in psutil.process_iter(["pid"]):
                try:
                    if os.getpgid(process.pid) != group_id:
                        continue
                except (ProcessLookupError, psutil.NoSuchProcess):
                    continue
                except (PermissionError, OSError):
                    inaccessible = True
                    continue
                try:
                    if process.status() != psutil.STATUS_ZOMBIE:
                        return True
                except psutil.NoSuchProcess:
                    continue
                except psutil.AccessDenied:
                    return True
            # Only a target-group existence check may turn an unrelated access error
            # into a conservative "still active" result.
            return inaccessible and ProductionProcessSupervisor._group_exists(group_id)
        except (psutil.Error, OSError):
            return True

    def _stop_posix_descendants(self, pid: int) -> bool:
        """Also stop descendants that deliberately detached from the original process group."""
        try:
            children = psutil.Process(pid).children(recursive=True)
        except psutil.NoSuchProcess:
            return True
        except (psutil.AccessDenied, OSError):
            return False
        for child in reversed(children):
            try:
                child.terminate()
            except psutil.NoSuchProcess:
                pass
            except (psutil.AccessDenied, OSError):
                return False
        _, alive = psutil.wait_procs(children, timeout=self.terminate_timeout)
        for child in alive:
            try:
                child.kill()
            except psutil.NoSuchProcess:
                pass
            except (psutil.AccessDenied, OSError):
                return False
        _, alive = psutil.wait_procs(alive, timeout=self.kill_timeout)
        return not alive

    def _capture_posix_descendant_groups(self, record: dict) -> list[dict] | None:
        """Snapshot Worker descendants that escaped its own process group.

        ACP launchers are deliberately isolated into their own sessions. The durable
        Agent registry normally owns them, but this snapshot closes the spawn-to-register
        race: a gated launcher is still a Worker descendant and cannot execute the Agent
        until its registry callback has committed.
        """
        if os.name == "nt":
            return []
        pid = int(record["pid"])
        expected_start = float(record["process_start_time"])
        worker_group = record["process_group_id"]
        identity = self._same_process(pid, expected_start)
        if identity is None:
            return []
        if identity is not True:
            return None
        try:
            descendants = psutil.Process(pid).children(recursive=True)
        except psutil.NoSuchProcess:
            return []
        except (psutil.AccessDenied, OSError):
            return None

        groups: dict[int, dict] = {}
        for child in descendants:
            try:
                group_id = os.getpgid(child.pid)
                if group_id == worker_group:
                    continue
                start_time = child.create_time()
            except (ProcessLookupError, psutil.NoSuchProcess):
                continue
            except (PermissionError, psutil.AccessDenied, OSError):
                return None
            if group_id <= 0:
                return None
            groups.setdefault(
                group_id,
                {
                    "pid": child.pid,
                    "process_group_id": group_id,
                    "process_start_time": start_time,
                },
            )
        return list(groups.values())

    def _stop_posix_group(self, record: dict) -> bool:
        pid = int(record["pid"])
        group_id = record["process_group_id"]
        start_time = float(record["process_start_time"])
        if not isinstance(group_id, int) or group_id <= 0:
            return False

        same = self._same_process(pid, start_time)
        if same is False:
            return False
        if same is True:
            try:
                if os.getpgid(pid) != group_id:
                    return False
            except ProcessLookupError:
                same = None
            except OSError:
                return False
        if same is None and not self._group_exists(group_id):
            return True
        if not self._group_active(group_id):
            return True
        if same is True and not self._stop_posix_descendants(pid):
            return False
        # A PGID cannot be reused while any member of that process group remains.
        try:
            os.killpg(group_id, signal.SIGTERM)
        except ProcessLookupError:
            return True
        except OSError:
            return False

        deadline = time.monotonic() + self.terminate_timeout
        while time.monotonic() < deadline:
            if not self._group_active(group_id):
                return True
            time.sleep(0.05)
        try:
            os.killpg(group_id, signal.SIGKILL)
        except ProcessLookupError:
            return True
        except OSError:
            return False

        deadline = time.monotonic() + self.kill_timeout
        while time.monotonic() < deadline:
            if not self._group_active(group_id):
                return True
            time.sleep(0.05)
        return not self._group_active(group_id)

    def _stop_windows_tree(self, record: dict) -> bool:
        pid = int(record["pid"])
        start_time = float(record["process_start_time"])
        same = self._same_process(pid, start_time)
        if same is None:
            return True
        if same is not True:
            return False
        try:
            root = psutil.Process(pid)
            children = root.children(recursive=True)
        except psutil.NoSuchProcess:
            return True
        except (psutil.AccessDenied, OSError):
            return False

        targets = list(reversed(children)) + [root]
        for process in targets:
            try:
                process.terminate()
            except psutil.NoSuchProcess:
                pass
            except (psutil.AccessDenied, OSError):
                return False
        _, alive = psutil.wait_procs(targets, timeout=self.terminate_timeout)
        for process in alive:
            try:
                process.kill()
            except psutil.NoSuchProcess:
                pass
            except (psutil.AccessDenied, OSError):
                return False
        _, alive = psutil.wait_procs(alive, timeout=self.kill_timeout)
        return not alive and self._same_process(pid, start_time) is None

    def _stop_record(self, record: dict) -> bool:
        if os.name == "nt":
            return self._stop_windows_tree(record)
        return self._stop_posix_group(record)

    def stop_attempt(
        self,
        job_id: str,
        attempt_id: str,
        *,
        preserve_reconciler: bool = False,
    ) -> bool:
        """Stop registered process trees; optionally defer to a live Reconciler owner."""
        try:
            records = self.jobs.list_attempt_processes(job_id, attempt_id, active_only=False)
        except Exception:
            return False
        if preserve_reconciler:
            active_reconcilers = [
                item for item in records
                if item["process_kind"] == "reconciler" and item["state"] == "active"
            ]
            for reconciler in active_reconcilers:
                # None means the recorded process identity is gone. A live process,
                # inaccessible PID, or PID reuse must block takeover.
                if self._same_process(
                    reconciler["pid"], reconciler["process_start_time"],
                ) is not None:
                    return False
                self.jobs.mark_attempt_process_stopped(
                    attempt_id,
                    pid=reconciler["pid"],
                    process_start_time=reconciler["process_start_time"],
                )
        workers = [item for item in records if item["process_kind"] == "worker"]
        if len(workers) != 1 or workers[0]["state"] not in {"active", "stopped", "released"}:
            return False

        worker = workers[0]
        descendant_groups = []
        if worker["state"] == "active":
            if os.name != "nt":
                descendant_groups = self._capture_posix_descendant_groups(worker)
                if descendant_groups is None:
                    return False
            try:
                if not self._stop_record(worker):
                    return False
            except (psutil.Error, OSError):
                return False
            self.jobs.mark_attempt_process_stopped(
                attempt_id,
                pid=worker["pid"],
                process_start_time=worker["process_start_time"],
            )
            for descendant in descendant_groups:
                try:
                    if not self._stop_posix_group(descendant):
                        return False
                except (psutil.Error, OSError):
                    return False

        # The Worker may have restarted and be reconciling a frozen Intent. Its
        # separate registry row is stopped before any ACP Agent rows.
        for process_kind in ("reconciler", "agent"):
            try:
                owned_processes = [
                    item for item in self.jobs.list_attempt_processes(
                        job_id, attempt_id, active_only=True
                    )
                    if item["process_kind"] == process_kind
                ]
            except Exception:
                return False
            for process in owned_processes:
                try:
                    if not self._stop_record(process):
                        return False
                except (psutil.Error, OSError):
                    return False
                self.jobs.mark_attempt_process_stopped(
                    attempt_id,
                    pid=process["pid"],
                    process_start_time=process["process_start_time"],
                )

        try:
            remaining = self.jobs.list_attempt_processes(
                job_id, attempt_id, active_only=True
            )
        except Exception:
            return False
        return not remaining
