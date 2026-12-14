from datetime import UTC, date
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import delete, func
from sqlmodel import select

from app.auth.scope_filters import org_column_scope_condition, resolve_effective_data_scope, scoped_conditions
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.datetime_local import parse_datetime_input
from app.modules.education.admission_source_service import get_recruitment_sources
from app.modules.file.service import PHOTO_MAX_BYTES, register_file_access, register_file_scene, service as files
from app.modules.masterdata.models import MdPerson
from .models import AdmTeacher
from .catalog import MANAGE_WORK_LOGS
from .repository import own_teacher_condition, repository as teachers
from .activity_models import AdmWorkLog, AdmSettlement, AdmSettlementLine

SCENE = "admission_work_log_photo"
BUSINESS = "admission_work_log"
SUBMIT_SETTLEMENT = "admission_settlement:submit"
READ_COMMISSION = "admission_commission:list"
EXPORT_SETTLEMENT = "admission_settlement:export"
register_file_scene(SCENE, kinds={"image"}, max_bytes=PHOTO_MAX_BYTES, max_count=6)


def work_log_teacher_scope(user, permission):
    conditions = [org_column_scope_condition(AdmTeacher.org_id, user, permission)]
    organization_scopes = {"all", "organization"}
    if (MANAGE_WORK_LOGS in user.permissions
        and resolve_effective_data_scope(user, permission) in organization_scopes
        and resolve_effective_data_scope(user, MANAGE_WORK_LOGS) in organization_scopes):
        conditions.append(org_column_scope_condition(AdmTeacher.org_id, user, MANAGE_WORK_LOGS))
    else:
        conditions.append(own_teacher_condition(user))
    return [condition for condition in conditions if condition is not None]


async def teacher_options(session, user):
    """工作记录选人契约：仅返回该动作范围内的老师 ID、姓名和组织，不要求老师管理权限。"""
    from app.modules.masterdata.models import MdPerson, MdParty
    query = select(AdmTeacher, MdPerson.full_name).join(MdPerson, MdPerson.party_id == AdmTeacher.party_id).join(
        MdParty, MdParty.id == MdPerson.party_id).where(
        *work_log_teacher_scope(user, "admission_work_log:list"),
        teachers._alive_row_condition(), MdPerson.deleted_at.is_(None), MdParty.deleted_at.is_(None))
    return [{"value": str(row.id), "label": name + ("（已停用）" if not row.is_active else ""),
             "org_id": str(row.org_id)} for row, name in (await session.exec(query.order_by(MdPerson.full_name, AdmTeacher.id))).all()]


def check_version(row, expected):
    actual = row.updated_at
    # PostgreSQL 始终带时区；内存 SQLite 测试驱动会丢弃 UTC 时区。
    if actual.tzinfo is None:
        actual = actual.replace(tzinfo=UTC)
    if parse_datetime_input(expected) != actual:
        raise AppException("记录已被他人修改，请刷新后重试", 409)


async def require_teacher(session, teacher_id, user, permission, *, lock=False):
    conditions = (work_log_teacher_scope(user, permission) if permission.startswith("admission_work_log:")
                  else scoped_conditions(AdmTeacher, user, permission))
    if permission.startswith("admission_settlement:"):
        from .ledger_repository import manages, org_conditions
        from .repository import manages_teacher_accounts
        conditions = org_conditions(AdmTeacher.org_id, user, permission)
        if manages(user, permission):
            conditions += org_conditions(AdmTeacher.org_id, user, "admission_settlement:manage_all")
        elif manages_teacher_accounts(user):
            conditions += org_conditions(AdmTeacher.org_id, user, "admission_teacher:manage_accounts")
        else:
            conditions.append(own_teacher_condition(user))
    statement = select(AdmTeacher).where(AdmTeacher.id == teacher_id,
        *conditions, teachers._alive_row_condition())
    if lock:
        statement = statement.with_for_update()
    row = (await session.exec(statement)).first()
    if row is None:
        raise AppException("招生老师不存在或无权访问", 404)
    return row


