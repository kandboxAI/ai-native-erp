"""学生考勤名单、统计及事务保存；SQL/ORM 仅在仓储执行。"""
from datetime import datetime, time
from uuid import UUID

from sqlalchemy import func, or_
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE, local_now, parse_datetime_input, format_display_datetime
from app.framework.db.models import utc_now
from app.modules.dictionary.models import SysDict
from app.modules.dictionary_item.models import SysDictItem
from app.modules.masterdata.models import MdPerson
from app.modules.student_leave.models import EduLeaveRequest
from app.modules.user_profile.models import SysUser
from .models import EduAttendanceSession, EduAttendanceRecord, EduClass, EduClassMember, EduStudent, EduScheduleEntry, EduCourseOffering, EduTimeSlot
from .scope import staff_class_ids

CODES = ("present", "absent", "late", "early_leave", "on_leave")


def checked_time(item):
    value = getattr(item, "checked_at", None)
    if value:
        return value
    return datetime.combine(item.session_date or local_now().date(), time(8), tzinfo=LOCAL_TIMEZONE)


def event_time(row):
    parsed = parse_datetime_input(row.flex_form.get("checked_at"))
    if parsed:
        return parsed
    taken = parse_datetime_input(row.taken_at)
    return taken if taken.date() == row.session_date else datetime.combine(row.session_date, time(8), tzinfo=LOCAL_TIMEZONE)


def session_status(row):
    return row.flex_form.get("status", "confirmed")


def covers(leave, at):
    return leave.status_code in {"approved", "returned"} and leave.from_at <= at < leave.to_at and (leave.returned_at is None or at < leave.returned_at)


async def dictionaries(session, code):
    rows = (await session.exec(select(SysDictItem.item_code, SysDictItem.item_name).join(SysDict, SysDict.id == SysDictItem.dict_id).where(SysDict.dict_code == code, SysDict.is_active.is_(True), SysDict.deleted_at.is_(None), SysDictItem.is_active.is_(True), SysDictItem.deleted_at.is_(None)).order_by(SysDictItem.sort_no, SysDictItem.item_code))).all()
    return [{"value": key, "label": label} for key, label in rows]


async def options(session, user, keyword=""):
    stmt = select(EduClass).where(*scoped_conditions(EduClass, user, "attendance:list"))
    if keyword:
        stmt = stmt.where(or_(EduClass.class_name.ilike(f"%{keyword}%"), EduClass.class_no.ilike(f"%{keyword}%")))
    rows = (await session.exec(stmt.order_by(EduClass.class_name, EduClass.id).limit(200))).all()
    return {"classes": [{"id": str(row.id), "class_name": row.class_name, "class_no": row.class_no} for row in rows], "session_types": await dictionaries(session, "edu_attendance_session_type"), "attendance_statuses": await dictionaries(session, "edu_attendance_status")}


async def require_class(session, class_id, user, permission, lock=False):
    stmt = select(EduClass).where(EduClass.id == class_id, *scoped_conditions(EduClass, user, permission))
    if permission != "attendance:list" and resolve_effective_data_scope(user, permission) == "related":
        stmt = stmt.where(EduClass.id.in_(staff_class_ids(user)))
    row = (await session.exec(stmt.with_for_update() if lock else stmt)).first()
    if row is None:
        raise AppException("班级不存在或无权操作该班级考勤", status_code=404)
    return row


async def members(session, klass, day, user, permission):
    stmt = select(EduStudent, MdPerson).join(EduClassMember, EduClassMember.student_id == EduStudent.id).join(MdPerson, MdPerson.party_id == EduStudent.party_id).where(EduClassMember.class_id == klass.id, EduClassMember.org_id == klass.org_id, EduStudent.org_id == klass.org_id, EduClassMember.valid_from <= day, or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > day), *scoped_conditions(EduStudent, user, permission), MdPerson.deleted_at.is_(None)).distinct().order_by(EduStudent.student_no)
    return (await session.exec(stmt)).all()


