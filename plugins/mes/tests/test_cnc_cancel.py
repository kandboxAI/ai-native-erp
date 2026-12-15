"""报价终止的状态、范围校验和本地进程停止回归。"""

import asyncio
import importlib
import sys
from contextlib import asynccontextmanager
from threading import Event, Timer
import time
from types import SimpleNamespace

import pytest

from app.modules.mes.cnc import worker
from app.modules.mes.cnc.cancellation import AnalysisCancelled, check_cancelled, run_process, stop_event
from app.modules.mes.cnc.repository import ANALYZE, MANAGE

service_module = importlib.import_module("app.modules.mes.cnc.service")


@pytest.mark.parametrize("status", ["queued", "running", "completed", "cancelled"])
def test_cancel_only_active_jobs_and_checks_both_scopes(monkeypatch, status):
    job = SimpleNamespace(part_id="part", status_code=status, stage="", error=None, lease_expires_at=1)
    checks, commits = [], []

    class Session:
        async def commit(self):
            commits.append(True)

    @asynccontextmanager
    async def session_context():
        yield Session()

    async def get_job(session, identifier, *, lock=False):
        assert identifier == "job"
        return job

    async def get_part(session, identifier, user, permission, *, lock=False):
        checks.append((identifier, permission, lock))

    monkeypatch.setattr(service_module, "get_session_context", session_context)
    monkeypatch.setattr(service_module, "repo", SimpleNamespace(job=get_job, part=get_part))
    user = SimpleNamespace(user_id="user")
    result = asyncio.run(service_module.service.cancel("job", user))
    assert checks == [("part", ANALYZE, True), ("part", MANAGE, False)]
    assert result["status_code"] == ("cancelled" if status in ("queued", "running") else status)
    assert bool(commits) == (status in ("queued", "running"))


def test_local_process_stops_when_signalled():
    signal = Event()
    token = stop_event.set(signal)
    timer = Timer(0.2, signal.set)
    timer.start()
    try:
        with pytest.raises(AnalysisCancelled):
            run_process([sys.executable, "-c", "import time; time.sleep(30)"], check=True, timeout=10)
    finally:
        timer.cancel()
        stop_event.reset(token)


def test_worker_signals_thread_when_job_is_cancelled(monkeypatch):
    started, stopped = Event(), Event()
    job = SimpleNamespace(status_code="running")

    @asynccontextmanager
    async def session_context():
        yield None

    async def get_job(session, identifier):
        return job

    def work():
        started.set()
        try:
            while True:
                check_cancelled()
                time.sleep(0.02)
        finally:
            stopped.set()

    monkeypatch.setattr(worker, "get_session_context", session_context)
    monkeypatch.setattr(worker, "repo", SimpleNamespace(job=get_job))

    async def scenario():
        task = asyncio.create_task(worker.run_cancellable("job", work))
        while not started.is_set():
            await asyncio.sleep(0.01)
        job.status_code = "cancelled"
        with pytest.raises(AnalysisCancelled):
            await asyncio.wait_for(task, 5)
        assert await asyncio.to_thread(stopped.wait, 2)

    asyncio.run(scenario())