async def require_log(session, ident, user, permission, *, lock=False):
    statement = select(AdmWorkLog).where(AdmWorkLog.id == ident, AdmWorkLog.deleted_at.is_(None))
    if lock:
        statement = statement.with_for_update()
    row = (await session.exec(statement)).first()
    if row is None:
        raise AppException("工作记录不存在或无权访问", 404)
    teacher = await require_teacher(session, row.teacher_id, user, permission)
    if row.org_id != teacher.org_id:
        raise AppException("工作记录与招生老师所属组织不一致", 409)
    return row


async def log_item(session, row):
    photos = (await files.items_for_business(session, BUSINESS, [row.id], scene_code=SCENE)).get(row.id, [])
    return {**row.model_dump(mode="json", exclude={"flex_form", "deleted_by", "deleted_at"}), "photos": photos}


async def list_logs(session, teacher_id, params, user):
    permission = "admission_work_log:list"
    teacher = await require_teacher(session, teacher_id, user, permission)
    from sqlalchemy import func, or_
    conditions = [AdmWorkLog.teacher_id == teacher.id, AdmWorkLog.org_id == teacher.org_id,
                  AdmWorkLog.deleted_at.is_(None)]
    if params.keyword:
        key = f"%{params.keyword}%"
        conditions.append(or_(AdmWorkLog.description.ilike(key), AdmWorkLog.location.ilike(key)))
    total = (await session.exec(select(func.count()).select_from(AdmWorkLog).where(*conditions))).one()
    rows = (await session.exec(select(AdmWorkLog).where(*conditions).order_by(AdmWorkLog.punched_at.desc(), AdmWorkLog.id.desc())
        .offset((params.page - 1) * params.page_size).limit(params.page_size))).all()
    # 一次批量取附件，列表避免逐条文件查询。
    photos = await files.items_for_business(session, BUSINESS, [r.id for r in rows], scene_code=SCENE)
    return {"items": [{**r.model_dump(mode="json", exclude={"flex_form", "deleted_by", "deleted_at"}), "photos": photos.get(r.id, [])} for r in rows],
            "total": total, "page": params.page, "page_size": params.page_size}


async def save_log(session, ident, body, user):
    action = "update" if ident else "create"
    permission = f"admission_work_log:{action}"
    teacher = await require_teacher(session, body.teacher_id, user, permission)
    if ident:
        row = await require_log(session, ident, user, permission, lock=True)
        if row.teacher_id != teacher.id:
            raise AppException("不能把工作记录转给其他招生老师", 409)
        if body.expected_updated_at is None:
            raise AppException("请刷新工作记录后再修改", 409)
        check_version(row, body.expected_updated_at)
    else:
        if not teacher.is_active:
            raise AppException("已离职老师不能新增工作记录", 409)
        row = AdmWorkLog(org_id=teacher.org_id, teacher_id=teacher.id, punched_at=body.punched_at,
                         description=body.description, created_by=user.user_id)
    for key in ("punched_at", "location", "description"):
        setattr(row, key, getattr(body, key))
    row.updated_by, row.updated_at = user.user_id, utc_now()
    session.add(row)
    await session.flush()
    await files.replace(session, body.photo_ids, user=user, org_id=row.org_id, scene_code=SCENE,
                        business_type_code=BUSINESS, business_id=row.id)
    await session.flush()
    return await log_item(session, row)


async def delete_log(session, ident, expected_updated_at, user):
    row = await require_log(session, ident, user, "admission_work_log:delete", lock=True)
    check_version(row, expected_updated_at)
    row.deleted_at, row.deleted_by = utc_now(), user.user_id
    row.updated_at, row.updated_by = utc_now(), user.user_id
    session.add(row)
    return {"deleted": True}


