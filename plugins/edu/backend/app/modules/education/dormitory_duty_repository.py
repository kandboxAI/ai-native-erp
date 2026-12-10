from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from uuid import UUID
from sqlalchemy import delete, func, true, or_, and_
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions, register_related_scope, accessible_org_ids
from app.auth.data_scope import ORG_ACCESS_ALL
from app.framework.datetime_local import LOCAL_TIMEZONE
from app.modules.masterdata.models import MdPerson
from app.modules.user_profile.models import SysUser
from app.modules.organization.models import SysOrg
from .models import EduTeacher
from .dormitory_duty_models import EduDormWeekendDuty as Duty, EduDormWeekendDutyTeacher as Member

VIEW = 'dormitory:duty:view'
MANAGE = 'dormitory:duty:manage'

# 班主任可查看所属组织的值班安排，但不因此获得排班维护或全校查寝权限。
register_related_scope(Duty.__tablename__, lambda table, user:
    true() if user.org_access_mode_code == ORG_ACCESS_ALL else table.org_id.in_(accessible_org_ids(user)))


@dataclass(frozen=True)
class DutyAccess:
    duty_id: UUID
    org_id: UUID
    duty_date: date


async def get(session, duty_id, user, *, write=False):
    conditions = scoped_conditions(Duty, user, VIEW)
    if write:
        conditions += scoped_conditions(Duty, user, MANAGE)
    stmt = select(Duty).where(Duty.id == duty_id, *conditions)
    return (await session.exec(stmt.with_for_update() if write else stmt)).first()


async def list_rows(session, query, user):
    conditions = scoped_conditions(Duty, user, VIEW)
    if query.duty_date:
        start = datetime.combine(query.duty_date, time.min, tzinfo=LOCAL_TIMEZONE)
        conditions.extend([Duty.starts_at < start + timedelta(days=1), Duty.ends_at > start])
    total = (await session.exec(select(func.count()).select_from(Duty).where(*conditions))).one()
    rows = (await session.exec(select(Duty).where(*conditions).order_by(Duty.starts_at.desc(), Duty.id.desc())
        .offset((query.page - 1) * query.page_size).limit(query.page_size))).all()
    editable = set((await session.exec(select(Duty.id).where(Duty.id.in_([r.id for r in rows]),
        *scoped_conditions(Duty, user, MANAGE)))).all()) if rows and MANAGE in user.permissions else set()
    return rows, total, editable


async def members(session, rows):
    if not rows:
        return {}
    found = (await session.exec(select(Member).join(Duty, Duty.id == Member.duty_id).where(
        Duty.id.in_([r.id for r in rows]), Member.org_id == Duty.org_id,
    ).order_by(Member.created_at, Member.id))).all()
    result = {row.id: [] for row in rows}
    for member in found:
        result[member.duty_id].append(member)
    return result


async def school(session, org_id, user):
    return (await session.exec(select(SysOrg).where(SysOrg.id == org_id, SysOrg.is_active.is_(True),
        *scoped_conditions(SysOrg, user, MANAGE)))).first()


async def teachers(session, org_id, ids=None):
    stmt = (select(EduTeacher.id, MdPerson.full_name).join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
        .join(SysUser, SysUser.id == MdPerson.user_id).where(EduTeacher.org_id == org_id,
            EduTeacher.is_active.is_(True), EduTeacher.deleted_at.is_(None), MdPerson.deleted_at.is_(None),
            SysUser.is_active.is_(True), SysUser.deleted_at.is_(None)).order_by(MdPerson.full_name, EduTeacher.id))
    if ids is not None:
        stmt = stmt.where(EduTeacher.id.in_(ids))
    return (await session.exec(stmt)).all()


async def lock_school(session, org_id):
    await session.exec(select(SysOrg.id).where(SysOrg.id == org_id).with_for_update())


async def duplicate(session, org_id, duty_date, exclude_id=None):
    start = datetime.combine(duty_date, time.min, tzinfo=LOCAL_TIMEZONE)
    # 同时保留旧索引的占位检查，避免历史“周五归属、周日开始”的排班引发唯一冲突。
    stmt = select(Duty.id).where(Duty.org_id == org_id, Duty.deleted_at.is_(None),
        or_(Duty.weekend_friday == duty_date, and_(Duty.starts_at >= start, Duty.starts_at < start + timedelta(days=1))))
    if exclude_id:
        stmt = stmt.where(Duty.id != exclude_id)
    return (await session.exec(stmt)).first() is not None


async def overlapping(session, org_id, starts_at, ends_at, exclude_id=None):
    stmt = select(Duty.id).where(Duty.org_id == org_id, Duty.deleted_at.is_(None), Duty.is_active.is_(True),
        Duty.starts_at < ends_at, Duty.ends_at > starts_at)
    if exclude_id:
        stmt = stmt.where(Duty.id != exclude_id)
    return (await session.exec(stmt)).first() is not None


async def save(session, row):
    session.add(row)
    await session.flush()


async def replace_members(session, row, teachers, actor_id):
    existing = (await members(session, [row]))[row.id]
    wanted = {teacher_id for teacher_id, _ in teachers}
    await session.exec(delete(Member).where(Member.duty_id == row.id, Member.teacher_id.not_in(wanted)))
    retained = {m.teacher_id for m in existing}
    for teacher_id, name in teachers:
        if teacher_id not in retained:
            session.add(Member(org_id=row.org_id, duty_id=row.id, teacher_id=teacher_id,
                teacher_name_snapshot=name, created_by=actor_id, updated_by=actor_id))
    await session.flush()


async def active_rows(session, user, now, duty_id=None, *, lock=False):
    if user.party_id is None:
        return []
    stmt = (select(Duty).join(Member, (Member.duty_id == Duty.id) & (Member.org_id == Duty.org_id))
        .join(EduTeacher, EduTeacher.id == Member.teacher_id)
        .join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
        .join(SysUser, SysUser.id == MdPerson.user_id).where(Duty.deleted_at.is_(None), Duty.is_active.is_(True),
            Duty.org_id.in_(select(SysOrg.id).where(SysOrg.is_active.is_(True), SysOrg.deleted_at.is_(None))),
            Duty.starts_at <= now, Duty.ends_at > now, EduTeacher.party_id == user.party_id,
            EduTeacher.org_id == Duty.org_id,
            EduTeacher.is_active.is_(True), EduTeacher.deleted_at.is_(None),
            MdPerson.user_id == user.user_id, MdPerson.deleted_at.is_(None),
            SysUser.is_active.is_(True), SysUser.deleted_at.is_(None)))
    if duty_id:
        stmt = stmt.where(Duty.id == duty_id)
    if lock:
        stmt = stmt.with_for_update(read=True, of=Duty)
    return (await session.exec(stmt.order_by(Duty.starts_at, Duty.id))).unique().all()
