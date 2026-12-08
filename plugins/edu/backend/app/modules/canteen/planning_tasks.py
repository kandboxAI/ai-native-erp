"""短期后台计算：Redis共享进度，数据库操作始终显式绑定租户。"""
from __future__ import annotations

import asyncio
import logging
import time
from contextlib import suppress
from decimal import DecimalException
from uuid import UUID

from redis.exceptions import RedisError
from sqlalchemy.exc import SQLAlchemyError, TimeoutError as DatabasePoolTimeout

from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.db.ids import uuid7
from app.framework.db.tenant import use_tenant_schema

from .planning_repository import LEASE_SECONDS, digest, planning_repository as store
from .planning_diagnostics import record_failure
from .service import service

logger = logging.getLogger(__name__)
_slots = asyncio.Semaphore(2)
HEARTBEAT_TIMEOUT_SECONDS = 8
MAX_STORE_FAILURES = 3
LEASE_SAFETY_SECONDS = 10
HEARTBEAT_INTERVAL_SECONDS = 1
HEARTBEAT_RETRY_BACKOFF_SECONDS = 1


class PlanningLeaseLost(AppException):
    def __init__(self, reason="owner_lost"):
        self.reason = reason
        super().__init__("计算任务已失去执行权，请刷新计划列表核对结果后重试", status_code=409)


def _failure_details(error):
    """Only publish fixed messages; exception text can contain SQL, parameters or credentials."""
    if isinstance(error, DecimalException):
        return "CANTEEN_NUMERIC_ERROR", "配方数值计算异常，请核对食材营养、每份用量及采购换算参数"
    if isinstance(error, (RedisError, TimeoutError)):
        return "CANTEEN_TASK_STORE_ERROR", "任务进度存储异常，请刷新计划列表核对结果后重试"
    if isinstance(error, DatabasePoolTimeout):
        return "CANTEEN_DB_POOL_TIMEOUT", "数据库连接繁忙，请稍后刷新计划列表核对结果"
    if isinstance(error, SQLAlchemyError):
        original = getattr(error, "orig", None)
        sqlstate = getattr(original, "sqlstate", None) or getattr(original, "pgcode", None)
        if sqlstate in {"42703", "42P01"}:
            return "CANTEEN_DB_SCHEMA_MISMATCH", "数据库结构与当前版本不一致，请检查当前租户的数据库升级状态"
        if sqlstate == "57014":
            return "CANTEEN_DB_QUERY_TIMEOUT", "数据库查询超时，请刷新计划列表核对结果后重试"
        if sqlstate == "25P03":
            return "CANTEEN_DB_TRANSACTION_TIMEOUT", "计算期间数据库事务超时，请刷新计划列表核对结果"
        return "CANTEEN_DATABASE_ERROR", "数据库操作失败，请凭任务编号检查后端日志"
    return "CANTEEN_PLANNING_INTERNAL_ERROR", "计算发生程序异常，请凭任务编号检查后端日志"


