"""手机收发查询、名单快照与带锁状态变更。"""
import secrets
from uuid import UUID
from sqlalchemy import func, or_
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions, resolve_effective_data_scope, register_related_scope, org_column_scope_condition
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, format_display_datetime
from app.framework.db.models import utc_now
from app.modules.masterdata.models import MdPerson
from .models import EduClass, EduStudent, EduClassMember, EduClassHeadTeacher, EduTeacher
from .phone_models import EduPhoneBatch, EduPhoneRecord, EduPhoneWindowSetting
from .phone_schemas import PhoneWindows
from app.modules.organization.models import SysOrg

def phone_head_class_ids(user):
    """手机收发关联范围只认当前班主任任职，单纯任课不获得出码资格。"""
    today = local_now().date()
    return select(EduClass.id).join(
        EduClassHeadTeacher, (EduClassHeadTeacher.class_id == EduClass.id) & (EduClassHeadTeacher.org_id == EduClass.org_id),
    ).join(EduTeacher, (EduTeacher.id == EduClassHeadTeacher.teacher_id) & (EduTeacher.org_id == EduClass.org_id)).where(
        EduClass.deleted_at.is_(None), EduClass.is_active.is_(True),
        EduTeacher.party_id == user.party_id, EduTeacher.is_active.is_(True), EduTeacher.deleted_at.is_(None),
        EduClassHeadTeacher.valid_from <= today,
        or_(EduClassHeadTeacher.valid_to.is_(None), EduClassHeadTeacher.valid_to > today))


def phone_class_conditions(user, permission):
    if resolve_effective_data_scope(user, permission) != 'related':
        return scoped_conditions(EduClass, user, permission)
    conditions = scoped_conditions(EduClass, user)
    conditions.append(EduClass.id.in_(phone_head_class_ids(user)))
    org_scope = org_column_scope_condition(EduClass.org_id, user, permission)
    if org_scope is not None:
        conditions.append(org_scope)
    return conditions


register_related_scope("edu_stu_phone_batch", lambda t, u: t.class_id.in_(phone_head_class_ids(u)))


async def require_class(session, class_id, user, permission, lock=False):
    stmt = select(EduClass).where(EduClass.id == class_id, *phone_class_conditions(user, permission))
    row = (await session.exec(stmt.with_for_update() if lock else stmt)).first()
    if row is None:
        raise AppException("班级不存在或无权操作该班级手机收发", status_code=404)
    return row


async def teacher_name(session, class_id, day):
    rows = (await session.exec(select(MdPerson.full_name).join(EduTeacher, EduTeacher.party_id == MdPerson.party_id).join(EduClassHeadTeacher, EduClassHeadTeacher.teacher_id == EduTeacher.id).where(EduClassHeadTeacher.class_id == class_id, EduClassHeadTeacher.valid_from <= day, or_(EduClassHeadTeacher.valid_to.is_(None), EduClassHeadTeacher.valid_to > day), EduTeacher.deleted_at.is_(None), MdPerson.deleted_at.is_(None)).order_by(MdPerson.full_name))).all()
    return "、".join(dict.fromkeys(rows)) or "未设置班主任"


async def options(session, user, keyword=""):
    stmt = select(EduClass).where(*phone_class_conditions(user, "phone:list"))
    if keyword:
        stmt = stmt.where(or_(EduClass.class_name.ilike(f"%{keyword}%"), EduClass.class_no.ilike(f"%{keyword}%")))
    classes = (await session.exec(stmt.order_by(EduClass.class_name, EduClass.id).limit(200))).all()
    return [{"value": str(row.id), "label": row.class_name, "teacher": await teacher_name(session, row.id, local_now().date())} for row in classes]


def summary(row, records):
    collected = [r for r in records if r.collected_at]
    ends_at = row.window_ends_at
    active = ends_at is not None and local_now() < ends_at
    return {"id": str(row.id), "batch_no": row.batch_no, "date": row.batch_date,
            "class_id": str(row.class_id), "class_name": row.class_name,
            "session": row.session_code, "action": "collect", "teacher": row.teacher_name,
            "status": "active" if active else "closed",
            "expected_count": len(records), "collected_count": len(collected),
            "returned_count": sum(r.returned_at is not None for r in collected),
            "pending_count": len(records) - len(collected), "remark": row.remark,
            "created_at": format_display_datetime(row.created_at),
            "closed_at": format_display_datetime(None if active else row.closed_at or ends_at)}


