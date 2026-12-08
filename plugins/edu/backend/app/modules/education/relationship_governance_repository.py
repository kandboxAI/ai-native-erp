"""成员/班主任关系的事务、范围、有效期及历史保护；不含任课规则。"""
from datetime import date

from sqlalchemy import or_, text
from sqlmodel import select

from app.auth.scope_filters import ensure_org_access, scoped_conditions
from app.core.exceptions import AppException
from app.framework.crud.repository import CONCURRENCY_TOKEN_FIELD
from app.framework.db.models import utc_now
from app.framework.db.tenant import get_tenant_schema
from .models import EduClass, EduClassHeadTeacher, EduClassMember, EduStudent, EduTeacher

MAX_RELATIONS = 200


async def lock_relationships(session):
    # Acquire before any student/class/relation row lock in all governed writers.
    # This first governance version serializes these relatively rare writes per
    # tenant; other teaching/attendance/financial writes are unaffected.
    if session.get_bind().dialect.name == 'postgresql':
        schema = get_tenant_schema()
        if not schema:
            raise AppException('缺少租户上下文', status_code=403)
        await session.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))'),
                              {'key': f'education:class-relationships:{schema}'})


async def create_pending(repo, session, payload, user):
    data = await repo._run_payload_normalizer(repo.create_payload_normalizer, session, payload, user, is_create=True)
    repo._stamp_create(data, user)
    row = repo.table_model(**data)
    session.add(row)
    await session.flush()
    return row


async def update_pending(repo, session, item_id, payload, user):
    row = (await session.exec(repo._scoped_detail_statement(str(item_id), user,
        action='update', for_update=True))).one_or_none()
    if row is None:
        return None
    data = dict(payload)
    expected = data.pop(CONCURRENCY_TOKEN_FIELD, None)
    data = await repo._run_payload_normalizer(repo.update_payload_normalizer, session,
                                            data, user, entity=row, is_create=False)
    repo._assert_not_stale(row, expected)
    repo._stamp_update(data, user)
    for key, value in data.items():
        setattr(row, key, value)
    session.add(row)
    await session.flush()
    return row


async def scoped_parent(session, model, item_id, user, permission):
    if permission not in user.permissions:
        raise AppException('缺少关系维护权限', status_code=403)
    row = (await session.exec(select(model).where(model.id == item_id,
        *scoped_conditions(model, user, permission)).with_for_update(read=True))).one_or_none()
    if row is None:
        raise AppException('关联资料不存在或无权维护', status_code=404)
    return row


async def validate_references(session, table, data, user, permission, *, trusted_member=False, allow_inactive=False):
    klass = await scoped_parent(session, EduClass, data['class_id'], user, permission)
    if not klass.is_active and not allow_inactive:
        raise AppException('班级已停用，不能新增或调整关系', status_code=409)
    ensure_org_access(user, klass.org_id, permission)
    # A relationship belongs to its class, not to the account primary campus.
    data['org_id'] = klass.org_id
    model, key = (EduStudent, 'student_id') if table is EduClassMember else (EduTeacher, 'teacher_id')
    if trusted_member and table is EduClassMember:
        # The caller already authorized and locked this student, including a new
        # related-scope student whose first membership does not exist yet.
        target = await session.get(model, data[key])
        if target is None or target.deleted_at is not None:
            raise AppException('关联资料不存在或无权维护', status_code=404)
    else:
        target = await scoped_parent(session, model, data[key], user, permission)
    if not target.is_active and not allow_inactive:
        raise AppException('关联学生或教师已停用，不能新增或调整关系', status_code=409)
    if table is EduClassHeadTeacher and not allow_inactive:
        from .organization_rules import school_family_ids
        if target.org_id not in await school_family_ids(session, klass.org_id):
            raise AppException('班主任须属于班级所在学校，可选择本校或本校校区的在任教师', status_code=409)
    return klass


async def head_teacher_identity(session, teacher_id, user, permission):
    """任职已校验后读取并锁定本次可维护的教师身份。"""
    return (await session.exec(select(EduTeacher).where(EduTeacher.id == teacher_id,
        *scoped_conditions(EduTeacher, user, permission)).with_for_update())).one_or_none()


async def mark_head_teacher(session, teacher, actor_id):
    teacher.is_head_teacher = True
    teacher.updated_at, teacher.updated_by = utc_now(), actor_id
    session.add(teacher)
    await session.flush()


async def has_overlap(session, table, data, item_id=None):
    start, end = data['valid_from'], data.get('valid_to')
    if end is not None and end <= start:
        raise AppException('结束日期必须晚于开始日期（有效期左闭右开）', status_code=422)
    stmt = select(table.id)
    if table is EduClassHeadTeacher:
        stmt = stmt.where(table.class_id == data['class_id'], table.teacher_id == data['teacher_id'])
    else:
        # 角色是在班记录的属性。同班不分角色去重，不同教学班仍可并行。
        target_class = await session.get(EduClass, data['class_id'])
        duplicate = table.class_id == data['class_id']
        if target_class.class_type_code == 'administrative':
            administrative = select(EduClass.id).where(EduClass.class_type_code == 'administrative')
            duplicate = or_(duplicate, table.class_id.in_(administrative))
        stmt = stmt.where(table.student_id == data['student_id'], duplicate)
    stmt = stmt.where(or_(table.valid_to.is_(None), table.valid_to > start))
    if end is not None:
        stmt = stmt.where(table.valid_from < end)
    if item_id is not None:
        stmt = stmt.where(table.id != item_id)
    return (await session.exec(stmt.limit(1))).first() is not None