def period(month):
    year, month_no = map(int, month.split("-"))
    return date(year, month_no, 1), date(year + (month_no == 12), month_no % 12 + 1, 1)


async def monthly_settlement_export(session, month, user):
    """已保存快照的月度批量读取；导出、查看范围取交集，不依赖确认或缴费状态。"""
    from app.modules.organization.models import SysOrg
    required = (EXPORT_SETTLEMENT, "admission_settlement:list")
    if not all(key in user.permissions for key in required):
        raise AppException("没有按月汇总导出招生核算的权限", 403)
    if any(resolve_effective_data_scope(user, key) not in {"all", "organization"} for key in required):
        raise AppException("按月汇总导出需配置本组织或全部数据范围", 403)
    start, end = period(month)
    scopes = [org_column_scope_condition(AdmSettlement.org_id, user, key) for key in required]
    from .ledger_repository import manages, org_conditions
    from .repository import manages_teacher_accounts
    for key in required:
        if manages(user, key):
            scopes += org_conditions(AdmSettlement.org_id, user, "admission_settlement:manage_all")
        elif manages_teacher_accounts(user):
            scopes += org_conditions(AdmSettlement.org_id, user, "admission_teacher:manage_accounts")
        else:
            scopes.append(own_teacher_condition(user))
    statement = select(AdmSettlement, MdPerson.full_name, AdmTeacher.teacher_no, SysOrg.org_name).select_from(AdmSettlement).join(
        AdmTeacher, (AdmTeacher.id == AdmSettlement.teacher_id) & (AdmTeacher.org_id == AdmSettlement.org_id),
    ).outerjoin(MdPerson, (MdPerson.party_id == AdmTeacher.party_id) & MdPerson.deleted_at.is_(None)).outerjoin(
        SysOrg, (SysOrg.id == AdmSettlement.org_id) & SysOrg.deleted_at.is_(None),
    ).where(AdmSettlement.deleted_at.is_(None),
        AdmSettlement.period_start == start, AdmSettlement.period_end == end,
        *(scope for scope in scopes if scope is not None),
    ).order_by(AdmSettlement.org_id, AdmTeacher.teacher_no, AdmSettlement.id).limit(10001)
    rows = (await session.exec(statement)).all()
    if len(rows) > 10000:
        raise AppException("该月核算记录过多，请缩小组织数据范围后导出", 413)
    if not rows:
        raise AppException("所选月份没有已保存的招生核算，请先保存核算", 409)
    ids = [row.id for row, *_ in rows]
    lines = (await session.exec(select(AdmSettlementLine).join(AdmSettlement,
        (AdmSettlement.id == AdmSettlementLine.settlement_id) & (AdmSettlement.org_id == AdmSettlementLine.org_id),
    ).where(AdmSettlementLine.settlement_id.in_(ids)).order_by(
        AdmSettlementLine.settlement_id, AdmSettlementLine.student_no_snapshot, AdmSettlementLine.id,
    ).limit(100001))).all()
    if len(lines) > 100000:
        raise AppException("该月学生明细过多，请缩小组织数据范围后导出", 413)
    return rows, lines


def calculate(sources, base, factor, adjustment):
    rows = []
    for source in sources:
        reduction = max(Decimal("0"), Decimal(source["tuition_reduction"]))
        commission = max(Decimal("0"), base - reduction * factor).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if source["is_paid"] else Decimal("0.00")
        rows.append({**source, "tuition_reduction": reduction, "commission_amount": commission})
    commission = sum((r["commission_amount"] for r in rows), Decimal("0.00"))
    total = commission + adjustment
    if total < 0:
        raise AppException("人工扣减不能超过佣金合计")
    return {"student_count": len(rows), "paid_count": sum(r["is_paid"] for r in rows),
            "commission_amount": commission, "adjustment_amount": adjustment, "total_amount": total, "rows": rows}


