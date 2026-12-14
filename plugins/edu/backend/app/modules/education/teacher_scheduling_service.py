"""教师专用权限仅允许维护本人设置，不授予通用教务修改权限。"""
from uuid import UUID
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.crud.repository import CONCURRENCY_TOKEN_FIELD
from .teacher_scheduling_repository import MANAGE, own_repository, own_teacher, validate_calendar, editable_own


async def save_own(spec, raw, user):
    from .service import validation_message
    if MANAGE not in user.permissions:
        raise AppException(f"缺少权限：{MANAGE}", 403)
    payload = {key: value for key, value in raw.items()
               if key in {"id", *spec.repository.writable_columns}}
    repo = own_repository(spec)
    async with get_session_context() as session:
        try:
            item_id = UUID(str(payload.pop("id"))) if payload.get("id") else None
            existing = None
            if item_id:
                existing = await editable_own(session, repo, item_id, user)
                if existing is None:
                    raise AppException("记录不存在或无权访问", 404)
            values = {**(existing.model_dump() if existing else {}), **payload}
            values = spec.create_model.model_validate(values).model_dump()
            teacher = await own_teacher(session, user, values["teacher_id"])
            if payload.get("org_id") and UUID(str(payload["org_id"])) != teacher.org_id:
                raise AppException("排课设置的归属机构须与本人教师资料一致", 409)
            values["org_id"] = teacher.org_id
            if spec.key == "teacherUnavailable":
                await validate_calendar(session, values, teacher.org_id, user)
            if item_id and CONCURRENCY_TOKEN_FIELD in raw:
                values[CONCURRENCY_TOKEN_FIELD] = raw[CONCURRENCY_TOKEN_FIELD]
            saved = await repo.update(session, str(item_id), values, user) if item_id else await repo.create(session, values, user)
            if saved is None:
                raise AppException("记录不存在或无权访问", 404)
            return saved.model_dump(mode="json")
        except ValidationError as exc:
            raise AppException(validation_message(exc)) from exc
        except (ValueError, TypeError) as exc:
            raise AppException("记录或教师编号格式不正确") from exc
        except IntegrityError as exc:
            await session.rollback()
            raise AppException("该教师排课设置已存在，请刷新后编辑已有记录", 409) from exc


async def delete_own(spec, item_id, user):
    if MANAGE not in user.permissions or spec.key != "teacherUnavailable":
        raise AppException("无权删除该排课设置", 403)
    try:
        item_id = UUID(str(item_id))
    except (ValueError, TypeError) as exc:
        raise AppException("记录编号格式不正确") from exc
    async with get_session_context() as session:
        deleted = await own_repository(spec).delete(session, str(item_id), user)
        if not deleted:
            raise AppException("记录不存在或无权访问", 404)
    return {"deleted": True}
