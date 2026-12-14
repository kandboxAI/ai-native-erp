"""申领待办的范围与来源状态，办理仍使用原申领服务。"""
from sqlalchemy import false, or_
from sqlalchemy.orm import load_only
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from app.core.exceptions import AppException
from app.modules.todo.lifecycle_service import pending_source_ids
from .catalog import PERM_APPROVE, PERM_CREATE
from .models import InvMaterialRequisition as Request

APPROVAL = "inventory_requisition.approval"
REVIEW = "inventory_requisition.review"
RECEIPT = "inventory_requisition.receipt"
TYPES = (REVIEW, APPROVAL, RECEIPT)


def visible_query(type_key, user):
    stmt = select(Request)
    if type_key == REVIEW:
        from app.modules.inventory.warehouse.review_repository import reviewer_scope_condition
        try:
            return stmt.where(Request.status_code == "pending_review", reviewer_scope_condition(Request, user))
        except AppException:
            return stmt.where(false())
    permission = PERM_APPROVE if type_key == APPROVAL else PERM_CREATE
    if permission not in user.permissions:
        return stmt.where(false())
    if type_key == RECEIPT:
        # 与收货接口一致：原申请人按本人关系签收，共享仓库所属组织不替代本人关系。
        return stmt.where(Request.status_code == "pending_receipt", Request.applicant_user_id == user.user_id)
    try:
        return stmt.where(Request.status_code == "submitted", *scoped_conditions(Request, user, permission))
    except AppException as error:
        if error.status_code != 403:
            raise
        return stmt.where(false())


def source_ids(type_key, user):
    return visible_query(type_key, user).with_only_columns(Request.id)


async def visible(session, type_key, user, source_id, org_id):
    # 待办只读取展示所需字段。旧审批/签收不应因尚未升级的前置审批列而导致整个首页 500。
    columns = [Request.id, Request.org_id, Request.request_no, Request.warehouse_id,
               Request.applicant_user_id, Request.applicant_name_snapshot, Request.status_code]
    if type_key == REVIEW:
        columns += [Request.review_type_key, Request.review_label_snapshot]
    stmt = visible_query(type_key, user).options(load_only(*columns, raiseload=True)).where(
        Request.id == source_id, Request.org_id == org_id)
    return (await session.exec(stmt)).first()


async def sync_page(session, cursor, size=100):
    stmt = select(Request).where(or_(
        Request.status_code.in_(("pending_review", "submitted", "pending_receipt")), Request.id.in_(pending_source_ids(TYPES)),
    ))
    if cursor is not None:
        stmt = stmt.where(Request.id > cursor)
    return (await session.exec(stmt.order_by(Request.id).limit(size).with_for_update(skip_locked=True))).all()