async def preview(session, teacher_id, body, user, *, permission="admission_settlement:list", lock=False):
    teacher = await require_teacher(session, teacher_id, user, permission, lock=lock)
    start, end = period(body.month)
    sources = await get_recruitment_sources(session, authorized_teacher=teacher, period_start=start, period_end=end, lock=lock)
    result = calculate(sources, body.base_per_student, body.reduction_factor, body.adjustment_amount)
    existing = (await session.exec(select(AdmSettlement).where(AdmSettlement.teacher_id == teacher.id,
        AdmSettlement.period_start == start, *scoped_conditions(AdmSettlement, user, permission)))).first()
    result.update(month=body.month, period_start=start, period_end=end, teacher_id=teacher.id,
        org_id=teacher.org_id, base_per_student=body.base_per_student, reduction_factor=body.reduction_factor,
        remark=body.remark, existing_id=existing.id if existing else None,
        existing_updated_at=existing.updated_at if existing else None,
        existing_submitted_at=existing.submitted_at if existing else None)
    return result


async def save_settlement(session, teacher_id, body, user):
    # 锁住招生老师，串行处理同一老师同月的核算保存，唯一索引兜底。
    result = await preview(session, teacher_id, body, user, permission="admission_settlement:save", lock=True)
    row = await session.get(AdmSettlement, result["existing_id"]) if result["existing_id"] else None
    if row:
        if row.submitted_at is not None:
            raise AppException("本月核算已确认，不能重新保存", 409)
        if body.expected_updated_at is None:
            raise AppException("本月已有核算，请刷新预览后再保存", 409)
        check_version(row, body.expected_updated_at)
        await session.exec(delete(AdmSettlementLine).where(AdmSettlementLine.settlement_id == row.id))
    else:
        row = AdmSettlement(org_id=result["org_id"], teacher_id=teacher_id, period_start=result["period_start"],
                            period_end=result["period_end"], created_by=user.user_id)
    for key in ("student_count", "paid_count", "commission_amount", "adjustment_amount", "total_amount", "remark"):
        setattr(row, key, result[key])
    row.base_per_student_snapshot, row.reduction_factor_snapshot = body.base_per_student, body.reduction_factor
    row.updated_by, row.updated_at = user.user_id, utc_now()
    session.add(row)
    await session.flush()
    for source in result["rows"]:
        session.add(AdmSettlementLine(org_id=row.org_id, settlement_id=row.id,
            application_id=source.get("application_id"), student_id=source.get("student_id"),
            student_no_snapshot=source["student_no"], student_name_snapshot=source["student_name"],
            paid_on_snapshot=source.get("paid_on"), has_bill_snapshot=source["has_bill"],
            is_paid_snapshot=source["is_paid"], tuition_reduction_snapshot=source["tuition_reduction"],
            commission_amount=source["commission_amount"], created_by=user.user_id, updated_by=user.user_id))
    await session.flush()
    return await settlement_item(session, row)


async def submit_settlement(session, teacher_id, ident, body, user):
    # 与保存核算按同一顺序锁定老师，防止提交与重算同时修改快照。
    teacher = await require_teacher(session, teacher_id, user, SUBMIT_SETTLEMENT, lock=True)
    row = (await session.exec(select(AdmSettlement).where(
        AdmSettlement.id == ident, AdmSettlement.teacher_id == teacher.id,
        AdmSettlement.org_id == teacher.org_id,
        *scoped_conditions(AdmSettlement, user, SUBMIT_SETTLEMENT),
    ))).first()
    if row is None:
        raise AppException("核算记录不存在或无权确认", 404)
    if row.submitted_at is None:
        check_version(row, body.expected_updated_at)
        row.submitted_at = row.updated_at = utc_now()
        row.submitted_by = row.updated_by = user.user_id
        session.add(row)
        await session.flush()
    return {"id": str(row.id), "submitted_at": row.submitted_at.isoformat()}