class PlanningTasks:
    async def start(self, background, kind, payload, user, plan_id=None, request_id=None):
        if kind == "optimize" and payload.apply:
            raise AppException("请先预览优化方案，再确认应用")
        org_id = await service.planning_task_org(kind, payload, user, plan_id)
        identifier = str(request_id or uuid7())
        request_digest = digest({"kind": kind, "plan_id": str(plan_id) if plan_id else None,
                                 "payload": payload.model_dump(mode="json")})

        async def existing_request():
            if request_id is None:
                return None
            state = await store.get(user, "task", identifier)
            if state is None:
                return None
            if state.get("request_digest") != request_digest:
                raise AppException("计算任务编号已用于其他请求，请刷新页面核对原任务", status_code=409)
            return await self.status(identifier, user)

        previous = await existing_request()
        if previous is not None:
            return previous
        acquired_at = time.monotonic()
        if not await store.acquire(user, identifier):
            previous = await existing_request()
            if previous is not None:
                return previous
            raise AppException("当前账号已有菜谱计算任务，请等待完成后再操作", status_code=409)
        state = {"id": identifier, "status_code": "queued", "progress": 0, "message": "正在等待计算",
                 "permission_key": "canteen_plan:create" if kind == "generate" else "canteen_plan:update",
                 "org_id": str(org_id), "request_digest": request_digest,
                 "lease_acquired_at": acquired_at,
                 "updated_at": time.time(), "result": None}
        try:
            await store.save(user, "task", identifier, state)
            background.add_task(self.run, state, kind, payload.model_copy(deep=True), user.model_copy(deep=True), plan_id)
        except BaseException:
            await store.release(user, identifier)
            raise
        return self.public(state)

    @staticmethod
    def public(state):
        return {key: state.get(key) for key in (
            "id", "status_code", "progress", "message", "result", "error_code", "failure_stage"
        )}

    async def status(self, identifier, user):
        state = await store.get(user, "task", identifier)
        if state is None:
            raise AppException("计算任务不存在或已过期", status_code=404)
        permission = state["permission_key"]
        if permission not in user.permissions:
            raise AppException("没有查看此计算任务的权限", status_code=403)
        ensure_org_access(user, UUID(state["org_id"]), permission)
        if state["status_code"] in {"queued", "running"} and time.time() - state["updated_at"] > 45:
            state = {**state, "status_code": "failed", "message": "计算任务已中断，请先刷新计划列表核对结果后再重试",
                     "error_code": "CANTEEN_TASK_INTERRUPTED", "failure_stage": state.get("message")}
        return self.public(state)

    async def run(self, state, kind, payload, user, plan_id):
        loop = asyncio.get_running_loop()
        identifier = state["id"]
        heartbeat_trace = []
        def trace(outcome, started, lag, remaining):
            heartbeat_trace.append({"outcome": outcome, "command_seconds": round(time.monotonic() - started, 3),
                                    "loop_lag_seconds": round(lag, 3), "lease_remaining_seconds": round(remaining, 3)})
            del heartbeat_trace[:-12]
        def record_error(error, code, stage):
            error._canteen_heartbeat_trace = list(heartbeat_trace)
            try:
                record_failure(identifier, kind, stage, code, error)
            except Exception as diagnostic_error:
                logger.warning("canteen planning diagnostic unavailable: task=%s exception=%s",
                               identifier, type(diagnostic_error).__name__)
        def update(progress, message):
            if state["status_code"] == "running":
                state.update(progress=max(state["progress"], min(progress, 99)), message=message)
        def progress(value, message):
            loop.call_soon_threadsafe(update, value, message)
        async def heartbeat():
            failures = 0
            elapsed = max(time.monotonic() - state.get("lease_acquired_at", time.monotonic()), 0)
            lease_deadline = time.monotonic() + max(LEASE_SECONDS - elapsed, 0)
            wakeup_due = time.monotonic()
            while True:
                remaining = lease_deadline - time.monotonic() - LEASE_SAFETY_SECONDS
                lag = max(time.monotonic() - wakeup_due, 0)
                if remaining <= 0:
                    trace("lease_deadline", time.monotonic(), lag, remaining)
                    raise PlanningLeaseLost("lease_deadline")
                started = time.monotonic()
                snapshot = {**state, "updated_at": time.time()}
                try:
                    async with asyncio.timeout(min(HEARTBEAT_TIMEOUT_SECONDS, remaining)):
                        renewed = await store.heartbeat(user, identifier, snapshot)
                    if not renewed:
                        trace("owner_lost", started, lag, remaining)
                        raise PlanningLeaseLost()
                except (RedisError, TimeoutError) as exc:
                    trace("timeout_or_connection_error", started, lag, remaining)
                    failures += 1
                    if failures >= MAX_STORE_FAILURES:
                        raise
                    logger.warning("canteen heartbeat retry: task=%s attempt=%s exception=%s",
                                   identifier, failures, type(exc).__name__)
                    delay = min(HEARTBEAT_RETRY_BACKOFF_SECONDS * failures,
                                max(lease_deadline - time.monotonic() - LEASE_SAFETY_SECONDS, 0))
                    wakeup_due = time.monotonic() + delay
                    await asyncio.sleep(delay)
                    continue
                trace("renewed", started, lag, remaining)
                failures = 0
                lease_deadline = started + LEASE_SECONDS
                state["updated_at"] = snapshot["updated_at"]
                wakeup_due = time.monotonic() + HEARTBEAT_INTERVAL_SECONDS
                await asyncio.sleep(HEARTBEAT_INTERVAL_SECONDS)
        async def execute():
            async with _slots:
                state.update(status_code="running", progress=5, message="正在加载配方、价格和库存")
                with use_tenant_schema(user.tenant_schema):
                    if kind == "generate":
                        return await service.generate_plan(payload, user, on_progress=progress)
                    return await service.optimize_plan_nutrition(plan_id, payload, user, on_progress=progress)
        pulse = asyncio.create_task(heartbeat())
        operation = asyncio.create_task(execute())
        try:
            done, _pending = await asyncio.wait({pulse, operation}, return_when=asyncio.FIRST_COMPLETED)
            if pulse in done:
                await pulse
            result = await operation
            state.update(status_code="completed", progress=100, message="采购计划已生成" if kind == "generate" else "优化预览已完成", result=result)
        except PlanningLeaseLost as exc:
            stage = state.get("message")
            record_error(exc, "CANTEEN_TASK_LEASE_LOST", stage)
            state.update(status_code="failed", message=exc.message, error_code="CANTEEN_TASK_LEASE_LOST",
                         failure_stage=state.get("message"))
        except AppException as exc:
            state.update(status_code="failed", message=exc.message, error_code="CANTEEN_PLANNING_REJECTED",
                         failure_stage=state.get("message"))
        except asyncio.CancelledError:
            state.update(status_code="failed", message="计算任务已中断，请刷新列表核对结果",
                         error_code="CANTEEN_TASK_INTERRUPTED", failure_stage=state.get("message"))
            raise
        except Exception as exc:
            code, message = _failure_details(exc)
            stage = state.get("message", "正在计算")
            logger.exception("canteen planning task failed: %s kind=%s stage=%s progress=%s error_code=%s",
                             identifier, kind, stage, state.get("progress"), code)
            state.update(status_code="failed", message=message, error_code=code, failure_stage=stage)
            record_error(exc, code, stage)
        finally:
            for task in (pulse, operation):
                if not task.done():
                    task.cancel()
                with suppress(asyncio.CancelledError, Exception):
                    await task
            state["updated_at"] = time.time()
            try:
                for attempt in range(MAX_STORE_FAILURES):
                    try:
                        async with asyncio.timeout(HEARTBEAT_TIMEOUT_SECONDS):
                            await store.save(user, "task", identifier, state)
                        break
                    except (RedisError, TimeoutError):
                        if attempt + 1 == MAX_STORE_FAILURES:
                            raise
                        await asyncio.sleep(attempt + 1)
            finally:
                try:
                    async with asyncio.timeout(HEARTBEAT_TIMEOUT_SECONDS):
                        await store.release(user, identifier)
                except (RedisError, TimeoutError) as exc:
                    logger.warning("canteen lease cleanup deferred to expiry: task=%s exception=%s",
                                   identifier, type(exc).__name__)


planning_tasks = PlanningTasks()
