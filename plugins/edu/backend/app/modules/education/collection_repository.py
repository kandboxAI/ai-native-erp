"""班级收款只读财务账单契约：校验学校、学生账户和本班关系，禁止写财务表。"""
from dataclasses import dataclass
from datetime import date
from typing import Any
from sqlalchemy import String, Uuid, cast, delete, or_, and_, func
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions, register_related_scope, has_global_access
from app.modules.ar.models import ArFeeItem, ArBill, ArBillLine, ArAccount
from app.modules.dictionary.models import SysDict
from app.modules.dictionary_item.models import SysDictItem
from app.modules.masterdata.models import MdPerson
from app.modules.message_bus.models import IntOutboxEvent
from .models import EduClass, EduStudent, EduClassMember, EduTerm
from .scope import head_teacher_class_ids
from .fee_models import EduFeeBill, EduFeeAccount
from .collection_models import EduFeeCollection as Batch, EduFeeCollectionLine as Line, EduFeeCollectionAllocation as Link, EduFeePeriod

VIEW = "education:collection:view"
MANAGE = "education:collection:manage"
REVIEW = "education:collection:review"
COLLECTION_STATUSES = ("submitted", "returned", "posted")
TERM_BILLS_ISSUED = "edu_term_bills_issued"
TERM_ISSUE_TABLES = tuple(model.__tablename__ for model in (ArBill, ArBillLine, EduFeeBill, Batch, Line, Link))

def can_manage_all(user):
    """全租户登记授权（内置管理员默认具备）；不按角色名旁路授权。"""
    return MANAGE in user.permissions and has_global_access(user, MANAGE)

register_related_scope(Batch.__tablename__, lambda table, user: table.class_id.in_(head_teacher_class_ids(user)))

@dataclass
class BillSource:
    student_id: Any
    line: Any
    bill: Any
    item: Any
    extension: Any
    term: Any = None
    period: Any = None

