import hmac
from uuid import UUID

from app.auth.scope_filters import ensure_org_access
from app.core.config import get_settings
from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime, local_now
from app.framework.db.session import get_session_context
from app.modules.education.student_avatar_repository import student_avatar_urls

from .repository import repository


def signature(tenant_id, payload):
    return hmac.digest(get_settings().jwt_secret.encode(), f"student-leave-gate:{tenant_id}:{payload}".encode(), "sha256").hex()


async def issue(leave_id, user):
    async with get_session_context() as session:
        leave = await repository.get_scoped(session, leave_id, user)
        if leave is None or not await repository.is_student_account(session, leave.student_id, user.user_id):
            raise AppException("请假单不存在或无权出示通行码", 404)
        if leave.leave_scope_code != "off_campus" or leave.status_code != "approved":
            raise AppException("只有已批准的外出请假可以出示通行码", 409)
        payload = f"HQLEAVE:{leave.id.hex}:{int(local_now().timestamp()) + 90}"
        return {"token": f"{payload}:{signature(user.tenant_id, payload)}", "expires_in": 90}


async def verify(token, user):
    try:
        prefix, key, expires_at, signed = token.split(":")
        payload = f"{prefix}:{key}:{expires_at}"
        leave_id = UUID(hex=key)
        valid = prefix == "HQLEAVE" and int(expires_at) > local_now().timestamp() and hmac.compare_digest(
            signed.encode(), signature(user.tenant_id, payload).encode()
        )
    except ValueError:
        valid = False
    if not valid:
        raise AppException("通行码无效或已过期，请学生刷新后重扫", 422)
    async with get_session_context() as session:
        leave = await repository.get(session, leave_id)
        if leave is None:
            raise AppException("请假单不存在", 404)
        ensure_org_access(user, leave.org_id, "student_leave:gate_verify")
        now = local_now()
        reason = ""
        if leave.status_code == "returned":
            reason = "学生已回校"
        elif leave.leave_scope_code != "off_campus" or leave.status_code != "approved":
            reason = "外出请假未获批准或已失效"
        elif now < leave.from_at:
            reason = "未到外出时间"
        elif now >= leave.to_at:
            reason = "外出请假已过期"
        info = await repository.display_info(session, leave)
        avatars = await student_avatar_urls(session, {leave.student_id})
        return {"can_pass": not reason, "reason": reason, "student_name": info["student_name"],
                "student_no": info["student_no"], "class_name": leave.class_name_snapshot,
                "avatar_url": avatars.get(leave.student_id), "from_at": format_display_datetime(leave.from_at),
                "to_at": format_display_datetime(leave.to_at)}
