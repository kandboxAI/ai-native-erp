"""Core 待办自动检查的最小业务契约；业务插件只通过此契约创建配置。"""

from uuid import UUID

from sqlmodel import select

from app.framework.db.models import utc_now
from .automation_models import SysTodoAutomation


async def ensure_for_todo(
    session,
    todo,
    *,
    checker_key: str,
    policy_code: str,
    plan_json: dict,
    created_by: UUID | None = None,
):
    """为一项待办幂等创建检查配置；不会直接改待办状态。"""
    row = (await session.exec(select(SysTodoAutomation).where(SysTodoAutomation.todo_id == todo.id).with_for_update())).first()
    if row is not None:
        return row
    row = SysTodoAutomation(
        org_id=todo.org_id,
        todo_id=todo.id,
        todo_type_key=todo.todo_type_key,
        checker_key=checker_key,
        policy_code=policy_code,
        plan_json=plan_json,
        created_by=created_by,
        updated_by=created_by,
    )
    session.add(row)
    await session.flush()
    return row


def touch(row) -> None:
    row.last_run_at = utc_now()