def record_item(row):
    return {"student": str(row.student_id), "student_id": str(row.student_id),
            "student_name": row.student_name, "student_no": row.student_no,
            "collected_at": format_display_datetime(row.collected_at),
            "returned_at": format_display_datetime(row.returned_at),
            "scanned_at": format_display_datetime(row.collected_at), "source": row.collect_source,
            "collect_source": row.collect_source, "return_source": row.return_source,
            "collected_by": str(row.collected_by) if row.collected_by else None,
            "returned_by": str(row.returned_by) if row.returned_by else None, "remark": row.remark}


async def records(session, batch_id):
    return (await session.exec(select(EduPhoneRecord).where(EduPhoneRecord.batch_id == batch_id).order_by(EduPhoneRecord.student_no, EduPhoneRecord.id))).all()


async def require_batch(session, batch_id, user, permission, lock=False):
    stmt = select(EduPhoneBatch).where(EduPhoneBatch.id == batch_id, *scoped_conditions(EduPhoneBatch, user, permission))
    row = (await session.exec(stmt.with_for_update() if lock else stmt)).first()
    if row is None:
        raise AppException("手机批次不存在或无权操作", status_code=404)
    await require_class(session, row.class_id, user, permission)
    return row


async def detail(session, batch_id, user, permission="phone:detail"):
    row = await require_batch(session, batch_id, user, permission)
    items = await records(session, row.id)
    result = summary(row, items)
    result.update({"roster": [record_item(r) for r in items],
                   "scans": [record_item(r) for r in items if r.collected_at]})
    return result


async def update_missing_reason(session, batch_id, student_id, reason, user):
    batch = await require_batch(session, batch_id, user, "phone:detail", lock=True)
    record = (await session.exec(select(EduPhoneRecord).where(
        EduPhoneRecord.batch_id == batch.id,
        EduPhoneRecord.student_id == student_id,
    ).with_for_update())).first()
    if record is None:
        raise AppException("手机批次学生记录不存在", status_code=404)
    if record.collected_at is not None:
        raise AppException("学生已上交，不能填写未上交原因", status_code=409)
    record.remark = reason
    record.updated_at = utc_now()
    record.updated_by = user.user_id
    session.add(record)
    await session.flush()
    return record_item(record)


async def list_batches(session, params, user):
    stmt = select(EduPhoneBatch).where(*scoped_conditions(EduPhoneBatch, user, "phone:list"),
        EduPhoneBatch.class_id.in_(select(EduClass.id).where(*phone_class_conditions(user, "phone:list"))))
    if params.keyword:
        term = f"%{params.keyword}%"
        stmt = stmt.where(or_(EduPhoneBatch.batch_no.ilike(term), EduPhoneBatch.class_name.ilike(term), EduPhoneBatch.teacher_name.ilike(term)))
    for field, value in (("class_id", params.class_id), ("batch_date", params.date), ("session_code", params.session)):
        if value is not None:
            stmt = stmt.where(getattr(EduPhoneBatch, field) == value)
    now = local_now()
    if params.class_id and params.date and not params.keyword and params.date <= now.date():
        klass = await require_class(session, params.class_id, user, "phone:list")
        return await daily_batches(session, stmt, params, klass, now)
    if params.status == "active":
        stmt = stmt.where(EduPhoneBatch.window_ends_at > now)
    elif params.status == "closed":
        stmt = stmt.where(or_(EduPhoneBatch.window_ends_at.is_(None), EduPhoneBatch.window_ends_at <= now))
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (await session.exec(stmt.order_by(EduPhoneBatch.batch_date.desc(), EduPhoneBatch.created_at.desc(), EduPhoneBatch.id).offset((params.page-1)*params.page_size).limit(params.page_size))).all()
    grouped = {}
    if rows:
        for record in (await session.exec(select(EduPhoneRecord).where(EduPhoneRecord.batch_id.in_([r.id for r in rows])))).all():
            grouped.setdefault(record.batch_id, []).append(record)
    return {"items": [summary(row, grouped.get(row.id, [])) for row in rows], "total": total,
            "page": params.page, "page_size": params.page_size}


