"""报价任务的协作式停止信号，在线程及本地解析进程之间传递。"""

import subprocess
import time
from contextvars import ContextVar
from threading import Event


class AnalysisCancelled(Exception):
    """任务已由用户终止。"""


stop_event: ContextVar[Event | None] = ContextVar("cnc_stop_event", default=None)


def check_cancelled():
    event = stop_event.get()
    if event is not None and event.is_set():
        raise AnalysisCancelled()


def run_process(args, **kwargs):
    """停止时仅结束本次任务启动的子进程。"""
    event = stop_event.get()
    if event is None:
        return subprocess.run(args, **kwargs)
    check_cancelled()
    timeout = kwargs.pop("timeout", None)
    check = kwargs.pop("check", False)
    deadline = time.monotonic() + timeout if timeout is not None else None
    with subprocess.Popen(args, **kwargs) as process:
        try:
            while True:
                check_cancelled()
                if deadline is not None and time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(args, timeout)
                try:
                    code = process.wait(timeout=0.5)
                    break
                except subprocess.TimeoutExpired:
                    continue
            if check and code:
                raise subprocess.CalledProcessError(code, args)
            return subprocess.CompletedProcess(args, code)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
