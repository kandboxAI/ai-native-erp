"""培养方向内部公开能力；维护身份不授予方案发布或审批权限。"""

from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import false
from sqlalchemy.exc import IntegrityError

from app.auth.dependencies import require_plugin_enabled
from app.auth.scope_filters import ensure_org_access, table_scope_condition
from app.core.exceptions import AppException
from app.framework.db.tenant import get_tenant_schema

from .models import EduMajor
from .training_direction_models import EduTrainingDirection
from .training_direction_repository import repository

READ_PERMISSION = "education:list"
CREATE_PERMISSION = "education:create"
UPDATE_PERMISSION = "education:update"


async def list_training_directions(session, *, current_user, org_id: UUID, major_id: UUID,
                                   page=1, page_size=20, q=None, is_active=None):
    """按可见专业筛选的有界方向列表，含停用历史；不写事务。"""
    from .curriculum_query_service import list_training_directions as list_directions
    return await list_directions(session, current_user=current_user, org_id=org_id, major_id=major_id,
                                  page=page, page_size=page_size, q=q, is_active=is_active)


class TrainingDirectionError(AppException):
    def __init__(self, message, status_code, reason_key):
        super().__init__(message, status_code)
        self.reason_key = reason_key


@dataclass(frozen=True)
class TrainingDirectionReference:
    id: UUID
    org_id: UUID
    major_id: UUID
    direction_no: str
    direction_name: str
    is_active: bool
    revision: int
    major_is_active: bool


def _invalid():
    return TrainingDirectionError("请提供有效的方向编号、名称、UUID及修订号", 422, "invalid_payload")


def _unavailable():
    return TrainingDirectionError("培养方向或专业不存在或无权访问", 404, "teaching_reference_unavailable")


def _inactive():
    return TrainingDirectionError("方向或专业已停用，不能新增引用或启用方向", 409, "training_direction_inactive")


def _conflict():
    return TrainingDirectionError("培养方向已被修改，请刷新后重试", 409, "curriculum_revision_conflict")


def _string(value, limit):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > limit or "\x00" in value:
        raise _invalid()
    return value.strip()


async def _authorize(user, permission, org_id, identifier):
    await require_plugin_enabled("edu")(user)
    if (permission not in user.permissions or get_tenant_schema() != user.tenant_schema
            or not isinstance(user.user_id, UUID)):
        raise TrainingDirectionError("无权访问培养方向", 403, "teaching_permission_denied")
    if not all(isinstance(value, UUID) for value in (org_id, identifier)):
        raise _invalid()
    try:
        for model in (EduTrainingDirection, EduMajor):
            condition = table_scope_condition(model, user, permission)
            if condition is not None and condition.compare(false()):
                raise AppException("培养方向数据范围未配置", 403)
    except AppException as exc:
        raise TrainingDirectionError("培养方向数据范围不支持本操作", 403, "teaching_permission_denied") from exc
    try:
        ensure_org_access(user, org_id, permission)
    except AppException as exc:
        raise _unavailable() from exc


async def _major(session, user, permission, org_id, major_id, *, lock=False):
    row = await repository.major(session, user, permission, org_id, major_id, lock=lock)
    if row is None:
        raise _unavailable()
    return row


async def _read(session, user, permission, org_id, direction_id, *, lock=False):
    row = await repository.read(session, user, permission, org_id, direction_id, lock=lock)
    if row is None:
        raise _unavailable()
    major = await _major(session, user, permission, org_id, row.major_id, lock=lock)
    return TrainingDirectionReference(*row, major.is_active)


async def read_training_direction(session, *, current_user, org_id: UUID,
                                  direction_id: UUID) -> TrainingDirectionReference:
    """当前名称/启停状态，不是历史名称快照；只读不flush或补写。"""
    await _authorize(current_user, READ_PERMISSION, org_id, direction_id)
    with session.no_autoflush:
        return await _read(session, current_user, READ_PERMISSION, org_id, direction_id)


async def validate_training_direction_for_new_reference(session, *, current_user, org_id: UUID,
                                                        direction_id: UUID,
                                                        lock: bool = False) -> TrainingDirectionReference:
    """新增引用前置；lock=True在调用者事务锁方向/专业，成功不替代消费者写权限。"""
    if type(lock) is not bool:
        raise _invalid()
    if lock:
        await _authorize(current_user, READ_PERMISSION, org_id, direction_id)
        _clean_transaction(session)
        with session.no_autoflush:
            result = await _read(session, current_user, READ_PERMISSION, org_id, direction_id, lock=True)
    else:
        result = await read_training_direction(session, current_user=current_user, org_id=org_id,
                                               direction_id=direction_id)
    if not result.is_active or not result.major_is_active:
        raise _inactive()
    return result


def _clean_transaction(session):
    if session.new or session.dirty or session.deleted:
        raise TrainingDirectionError("请先在当前事务保存其他修改，再维护方向", 409, "curriculum_revision_conflict")


async def create_training_direction(session, *, current_user, org_id: UUID, major_id: UUID,
                                    direction_no: str, direction_name: str) -> TrainingDirectionReference:
    """显式创建新方向；成功仅flush，失败回滚整个调用者动作。"""
    try:
        await _authorize(current_user, CREATE_PERMISSION, org_id, major_id)
        _clean_transaction(session)
        number, name = _string(direction_no, 64), _string(direction_name, 128)
        with session.no_autoflush:
            major = await _major(session, current_user, CREATE_PERMISSION, org_id, major_id, lock=True)
            if not major.is_active:
                raise _inactive()
            row = EduTrainingDirection(org_id=org_id, major_id=major_id, direction_no=number,
                                       direction_name=name, created_by=current_user.user_id,
                                       updated_by=current_user.user_id)
            await repository.add(session, row)
            return TrainingDirectionReference(row.id, org_id, major_id, number, name, True, 1, True)
    except IntegrityError as exc:
        await session.rollback()
        raise TrainingDirectionError("培养方向编号重复或关联已变化，请核对后重试", 409,
                                     "training_direction_conflict") from exc
    except Exception:
        await session.rollback()
        raise


async def update_training_direction(session, *, current_user, org_id: UUID, direction_id: UUID,
                                    expected_revision: int, direction_name: str | None = None,
                                    is_active: bool | None = None) -> TrainingDirectionReference:
    """仅维护显示名称和启停；不改组织、专业、编号或旧方案。"""
    try:
        await _authorize(current_user, UPDATE_PERMISSION, org_id, direction_id)
        _clean_transaction(session)
        if (type(expected_revision) is not int or expected_revision < 1
                or (direction_name is None and is_active is None)
                or (is_active is not None and type(is_active) is not bool)):
            raise _invalid()
        name = _string(direction_name, 128) if direction_name is not None else None
        with session.no_autoflush:
            old = await _read(session, current_user, UPDATE_PERMISSION, org_id, direction_id, lock=True)
            if old.revision != expected_revision:
                raise _conflict()
            if is_active is True and not old.major_is_active:
                raise _inactive()
            name = old.direction_name if name is None else name
            active = old.is_active if is_active is None else is_active
            if (name, active) == (old.direction_name, old.is_active):
                return old
            if not await repository.change(session, old, name=name, active=active, actor_id=current_user.user_id):
                raise _conflict()
            return TrainingDirectionReference(old.id, org_id, old.major_id, old.direction_no,
                                              name, active, old.revision + 1, old.major_is_active)
    except IntegrityError as exc:
        await session.rollback()
        raise TrainingDirectionError("培养方向关联已变化，请刷新后重试", 409,
                                     "training_direction_conflict") from exc
    except Exception:
        await session.rollback()
        raise
