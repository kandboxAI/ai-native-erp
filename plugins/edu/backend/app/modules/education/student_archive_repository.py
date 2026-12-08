"""档案组合读与离校联办原子事务；所有 SQL 都在本文件。"""
from datetime import date
from decimal import Decimal
from uuid import UUID
from app.framework.datetime_local import format_display_datetime, local_now
from sqlmodel import select
from sqlalchemy import func
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.auth.scope_filters import scoped_conditions
from .student_archive_models import (EduStudentCertificate, EduStudentHonor, EduStudentPost, EduStudentSkill, EduStudentEmployment,
    EduStudentEmploymentFollowup, EduStudentExit, EduStudentExitTask, EduStudentExitAction, EduStudentExitFollowup)
from app.modules.safety_incident.models import EduSafetyIncident, EduSafetyIncidentStudent
from .models import (EduStudent, EduRegistration, EduRegistrationChange, EduClassMember, EduClass,
    EduCourse, EduCourseOffering, EduAttendanceSession, EduAttendanceRecord)
from .grade_models import EduScore, EduScoreSheet, EduExam
from app.modules.student_leave.models import EduLeaveRequest
from app.modules.ar.models import ArBill, ArBillLine, ArFeeItem
from .exit_asset_models import EduGradAssetCheck, EduGradAssetCheckLine
from .fee_models import EduFeeBill

DEPARTMENTS = (("education", "教务科"), ("finance", "财务科"), ("logistics", "后勤科"), ("assets", "资产管理"))
SECTION_MODELS = {"certificates": EduStudentCertificate, "honors": EduStudentHonor, "posts": EduStudentPost, "skills": EduStudentSkill,
    "employment": EduStudentEmployment, "employmentFollowups": EduStudentEmploymentFollowup,
    "followups": EduStudentExitFollowup}


def outstanding(amount, waived, paid):
    return max(Decimal("0"), Decimal(amount) - Decimal(waived) - Decimal(paid))


async def require_parent(session, entity, payload):
    model, key = (EduStudentEmployment, "employment_id") if entity == "studentEmploymentFollowup" else (EduStudentExit, "exit_id")
    parent = (await session.exec(select(model).where(model.id == payload[key], model.student_id == payload["student_id"], model.org_id == payload["org_id"], model.deleted_at.is_(None)).with_for_update())).first()
    if parent is None or (entity == "studentFollowup" and parent.status != "completed"):
        raise AppException("关联档案不存在、不属于此学生或尚未完成离校", status_code=409)


async def fees(session, student, lock=False):
    """学生的未作废账单明细：学生 → edu_fee_bill → ar_bill → ar_bill_line。"""
    stmt = (select(ArBill).join(EduFeeBill, EduFeeBill.bill_id == ArBill.id)
            .where(EduFeeBill.student_id == student.id, ArBill.org_id == student.org_id, ArBill.status_code.not_in(["draft", "voided", "refunded"]))
            .order_by(ArBill.bill_date.desc(), ArBill.id))
    bills = (await session.exec(stmt.with_for_update(of=ArBill) if lock else stmt)).all()
    if not bills:
        return []
    lines_stmt = select(ArBillLine, ArFeeItem).join(ArFeeItem, ArFeeItem.id == ArBillLine.fee_item_id).where(ArBillLine.bill_id.in_([b.id for b in bills]), ArBillLine.org_id == student.org_id, ArFeeItem.org_id == student.org_id).order_by(ArBillLine.line_no)
    pairs = (await session.exec(lines_stmt.with_for_update(of=ArBillLine) if lock else lines_stmt)).all()
    grouped = {}
    for line, item in pairs:
        grouped.setdefault(line.bill_id, []).append((line, item))
    result = []
    for bill in bills:
        items = grouped.get(bill.id) or [(None, None)]
        for line, item in items:
            total, adjusted, paid = (line.amount_snapshot, line.adjusted_amount, line.paid_amount) if line else (bill.total_amount, bill.adjusted_amount, bill.paid_amount)
            debt = outstanding(total, adjusted, paid)
            result.append({"id": str(line.id if line else bill.id), "name": str(line.id if line else bill.id), "bill_id": str(bill.id), "bill_no": bill.bill_no,
                "fee_item_id": str(item.id) if item else None, "item_name": item.item_name if item else "账单合计",
                "bill_date": bill.bill_date, "due_date": bill.due_date, "grand_total": total,
                "adjusted_amount": adjusted, "paid_amount": paid, "outstanding_amount": debt, "currency_code": bill.currency_code,
                "period_label": bill.period_label, "status_code": bill.status_code})
    return result