async def daily_batches(session, statement, params, klass, now):
    batches = (await session.exec(statement.order_by(EduPhoneBatch.created_at.desc()))).all()
    windows = await get_windows(session, await school_id(session, klass.org_id))
    teacher = await teacher_name(session, klass.id, params.date)
    expected_count = None
    items = []
    for key, start, end in windows.windows_on(params.date, now.tzinfo):
        if params.session and key != params.session:
            continue
        existing = [batch for batch in batches if batch.session_code == key]
        if existing:
            items.extend([summary(batch, await records(session, batch.id)) for batch in existing])
        else:
            if expected_count is None:
                expected_count = (await session.exec(
                    select(func.count()).select_from(class_roster(klass, params.date).subquery())
                )).one()
            items.append({
                "id": f"{klass.id}:{params.date}:{key}", "is_empty": True, "batch_no": "—",
                "class_id": str(klass.id), "class_name": klass.class_name, "date": params.date,
                "session": key, "teacher": teacher, "collected_count": 0, "expected_count": expected_count, "pending_count": expected_count,
                "status": "scheduled" if now < start else "active" if now < end else "closed",
            })
    filtered = [item for item in items if not params.status or item["status"] == params.status]
    offset = (params.page - 1) * params.page_size
    return {"items": filtered[offset:offset + params.page_size], "total": len(filtered),
            "page": params.page, "page_size": params.page_size}


def own_phone_conditions(user):
    """本人的教育身份与可访问组织；不采用监护关系，也不依赖创建人。"""
    conditions = [EduStudent.party_id == user.party_id, EduStudent.deleted_at.is_(None)]
    org_scope = org_column_scope_condition(EduStudent.org_id, user, "phone:submit")
    if org_scope is not None:
        conditions.append(org_scope)
    return conditions


async def my_records(session, params, user):
    if user.party_id is None:
        return {"items": [], "total": 0, "page": params.page, "page_size": params.page_size}
    statement = select(EduPhoneRecord, EduPhoneBatch).join(
        EduPhoneBatch, EduPhoneBatch.id == EduPhoneRecord.batch_id,
    ).join(EduStudent, EduStudent.id == EduPhoneRecord.student_id).where(
        *own_phone_conditions(user),
        EduPhoneRecord.org_id == EduStudent.org_id,
        EduPhoneBatch.org_id == EduStudent.org_id,
        EduPhoneRecord.collected_at.is_not(None),
    )
    total = (await session.exec(select(func.count()).select_from(statement.subquery()))).one()
    rows = (await session.exec(statement.order_by(
        EduPhoneRecord.collected_at.desc(), EduPhoneRecord.id.desc(),
    ).offset((params.page - 1) * params.page_size).limit(params.page_size))).all()
    items = [{
        "id": str(record.id), "batch_id": str(batch.id),
        "batch_no": batch.batch_no, "class_name": batch.class_name,
        "date": batch.batch_date, "session": batch.session_code,
        "collected_at": format_display_datetime(record.collected_at),
        "returned_at": format_display_datetime(record.returned_at),
    } for record, batch in rows]
    return {"items": items, "total": total, "page": params.page, "page_size": params.page_size}



async def school_id(session, org_id):
    current = org_id
    seen = set()
    while current and current not in seen:
        seen.add(current)
        org = await session.get(SysOrg, current)
        if org is None or org.deleted_at is not None:
            break
        if org.org_type_code == "school":
            return org.id
        current = org.parent_id
    return org_id


async def get_windows(session, school):
    row = (await session.exec(select(EduPhoneWindowSetting).where(EduPhoneWindowSetting.org_id == school))).first()
    return PhoneWindows.model_validate(row, from_attributes=True) if row else PhoneWindows()


