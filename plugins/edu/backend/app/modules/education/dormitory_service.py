from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from . import dormitory_repository as repo
from .dormitory_permissions import VIEW, TRANSFER, CHECKOUT, WRITE_ACTIONS
from .dormitory_schemas import Checkout


class DormitoryService:
    async def checkout_on_exit(self, session, student_id, org_id, user, reason: str = "离校"):
        """供完成离校调用，调用方已校验学生范围并锁定学生。"""
        if "student:exit:complete" not in user.permissions:
            raise AppException("缺少完成离校权限", status_code=403)
        await repo.checkout_on_exit(session, student_id, org_id, user, reason=reason)

    async def checkout_on_suspend(self, session, student_id, org_id, user):
        """休学办理生效时退宿；复用同一退宿原子能力，原因记为「休学」。"""
        if "registration_change:execute" not in user.permissions:
            raise AppException("缺少学籍异动办理权限", status_code=403)
        await repo.checkout_on_exit(session, student_id, org_id, user, reason="休学")

    async def checkout_from_student_exit(self, session, assignment_id, user, reason):
        """跨模块公开能力：离校资产核查通过后在同一事务完成退宿。"""
        if "student:exit:asset_check:inspect" not in user.permissions:
            raise AppException("缺少离校资产核查办理权限", status_code=403)
        return await repo.change(
            session,
            assignment_id,
            Checkout(reason=reason),
            False,
            user,
            permission_override="student:exit:asset_check:inspect",
        )

    async def call(self, action, user, *args, write=False):
        permission = (TRANSFER if args[2] else CHECKOUT) if action == 'change' else WRITE_ACTIONS.get(action, VIEW)
        if permission not in user.permissions or VIEW not in user.permissions:
            raise AppException(f'缺少住宿权限：{permission}（同时需要 {VIEW}）', status_code=403)
        async with get_session_context() as session:
            if action == 'options':
                data = {'rooms':await repo.rooms(session, user), 'classes':await repo.class_options(session, user, for_stay=bool(args and args[0] == 'stay')), 'teachers':await repo.teacher_options(session, user)}
            elif action == 'students':
                data = await repo.students(session, args[0], args[1], user, for_stay=len(args) > 2 and args[2] == 'stay')
            elif action == 'check_detail':
                data = await repo.check_item(session, await repo.require(session, repo.Check, args[0], user), user)
            else:
                data = await getattr(repo, action)(session, *args, user)
            if write:
                await session.commit()
            return data

dormitory_service = DormitoryService()