async def dorm_checks(session, student, *, include_normal=False):
    """该生查寝记录。档案只列出非在寝明细；返回值另含检查总次数。不带学生姓名。"""
    from app.modules.user_profile.models import SysUser
    from .dormitory_models import EduDormCheck, EduDormCheckLine, EduDormRoom

    rows = (
        await session.exec(
            select(EduDormCheckLine, EduDormCheck, EduDormRoom)
            .join(EduDormCheck, EduDormCheck.id == EduDormCheckLine.check_id)
            .join(EduDormRoom, EduDormRoom.id == EduDormCheck.room_id)
            .where(
                EduDormCheckLine.student_id == student.id,
                EduDormCheckLine.org_id == student.org_id,
            )
            .order_by(EduDormCheck.check_date.desc(), EduDormCheckLine.id)
        )
    ).all()
    actor_ids = {check.updated_by or check.created_by for _, check, _ in rows if check.updated_by or check.created_by}
    names = {}
    if actor_ids:
        names = {
            row.id: row.display_name
            for row in (await session.exec(select(SysUser).where(SysUser.id.in_(actor_ids)))).all()
        }
    abnormal = [
        {
            "name": str(line.id), "can_use_in_portrait": line.can_use_in_portrait,
            "date": check.check_date.isoformat(),
            "building": room.building,
            "room": room.room_no,
            "bed_no": line.bed_no,
            "status": line.status,
            "inspector": names.get(check.updated_by or check.created_by) or "",
            "note": check.remark or "",
        }
        for line, check, room in rows
        if include_normal or line.status != "在寝"
    ]
    return abnormal, len(rows)