async def list_finance_commissions(session, params, user):
    statement = (
        select(AdmSettlement, MdPerson.full_name)
        .select_from(AdmSettlement)
        .join(AdmTeacher, (AdmTeacher.id == AdmSettlement.teacher_id) & (AdmTeacher.org_id == AdmSettlement.org_id))
        .outerjoin(MdPerson, (MdPerson.party_id == AdmTeacher.party_id) & MdPerson.deleted_at.is_(None))
        .where(AdmSettlement.submitted_at.is_not(None), *scoped_conditions(AdmSettlement, user, READ_COMMISSION))
    )
    total = (await session.exec(select(func.count()).select_from(statement.subquery()))).one()
    rows = (await session.exec(statement.order_by(AdmSettlement.submitted_at.desc(), AdmSettlement.id.desc())
        .offset((params.page - 1) * params.page_size).limit(params.page_size))).all()
    return {"items": [{
        "id": str(row.id), "teacher_name": name, "period_start": row.period_start.isoformat(),
        "paid_count": row.paid_count, "commission_amount": str(row.commission_amount),
        "adjustment_amount": str(row.adjustment_amount), "total_amount": str(row.total_amount),
        "remark": row.remark, "submitted_at": row.submitted_at.isoformat(),
    } for row, name in rows], "total": total, "page": params.page, "page_size": params.page_size}


async def settlement_item(session, row):
    lines = (await session.exec(select(AdmSettlementLine).where(AdmSettlementLine.settlement_id == row.id,
        AdmSettlementLine.org_id == row.org_id).order_by(AdmSettlementLine.student_no_snapshot))).all()
    return {**row.model_dump(mode="json", exclude={"flex_form", "deleted_at", "deleted_by"}), "rows": [
        {"application_id": str(line.application_id) if line.application_id else None,
         "student_id": str(line.student_id) if line.student_id else None,
         "student_name": line.student_name_snapshot, "student_no": line.student_no_snapshot,
         "paid_on": line.paid_on_snapshot.isoformat() if line.paid_on_snapshot else None,
         "has_bill": line.has_bill_snapshot, "is_paid": line.is_paid_snapshot,
         "tuition_reduction": str(line.tuition_reduction_snapshot), "commission_amount": str(line.commission_amount)} for line in lines]}


async def list_settlements(session, teacher_id, params, user):
    teacher = await require_teacher(session, teacher_id, user, "admission_settlement:list")
    from sqlalchemy import func
    conditions = [AdmSettlement.teacher_id == teacher.id, AdmSettlement.org_id == teacher.org_id,
                  *scoped_conditions(AdmSettlement, user, "admission_settlement:list")]
    total = (await session.exec(select(func.count()).select_from(AdmSettlement).where(*conditions))).one()
    rows = (await session.exec(select(AdmSettlement).where(*conditions).order_by(AdmSettlement.period_start.desc())
        .offset((params.page - 1) * params.page_size).limit(params.page_size))).all()
    return {"items": [row.model_dump(mode="json", exclude={"flex_form", "deleted_at", "deleted_by"}) for row in rows],
            "total": total, "page": params.page, "page_size": params.page_size}


async def detail_settlement(session, teacher_id, ident, user):
    teacher = await require_teacher(session, teacher_id, user, "admission_settlement:list")
    row = (await session.exec(select(AdmSettlement).where(AdmSettlement.id == ident, AdmSettlement.teacher_id == teacher.id,
        AdmSettlement.org_id == teacher.org_id, *scoped_conditions(AdmSettlement, user, "admission_settlement:list")))).first()
    if row is None:
        raise AppException("核算记录不存在或无权访问", 404)
    return await settlement_item(session, row)


async def can_read_files(session, user, ident):
    if "admission_work_log:list" not in user.permissions:
        return False
    try:
        await require_log(session, ident, user, "admission_work_log:list")
        return True
    except AppException:
        return False


register_file_access(BUSINESS, can_read_files)
