from app.auth.scope_filters import resolve_write_org_id, ensure_org_access
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, to_local_datetime
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from . import dormitory_duty_repository as repo
from .dormitory_duty_models import EduDormWeekendDuty


def item(row, members, now, can_manage=False):
    return {'id': str(row.id), 'org_id': str(row.org_id), 'duty_date': str(to_local_datetime(row.starts_at).date()),
        'starts_at': row.starts_at.isoformat(), 'ends_at': row.ends_at.isoformat(),
        'is_active': row.is_active, 'version_no': row.version_no, 'remark': row.remark,
        'teachers': [{'id': str(m.teacher_id), 'name': m.teacher_name_snapshot} for m in members],
        'state': '已结束' if now >= row.ends_at else '已停用' if not row.is_active else '值班中' if row.starts_at <= now else '未开始',
        'can_manage': can_manage and now < row.ends_at}


async def listing(query, user):
    async with get_session_context() as session:
        rows, total, editable = await repo.list_rows(session, query, user)
        people = await repo.members(session, rows)
        now = local_now()
        return {'items': [item(row, people[row.id], now, row.id in editable) for row in rows], 'total': total}


async def options(user, org_id=None):
    org_id = resolve_write_org_id(user, org_id, repo.MANAGE)
    async with get_session_context() as session:
        school = await repo.school(session, org_id, user)
        if school is None:
            raise AppException('学校不存在、已停用或无权维护', 404)
        teachers = await repo.teachers(session, org_id)
        return {'org_id': str(org_id), 'org_name': school.org_name,
            'teachers': [{'id': str(id), 'name': name} for id, name in teachers]}


async def save(body, user, duty_id=None):
    ensure_org_access(user, body.org_id, repo.MANAGE)
    ensure_org_access(user, body.org_id, repo.VIEW)
    async with get_session_context() as session:
        await repo.lock_school(session, body.org_id)
        row = await repo.get(session, duty_id, user, write=True) if duty_id else None
        now = local_now()
        if duty_id and row is None:
            raise AppException('排班不存在或无权修改', 404)
        if row:
            if row.org_id != body.org_id:
                raise AppException('已建排班不能更改学校，请另建排班', 409)
            if now >= row.ends_at:
                raise AppException('历史排班只读，不能修改', 409)
            if body.version_no != row.version_no:
                raise AppException('排班已被修改，请刷新后重试', 409)
        if body.ends_at <= now:
            raise AppException('值班结束时间已过，请检查所选日期', 422)
        if await repo.school(session, body.org_id, user) is None:
            raise AppException('学校不存在或已停用', 404)
        if await repo.duplicate(session, body.org_id, body.duty_date, duty_id):
            raise AppException('该学校此日期已有排班，请编辑已有排班', 409)
        if body.is_active and await repo.overlapping(session, body.org_id, body.starts_at, body.ends_at, duty_id):
            raise AppException('该学校已有生效时段重叠的排班，请调整起止时间或编辑已有排班', 409)
        teachers = await repo.teachers(session, body.org_id, body.teacher_ids)
        if row and not body.is_active:
            previous = (await repo.members(session, [row]))[row.id]
            if set(body.teacher_ids) == {member.teacher_id for member in previous}:
                teachers = [(member.teacher_id, member.teacher_name_snapshot) for member in previous]
        if {id for id, _ in teachers} != set(body.teacher_ids):
            raise AppException('请选择本校在任且已关联有效登录账号的教师', 422)
        if row is None:
            row = EduDormWeekendDuty(org_id=body.org_id, weekend_friday=body.duty_date,
                starts_at=body.starts_at, ends_at=body.ends_at, created_by=user.user_id, updated_by=user.user_id)
        else:
            row.version_no += 1
        row.starts_at, row.ends_at = body.starts_at, body.ends_at
        row.weekend_friday = body.duty_date
        row.is_active, row.remark = body.is_active, body.remark
        row.updated_by, row.updated_at = user.user_id, utc_now()
        await repo.save(session, row)
        await repo.replace_members(session, row, teachers, user.user_id)
        result = item(row, (await repo.members(session, [row]))[row.id], now, True)
        await session.commit()
        return result


async def contexts(session, user, now):
    rows = await repo.active_rows(session, user, now)
    people = await repo.members(session, rows)
    return [item(row, people[row.id], now) for row in rows]


async def authorize(session, user, duty_id, now, *, write=False):
    rows = await repo.active_rows(session, user, now, duty_id, lock=write)
    if not rows:
        raise AppException('当前不在有效值班名单或时段内，请刷新查寝页面', 403)
    row = rows[0]
    return repo.DutyAccess(row.id, row.org_id, row.weekend_friday)