async def archive_profile(session, student, user):
    result = {}
    for key, model in SECTION_MODELS.items():
        if key == "employment":
            # 档案只读取自身协议字段，不耦合就业统计模块的扩展列。
            fields = ("id", "org_id", "student_id", "type", "company", "position",
                      "start_date", "end_date", "status", "note", "created_at", "updated_at", "can_use_in_portrait")
            rows = (await session.exec(select(*(getattr(model, field) for field in fields)).where(
                model.student_id == student.id, model.org_id == student.org_id,
                model.deleted_at.is_(None),
            ).order_by(model.created_at.desc()))).all()
            from fastapi.encoders import jsonable_encoder
            result[key] = [dict(jsonable_encoder(dict(row._mapping)), name=str(row.id)) for row in rows]
            continue
        rows = (await session.exec(select(model).where(model.student_id == student.id, model.org_id == student.org_id, model.deleted_at.is_(None)).order_by(model.created_at.desc()))).all()
        if key == "employmentFollowups":
            ids = (await session.exec(select(EduStudentEmployment.id).where(EduStudentEmployment.student_id == student.id, EduStudentEmployment.deleted_at.is_(None)))).all()
            rows = [row for row in rows if row.employment_id in ids]
        result[key] = [{**row.model_dump(mode="json"), "name": str(row.id)} for row in rows]
    # 成绩单、考试已按学生所在学校过滤。课程和开课计划可以挂在其他组织（例如已停用校区的课程目录），仍应显示本生成绩。
    from .exam_register_repository import published_student_marks
    grade_rows = await published_student_marks(session,student.id,student.org_id)
    result['grades']=[dict(name=str(mark.id),can_use_in_portrait=mark.can_use_in_portrait,course=subject.subject_name_snapshot,assessment_group=exam.exam_name,
        total_score='缺考' if mark.is_absent else mark.score_value,maximum_score=class_subject.full_score,
        grade=mark.score_level_code,is_makeup=False) for mark,candidate,class_subject,subject,exam,sheet in grade_rows]

    attendance_rows = (await session.exec(select(EduAttendanceRecord, EduAttendanceSession, EduClass).join(EduAttendanceSession, EduAttendanceSession.id == EduAttendanceRecord.session_id).join(EduClass, EduClass.id == EduAttendanceSession.class_id).where(EduAttendanceRecord.student_id == student.id, EduAttendanceRecord.org_id == student.org_id, EduAttendanceSession.org_id == student.org_id, EduClass.org_id == student.org_id, func.coalesce(EduAttendanceSession.flex_form["status"].as_string(), "confirmed") == "confirmed").order_by(EduAttendanceSession.session_date.desc(), EduAttendanceRecord.id))).all()
    labels = {"present":"出勤", "absent":"缺勤", "late":"迟到", "early_leave":"早退", "leave":"请假", "on_leave":"请假"}
    result["attendance"] = [{"name": str(row.id), "can_use_in_portrait": row.can_use_in_portrait, "date": s.session_date, "student_group": c.class_name, "status": labels.get(row.attendance_status_code,row.attendance_status_code), "remark": row.remark} for row,s,c in attendance_rows]
    leaves = (await session.exec(select(EduLeaveRequest).where(EduLeaveRequest.student_id == student.id, EduLeaveRequest.org_id == student.org_id).order_by(EduLeaveRequest.from_at.desc()))).all()
    leave_labels = {"draft":"草稿", "submitted":"待审批", "pending_teacher":"待班主任审批", "pending_student_affairs":"待学生科审批", "approved":"已批准", "rejected":"已驳回", "returned":"已销假", "cancelled":"已撤销"}
    result["leaves"] = [{"name": str(row.id), "can_use_in_portrait": row.can_use_in_portrait, "from_date": format_display_datetime(row.from_at), "to_date": format_display_datetime(row.to_at), "reason": row.reason, "status": leave_labels.get(row.status_code,row.status_code)} for row in leaves]
    incident_rows = (await session.exec(select(EduSafetyIncident, EduSafetyIncidentStudent).join(EduSafetyIncidentStudent, EduSafetyIncidentStudent.incident_id == EduSafetyIncident.id).where(EduSafetyIncidentStudent.student_id == student.id, EduSafetyIncidentStudent.org_id == student.org_id, EduSafetyIncident.org_id == student.org_id, EduSafetyIncident.incident_kind_key == "incident").order_by(EduSafetyIncident.happened_at.desc()))).all()
    result["disciplines"] = [{"name": str(link.id), "can_use_in_portrait": link.can_use_in_portrait, "title": incident.title, "level": incident.category, "date": incident.happened_at.date().isoformat(), "status": incident.status, "note": incident.result or incident.process_note or incident.description} for incident, link in incident_rows]
    result["dormChecks"], result["dormCheckTotal"] = await dorm_checks(session, student)
    can_fees = "student:fees:view" in user.permissions
    if can_fees:
        can_fees = (await session.exec(select(EduStudent.id).where(EduStudent.id == student.id, *scoped_conditions(EduStudent, user, "student:fees:view")))).first() is not None
    result["fees"] = await fees(session, student) if can_fees else []
    result["capabilities"] = {"fees": can_fees, "exitComplete": "student:exit:complete" in user.permissions,
        "exitDepartments": [code for code,_ in DEPARTMENTS if f"student:exit:confirm:{code}" in user.permissions]}
    exits = (await session.exec(select(EduStudentExit).where(EduStudentExit.student_id == student.id, EduStudentExit.org_id == student.org_id, EduStudentExit.deleted_at.is_(None)).order_by(EduStudentExit.created_at.desc()))).all()
    result["exit"] = None
    result["exitHistory"] = [row.model_dump(mode="json") for row in exits]
    if exits:
        current = exits[0]
        tasks = (await session.exec(select(EduStudentExitTask).where(EduStudentExitTask.exit_id == current.id, EduStudentExitTask.deleted_at.is_(None)).order_by(EduStudentExitTask.created_at))).all()
        actions = (await session.exec(select(EduStudentExitAction).where(EduStudentExitAction.exit_id == current.id).order_by(EduStudentExitAction.created_at))).all()
        from app.modules.user_profile.models import SysUser
        actor_ids = {t.confirmed_by for t in tasks if t.confirmed_by} | {a.created_by for a in actions if a.created_by}
        actors = {row.id: row.display_name for row in (await session.exec(select(SysUser).where(SysUser.id.in_(actor_ids)))).all()} if actor_ids else {}
        departments = dict(DEPARTMENTS)
        approval = await exit_approval(session, current)
        result["exit"] = {
            "wf_instance_id": str(approval.id) if approval else None,
            "approval_status_code": approval.status_code if approval else None,
            "can_edit": bool(approval and approval.status_code == "rejected" and current.created_by == user.user_id and "student:update" in user.permissions),
            **current.model_dump(mode="json"),
            "tasks": [{**t.model_dump(mode="json"), "confirmed_by_name": actors.get(t.confirmed_by), "confirmed_at": format_display_datetime(t.confirmed_at)} for t in tasks],
            "actions": [{**a.model_dump(mode="json"), "actor_name": actors.get(a.created_by), "created_at": format_display_datetime(a.created_at), "department_name": departments.get(a.department_code)} for a in actions],
        }
        asset_check = (
            await session.exec(
                select(EduGradAssetCheck).where(EduGradAssetCheck.exit_id == current.id)
            )
        ).first()
        if asset_check:
            check_lines = (
                await session.exec(
                    select(EduGradAssetCheckLine)
                    .where(EduGradAssetCheckLine.check_id == asset_check.id)
                    .order_by(EduGradAssetCheckLine.sort_no)
                )
            ).all()
            result["exit"]["asset_check"] = {
                **asset_check.model_dump(mode="json"),
                "lines": [line.model_dump(mode="json") for line in check_lines],
            }
    return result