async def find_session(session, item, day):
    stmt = select(EduAttendanceSession).where(EduAttendanceSession.class_id == item.class_id, EduAttendanceSession.session_date == day, EduAttendanceSession.session_type_code == item.session_type_code)
    for name in ("time_slot_id", "schedule_entry_id"):
        value = getattr(item, name)
        column = getattr(EduAttendanceSession, name)
        stmt = stmt.where(column == value if value else column.is_(None))
    rows = (await session.exec(stmt.order_by(EduAttendanceSession.created_at))).all()
    if len(rows) > 1:
        raise AppException("同一场次存在重复历史记录，请先清理重复场次", status_code=409)
    return rows[0] if rows else None


async def leaves(session, student_ids, org_id):
    if not student_ids:
        return []
    return (await session.exec(select(EduLeaveRequest).where(EduLeaveRequest.student_id.in_(student_ids), EduLeaveRequest.org_id == org_id, EduLeaveRequest.status_code.in_(["approved", "returned"])).order_by(EduLeaveRequest.from_at.desc(), EduLeaveRequest.id))).all()


def matched_leave(rows, student_id, at):
    return next((row for row in rows if row.student_id == student_id and covers(row, at)), None)


async def roster(session, item, user):
    klass = await require_class(session, item.class_id, user, "attendance:list")
    at = checked_time(item)
    found = await find_session(session, item, at.date())
    roster_rows = await members(session, klass, at.date(), user, "attendance:list")
    existing = {r.student_id: r for r in (await session.exec(select(EduAttendanceRecord).where(EduAttendanceRecord.session_id == found.id, EduAttendanceRecord.org_id == klass.org_id))).all()} if found else {}
    approved = await leaves(session, [stu.id for stu, _ in roster_rows], klass.org_id)
    items = []
    for stu, person in roster_rows:
        old = existing.get(stu.id)
        leave = matched_leave(approved, stu.id, at)
        stored = old.attendance_status_code if old else "present"
        if old and old.leave_request_id and not leave:
            stored = old.flex_form.get("before_leave", {}).get("attendance_status_code", "present")
        items.append({"student_id": str(stu.id), "student_no": stu.student_no, "full_name": person.full_name, "attendance_status_code": "on_leave" if leave else stored, "remark": old.remark if old else None, "can_use_in_portrait": old.can_use_in_portrait if old else True, "leave_request_id": str(leave.id) if leave else None, "leave_reason": leave.reason if leave else None})
    return {"session_id": str(found.id) if found else None, "class_id": str(klass.id), "class_name": klass.class_name, "checked_at": format_display_datetime(at), "status": session_status(found) if found else "draft", "updated_at": found.updated_at.isoformat() if found else None, "list": items}


async def validate_identity(session, klass, item):
    allowed = {option["value"] for option in await dictionaries(session, "edu_attendance_session_type")}
    if item.session_type_code not in allowed:
        raise AppException("考勤场次类型无效", status_code=400)
    if item.time_slot_id:
        slot = await session.get(EduTimeSlot, item.time_slot_id)
        if slot is None or slot.org_id != klass.org_id or slot.deleted_at is not None or not slot.is_active:
            raise AppException("节次不存在或不属于当前学校", status_code=400)
    if item.schedule_entry_id:
        entry = await session.get(EduScheduleEntry, item.schedule_entry_id)
        offering = await session.get(EduCourseOffering, entry.offering_id) if entry else None
        if entry is None or entry.org_id != klass.org_id or offering is None or offering.class_id != klass.id or offering.org_id != klass.org_id or (item.time_slot_id and item.time_slot_id != entry.start_slot_id):
            raise AppException("课表条目不属于此班级或节次不匹配", status_code=400)


