import hmac
import re
from uuid import UUID
from app.auth.scope_filters import ensure_org_access
from app.core.config import get_settings
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from . import phone_repository as repository


def class_token(class_id, tenant_id):
    signature = hmac.digest(get_settings().jwt_secret.encode(), f"phone-class:{tenant_id}:{class_id}".encode(), "sha256").hex()
    return f"HQPHONECLASS:{class_id}:{signature}"


class PhoneService:
    @staticmethod
    def require(user, permission):
        if permission not in user.permissions:
            raise AppException(f"缺少权限：{permission}", status_code=403)

    async def options(self, user, keyword=""):
        self.require(user, "phone:list")
        async with get_session_context() as session:
            return await repository.options(session, user, keyword)

    async def list(self, params, user):
        self.require(user, "phone:list")
        async with get_session_context() as session:
            return await repository.list_batches(session, params, user)

    async def detail(self, batch_id, user):
        self.require(user, "phone:detail")
        async with get_session_context() as session:
            return await repository.detail(session, batch_id, user)

    async def update_missing_reason(self, batch_id, student_id, reason, user):
        self.require(user, "phone:detail")
        async with get_session_context() as session:
            result = await repository.update_missing_reason(session, batch_id, student_id, reason, user)
            await session.commit()
            return result

    async def class_code(self, class_id, user):
        self.require(user, "phone:list")
        async with get_session_context() as session:
            klass = await repository.require_class(session, class_id, user, "phone:list")
            school = await repository.school_id(session, klass.org_id)
            windows = await repository.get_windows(session, school)
            return {"class_name": klass.class_name, "token": class_token(klass.id, user.tenant_id), "windows": windows}

    async def update_windows(self, class_id, windows, user):
        self.require(user, "phone:list")
        self.require(user, "system_setting:update")
        async with get_session_context() as session:
            klass = await repository.require_class(session, class_id, user, "phone:list")
            school = await repository.school_id(session, klass.org_id)
            ensure_org_access(user, school, "system_setting:update")
            await repository.save_windows(session, school, windows, user)
            await session.commit()
            return windows

    async def scan(self, payload, user):
        self.require(user, "phone:submit")
        match = re.fullmatch(r"HQPHONECLASS:([0-9a-f-]{36}):[0-9a-f]{64}", payload.token)
        try:
            class_id = UUID(match[1]) if match else None
        except ValueError:
            class_id = None
        if class_id is None or not hmac.compare_digest(payload.token, class_token(class_id, user.tenant_id)):
            raise AppException("二维码无效，请扫描班级固定上交码", status_code=422)
        now = local_now()
        async with get_session_context() as session:
            data = await repository.scan_class(session, class_id, user, now)
            await session.commit()
            return data

    async def mine(self, params, user):
        self.require(user, "phone:submit")
        async with get_session_context() as session:
            return await repository.my_records(session, params, user)


phone_service = PhoneService()