async def locked_student(session, student_id, user, permission):
    student = (await session.exec(select(EduStudent).where(EduStudent.id == student_id, *scoped_conditions(EduStudent, user, permission)).with_for_update())).first()
    if student is None:
        raise AppException("学生不存在或无权办理", status_code=404)
    return student


async def exit_record(session, exit_id, *, lock=False):
    statement = select(EduStudentExit).where(EduStudentExit.id == exit_id, EduStudentExit.deleted_at.is_(None))
    return (await session.exec(statement.with_for_update() if lock else statement)).first()


async def exit_approval(session, record):
    """跨模块只读契约：已校验离校单范围后，仅查询本组织、本单据的学生离校实例。"""
    from app.modules.workflow.models import WfInstance
    return (await session.exec(select(WfInstance).where(
        WfInstance.business_type_code == "student_exit", WfInstance.business_id == record.id,
        WfInstance.org_id == record.org_id,
    ).order_by(WfInstance.created_at.desc(), WfInstance.id.desc()).limit(1))).first()


async def exit_workflow_detail(session, exit_id):
    """仅由审批参与权限校验后的业务适配器调用，读取本单据必要展示字段。"""
    from app.modules.masterdata.models import MdPerson
    row = await exit_record(session, exit_id)
    if row is None:
        return {"fields": [], "tables": []}
    student = (await session.exec(select(EduStudent).where(
        EduStudent.id == row.student_id, EduStudent.org_id == row.org_id,
        EduStudent.deleted_at.is_(None)))).first()
    person = await session.get(MdPerson, student.party_id) if student else None
    values = [("学生", person.full_name if person else ""), ("学号", student.student_no if student else ""),
              ("离校类型", row.leaving_type), ("计划离校日期", row.date_of_leaving.isoformat()),
              ("离校原因", row.reason_for_leaving), ("去向", row.destination or ""),
              ("办理说明", "请在各自业务模块处理相关事项后审批。离校流程只跟踪审批结果。")]
    return {"fields": [{"label": label, "value": value} for label, value in values], "tables": []}


