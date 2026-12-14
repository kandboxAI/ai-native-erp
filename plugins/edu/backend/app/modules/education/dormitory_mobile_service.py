from uuid import UUID
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from . import dormitory_mobile_repository as repo
from . import dormitory_duty_service as duty_service


async def check_access(session, user, *, write=False, duty_id=None):
    if duty_id is not None:
        return await duty_service.authorize(session, user, duty_id, local_now(), write=write)
    return await repo.access(session, user, write=write)


class DormitoryMobileService:
    async def contexts(self, user):
        async with get_session_context() as session:
            permission = None
            try:
                permission = await repo.access(session, user)
                standard = True
            except AppException:
                standard = False
            duties = await duty_service.contexts(session, user, local_now())
            # 学校工作人员保留正式授权；其他教师值班时优先使用值班范围。
            default_duty_id = duties[0]['id'] if duties and permission is None else None
            return {'can_standard': standard, 'duties': duties, 'default_duty_id': default_duty_id}

    async def rooms(self, user, building=None, class_id=None, room_id=None, duty_id=None):
        now = local_now()
        async with get_session_context() as session:
            permission = await check_access(session, user, duty_id=duty_id)
            rows = await repo.roster_rows(session, user, now.date(), permission, room_id, class_id, building)
            if room_id and not rows:
                raise AppException('房间无在住学生或无权查寝', 404)
            groups = {}
            for row in rows:
                groups.setdefault(row[0].id, []).append(row)
            latest, lines = await repo.checks(session, list(groups), now.date(), full=bool(room_id))
            items = [await repo.room_item(session, group, latest.get(key), lines, user, full=bool(room_id), staff=permission is not None)
                for key, group in groups.items()]
            try:
                write_permission = await check_access(session, user, write=True, duty_id=duty_id)
                write_rows = await repo.roster_rows(session, user, now.date(), write_permission, room_id, class_id, building)
                allowed = {(r[0].id, r[3].id) for r in write_rows}
                for item in items:
                    item['can_write'] = all((UUID(item['room_id']),UUID(p['student'])) in allowed for p in item['occupants'])
                can_write = any(i['can_write'] for i in items)
            except AppException:
                can_write = False
                for item in items:
                    item["can_write"] = False
            return dict(date=str(now.date()), items=items, can_write=can_write)

    async def save(self, user, body):
        async with get_session_context() as session:
            permission = await check_access(session, user, write=True, duty_id=body.duty_id)
            await repo.room_lock(session, body.room_id)
            now = local_now()
            if body.duty_id:
                permission = await check_access(session, user, write=True, duty_id=body.duty_id)
            rows = await repo.roster_rows(session, user, now.date(), permission, body.room_id, body.class_id)
            if not rows:
                raise AppException('房间无在住学生或无权查寝', 404)
            result = await repo.save(session, user, body, rows, now)
            await session.commit()
            return result


service = DormitoryMobileService()
