"""离校财务读取契约：校验学生范围后，只读其收费账户、原收款和已关联退费；AR 写入经公开服务。"""
from sqlmodel import select
from app.core.exceptions import AppException
from app.modules.ar.models import ArRefund
from .fee_repository import fee_repository as fees
from .student_archive_models import EduStudentExit, EduStudentExitTask, EduStudentExitRefund
from .student_archive_repository import locked_student


async def context(session, exit_id, user):
    student_id = (await session.exec(select(EduStudentExit.student_id).where(
        EduStudentExit.id == exit_id, EduStudentExit.deleted_at.is_(None)))).first()
    if student_id is None:
        raise AppException("离校申请不存在", 404)
    student = await locked_student(session, student_id, user, "student:exit:confirm:finance")
    record = (await session.exec(select(EduStudentExit).where(
        EduStudentExit.id == exit_id, EduStudentExit.org_id == student.org_id,
        EduStudentExit.deleted_at.is_(None)).with_for_update())).first()
    if record is None:
        raise AppException("离校申请与学生所属组织不一致", 409)
    account_pair = await fees.account_of_student(session, student.id)
    account = account_pair[0] if account_pair else None
    if account is not None and account.org_id != student.org_id:
        raise AppException("学生收费账户与所属组织不一致", 409)
    return student, record, account


async def linked_refunds(session, record, *, lock=False):
    statement = select(ArRefund).join(EduStudentExitRefund, EduStudentExitRefund.refund_id == ArRefund.id).where(
        EduStudentExitRefund.exit_id == record.id, EduStudentExitRefund.org_id == record.org_id,
        EduStudentExitRefund.student_id == record.student_id, EduStudentExitRefund.deleted_at.is_(None),
        ArRefund.org_id == record.org_id)
    return list((await session.exec(statement.with_for_update(of=ArRefund) if lock else statement)).all())


async def refund_for_request(session, record, request_key):
    return (await session.exec(select(ArRefund).join(EduStudentExitRefund, EduStudentExitRefund.refund_id == ArRefund.id).where(
        EduStudentExitRefund.exit_id == record.id, EduStudentExitRefund.request_key == request_key,
        EduStudentExitRefund.org_id == record.org_id, EduStudentExitRefund.deleted_at.is_(None),
        ArRefund.org_id == record.org_id))).first()


async def link_refund(session, record, refund, actor, request_key):
    session.add(EduStudentExitRefund(org_id=record.org_id, student_id=record.student_id,
        exit_id=record.id, refund_id=refund.id, request_key=request_key, created_by=actor, updated_by=actor))
    from .student_archive_models import EduStudentExitAction
    session.add(EduStudentExitAction(org_id=record.org_id, student_id=record.student_id, exit_id=record.id,
        event="refund_created", department_code="finance", note=f"生成退费单 {refund.refund_no}", created_by=actor, updated_by=actor))
    await session.flush()


def require_refund_review(is_refund_required, refunds):
    if is_refund_required is None:
        raise AppException("请核定本次离校是否需要退费", 409)
    active = [r for r in refunds if r.status_code in {"pending_approval", "approved", "refunded"}]
    if is_refund_required and not active:
        raise AppException("本次离校需要退费，请先生成有效退费单", 409)
    if not is_refund_required and active:
        raise AppException("已有有效退费单，请按需要退费核定", 409)