async def exit_workflow_hook(ctx, event):
    identity = await exit_record(ctx.session, ctx.business_id)
    if identity is None or identity.org_id != ctx.org_id:
        raise AppException("离校申请不存在或组织不匹配", status_code=404)
    # 与最终办结保持相同的锁顺序，避免审批结果和办结并发覆盖。
    await ctx.session.exec(select(EduStudent).where(
        EduStudent.id == identity.student_id, EduStudent.org_id == ctx.org_id).with_for_update())
    row = await exit_record(ctx.session, ctx.business_id, lock=True)
    latest = await exit_approval(ctx.session, row)
    if latest is None or latest.id != ctx.instance_id:
        raise AppException("审批实例与离校申请不匹配", status_code=409)
    actor = ctx.current_user.user_id if ctx.current_user else None
    if event == "started" and actor != row.created_by:
        raise AppException("只有原发起人可以发起学生离校审批", status_code=403)
    if row.status != "pending" and not (event == "cancelled" and row.status == "cancelled"):
        raise AppException("离校申请已结束，不能继续审批", status_code=409)
    if event == "cancelled":
        row.status = "cancelled"
        await mark_exit_change_cancelled(ctx.session, row, actor)
    row.updated_at, row.updated_by = utc_now(), actor
    ctx.session.add(row)
    task_name = (ctx.payload or {}).get("task_name") if event == "task_completed" else None
    note = f"{task_name}：{ctx.comment or '同意'}" if task_name else ctx.comment
    ctx.session.add(EduStudentExitAction(org_id=row.org_id, student_id=row.student_id, exit_id=row.id,
        event=f"workflow_{event}", note=note[:1000] if note else None, created_by=actor, updated_by=actor))


async def mark_exit_change_cancelled(session, record, actor):
    linked_id = record.flex_form.get("registration_change_id")
    if linked_id:
        linked = await session.get(EduRegistrationChange, UUID(linked_id), with_for_update=True)
        if linked and linked.org_id == record.org_id:
            linked.flex_form = {**linked.flex_form, "execution_status": "exit_cancelled"}
            linked.updated_at, linked.updated_by = utc_now(), actor
            session.add(linked)


async def update_exit(session, exit_id, payload, user):
    row = await exit_for_prepare(session, exit_id, user)
    approval = await exit_approval(session, row)
    if row.created_by != user.user_id or approval is None or approval.status_code != "rejected":
        raise AppException("只有原发起人可以修改被驳回的离校申请", status_code=409)
    if payload.student_id != row.student_id:
        raise AppException("不能更换离校申请的学生", status_code=409)
    if row.flex_form.get("registration_change_id") and (payload.leaving_type != row.leaving_type or payload.date_of_leaving != row.date_of_leaving):
        raise AppException("关联学籍变更的离校类型和生效日期不能修改", status_code=409)
    for key, value in payload.model_dump(exclude={"org_id", "student_id", "starter_choices"}).items():
        setattr(row, key, value)
    row.updated_at, row.updated_by = utc_now(), user.user_id
    session.add(row)
    session.add(EduStudentExitAction(org_id=row.org_id, student_id=row.student_id, exit_id=row.id,
        event="update", note="修改被驳回的离校申请", created_by=user.user_id, updated_by=user.user_id))
    return row.model_dump(mode="json")


async def apply_exit(session, payload, user):
    student = await locked_student(session, payload.student_id, user, "student:update")
    return await _create_exit(session, student, payload, user)