def audit_change(record, code, remark, actor, reason):
    if record.attendance_status_code != code or record.remark != remark:
        history = record.flex_form.get("changes", [])
        record.flex_form = {**record.flex_form, "changes": [*history[-19:], {"at": utc_now().isoformat(), "actor_id": str(actor) if actor else None, "from_status": record.attendance_status_code, "to_status": code, "from_remark": record.remark, "to_remark": remark, "reason": reason}]}
    record.attendance_status_code, record.remark = code, remark
    record.updated_at, record.updated_by = utc_now(), actor


def apply_leave(record, leave, actor):
    if record.leave_request_id == leave.id and record.attendance_status_code == "on_leave":
        return
    if not record.leave_request_id:
        record.flex_form = {**record.flex_form, "before_leave": {"attendance_status_code": record.attendance_status_code, "remark": record.remark}}
    audit_change(record, "on_leave", record.remark, actor, "已批准请假自动关联")
    record.leave_request_id = leave.id


async def save(session, item, user):
    from . import attendance_review_repository as reviews
    from . import attendance_review_service as review_flow
    at = checked_time(item)
    if at > local_now():
        raise AppException("不能登记未来时间的考勤", status_code=400)
    initial_permission = "attendance:update" if item.session_id else "attendance:create"
    if initial_permission not in user.permissions:
        raise AppException(f"缺少权限：{initial_permission}", status_code=403)
    klass = await require_class(session, item.class_id, user, initial_permission, lock=True)
    await validate_identity(session, klass, item)
    found = await session.get(EduAttendanceSession, item.session_id, with_for_update=True) if item.session_id else await find_session(session, item, at.date())
    if item.session_id and found is None:
        raise AppException("考勤场次不存在", status_code=404)
    permission = "attendance:update" if found else "attendance:create"
    if permission not in user.permissions:
        raise AppException(f"缺少权限：{permission}", status_code=403)
    await require_class(session, klass.id, user, permission)
    if found:
        if found.org_id != klass.org_id or found.class_id != klass.id or found.session_date != at.date() or found.session_type_code != item.session_type_code or found.time_slot_id != item.time_slot_id or found.schedule_entry_id != item.schedule_entry_id:
            raise AppException("不能更换已有考勤场次的班级、日期、类型或课表信息", status_code=409)
        if item.expected_updated_at and item.expected_updated_at != found.updated_at:
            raise AppException("考勤已被其他人修改，请刷新后再保存", status_code=409)
        if session_status(found) == "confirmed" and item.status == "draft":
            raise AppException("已确认考勤不能退回草稿", status_code=409)
    roster_rows = await members(session, klass, at.date(), user, permission)
    roster_ids = {stu.id for stu, _ in roster_rows}
    if {record.student_id for record in item.records} != roster_ids:
        raise AppException("考勤名单与该日期班级名单不一致，请重新加载名单后登记全班考勤", status_code=409)
    approved = await leaves(session, roster_ids, klass.org_id)
    if found is None:
        found = EduAttendanceSession(org_id=klass.org_id, class_id=klass.id, session_date=at.date(), session_type_code=item.session_type_code, time_slot_id=item.time_slot_id, schedule_entry_id=item.schedule_entry_id, taken_by=user.user_id, taken_at=utc_now(), created_by=user.user_id, updated_by=user.user_id)
        session.add(found)
        await session.flush()
    existing = {r.student_id: r for r in (await session.exec(select(EduAttendanceRecord).where(EduAttendanceRecord.session_id == found.id).with_for_update())).all()}
    registrations = []
    originals = {}
    for mark in item.records:
        leave = matched_leave(approved, mark.student_id, at)
        if mark.attendance_status_code == "on_leave" and not leave:
            raise AppException("请假状态必须关联覆盖考勤时间的已批准请假单", status_code=409)
        record = existing.get(mark.student_id)
        if record is None:
            record = EduAttendanceRecord(org_id=klass.org_id, session_id=found.id, student_id=mark.student_id, attendance_status_code="present", created_by=user.user_id, updated_by=user.user_id)
        elif item.status == "confirmed" and session_status(found) == "confirmed":
            originals[record.id] = {"attendance_status_code": record.attendance_status_code,
                "remark": record.remark, "created_by": record.updated_by or record.created_by,
                "created_at": record.updated_at}
        if mark.can_use_in_portrait is not None and record.can_use_in_portrait != mark.can_use_in_portrait:
            record.can_use_in_portrait = mark.can_use_in_portrait
            from .student_portrait_scope_service import invalidate_sources
            await invalidate_sources(session, [record.student_id], record.org_id, user.user_id)
        code = mark.attendance_status_code
        if record.leave_request_id and code == "on_leave" and not leave:
            code = record.flex_form.get("before_leave", {}).get("attendance_status_code", "present")
        if leave:
            if not record.leave_request_id:
                audit_change(record, code if code != "on_leave" else "present", mark.remark, user.user_id, "登记考勤")
            else:
                record.remark = mark.remark
            apply_leave(record, leave, user.user_id)
        else:
            record.leave_request_id = None
            record.flex_form = {k: v for k, v in record.flex_form.items() if k != "before_leave"}
            audit_change(record, code, mark.remark, user.user_id, "登记考勤")
        session.add(record)
        registrations.append((record, mark))
    found.flex_form = {**found.flex_form, "checked_at": at.isoformat(), "status": item.status, "source": "manual"}
    found.taken_by, found.taken_at, found.updated_at, found.updated_by = user.user_id, utc_now(), utc_now(), user.user_id
    session.add(found)
    await session.flush()
    if item.status == "confirmed":
        await reviews.capture_registrations(session, found, registrations, user.user_id, originals)
        await review_flow.sync_registrations(session, found, registrations, user.user_id)
        await session.flush()
    return {"session_id": str(found.id), "saved": len(item.records), "status": item.status, "updated_at": found.updated_at.isoformat()}


