"""宿舍批量建档与入住导入：整批校验，同一事务写入。"""
from datetime import datetime, time

from pydantic import ValidationError

from app.core.exceptions import AppException
from app.core.validation import format_validation_errors
from app.framework.datetime_local import LOCAL_TIMEZONE, local_now
from app.framework.db.session import get_session_context
from . import dormitory_repository as repo
from .dormitory_permissions import CHECKIN, VIEW, ROOM
from .dormitory_schemas import CheckIn, RoomCreate
from .import_excel import IMPORT_SPECS, parse_import_workbook
from .import_models import EducationImportError, EducationImportResult
from .organization_rules import school_family_ids
from .repository import EducationRepository


async def import_rooms(content: bytes, filename: str, user) -> EducationImportResult:
    if not {VIEW, ROOM}.issubset(user.permissions):
        raise AppException('需要查看住宿信息和管理宿舍与床位权限', status_code=403)
    rows, errors = parse_import_workbook('dormRoom', content, filename)
    if not rows and not errors:
        raise AppException('导入文件没有宿舍数据')
    result = EducationImportResult(entity='dormRoom', rows=len(rows), errors=errors)
    prepared, seen = [], set()
    labels = {c.field: c.label for c in IMPORT_SPECS['dormRoom'][1]}
    invalid_rows = {e.row for e in errors}
    for row_no, payload in rows:
        if row_no in invalid_rows:
            continue
        try:
            body = RoomCreate.model_validate(payload)
        except ValidationError as exc:
            errors.append(EducationImportError(row=row_no, message=format_validation_errors(exc.errors(), labels)))
            continue
        key = (body.building, body.room_no)
        if key in seen:
            errors.append(EducationImportError(row=row_no, message=f'楼栋与房间号重复：{body.building} / {body.room_no}'))
        seen.add(key)
        prepared.append((row_no, body))
    if errors:
        result.errors = errors
        result.failed = len({e.row for e in errors})
        return result
    async with get_session_context() as session:
        # 同组织建档共用组织锁，避免与单间新增并发产生重复。
        existing = await repo.room_import_keys(session, user)
        for row_no, body in prepared:
            if (body.building, body.room_no) in existing:
                errors.append(EducationImportError(row=row_no, message=f'宿舍已存在：{body.building} / {body.room_no}；本导入仅支持新增'))
        if errors:
            result.errors = errors
            result.failed = len(errors)
            return result
        for _, body in prepared:
            await repo.room_create(session, body, user)
        await session.commit()
    result.created = len(prepared)
    return result


def _fail(result, errors):
    result.errors = errors
    result.failed = len({item.row for item in errors})
    return result


async def import_assignments(content: bytes, filename: str, user) -> EducationImportResult:
    if not {VIEW, CHECKIN}.issubset(user.permissions):
        raise AppException('需要查看住宿信息和办理学生入住权限', status_code=403)
    rows, errors = parse_import_workbook('dormCheckIn', content, filename)
    if not rows and not errors:
        raise AppException('导入文件没有入住数据')
    result = EducationImportResult(entity='dormCheckIn', rows=len(rows), errors=errors)
    invalid_rows = {item.row for item in errors}
    prepared, seen_students, seen_beds = [], {}, {}
    for row_no, payload in rows:
        if row_no in invalid_rows:
            continue
        student_no = str(payload['student_no']).strip()
        building = str(payload['building']).strip()
        room_no = str(payload['room_no']).strip()
        bed_no = repo.normalize_bed_no(payload['bed_no'])
        check_in_date = payload['check_in_date']
        if check_in_date > local_now().date():
            errors.append(EducationImportError(row=row_no, field='入住日期', message='入住日期不能晚于今天'))
        if student_no in seen_students:
            errors.append(EducationImportError(row=row_no, message=f'学号重复：{student_no}'))
        else:
            seen_students[student_no] = row_no
        bed_key = (building, room_no, bed_no)
        if bed_key in seen_beds:
            errors.append(EducationImportError(row=row_no, message=f'床位重复：{building} / {room_no} / {bed_no}'))
        else:
            seen_beds[bed_key] = row_no
        prepared.append((row_no, student_no, building, room_no, bed_no, check_in_date))
    if errors:
        return _fail(result, errors)
    async with get_session_context() as session:
        org_id = await repo.lock_check_in_org(session, user)
        accepted = []
        for row_no, student_no, building, room_no, bed_no, check_in_date in prepared:
            student = await EducationRepository.find_import_student_for_guardian(session, student_no, org_id, user, CHECKIN)
            if student is None:
                errors.append(EducationImportError(row=row_no, message=f'学号不存在或无权办理入住：{student_no}'))
                continue
            bed, room = await repo.find_import_bed(session, user, building, room_no, bed_no)
            if room is None:
                errors.append(EducationImportError(row=row_no, message=f'宿舍不存在：{building} / {room_no}'))
                continue
            if bed is None:
                errors.append(EducationImportError(row=row_no, message=f'床位不存在：{building} / {room_no} / {bed_no}'))
                continue
            try:
                _, info = await repo.student_info(session, student.id, user, CHECKIN)
            except AppException as exc:
                errors.append(EducationImportError(row=row_no, message=exc.message))
                continue
            family = await school_family_ids(session, student.org_id)
            reason = repo.lodging_rejection(student, info, bed, room, allowed_org_ids=family)
            if reason:
                errors.append(EducationImportError(row=row_no, message=reason))
                continue
            if await repo.active_stay(session, student_id=student.id):
                errors.append(EducationImportError(row=row_no, message=f'该学生已有在住床位：{student_no}；调宿请在调整记录办理'))
                continue
            if await repo.active_stay(session, bed_id=bed.id):
                errors.append(EducationImportError(row=row_no, message=f'该床位已有在住学生：{building} / {room_no} / {bed_no}'))
                continue
            accepted.append((student.id, bed.id, check_in_date))
        if errors:
            return _fail(result, errors)
        for student_id, bed_id, check_in_date in accepted:
            when = datetime.combine(check_in_date, time.min, tzinfo=LOCAL_TIMEZONE)
            await repo.check_in(session, CheckIn(student_id=student_id, bed_id=bed_id), user, when)
        await session.commit()
    result.created = len(accepted)
    return result
