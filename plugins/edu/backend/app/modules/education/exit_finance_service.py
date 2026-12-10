"""离校先核定并生成 AR 退费单即可放行；实际退款使用既有 AR 流程独立跟进。"""
from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.modules.ar.service import service as ar, refund_item
from . import exit_finance_repository as repository
from .student_archive_repository import fees


def require(user, permission):
    if permission not in user.permissions:
        raise AppException(f"缺少权限：{permission}", 403)


class ExitFinanceService:
    async def detail(self, exit_id, user):
        require(user, "student:exit:confirm:finance")
        permission = "ar_refund:list" if "ar_refund:list" in user.permissions else "ar_refund:manage"
        require(user, permission)
        async with get_session_context() as session:
            student, record, account = await repository.context(session, exit_id, user)
            ensure_org_access(user, student.org_id, permission)
            summary = {"has_account": account is not None, "successful_payment_count": 0,
                       "refundable_allocation_count": 0, "active_refund_count": 0}
            sources = await ar.refundable_sources(session, account_id=account.id, org_id=student.org_id,
                                                 diagnostics=summary) if account else []
            refunds = await repository.linked_refunds(session, record)
            debts = await fees(session, student)
            return {"sources": sources, "source_summary": summary, "refunds": [refund_item(r) for r in refunds],
                    "outstanding_amount": sum((r["outstanding_amount"] for r in debts), 0)}

    async def create(self, exit_id, payload, user):
        require(user, "student:exit:confirm:finance")
        require(user, "ar_refund:manage")
        async with get_session_context() as session, session.begin():
            student, record, account = await repository.context(session, exit_id, user)
            ensure_org_access(user, student.org_id, "ar_refund:manage")
            existing = await repository.refund_for_request(session, record, payload.request_key)
            if existing is not None:
                if (existing.payment_id != payload.payment_id or existing.bill_line_id != payload.bill_line_id
                        or existing.amount != payload.amount):
                    raise AppException("提交内容已变化，请刷新后重新核定", 409)
                return refund_item(existing)
            if record.status != "pending" or account is None:
                raise AppException("离校申请已结束或学生没有有效收费账户", 409)
            row = await ar.request_refund(session, org_id=student.org_id, account_id=account.id,
                payment_id=payload.payment_id, bill_line_id=payload.bill_line_id, amount=payload.amount,
                refund_method_code=payload.refund_method_code, reason=payload.reason, created_by=user.user_id)
            await repository.link_refund(session, record, row, user.user_id, payload.request_key)
            return refund_item(row)


service = ExitFinanceService()