async def exit_for_prepare(session, exit_id, user):
    identity = (await session.exec(select(EduStudentExit.student_id).where(
        EduStudentExit.id == exit_id, EduStudentExit.deleted_at.is_(None)))).first()
    if identity is None:
        raise AppException("离校申请不存在", status_code=404)
    student = await locked_student(session, identity, user, "student:update")
    row = (await session.exec(select(EduStudentExit).where(EduStudentExit.id == exit_id,
        EduStudentExit.org_id == student.org_id, EduStudentExit.deleted_at.is_(None)).with_for_update())).first()
    if row is None or row.status != "pending":
        raise AppException("只有办理中的离校单可以发起审批", status_code=409)
    return row


async def apply_exit_from_change(session, change, user):
    """仅供已验证审批回调使用；普通离校入口仍要求 student:update 及学生范围。"""
    if change.status_code != "approved" or change.change_type_code not in {"withdraw", "transfer_out"} or change.wf_instance_id is None:
        raise AppException("只有已审批通过的退学或转学申请可以进入离校流程", status_code=409)
    reg = await session.get(EduRegistration, change.registration_id)
    if reg is None or reg.deleted_at is not None or reg.org_id != change.org_id or reg.valid_to is not None:
        raise AppException("学籍变更对应的有效学籍不存在", status_code=409)
    student = (await session.exec(select(EduStudent).where(EduStudent.id == reg.student_id,
        EduStudent.org_id == change.org_id, EduStudent.deleted_at.is_(None)).with_for_update())).first()
    if student is None:
        raise AppException("学籍变更对应学生不存在", status_code=409)
    previous_id = change.flex_form.get("exit_id")
    if previous_id:
        existing = await session.get(EduStudentExit, UUID(previous_id), with_for_update=True)
        if (existing is None or existing.student_id != student.id or existing.org_id != student.org_id
                or existing.deleted_at is not None or existing.status == "cancelled"
                or existing.flex_form.get("registration_change_id") != str(change.id)):
            raise AppException("学籍变更关联离校单已变化，请重新核实", status_code=409)
        return existing.model_dump(mode="json")
    from .student_archive_schemas import ExitCreate
    payload = ExitCreate(student_id=student.id, date_of_leaving=change.effective_date,
        leaving_type={"withdraw": "退学", "transfer_out": "转学"}[change.change_type_code],
        destination=change.flex_form.get("transfer_school"), reason_for_leaving=change.reason)
    return await _create_exit(session, student, payload, user, change=change)


async def _create_exit(session, student, payload, user, *, change=None):
    if not student.is_active or student.status_code in {"left", "graduated"}:
        raise AppException("学生已离校", status_code=409)
    registration = (await session.exec(select(EduRegistration.id).where(
        EduRegistration.student_id == student.id, EduRegistration.org_id == student.org_id,
        EduRegistration.deleted_at.is_(None), EduRegistration.valid_to.is_(None),
        EduRegistration.status_code.in_(["enrolled", "suspended"])))).first()
    if registration is None:
        raise AppException("学生没有有效学籍，请先补齐学籍", status_code=409)
    existing = (await session.exec(select(EduStudentExit).where(EduStudentExit.student_id == student.id, EduStudentExit.deleted_at.is_(None), EduStudentExit.status == "pending"))).first()
    if existing:
        raise AppException("已有办理中的离校申请", status_code=409)
    record = EduStudentExit(**payload.model_dump(exclude={"org_id", "starter_choices"}), org_id=student.org_id, status="pending",
        flex_form={"registration_change_id": str(change.id)} if change else {}, created_by=user.user_id, updated_by=user.user_id)
    session.add(record)
    await session.flush()
    session.add(EduStudentExitAction(student_id=student.id, org_id=student.org_id, exit_id=record.id, event="apply",
        note="学籍变更审批通过，进入统一离校流程" if change else None, created_by=user.user_id))
    if change is not None:
        change.flex_form = {**change.flex_form, "exit_id": str(record.id), "execution_status": "awaiting_exit"}
        change.updated_at, change.updated_by = utc_now(), user.user_id
        session.add(change)
    await session.flush()
    return record.model_dump(mode="json")