def session_filters(params):
    conditions = []
    for name in ("class_id", "session_type_code"):
        if getattr(params, name):
            conditions.append(getattr(EduAttendanceSession, name) == getattr(params, name))
    if params.session_id:
        conditions.append(EduAttendanceSession.id == params.session_id)
    if params.date_from:
        conditions.append(EduAttendanceSession.session_date >= params.date_from)
    if params.date_to:
        conditions.append(EduAttendanceSession.session_date <= params.date_to)
    state = func.coalesce(EduAttendanceSession.flex_form["status"].as_string(), "confirmed")
    if params.status:
        conditions.append(state == params.status)
    return conditions


def record_statement(user, params, permission="attendance:list", *, scope_on_record=True):
    # 核验查询另以核验单范围授权，允许有明确权限的被转派人员处理；普通考勤仍沿用原范围。
    conditions = [*scoped_conditions(EduAttendanceRecord, user, permission), *scoped_conditions(EduAttendanceSession, user, permission)] if scope_on_record else []
    stmt = select(EduAttendanceRecord, EduAttendanceSession, EduClass, EduStudent, MdPerson, EduTimeSlot).join(EduAttendanceSession, EduAttendanceSession.id == EduAttendanceRecord.session_id).join(EduClass, EduClass.id == EduAttendanceSession.class_id).join(EduStudent, EduStudent.id == EduAttendanceRecord.student_id).join(MdPerson, MdPerson.party_id == EduStudent.party_id).outerjoin(EduTimeSlot, EduTimeSlot.id == EduAttendanceSession.time_slot_id).where(*conditions, EduAttendanceRecord.org_id == EduAttendanceSession.org_id, EduClass.org_id == EduAttendanceSession.org_id, EduStudent.org_id == EduAttendanceSession.org_id, EduStudent.deleted_at.is_(None), EduClass.deleted_at.is_(None), MdPerson.deleted_at.is_(None), *session_filters(params))
    if params.student_id:
        stmt = stmt.where(EduAttendanceRecord.student_id == params.student_id)
    if params.attendance_status_code:
        stmt = stmt.where(EduAttendanceRecord.attendance_status_code == params.attendance_status_code)
    if params.keyword:
        stmt = stmt.where(or_(MdPerson.full_name.ilike(f"%{params.keyword}%"), EduStudent.student_no.ilike(f"%{params.keyword}%"), EduAttendanceRecord.remark.ilike(f"%{params.keyword}%")))
    return stmt