class CollectionRepository:
    def _term_issue_scope(self, user):
        classes = select(cast(EduClass.id, String)).where(
            EduClass.id.in_(head_teacher_class_ids(user)), EduClass.deleted_at.is_(None),
        )
        return select(IntOutboxEvent.id).where(
            IntOutboxEvent.event_type_code == TERM_BILLS_ISSUED,
            IntOutboxEvent.payload["class_id"].as_string().in_(classes),
        )

    def _uncovered_issue_students(self):
        from .fee_deferral_repository import line_deferrals
        from app.framework.datetime_local import local_now
        deferred = line_deferrals().subquery()
        bill_ids = func.jsonb_array_elements_text(
            IntOutboxEvent.payload["bill_ids"]
        ).table_valued("value").lateral()
        submitted_amount = (
            select(func.coalesce(func.sum(Link.amount), 0)).select_from(Link)
            .join(Line, Line.id == Link.line_id)
            .join(Batch, Batch.id == Line.collection_id)
            .where(
                Link.bill_line_id == ArBillLine.id,
                Link.org_id == ArBillLine.org_id,
                Line.org_id == ArBillLine.org_id,
                Batch.org_id == ArBillLine.org_id,
                Line.student_id == EduFeeBill.student_id,
                Batch.status_code == "submitted",
                Batch.deleted_at.is_(None),
            ).correlate(ArBillLine, EduFeeBill).scalar_subquery()
        )
        return (
            select(EduFeeBill.student_id).select_from(bill_ids)
            .join(ArBill, ArBill.id == cast(bill_ids.c.value, Uuid))
            .join(EduFeeBill, EduFeeBill.bill_id == ArBill.id)
            .join(ArBillLine, ArBillLine.bill_id == ArBill.id)
            .outerjoin(deferred, and_(deferred.c.bill_line_id == ArBillLine.id,
                deferred.c.deferred_until >= local_now().date()))
            .where(
                EduFeeBill.org_id == ArBill.org_id, ArBillLine.org_id == ArBill.org_id,
                ArBill.status_code.not_in(("draft", "voided")), ArBill.balance_amount > 0,
                ArBillLine.amount_snapshot - ArBillLine.adjusted_amount - ArBillLine.paid_amount > submitted_amount + func.coalesce(deferred.c.deferred_amount, 0),
            ).correlate(IntOutboxEvent)
        )

    def term_issue_sources(self, user):
        return self._term_issue_scope(user).where(self._uncovered_issue_students().exists())

    async def term_issue_remaining(self, session, event_id, user):
        remaining = self._uncovered_issue_students().with_only_columns(
            func.count(func.distinct(EduFeeBill.student_id)), maintain_column_froms=True,
        ).scalar_subquery()
        query = select(remaining).select_from(IntOutboxEvent).where(
            IntOutboxEvent.id == event_id, IntOutboxEvent.id.in_(self._term_issue_scope(user)),
        )
        return (await session.exec(query)).first()

    async def term_issue_payload(self, session, event_id, user):
        query = select(IntOutboxEvent.payload).where(
            IntOutboxEvent.id == event_id, IntOutboxEvent.id.in_(self._term_issue_scope(user)),
        )
        return (await session.exec(query)).first()

    def student_sources(self, user_id):
        return select(EduStudent.id).join(MdPerson, MdPerson.party_id == EduStudent.party_id).where(
            MdPerson.user_id == user_id, MdPerson.deleted_at.is_(None),
            EduStudent.deleted_at.is_(None), EduStudent.is_active.is_(True),
        )

    async def owns_student(self, s, user_id, student_id, org_id):
        query = self.student_sources(user_id).where(EduStudent.id == student_id, EduStudent.org_id == org_id)
        return (await s.exec(query)).first() is not None

    async def pending_for_student(self,session,user,org_id,student_id):
        return list((await session.exec(select(Batch.id,Line.amount).join(Line,Line.collection_id==Batch.id).where(
            Batch.org_id==org_id,Line.org_id==org_id,Line.student_id==student_id,Batch.status_code=='submitted',
            *scoped_conditions(Batch,user,REVIEW)))).all())

    async def classes(self, s, user, *, write=False):
        conditions = scoped_conditions(EduClass, user, MANAGE if write else VIEW)
        if not can_manage_all(user) and (write or REVIEW not in user.permissions):
            conditions.append(EduClass.id.in_(head_teacher_class_ids(user)))
        if write:
            conditions.append(EduClass.is_active.is_(True))
        return (await s.exec(select(EduClass).where(*conditions).order_by(EduClass.class_name))).all()

    async def classroom(self, s, user, class_id, *, write=False):
        return next((c for c in await self.classes(s, user, write=write) if c.id == class_id), None)

    async def roster(self, s, classroom):
        today = date.today()
        return (await s.exec(select(EduStudent, MdPerson).join(MdPerson, MdPerson.party_id == EduStudent.party_id).where(
            EduStudent.org_id == classroom.org_id, EduStudent.deleted_at.is_(None), EduStudent.is_active.is_(True),
            MdPerson.deleted_at.is_(None), EduStudent.id.in_(select(EduClassMember.student_id).where(
                EduClassMember.class_id == classroom.id, EduClassMember.org_id == classroom.org_id,
                EduClassMember.valid_from <= today, or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > today))),
        ).order_by(EduStudent.student_no))).all()

    def source_statement(self, org_id):
        # 公开结果仅发布学生归属、项目、账单期间和项目金额，不返回付款人或支付凭据。
        return select(EduFeeBill.student_id, ArBillLine, ArBill, ArFeeItem, EduFeeBill, EduTerm, EduFeePeriod).select_from(ArBillLine).join(
            ArBill, ArBill.id == ArBillLine.bill_id).join(EduFeeBill, EduFeeBill.bill_id == ArBill.id).join(
            ArFeeItem, ArFeeItem.id == ArBillLine.fee_item_id).join(EduFeeAccount, EduFeeAccount.account_id == ArBill.account_id).join(
            ArAccount, ArAccount.id == ArBill.account_id).outerjoin(EduTerm, and_(EduTerm.id == EduFeeBill.term_id, EduTerm.org_id == org_id)).outerjoin(
            EduFeePeriod, and_(EduFeePeriod.id == EduFeeBill.billing_period_id, EduFeePeriod.org_id == org_id,
                              EduFeePeriod.fee_item_id == ArBillLine.fee_item_id)).where(
                ArBill.org_id == org_id, ArBillLine.org_id == org_id, EduFeeBill.org_id == org_id,
                ArFeeItem.org_id == org_id, ArFeeItem.deleted_at.is_(None),
                EduFeeAccount.org_id == org_id, ArAccount.org_id == org_id, ArAccount.deleted_at.is_(None),
                EduFeeAccount.student_id == EduFeeBill.student_id, ArBill.currency_code == "CNY",
                ArBill.status_code.in_(["unpaid", "partially_paid", "paid", "refunded"]),
            ).order_by(ArBill.due_date.asc().nulls_last(), ArBill.bill_date, ArBill.id, ArBillLine.line_no, ArBillLine.id)

    async def bill_rows(self, s, org_id, student_ids):
        if not student_ids:
            return []
        rows = (await s.exec(self.source_statement(org_id).where(EduFeeBill.student_id.in_(student_ids)))).all()
        return [BillSource(*r) for r in rows]

    async def submitted_student_ids(self, s, org_id, fee_item_id, period_key, student_ids, *, exclude_batch_id=None):
        if not student_ids:
            return set()
        stmt = select(Line.student_id).join(Batch, Batch.id == Line.collection_id).where(
            Batch.org_id == org_id, Line.org_id == org_id, Batch.fee_item_id == fee_item_id,
            Batch.period_key_snapshot == period_key, Batch.status_code == "submitted",
            Batch.deleted_at.is_(None), Line.student_id.in_(student_ids),
        )
        if exclude_batch_id is not None:
            stmt = stmt.where(Batch.id != exclude_batch_id)
        return set((await s.exec(stmt)).all())

    async def source_rows(self, s, batch, student_ids, bill_line_ids, *, lock=False):
        if not bill_line_ids:
            return []
        stmt = self.source_statement(batch.org_id).where(EduFeeBill.student_id.in_(student_ids),
            ArBillLine.fee_item_id == batch.fee_item_id, ArBillLine.id.in_(bill_line_ids))
        if lock:
            stmt = stmt.with_for_update(of=(ArBillLine, ArBill)).execution_options(populate_existing=True)
        return [BillSource(*r) for r in (await s.exec(stmt)).all()]

    async def list(self, s, user, status_code, page, page_size):
        conditions = scoped_conditions(Batch, user, VIEW)
        conditions.append(Batch.status_code.in_(COLLECTION_STATUSES))
        if REVIEW not in user.permissions and not can_manage_all(user):
            conditions.append(Batch.class_id.in_(head_teacher_class_ids(user)))
        if status_code:
            conditions.append(Batch.status_code == status_code)
        total = (await s.exec(select(func.count()).select_from(Batch).where(*conditions))).one()
        rows = (await s.exec(select(Batch, EduClass.class_name, ArFeeItem.item_name).join(EduClass, EduClass.id == Batch.class_id)
            .join(ArFeeItem, ArFeeItem.id == Batch.fee_item_id).where(*conditions)
            .order_by(Batch.created_at.desc(), Batch.id.desc()).offset((page-1)*page_size).limit(page_size))).all()
        return rows, total

    async def batch(self, s, user, batch_id, *, permission=VIEW, lock=False):
        stmt = select(Batch).where(Batch.id == batch_id, Batch.status_code.in_(COLLECTION_STATUSES),
                                   *scoped_conditions(Batch, user, permission))
        if permission in {VIEW, MANAGE} and REVIEW not in user.permissions and not can_manage_all(user):
            stmt = stmt.where(Batch.class_id.in_(head_teacher_class_ids(user)))
        if lock:
            stmt = stmt.with_for_update()
        return (await s.exec(stmt)).first()

    async def lines(self, s, batch_id):
        return (await s.exec(select(Line, EduStudent.student_no, MdPerson.full_name)
            .join(EduStudent, EduStudent.id == Line.student_id).join(MdPerson, MdPerson.party_id == EduStudent.party_id)
            .where(Line.collection_id == batch_id).order_by(EduStudent.student_no))).all()

    async def names(self, s, batch):
        row = (await s.exec(select(EduClass.class_name, ArFeeItem.item_name).select_from(Batch)
            .join(EduClass, EduClass.id == Batch.class_id).join(ArFeeItem, ArFeeItem.id == Batch.fee_item_id)
            .where(Batch.id == batch.id))).first()
        return {"class_name": row[0], "item_name": row[1]} if row else {}

    async def links(self, s, line_id):
        return (await s.exec(select(Link).where(Link.line_id == line_id).order_by(Link.id))).all()

    async def batch_links(self, s, batch_id):
        return (await s.exec(select(Link).join(Line, Line.id == Link.line_id).where(Line.collection_id == batch_id).order_by(Link.id))).all()

    async def clear_lines(self, s, batch_id):
        await s.exec(delete(Link).where(Link.line_id.in_(select(Line.id).where(Line.collection_id == batch_id))))
        await s.exec(delete(Line).where(Line.collection_id == batch_id))
        await s.flush()

    async def payment_methods(self, s):
        return (await s.exec(select(SysDictItem).join(SysDict, SysDict.id == SysDictItem.dict_id).where(
            SysDict.dict_code == "ar_pay_method", SysDict.is_active.is_(True), SysDict.deleted_at.is_(None),
            SysDictItem.is_active.is_(True), SysDictItem.deleted_at.is_(None)))).all()

    async def lock_account(self, s, batch, student_id):
        return (await s.exec(select(ArAccount).join(EduFeeAccount, EduFeeAccount.account_id == ArAccount.id).where(
            EduFeeAccount.student_id == student_id, EduFeeAccount.org_id == batch.org_id,
            ArAccount.org_id == batch.org_id, ArAccount.deleted_at.is_(None)).with_for_update(of=ArAccount))).first()

    async def add(self, s, row):
        s.add(row)
        await s.flush()

repository = CollectionRepository()