async def process_exit(session, exit_id, event, user, department=None, note=None, approved=True, is_refund_required=None):
    if event == "complete":
        # Formal departure owns its existing historical execution rules, but
        # must serialize with member edits before it locks the student row.
        from .relationship_governance_repository import lock_relationships
        await lock_relationships(session)
    # Read identity first, then lock student before exit everywhere to avoid inverse lock order.
    identity = (await session.exec(select(EduStudentExit.student_id).where(EduStudentExit.id == exit_id, EduStudentExit.deleted_at.is_(None)))).first()
    if identity is None:
        raise AppException("离校申请不存在", status_code=404)
    permission = "student:update" if event == "cancel" else "student:exit:complete" if event == "complete" else f"student:exit:confirm:{department}"
    student = await locked_student(session, identity, user, permission)
    record = (await session.exec(select(EduStudentExit).where(EduStudentExit.id == exit_id, EduStudentExit.org_id == student.org_id).with_for_update())).first()
    if record.status != "pending":
        raise AppException("离校申请已结束，不能重复办理", status_code=409)
    if event == "confirm":
        raise AppException("请在统一审批待办中办理学生离校审批", status_code=409)
    elif event == "cancel":
        record.status = "cancelled"
    elif event == "complete":
        approval = await exit_approval(session, record)
        if approval is None or approval.status_code != "completed":
            raise AppException("学生离校审批尚未通过，不能完成离校", status_code=409)
        if record.date_of_leaving > local_now().date():
            raise AppException("离校日期尚未到达，不能提前结束学籍", status_code=409)
        regs = (await session.exec(select(EduRegistration).where(EduRegistration.student_id == student.id, EduRegistration.org_id == student.org_id, EduRegistration.deleted_at.is_(None), EduRegistration.valid_to.is_(None)).with_for_update())).all()
        if not regs:
            raise AppException("学生没有有效学籍，请先补齐学籍", status_code=409)
        members = (await session.exec(select(EduClassMember).where(EduClassMember.student_id == student.id, EduClassMember.org_id == student.org_id, EduClassMember.valid_to.is_(None)).with_for_update())).all()
        if any(r.valid_from > record.date_of_leaving for r in [*regs, *members]):
            raise AppException("离校日期不能早于学籍或入班日期", status_code=409)
        status, change = {"毕业": ("graduated", "graduate"), "退学": ("withdrawn", "withdraw"), "转学": ("transferred_out", "transfer_out")}[record.leaving_type]
        for reg in regs:
            linked_id = record.flex_form.get("registration_change_id")
            linked = await session.get(EduRegistrationChange, UUID(linked_id), with_for_update=True) if linked_id else None
            if linked_id and linked is None:
                raise AppException("关联学籍变更不存在", status_code=409)
            if linked:
                if linked.registration_id != reg.id or linked.org_id != student.org_id or linked.status_code != "approved" or linked.change_type_code != change:
                    raise AppException("关联学籍变更与离校办理不匹配", status_code=409)
                linked.flex_form = {**linked.flex_form, "execution_status": "completed", "executed_at": utc_now().isoformat()}
                linked.updated_at, linked.updated_by = utc_now(), user.user_id
                session.add(linked)
            else:
                session.add(EduRegistrationChange(org_id=student.org_id, registration_id=reg.id, change_type_code=change, effective_date=record.date_of_leaving, reason=record.reason_for_leaving, status_code="approved", created_by=user.user_id, updated_by=user.user_id))
            reg.status_code, reg.valid_to, reg.updated_by, reg.updated_at = status, record.date_of_leaving, user.user_id, utc_now()
            session.add(reg)
        for member in members:
            member.valid_to, member.updated_by, member.updated_at = record.date_of_leaving, user.user_id, utc_now()
            session.add(member)
        student.status_code = "graduated" if status == "graduated" else "left"
        student.is_active, student.updated_by, student.updated_at = False, user.user_id, utc_now()
        session.add(student)
        from .student_account import set_student_account_active
        await set_student_account_active(session, student.party_id, False, user)
        record.status = "completed"
    record.updated_by, record.updated_at = user.user_id, utc_now()
    if event == "cancel":
        await mark_exit_change_cancelled(session, record, user.user_id)
    session.add(record)
    session.add(EduStudentExitAction(student_id=student.id, org_id=student.org_id, exit_id=record.id, event=event if approved else "blocked", department_code=department, note=note, created_by=user.user_id))
    return record.model_dump(mode="json")