async def actors(session, ids):
    return {row.id: row.display_name for row in (await session.exec(select(SysUser).where(SysUser.id.in_(ids)))).all()} if ids else {}


def record_item(record, row, klass, stu, person, slot, names):
    return {"id": str(record.id), "session_id": str(row.id), "class_id": str(klass.id), "class_name": klass.class_name, "student_id": str(stu.id), "student_no": stu.student_no, "student_name": person.full_name, "checked_at": format_display_datetime(event_time(row)), "session_type_code": row.session_type_code, "slot_name": slot.slot_name if slot else None, "attendance_status_code": record.attendance_status_code, "remark": record.remark, "leave_request_id": str(record.leave_request_id) if record.leave_request_id else None, "operator": names.get(record.updated_by or record.created_by), "updated_at": record.updated_at.isoformat(), "session_status": session_status(row), "changes": record.flex_form.get("changes", [])}


async def records_list(session, params, user, abnormal=True, permission="attendance:list"):
    stmt = record_statement(user, params, permission)
    if abnormal:
        stmt = stmt.where(EduAttendanceRecord.attendance_status_code != "present", func.coalesce(EduAttendanceSession.flex_form["status"].as_string(), "confirmed") == "confirmed")
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    pairs = (await session.exec(stmt.order_by(EduAttendanceSession.session_date.desc(), EduAttendanceSession.id, EduStudent.student_no).offset((params.page-1)*params.page_size).limit(params.page_size))).all()
    names = await actors(session, {r.updated_by or r.created_by for r, *_ in pairs})
    return {"items": [record_item(*pair, names) for pair in pairs], "total": total, "page": params.page, "page_size": params.page_size}


async def sessions_list(session, params, user, permission="attendance:list"):
    stmt = select(EduAttendanceSession, EduClass).join(EduClass, EduClass.id == EduAttendanceSession.class_id).where(*scoped_conditions(EduAttendanceSession, user, permission), EduClass.deleted_at.is_(None), EduClass.org_id == EduAttendanceSession.org_id, *session_filters(params))
    total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
    rows = (await session.exec(stmt.order_by(EduAttendanceSession.session_date.desc(), EduAttendanceSession.created_at.desc()).offset((params.page-1)*params.page_size).limit(params.page_size))).all()
    counts = {}
    if rows:
        grouped = (await session.exec(select(EduAttendanceRecord.session_id, EduAttendanceRecord.attendance_status_code, func.count()).where(EduAttendanceRecord.session_id.in_([r.id for r,_ in rows]), *scoped_conditions(EduAttendanceRecord, user, permission)).group_by(EduAttendanceRecord.session_id, EduAttendanceRecord.attendance_status_code))).all()
        for sid, code, amount in grouped:
            counts.setdefault(sid, {})[code] = amount
    names = await actors(session, {row.taken_by for row,_ in rows})
    return {"items": [{"id": str(row.id), "class_id": str(klass.id), "class_name": klass.class_name, "checked_at": format_display_datetime(event_time(row)), "session_date": row.session_date.isoformat(), "session_type_code": row.session_type_code, "time_slot_id": str(row.time_slot_id) if row.time_slot_id else None, "schedule_entry_id": str(row.schedule_entry_id) if row.schedule_entry_id else None, "status": session_status(row), "operator": names.get(row.taken_by), "updated_at": row.updated_at.isoformat(), "class_size": sum(counts.get(row.id, {}).values()), **{f"{code}_count": counts.get(row.id, {}).get(code, 0) for code in CODES}} for row,klass in rows], "total": total, "page": params.page, "page_size": params.page_size}