async def save_windows(session, school, windows, user):
    values = windows.model_dump()
    statement = insert(EduPhoneWindowSetting).values(
        org_id=school, **values, created_by=user.user_id, updated_by=user.user_id,
    ).on_conflict_do_update(
        index_elements=[EduPhoneWindowSetting.org_id],
        set_={**values, "updated_by": user.user_id, "updated_at": utc_now()},
    )
    await session.exec(statement)


def class_roster(klass, day):
    return select(EduStudent, MdPerson).join(
        EduClassMember, EduClassMember.student_id == EduStudent.id,
    ).join(MdPerson, MdPerson.party_id == EduStudent.party_id).where(
        EduClassMember.class_id == klass.id, EduClassMember.org_id == klass.org_id,
        EduStudent.org_id == klass.org_id, EduStudent.deleted_at.is_(None), MdPerson.deleted_at.is_(None),
        EduStudent.is_active.is_(True), EduStudent.status_code == "enrolled",
        EduClassMember.valid_from <= day, or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > day),
    ).distinct().order_by(EduStudent.student_no)


def active_window(windows, now):
    for key, start, end in windows.windows_on(now.date(), now.tzinfo):
        if start <= now < end:
            return key, start, end
        if now < start:
            raise AppException(f"当前不在手机上交时段，下次开放：今天 {start:%H:%M}", status_code=409)
    raise AppException(f"当前不在手机上交时段，下次开放：明天 {windows.morning:%H:%M}", status_code=409)


async def scan_class(session, class_id, user, now):
    if user.party_id is None:
        raise AppException("当前账号未绑定本班学生本人", status_code=403)
    klass = (await session.exec(select(EduClass).where(
        EduClass.id == class_id, EduClass.deleted_at.is_(None),
    ).with_for_update())).first()
    if klass is None:
        raise AppException("班级二维码无效", status_code=404)
    roster = class_roster(klass, now.date())
    own = (await session.exec(roster.where(*own_phone_conditions(user)))).first()
    if own is None:
        raise AppException("当前账号未绑定本班学生本人", status_code=403)
    student, person = own
    windows = await get_windows(session, await school_id(session, klass.org_id))
    key, start, end = active_window(windows, now)
    batch = (await session.exec(select(EduPhoneBatch).where(
        EduPhoneBatch.class_id == klass.id, EduPhoneBatch.batch_date == now.date(),
        EduPhoneBatch.session_code == key, EduPhoneBatch.window_ends_at.is_not(None),
    ))).first()
    if batch is None:
        batch = EduPhoneBatch(
            org_id=klass.org_id, batch_no="PHB-" + secrets.token_hex(12).upper(),
            class_id=klass.id, class_name=klass.class_name, batch_date=now.date(), session_code=key,
            teacher_name=await teacher_name(session, klass.id, now.date()),
            window_starts_at=start, window_ends_at=end, qr_nonce=secrets.token_urlsafe(24),
        )
        session.add(batch)
        await session.flush()
        for member, identity in (await session.exec(roster)).all():
            session.add(EduPhoneRecord(
                org_id=klass.org_id, batch_id=batch.id, student_id=member.id,
                student_name=identity.full_name, student_no=member.student_no,
            ))
        await session.flush()
    elif batch.window_starts_at != start:
        # 调整当天窗口时沿用同一批次及去重记录。
        batch.window_starts_at, batch.window_ends_at = start, end
        batch.updated_at = now
        session.add(batch)
    record = (await session.exec(select(EduPhoneRecord).where(
        EduPhoneRecord.batch_id == batch.id, EduPhoneRecord.student_id == student.id,
        EduPhoneRecord.org_id == klass.org_id,
    ))).first()
    if record is not None and record.collected_at is not None:
        return {"duplicated": True, "record": record_item(record)}
    if record is None:
        record = EduPhoneRecord(
            org_id=klass.org_id, batch_id=batch.id, student_id=student.id,
            student_name=person.full_name, student_no=student.student_no,
        )
    record.collected_at, record.collected_by, record.collect_source = now, user.user_id, "scan"
    record.updated_at, record.updated_by = now, user.user_id
    session.add(record)
    await session.flush()
    return {"duplicated": False, "record": record_item(record)}