async def require_no_overlap(session, table, data, item_id=None):
    if await has_overlap(session, table, data, item_id):
        # Includes hidden conflicts, returns no IDs or names and never claims
        # that a scope-limited empty page establishes absence of impact.
        raise AppException('关系有效期重叠，请先结束已有关系或调整生效日期', status_code=409)
    if table is EduClassHeadTeacher and data.get('category_code') == 'full_time_first':
        stmt = select(table.id).where(table.teacher_id == data['teacher_id'],
            table.category_code == 'full_time_first',
            or_(table.valid_to.is_(None), table.valid_to > data['valid_from']))
        if data.get('valid_to') is not None:
            stmt = stmt.where(table.valid_from < data['valid_to'])
        if item_id is not None:
            stmt = stmt.where(table.id != item_id)
        if (await session.exec(stmt.limit(1))).first() is not None:
            raise AppException('该教师在此期间已有专职首班，请将其他班级设为次班或调整任职有效期', status_code=409)


def protect_history(table, data, existing=None, *, today=None, deleting=False):
    today = today or date.today()
    if existing is None:
        if data['valid_from'] < today:
            raise AppException('历史关系不能通过基础资料补写，请保留原始记录', status_code=409)
        return
    if existing.valid_from < today:
        identity = ['org_id', 'class_id', 'valid_from'] + (
            ['student_id', 'member_role_code'] if table is EduClassMember else ['teacher_id', 'category_code'])
        closed = existing.valid_to is not None and existing.valid_to <= today
        if deleting or closed or any(data.get(key) != getattr(existing, key) for key in identity):
            raise AppException('历史关系不能覆盖或删除，请保留原记录并办理后续变更', status_code=409)
        if data.get('valid_to') is not None and data['valid_to'] < today:
            raise AppException('不能追溯缩短已发生的关系有效期', status_code=409)
    elif not deleting and data['valid_from'] < today:
        raise AppException('不能将关系调整到过去日期', status_code=409)


async def sync_relationship(session, table, *, owner, value_column, new_value,
                            org_id, actor_id, user, permission, start=None, extra=None, today=None,
                            authorized_member=None):
    await lock_relationships(session)
    today = today or date.today()
    start = start or today
    trusted_member = (table is EduClassMember and authorized_member is not None and
                      authorized_member.id == owner.get('student_id'))
    if table is EduClassMember:
        if not trusted_member:
            await scoped_parent(session, EduStudent, owner['student_id'], user, permission)
    else:
        await scoped_parent(session, EduClass, owner['class_id'], user, permission)
    conditions = [getattr(table, key) == value for key, value in owner.items()]
    rows = (await session.exec(select(table).where(*conditions,
        or_(table.valid_to.is_(None), table.valid_to > start))
        .order_by(table.valid_from, table.id).limit(MAX_RELATIONS + 1))).all()
    if len(rows) > MAX_RELATIONS:
        raise AppException('关系数量超出本次安全处理范围，请分批核对', status_code=409)
    current = [row for row in rows if row.valid_from <= start]
    future = [row for row in rows if row.valid_from > start]
    matching = [row for row in current if getattr(row, value_column) == new_value
                and all(getattr(row, key) == value for key, value in (extra or {}).items())]
    if new_value is not None and matching:
        await validate_references(session, table, matching[0].model_dump(), user, permission,
                                  trusted_member=trusted_member, allow_inactive=True)
        await require_no_overlap(session, table, matching[0].model_dump(), matching[0].id)
        return  # Keep existing finite end and all future arrangements.
    if len(current) > 1:
        raise AppException('当前存在多条关系，请在关系明细中逐项处理，不能由单选字段覆盖', status_code=409)
    ends = [row.valid_to for row in current if row.valid_to is not None]
    ends.extend(row.valid_from for row in future)
    end = min(ends) if ends else None
    for row in current:
        if row.valid_from < start:
            row.valid_to = start
            row.updated_at, row.updated_by = utc_now(), actor_id
            session.add(row)
        else:
            await session.delete(row)  # Only the same-day, not-yet-historical segment.
    await session.flush()
    if new_value is None:
        return
    data = dict(org_id=org_id, **owner, **{value_column: new_value},
                **(extra or {}), valid_from=start, valid_to=end)
    await validate_references(session, table, data, user, permission,
                              trusted_member=trusted_member)
    await require_no_overlap(session, table, data)
    session.add(table(**data, created_by=actor_id, updated_by=actor_id))
    await session.flush()


async def close_relationships(session, table, owner, actor_id, *, today=None):
    today = today or date.today()
    conditions = [getattr(table, key) == value for key, value in owner.items()]
    rows = (await session.exec(select(table).where(*conditions,
        or_(table.valid_to.is_(None), table.valid_to > today)).limit(MAX_RELATIONS + 1))).all()
    if len(rows) > MAX_RELATIONS:
        raise AppException('关系数量超出本次安全处理范围，请分批核对', status_code=409)
    for row in rows:
        if row.valid_from >= today:
            await session.delete(row)
        else:
            row.valid_to = today
            row.updated_at, row.updated_by = utc_now(), actor_id
            session.add(row)
    await session.flush()


async def class_has_members(session, class_id, *, include_history=False):
    stmt = select(EduClassMember.id).where(EduClassMember.class_id == class_id)
    if not include_history:
        stmt = stmt.where(or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > date.today()))
    return (await session.exec(stmt.limit(1))).first() is not None


async def class_has_heads(session, class_id):
    return (await session.exec(select(EduClassHeadTeacher.id).where(
        EduClassHeadTeacher.class_id == class_id).limit(1))).first() is not None