async def summary(session, params, user):
    # 与记录查询保持同一范围；草稿不进入正式统计。
    stmt = record_statement(user, params).where(func.coalesce(EduAttendanceSession.flex_form["status"].as_string(), "confirmed") == "confirmed")
    sub = stmt.with_only_columns(EduAttendanceRecord.attendance_status_code, EduAttendanceRecord.session_id).subquery()
    grouped = (await session.exec(select(sub.c.attendance_status_code, func.count()).group_by(sub.c.attendance_status_code))).all()
    counts = dict(grouped)
    return {"records": sum(counts.values()), "sessions": (await session.exec(select(func.count(func.distinct(sub.c.session_id))))).one(), **{f"{code}_count": counts.get(code, 0) for code in CODES}}


async def correct(session, record_id, payload, user, clear=False):
    from . import attendance_review_repository as reviews
    from . import attendance_review_service as review_flow
    identity = await session.get(EduAttendanceRecord, record_id)
    parent = await session.get(EduAttendanceSession, identity.session_id) if identity else None
    if parent is None:
        raise AppException("考勤记录不存在", status_code=404)
    permission = "attendance:delete" if clear else "attendance:update"
    await require_class(session, parent.class_id, user, permission, lock=True)
    await session.refresh(parent)
    row = (await session.exec(select(EduAttendanceRecord).where(EduAttendanceRecord.id == record_id, *scoped_conditions(EduAttendanceRecord, user, permission)).with_for_update().execution_options(populate_existing=True))).first()
    if row is None or row.org_id != parent.org_id:
        raise AppException("考勤记录不存在或无权修改", status_code=404)
    if payload.expected_updated_at and parse_datetime_input(payload.expected_updated_at) != row.updated_at:
        raise AppException("考勤已被修改，请刷新后重试", status_code=409)
    approved = await leaves(session, [row.student_id], row.org_id)
    leave = matched_leave(approved, row.student_id, event_time(parent))
    if leave and payload.attendance_status_code != "on_leave":
        raise AppException("已批准请假覆盖此考勤时间，不能改为其他状态；请先办理销假", status_code=409)
    if not leave and payload.attendance_status_code == "on_leave":
        raise AppException("请假状态必须有对应的已批准请假单", status_code=409)
    if session_status(parent) == "confirmed":
        await reviews.seed_history(session, row)
    audit_change(row, payload.attendance_status_code, payload.remark, user.user_id, "取消缺勤改为出勤" if clear else "修正考勤")
    row.leave_request_id = leave.id if leave else None
    if not leave:
        row.flex_form = {k: v for k,v in row.flex_form.items() if k != "before_leave"}
    session.add(row)
    parent.updated_at, parent.updated_by = utc_now(), user.user_id
    session.add(parent)
    await session.flush()
    if session_status(parent) == "confirmed":
        await reviews.record_history(session, row, parent, user.user_id, payload.attendance_status_code, payload.remark, correction=True)
        await review_flow.sync_record(session, row, parent, user.user_id)
        await session.flush()
    return {"id": str(row.id), "attendance_status_code": row.attendance_status_code, "updated_at": row.updated_at.isoformat()}


async def notify_parent(session, record_id, user):
    """不改考勤结果，只按当前记录生成一句话发给该学生的家长。"""
    identity = await session.get(EduAttendanceRecord, record_id)
    parent = await session.get(EduAttendanceSession, identity.session_id) if identity else None
    if parent is None or session_status(parent) != "confirmed":
        raise AppException("考勤记录不存在", status_code=404)
    await require_class(session, parent.class_id, user, "attendance:update")
    row = (await session.exec(select(EduAttendanceRecord).where(EduAttendanceRecord.id == record_id, *scoped_conditions(EduAttendanceRecord, user, "attendance:update")))).first()
    if row is None or row.org_id != parent.org_id:
        raise AppException("考勤记录不存在或无权通知", status_code=404)
    if row.attendance_status_code not in {"absent", "late", "early_leave"}:
        raise AppException("只有缺勤、迟到或早退可以通知家长", status_code=409)
    return await notify_parent_record(session, row, parent, user.user_id)