async def reminder_students(session, student_id, line_ids, mode, user):
    from .repository import ENTITY_SPECS
    student = await ENTITY_SPECS["student"].repository.detail(session, str(student_id), user)
    if student is None:
        raise AppException("学生不存在或无权访问", status_code=404)
    fee_access = (await session.exec(select(EduStudent.id).where(EduStudent.id == student.id, *scoped_conditions(EduStudent, user, "student:fees:view"), *scoped_conditions(EduStudent, user, "notification_center:fee_remind")))).first()
    if fee_access is None:
        raise AppException("无权查看或提醒此学生收费", status_code=403)
    selected = [row for row in await fees(session, student) if row["id"] in {str(i) for i in line_ids} and row["outstanding_amount"] > 0]
    if len(selected) != len(set(line_ids)):
        raise AppException("勾选项目已缴清、已失效或不属于此学生", status_code=409)
    item_ids = {row["fee_item_id"] for row in selected if row["fee_item_id"]}
    targets = [student]
    if mode == "all":
        if not item_ids:
            raise AppException("合计账单不支持跨学生提醒")
        stmt = select(EduStudent).where(*scoped_conditions(EduStudent, user, "student:list"), *scoped_conditions(EduStudent, user, "student:fees:view"), *scoped_conditions(EduStudent, user, "notification_center:fee_remind"), EduStudent.org_id == student.org_id,
            EduStudent.id.in_(select(EduFeeBill.student_id).join(ArBill, ArBill.id == EduFeeBill.bill_id).join(ArBillLine, ArBillLine.bill_id == ArBill.id).where(ArBill.org_id == student.org_id, ArBill.status_code.not_in(["draft", "voided", "refunded"]), ArBillLine.fee_item_id.in_([UUID(i) for i in item_ids]), ArBillLine.amount_snapshot - ArBillLine.adjusted_amount - ArBillLine.paid_amount > 0))).limit(501)
        targets = (await session.exec(stmt)).all()
        if len(targets) > 500:
            raise AppException("范围超过 500 名学生，请缩小数据范围")
    enriched = await ENTITY_SPECS["student"].repository.enrich(session, [s.model_dump(mode="json") for s in targets])
    result = []
    for target, info in zip(targets, enriched):
        rows = selected if mode == "self" else [row for row in await fees(session, target) if row["fee_item_id"] in item_ids and row["outstanding_amount"] > 0]
        if rows:
            result.append({"student_id": str(target.id), "student_name": info["full_name"], "class_name": info.get("class_name") or "", "items": [{"item_name": row["item_name"][:64], "amount": float(row["outstanding_amount"])} for row in rows]})
    return result

async def require_no_followups(session, spec, item_id, user):
    parent = await spec.repository.detail(session, item_id, user)
    if parent is None:
        raise AppException("记录不存在或无权访问", status_code=404)
    await locked_student(session, parent.student_id, user, "student:delete")
    children = (await session.exec(select(EduStudentEmploymentFollowup.id).where(EduStudentEmploymentFollowup.employment_id == parent.id, EduStudentEmploymentFollowup.deleted_at.is_(None)).limit(1))).first()
    if children:
        raise AppException("此就业记录已有回访，请先删除回访", status_code=409)
