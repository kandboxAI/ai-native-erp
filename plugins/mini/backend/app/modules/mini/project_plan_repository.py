"""草案仅对创建人开放，在组织权限内读写，原始计划不进入列表。"""
from sqlmodel import select
from sqlalchemy import func
from app.modules.masterdata.models import MdPerson

from app.auth.scope_filters import scoped_conditions
from app.framework.db.models import utc_now
from .models import ProjectPlanDraft as Draft, ProjectDraftMember as Member, SampleEmployee, SampleProject


def filters(scope):
    conditions = [*scoped_conditions(Draft, scope.user, "mini:access"), Draft.created_by == scope.user_id]
    if scope.selected_org_id is not None:
        conditions.append(Draft.org_id == scope.selected_org_id)
    return conditions


async def catalog(session, scope, page, size):
    total = (await session.exec(select(func.count()).select_from(Draft).where(*filters(scope)))).one()
    query = select(Draft.id, Draft.org_id, Draft.project_name, Draft.revision,
                   Draft.project_id, Draft.updated_at).where(*filters(scope)).order_by(
        Draft.updated_at.desc(), Draft.id.desc()).offset((page - 1) * size).limit(size + 1)
    rows = (await session.exec(query)).all()
    return {"items": [dict(r._mapping) for r in rows[:size]], "has_more": len(rows) > size, "total": total}


async def member_labels(session, org_id, members):
    if not members:
        return {}
    query = select(SampleEmployee.id, SampleEmployee.employee_no, MdPerson.full_name).join(
        MdPerson, MdPerson.party_id == SampleEmployee.party_id).where(
        SampleEmployee.org_id == org_id, SampleEmployee.deleted_at.is_(None), MdPerson.deleted_at.is_(None),
        SampleEmployee.id.in_([m.employee_id for m in members]))
    names = {identity: f"{name}（{number}）" for identity, number, name in (await session.exec(query)).all()}
    return {m.ref: names.get(m.employee_id, "已失效成员") for m in members}


async def get(session, scope, identity, *, lock):
    query = select(Draft).where(*filters(scope), Draft.id == identity)
    return (await session.exec(query.with_for_update() if lock else query.with_for_update(read=True))).first()


async def version(session, scope, identity):
    query = select(Draft.id, Draft.revision, Draft.project_id).where(*filters(scope), Draft.id == identity)
    return (await session.exec(query)).first()


async def receipt(session, scope, request_no):
    query = select(Draft.id, Draft.revision, Draft.project_id).where(
        *filters(scope), Draft.request_no == request_no)
    return (await session.exec(query)).first()


async def members(session, draft):
    query = select(Member).where(Member.org_id == draft.org_id, Member.draft_id == draft.id,
                                 Member.valid_from <= utc_now(), Member.valid_to.is_(None)).order_by(Member.member_no)
    return (await session.exec(query)).all()


async def active_members(session, org_id, ids):
    if not ids:
        return set()
    query = select(SampleEmployee.id).where(
        SampleEmployee.org_id == org_id, SampleEmployee.deleted_at.is_(None),
        SampleEmployee.employment_status_code == "active", SampleEmployee.id.in_(ids))
    return set((await session.exec(query.with_for_update(read=True))).all())


async def name_exists(session, org_id, name):
    query = select(SampleProject.id).where(SampleProject.org_id == org_id,
        SampleProject.deleted_at.is_(None), SampleProject.project_name == name)
    return (await session.exec(query)).first() is not None


async def save(session, draft, user_id, *, current=(), wanted=None):
    now = utc_now()
    draft.updated_at, draft.updated_by = now, user_id
    session.add(draft)
    if wanted is not None:
        previous = {row.member_no: row.employee_id for row in current}
        for row in current:
            if wanted.get(row.member_no) != row.employee_id:
                row.valid_to = row.updated_at = now
                row.updated_by = user_id
                session.add(row)
        await session.flush()
        for ref, employee_id in wanted.items():
            if previous.get(ref) != employee_id:
                session.add(Member(org_id=draft.org_id, draft_id=draft.id, member_no=ref,
                                   employee_id=employee_id, valid_from=now, created_by=user_id, updated_by=user_id))
    await session.flush()


async def insert(session, rows):
    session.add_all(rows)
    await session.flush()


async def sources(session, draft):
    from .models import ProjectDraftSource as Source
    return (await session.exec(select(Source).where(
        Source.draft_id == draft.id, Source.org_id == draft.org_id,
        Source.created_by == draft.created_by).order_by(Source.created_at))).all()