async def notify_parent_record(session, row, parent, actor):
    """调用者已校验本条考勤的修改权限或核验负责人权限；统一复用原家校发送过程。"""
    student = await session.get(EduStudent, row.student_id)
    person = await session.get(MdPerson, student.party_id) if student else None
    klass = await session.get(EduClass, parent.class_id)
    slot = await session.get(EduTimeSlot, parent.time_slot_id) if parent.time_slot_id else None
    status_labels = {item["value"]: item["label"] for item in await dictionaries(session, "edu_attendance_status")}
    type_labels = {item["value"]: item["label"] for item in await dictionaries(session, "edu_attendance_session_type")}
    from .family_notice import notice_of, notify_absence_record, parent_notice_text
    content = parent_notice_text(
        person.full_name if person else "学生",
        [{
            "slot_name": slot.slot_name if slot else "",
            "slot_sort": 0,
            "checked_at": "",
            "session_type_code": parent.session_type_code,
            "attendance_status_code": row.attendance_status_code,
            "remark": row.remark,
        }],
        "",
        status_labels,
        type_labels,
    )
    result = await notify_absence_record(
        session,
        record=row,
        class_id=parent.class_id,
        student_name=person.full_name if person else "",
        class_name=klass.class_name if klass else "",
        content=content,
        created_by=actor,
    )
    notice, recipients = notice_of(result)
    return {"id": str(row.id), "notice": notice, "recipients": recipients, "content": content}


async def sync_leave_records(session, leave, actor):
    """审批通过与提前销假同事务同步已登记考勤，保留人工结果供恢复。"""
    from . import attendance_review_service as review_flow
    pairs = (await session.exec(select(EduAttendanceRecord, EduAttendanceSession).join(EduAttendanceSession, EduAttendanceSession.id == EduAttendanceRecord.session_id).where(EduAttendanceRecord.student_id == leave.student_id, EduAttendanceRecord.org_id == leave.org_id, EduAttendanceSession.org_id == leave.org_id, EduAttendanceSession.session_date >= leave.from_at.astimezone(LOCAL_TIMEZONE).date(), EduAttendanceSession.session_date <= leave.to_at.astimezone(LOCAL_TIMEZONE).date()).order_by(EduAttendanceSession.class_id, EduAttendanceSession.id))).all()
    approved = await leaves(session, [leave.student_id], leave.org_id)
    for record, row in pairs:
        await session.exec(select(EduClass.id).where(EduClass.id == row.class_id).with_for_update())
        locked = (await session.exec(select(EduAttendanceRecord).where(EduAttendanceRecord.id == record.id).with_for_update().execution_options(populate_existing=True))).one()
        candidate = matched_leave(approved, leave.student_id, event_time(row))
        if candidate:
            previous = (locked.attendance_status_code, locked.leave_request_id)
            apply_leave(locked, candidate, actor)
            if previous == (locked.attendance_status_code, locked.leave_request_id):
                continue
        elif locked.leave_request_id:
            before = locked.flex_form.get("before_leave", {})
            audit_change(locked, before.get("attendance_status_code", "present"), before.get("remark"), actor, "提前销假恢复原考勤")
            locked.leave_request_id = None
            locked.flex_form = {k:v for k,v in locked.flex_form.items() if k != "before_leave"}
        else:
            continue
        session.add(locked)
        row.updated_at, row.updated_by = utc_now(), actor
        session.add(row)
        await session.flush()
        await review_flow.sync_record(session, locked, row, actor)
