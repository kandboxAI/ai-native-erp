"""教育学费（L3）数据访问层：读 L2 的 ``ar_`` 表时一律用 join，写操作一律交给 ``ar`` 服务。

分层边界（erp-layered-architecture）
------------------------------------
- 本层可以引用 L1（``md_person``）、L2（``ar_*``）、L3 教育表（``edu_*``）；
- **L2 不允许引用本层**：所以“按班级/专业/学生看账单、收款、欠费”的报表都在这里实现，
  ``ar/repository.py`` 只提供不含行业维度的取数。
- 账户主体是 ``md_party``；学生的收费账户通过 ``edu_fee_account`` 一对一扩展（ar-billing-design §6.1）。
"""

from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, case, func, or_
from sqlmodel import select

from app.auth.scope_filters import org_column_scope_condition, scoped_conditions
from app.modules.ar.models import (
    ArAccount,
    ArBill,
    ArBillLine,
    ArCharge,
    ArFeeItem,
    ArFeeStandard,
    ArPayment,
)
from app.modules.masterdata.models import MdPerson
from app.modules.organization.models import SysOrg

from .fee_models import EduFeeAccount, EduFeeBill, EduFeeStandardScope
from .models import (
    EduAcademicYear,
    EduClass,
    EduClassMajor,
    EduClassMember,
    EduMajor,
    EduRegistration,
    EduStudent,
    EduTerm,
)
from .repository import open_registration_ids
from .scope import _open
from .organization_rules import ORG_TYPE_CAMPUS, SCHOOL_LEVEL_TYPES

ZERO = Decimal("0")


async def _count(session, query) -> int:
    return int((await session.exec(select(func.count()).select_from(query.subquery()))).one())


def _page(query, params, order_by):
    return query.order_by(*order_by).offset((params.page - 1) * params.page_size).limit(params.page_size)


def _open_member(today: date | None = None):
    """班级成员的有效期（左闭右开，valid_to 为空表示至今）。"""
    return _open(EduClassMember, today)


def _current_member_id(student_table, student_id, class_id=None):
    membership = select(EduClassMember.id).where(
        EduClassMember.student_id == student_id,
        EduClassMember.org_id == student_table.org_id,
        _open_member(),
    ).correlate(student_table)
    if class_id is not None:
        membership = membership.where(EduClassMember.class_id == class_id)
    return membership.order_by(
        EduClassMember.valid_from.desc(), EduClassMember.id.desc(),
    ).limit(1).scalar_subquery()


class FeeRepository:
    # ─────────────────────────── 收费账户 ───────────────────────────

    async def account_of_student(self, session, student_id: UUID):
        return (
            await session.exec(
                select(ArAccount, EduFeeAccount)
                .join(EduFeeAccount, EduFeeAccount.account_id == ArAccount.id)
                .where(EduFeeAccount.student_id == student_id, ArAccount.deleted_at.is_(None))
            )
        ).first()

    async def accounts_of_students(self, session, student_ids: list[UUID]) -> dict[UUID, tuple]:
        if not student_ids:
            return {}
        rows = (
            await session.exec(
                select(EduFeeAccount.student_id, ArAccount, EduFeeAccount)
                .join(ArAccount, ArAccount.id == EduFeeAccount.account_id)
                .where(EduFeeAccount.student_id.in_(student_ids), ArAccount.deleted_at.is_(None))
            )
        ).all()
        return {student_id: (account, ext) for student_id, account, ext in rows}

    # ─────────────────────────── 待计费学生 ───────────────────────────

    async def billable_students(
        self,
        session,
        *,
        org_id: UUID | None = None,
        class_ids: list[UUID] | None = None,
        cohort: int | None = None,
        grade_level: int | None = None,
        major_ids: list[UUID] | None = None,
        study_mode_code: str | None = None,
        keyword: str | None = None,
        limit: int = 5000,
    ):
        """在籍学生（含姓名、班级、当前学籍，以及该生专业对应的班级专业）。

        专业取学籍。学习形式优先学籍，学籍未填时用「该生专业」在本班的那条关联，不取班级主专业。
        """
        query = (
            select(EduStudent, MdPerson, EduClass, EduRegistration, EduClassMajor)
            .join(MdPerson, MdPerson.party_id == EduStudent.party_id, isouter=True)
            .join(
                EduClassMember,
                (EduClassMember.student_id == EduStudent.id) & _open_member(),
                isouter=True,
            )
            .join(EduClass, EduClass.id == EduClassMember.class_id, isouter=True)
            .join(
                EduRegistration,
                and_(
                    EduRegistration.student_id == EduStudent.id,
                    EduRegistration.id.in_(open_registration_ids()),
                ),
                isouter=True,
            )
            .join(
                EduClassMajor,
                and_(
                    EduClassMajor.class_id == EduClass.id,
                    EduClassMajor.major_id == EduRegistration.major_id,
                ),
                isouter=True,
            )
            .where(EduStudent.deleted_at.is_(None), EduStudent.is_active.is_(True))
        )
        if org_id is not None:
            query = query.where(EduStudent.org_id == org_id,
                or_(EduRegistration.id.is_(None), EduRegistration.org_id == org_id),
                or_(EduClass.id.is_(None), EduClass.org_id == org_id))
        if class_ids:
            query = query.where(EduClassMember.class_id.in_(class_ids))
        if cohort is not None:
            query = query.where(func.coalesce(EduRegistration.cohort, EduClass.cohort) == cohort)
        if grade_level is not None:
            query = query.where(EduClass.grade_level == grade_level)
        if major_ids:
            query = query.where(EduRegistration.major_id.in_(major_ids))
        if study_mode_code:
            query = query.where(
                or_(
                    EduRegistration.study_mode_code == study_mode_code,
                    and_(
                        EduRegistration.study_mode_code.is_(None),
                        EduClassMajor.study_mode_code == study_mode_code,
                    ),
                )
            )
        if keyword:
            word = f"%{keyword.strip()}%"
            query = query.where(or_(EduStudent.student_no.ilike(word), MdPerson.full_name.ilike(word)))
        return list((await session.exec(query.distinct()
            .order_by(EduStudent.student_no, EduStudent.id, EduClass.id).limit(limit))).all())

    async def standard_scopes(self, session, fee_standard_ids: list[UUID]) -> dict[UUID, EduFeeStandardScope]:
        if not fee_standard_ids:
            return {}
        rows = (
            await session.exec(
                select(EduFeeStandardScope).where(EduFeeStandardScope.fee_standard_id.in_(fee_standard_ids))
            )
        ).all()
        from .fee_management_repository import repository as management
        targets = await management.targets(session, fee_standard_ids)
        from .fee_treatment_repository import repository as treatments
        group_ids = {row.treatment_group_id for row in rows if row.treatment_group_id}
        members = await treatments.current_members(session, group_ids)
        from .fee_treatment_models import EduFeeTreatmentGroup
        groups = (await session.exec(select(EduFeeTreatmentGroup).where(EduFeeTreatmentGroup.id.in_(group_ids)))).all() if group_ids else []
        for row in rows:
            object.__setattr__(row, "_targets", [target for target in targets if target.fee_standard_id == row.fee_standard_id])
            object.__setattr__(row, "_treatment_student_ids", {m.student_id for m in members if m.group_id == row.treatment_group_id})
            object.__setattr__(row, "_treatment_group_name", next((g.group_name for g in groups if g.id == row.treatment_group_id and g.org_id == row.org_id), "特殊待遇名单"))
        return {row.fee_standard_id: row for row in rows}

    async def standard_scope(self, session, fee_standard_id: UUID) -> EduFeeStandardScope | None:
        return (await self.standard_scopes(session, [fee_standard_id])).get(fee_standard_id)

    async def scope_display(self, session, scopes, user, permission):
        from .fee_management_repository import repository as management
        from .fee_standard_scope import target_ids
        student_ids = {ident for scope in scopes for ident in target_ids(scope, "student_id")}
        class_ids = {ident for scope in scopes for ident in target_ids(scope, "class_id")}
        students = (await session.exec(management.student_query(user, permission).where(EduStudent.id.in_(student_ids)))).all() if student_ids else []
        classes = (await session.exec(select(EduClass).where(EduClass.id.in_(class_ids),
            *scoped_conditions(EduClass, user, permission)))).all() if class_ids else []
        for scope in scopes:
            object.__setattr__(scope, "_student_options", [dict(value=str(s.id), label=f"{s.student_no} {name or ''}")
                for s, name in students if s.id in target_ids(scope, "student_id")])
            object.__setattr__(scope, "_class_names", [c.class_name for c in classes if c.id in target_ids(scope, "class_id")])

    async def overlapping_standards(
        self,
        session,
        *,
        org_id: UUID,
        fee_item_id: UUID,
        major_ids: list[UUID] | None,
        valid_from,
        valid_to,
        exclude_id: UUID | None = None,
    ) -> list[ArFeeStandard]:
        """同一收费项目下，适用专业集合有交叉且有效期重叠的已有标准。"""
        from .fee_standard_scope import major_sets_overlap

        query = select(ArFeeStandard).where(
            ArFeeStandard.org_id == org_id,
            ArFeeStandard.fee_item_id == fee_item_id,
            ArFeeStandard.deleted_at.is_(None),
            ArFeeStandard.valid_from < (valid_to if valid_to is not None else date(9999, 12, 31)),
            or_(ArFeeStandard.valid_to.is_(None), ArFeeStandard.valid_to > valid_from),
        )
        if exclude_id is not None:
            query = query.where(ArFeeStandard.id != exclude_id)
        rows = list((await session.exec(query)).all())
        if not rows:
            return []
        scopes = await self.standard_scopes(session, [row.id for row in rows])
        target = frozenset(major_ids) if major_ids else None
        return [row for row in rows if major_sets_overlap(scopes.get(row.id), target)]

    async def standard_items(self, session, ids):
        if not ids:
            return {}
        rows = (await session.exec(select(ArFeeItem).where(ArFeeItem.id.in_(ids), ArFeeItem.deleted_at.is_(None)))).all()
        return {row.id: row for row in rows}

    async def import_standard_match(self, session, org_id, standard_name):
        return list((await session.exec(select(ArFeeStandard).where(
            ArFeeStandard.org_id == org_id, ArFeeStandard.standard_name == standard_name,
            ArFeeStandard.deleted_at.is_(None)))).all())

    async def import_major_options(self, session, org_id):
        return list((await session.exec(select(EduMajor).where(
            EduMajor.org_id == org_id, EduMajor.deleted_at.is_(None), EduMajor.is_active.is_(True)))).all())

    async def standard_choices(self, session, user, org_id, bill_date, keyword, page, page_size, *, monthly=False):
        from app.auth.scope_filters import org_column_scope_condition
        conditions = [ArFeeStandard.org_id == org_id, ArFeeStandard.deleted_at.is_(None),
                      ArFeeItem.deleted_at.is_(None), ArFeeItem.is_active.is_(True),
                      ArFeeItem.org_id == org_id, ArFeeStandard.valid_from <= bill_date,
                      or_(ArFeeStandard.valid_to.is_(None), ArFeeStandard.valid_to > bill_date)]
        conditions.append(
            ArFeeStandard.billing_cycle_code == "month" if monthly else ArFeeStandard.billing_cycle_code != "month"
        )
        scoped = org_column_scope_condition(ArFeeStandard.org_id, user, "education:fee:plan")
        if scoped is not None:
            conditions.append(scoped)
        if keyword.strip():
            word = f"%{keyword.strip()}%"
            conditions.append(or_(ArFeeStandard.standard_name.ilike(word), ArFeeItem.item_name.ilike(word),
                                  ArFeeItem.item_no.ilike(word)))
        query = select(ArFeeStandard, ArFeeItem).join(ArFeeItem, ArFeeItem.id == ArFeeStandard.fee_item_id).where(*conditions)
        total = (await session.exec(select(func.count()).select_from(query.subquery()))).one()
        rows = (await session.exec(query.order_by(ArFeeStandard.standard_name, ArFeeStandard.id)
                                  .offset((page - 1) * page_size).limit(page_size))).all()
        return rows, total

    # ─────────────────────────── 学费单 ───────────────────────────

    def _bill_query(self, params, user, permission: str):
        class_id = getattr(params, "class_id", None)
        query = (
            select(ArBill, EduFeeBill, EduStudent, MdPerson, EduClass, EduMajor)
            .select_from(ArBill)
            .join(ArAccount, ArAccount.id == ArBill.account_id)
            .join(EduFeeBill, EduFeeBill.bill_id == ArBill.id, isouter=True)
            .join(EduStudent, EduStudent.id == EduFeeBill.student_id, isouter=True)
            .join(
                MdPerson,
                MdPerson.party_id == func.coalesce(EduStudent.party_id, ArAccount.party_id),
                isouter=True,
            )
            .join(
                EduClassMember,
                EduClassMember.id == _current_member_id(EduStudent, EduStudent.id, class_id),
                isouter=True,
            )
            .join(EduClass, EduClass.id == EduClassMember.class_id, isouter=True)
            .join(
                EduRegistration,
                and_(
                    EduRegistration.student_id == EduStudent.id,
                    EduRegistration.id.in_(open_registration_ids()),
                ),
                isouter=True,
            )
            .join(EduMajor, EduMajor.id == EduRegistration.major_id, isouter=True)
            .where(*scoped_conditions(ArBill, user, permission))
            .where(or_(EduFeeBill.bill_id.is_not(None), ArAccount.account_type_code == "applicant"))
        )
        if getattr(params, "status_code", None):
            query = query.where(ArBill.status_code == params.status_code)
        if getattr(params, "status_codes", None):
            query = query.where(ArBill.status_code.in_(params.status_codes.split(",")))
        if getattr(params, "is_dashboard_scope", False):
            from app.core.exceptions import AppException
            if "ar_report:view" not in user.permissions:
                raise AppException("查看经营看板对应明细需要应收报表权限", 403)
            query = query.where(*scoped_conditions(ArBill, user, "ar_report:view"),
                ArAccount.org_id == ArBill.org_id, ArAccount.deleted_at.is_(None),
                ArBill.status_code.not_in(("draft", "voided")),
                or_(EduFeeBill.bill_id.is_(None), EduFeeBill.org_id == ArBill.org_id))
        if getattr(params, "term_id", None):
            # 在校生：edu_fee_bill.term_id；招生申请学费单：ar_bill.flex_form.term_id
            term_key = str(params.term_id)
            query = query.where(
                or_(
                    EduFeeBill.term_id == params.term_id,
                    ArBill.flex_form["term_id"].as_string() == term_key,
                )
            )
        if class_id is not None:
            query = query.where(EduClassMember.id.is_not(None))
        if getattr(params, "major_id", None):
            query = query.where(EduRegistration.major_id == params.major_id)
        if getattr(params, "only_arrears", False):
            query = query.where(ArBill.balance_amount > ZERO, ArBill.status_code.not_in(("draft", "voided")))
        if getattr(params, "only_deferred", False):
            from .fee_deferral_repository import bill_deferrals
            deferred = bill_deferrals().subquery()
            query = query.where(ArBill.id.in_(select(deferred.c.bill_id)), ArBill.balance_amount > ZERO,
                ArBill.status_code.not_in(("draft", "voided")))
        keyword = getattr(params, "keyword", None)
        if keyword:
            word = f"%{keyword.strip()}%"
            query = query.where(
                or_(ArBill.bill_no.ilike(word), EduStudent.student_no.ilike(word), MdPerson.full_name.ilike(word))
            )
        return query

    async def student_bills(self, session, params, user, permission: str):
        query = self._bill_query(params, user, permission)
        total = await _count(session, query)
        rows = (
            await session.exec(_page(query, params, (ArBill.bill_date.desc(), ArBill.bill_no.desc())))
        ).all()
        return list(rows), total

    async def student_bills_for_export(self, session, params, user, permission: str, *, limit: int):
        """导出用：与 ``student_bills`` 同一筛选条件，但不分页、按上限截断。"""
        query = self._bill_query(params, user, permission).order_by(
            ArBill.bill_date.desc(), ArBill.bill_no.desc()
        )
        rows = (await session.exec(query.limit(limit))).all()
        return list(rows)

    async def count_bills(self, session, params, user, permission: str) -> int:
        """筛选后的学费单总数（导出截断提示用，与 ``student_bills`` 的 total 同源）。"""
        return await _count(session, self._bill_query(params, user, permission))

    async def student_bill(self, session, bill_id: UUID, user, permission: str):
        query = self._bill_query(_EmptyParams(), user, permission).where(ArBill.id == bill_id)
        return (await session.exec(query)).first()

    async def bill_lines(self, session, bill_ids: list[UUID]) -> dict[UUID, list[tuple]]:
        if not bill_ids:
            return {}
        rows = (
            await session.exec(
                select(ArBillLine, ArFeeItem)
                .join(ArFeeItem, ArFeeItem.id == ArBillLine.fee_item_id, isouter=True)
                .where(ArBillLine.bill_id.in_(bill_ids))
                .order_by(ArBillLine.bill_id, ArBillLine.line_no)
            )
        ).all()
        grouped: dict[UUID, list[tuple]] = {}
        for line, item in rows:
            grouped.setdefault(line.bill_id, []).append((line, item))
        return grouped

    # ─────────────────────────── 收款记录 ───────────────────────────

    async def payment_records(self, session, params, user, permission: str):
        query = self._payment_query(params, user, permission)
        total = await _count(session, query)
        rows = (await session.exec(_page(query, params, (ArPayment.paid_at.desc(),)))).all()
        return list(rows), total

    async def payment_records_for_export(self, session, params, user, permission: str, *, limit: int):
        """导出用：与 ``payment_records`` 同一筛选条件，但不分页、按上限截断。"""
        query = self._payment_query(params, user, permission).order_by(ArPayment.paid_at.desc())
        rows = (await session.exec(query.limit(limit))).all()
        return list(rows)

    async def count_payments(self, session, params, user, permission: str) -> int:
        """筛选后的收款记录总数（导出截断提示用）。"""
        return await _count(session, self._payment_query(params, user, permission))

    def _payment_query(self, params, user, permission: str):
        query = (
            select(ArPayment, ArAccount, EduStudent, MdPerson)
            .select_from(ArPayment)
            .join(ArAccount, ArAccount.id == ArPayment.account_id)
            .join(EduFeeAccount, EduFeeAccount.account_id == ArPayment.account_id, isouter=True)
            .join(EduStudent, EduStudent.id == EduFeeAccount.student_id, isouter=True)
            .join(
                MdPerson,
                MdPerson.party_id == func.coalesce(EduStudent.party_id, ArAccount.party_id),
                isouter=True,
            )
            .where(*scoped_conditions(ArPayment, user, permission))
            .where(or_(EduFeeAccount.account_id.is_not(None), ArAccount.account_type_code == "applicant"))
        )
        if getattr(params, "pay_method_code", None):
            query = query.where(ArPayment.pay_method_code == params.pay_method_code)
        if getattr(params, "status_code", None):
            query = query.where(ArPayment.status_code == params.status_code)
        if getattr(params, "paid_at_start", None):
            query = query.where(ArPayment.paid_at >= params.paid_at_start)
        if getattr(params, "paid_at_end", None):
            query = query.where(ArPayment.paid_at <= params.paid_at_end)
        keyword = getattr(params, "keyword", None)
        if keyword:
            word = f"%{keyword.strip()}%"
            query = query.where(
                or_(ArPayment.payment_no.ilike(word), ArPayment.channel_trade_no.ilike(word),
                    MdPerson.full_name.ilike(word), EduStudent.student_no.ilike(word))
            )
        return query

    # ─────────────────────────── 收费进度 ───────────────────────────

    async def dashboard_summary(self, session, user):
        """与学费单列表同源；按账单聚合，避免班级/学籍关系联查重复计费。

        包括教育账单扩展及招生申请账户账单；按币种分组，不混算金额。
        教育查看与应收报表的范围取交集，关联账户及扩展组织必须一致。
        """
        from .fee_deferral_repository import bill_deferrals
        deferred = bill_deferrals().subquery()
        query = select(
            ArBill.currency_code, func.count(ArBill.id),
            func.coalesce(func.sum(ArBill.paid_amount), 0),
            func.coalesce(func.sum(ArBill.balance_amount), 0),
            func.coalesce(func.sum(case((ArBill.balance_amount <= 0, 0),
                (deferred.c.deferred_amount > ArBill.balance_amount, ArBill.balance_amount),
                else_=deferred.c.deferred_amount)), 0),
        ).select_from(ArBill).join(
            ArAccount, (ArAccount.id == ArBill.account_id) & (ArAccount.org_id == ArBill.org_id)
        ).outerjoin(EduFeeBill,
            (EduFeeBill.bill_id == ArBill.id) & (EduFeeBill.org_id == ArBill.org_id)
        ).outerjoin(deferred, deferred.c.bill_id == ArBill.id).where(
            or_(EduFeeBill.bill_id.is_not(None), ArAccount.account_type_code == "applicant"),
            ArAccount.deleted_at.is_(None),
            ArBill.status_code.not_in(("draft", "voided")),
            *scoped_conditions(ArBill, user, "education:fee:view"),
            *scoped_conditions(ArBill, user, "ar_report:view"),
        ).group_by(ArBill.currency_code)
        return list((await session.exec(query)).all())

    async def class_progress(self, session, user, permission: str, *, term_id: UUID | None = None):
        """按班级汇总应收/调整/已收/欠费（R-FEE-05：按账单计费周期，此处以学期维度收窄）。"""
        query = (
            select(
                EduClass.id,
                EduClass.class_name,
                EduClass.cohort,
                EduClass.grade_level,
                func.count(func.distinct(EduFeeBill.student_id)),
                func.count(ArBill.id),
                func.coalesce(func.sum(ArBill.total_amount), 0),
                func.coalesce(func.sum(ArBill.adjusted_amount), 0),
                func.coalesce(func.sum(ArBill.paid_amount), 0),
                func.coalesce(func.sum(ArBill.balance_amount), 0),
            )
            .select_from(ArBill)
            .join(EduFeeBill, EduFeeBill.bill_id == ArBill.id)
            .join(
                EduClassMember,
                EduClassMember.id == _current_member_id(EduFeeBill, EduFeeBill.student_id),
            )
            .join(EduClass, EduClass.id == EduClassMember.class_id)
            .where(ArBill.status_code.not_in(("draft", "voided")), *scoped_conditions(ArBill, user, permission))
            .group_by(EduClass.id, EduClass.class_name, EduClass.cohort, EduClass.grade_level)
            .order_by(EduClass.cohort.desc(), EduClass.class_name)
        )
        if term_id is not None:
            query = query.where(EduFeeBill.term_id == term_id)
        return list((await session.exec(query)).all())

    async def arrears(self, session, params, user, permission: str):
        """欠费明细：未结清的账单（按余额倒序）。"""
        query = self._arrears_query(params, user, permission)
        total = await _count(session, query)
        rows = (await session.exec(_page(query, params, (ArBill.balance_amount.desc(), ArBill.due_date)))).all()
        return list(rows), total

    async def arrears_for_export(self, session, params, user, permission: str, *, limit: int):
        """导出用：与 ``arrears`` 同一筛选条件，但不分页、按上限截断。"""
        query = self._arrears_query(params, user, permission).order_by(
            ArBill.balance_amount.desc(), ArBill.due_date
        )
        rows = (await session.exec(query.limit(limit))).all()
        return list(rows)

    async def count_arrears(self, session, params, user, permission: str) -> int:
        """筛选后的欠费账单总数（导出截断提示用）。"""
        return await _count(session, self._arrears_query(params, user, permission))

    def _arrears_query(self, params, user, permission: str):
        return self._bill_query(params, user, permission).where(
            ArBill.balance_amount > ZERO, ArBill.status_code.not_in(("draft", "voided"))
        )

    # ────────────── 需求 88：班主任看本班缴费状态（脱敏：不返回金额） ──────────────

    async def head_teacher_classes(self, session, user) -> list[tuple]:
        """当前用户担任班主任的班级 `(class_id, class_name)`；非班主任为空列表。

        班主任身份按 ``scope.head_teacher_class_ids`` 识别（与数据范围 `related` 同一口径），
        不看角色编号，也不依赖前端传班级。
        """
        from .scope import head_teacher_class_ids

        rows = (await session.exec(head_teacher_class_ids(user))).all()
        # 单列 select 可能返回标量、1 元组或 SQLAlchemy Row（`Row` 不是 tuple 子类，
        # `isinstance(row, tuple)` 判不出来）⇒ 统一取值并强制成 UUID，避免 `IN` 传整个行。
        class_ids = []
        for row in rows:
            try:
                class_ids.append(UUID(str(row)))
            except (TypeError, ValueError):
                class_ids.append(UUID(str(row[0])))
        if not class_ids:
            return []
        return list(
            (
                await session.exec(
                    select(EduClass.id, EduClass.class_name).where(
                        EduClass.id.in_(class_ids), EduClass.deleted_at.is_(None)
                    )
                )
            ).all()
        )

    async def class_students(self, session, class_ids) -> list[tuple]:
        """在班学生 `(student_id, student_no, full_name, class_id, class_name)`。"""
        if not class_ids:
            return []
        return list(
            (
                await session.exec(
                    select(
                        EduStudent.id,
                        EduStudent.student_no,
                        MdPerson.full_name,
                        EduClass.id,
                        EduClass.class_name,
                    )
                    .select_from(EduClassMember)
                    .join(EduStudent, EduStudent.id == EduClassMember.student_id)
                    .join(
                        MdPerson,
                        MdPerson.party_id == EduStudent.party_id,
                        isouter=True,
                    )
                    .join(EduClass, EduClass.id == EduClassMember.class_id)
                    .where(
                        EduClassMember.class_id.in_(class_ids),
                        or_(
                            EduClassMember.valid_to.is_(None),
                            EduClassMember.valid_to >= date.today(),
                        ),
                        EduStudent.deleted_at.is_(None),
                    )
                )
            ).all()
        )

    async def student_bill_status(self, session, student_ids) -> list[tuple]:
        """学生的有效账单金额状态 `(student_id, paid_amount, balance_amount)`。

        只取到「有没有欠、欠多少」的判断依据，**金额本身不下发到小程序**（需求 88）。
        """
        if not student_ids:
            return []
        return list(
            (
                await session.exec(
                    select(
                        EduFeeBill.student_id,
                        ArBill.paid_amount,
                        ArBill.balance_amount,
                    )
                    .join(ArBill, ArBill.id == EduFeeBill.bill_id)
                    .where(
                        EduFeeBill.student_id.in_(student_ids),
                        # `ArBill` 没有 `deleted_at`（软删表清单见归档），作废靠 status_code
                        ArBill.status_code.not_in(("draft", "voided")),
                    )
                )
            ).all()
        )

    # ─────────────────────────── 收费计划（学期出账看板） ───────────────────────────

    async def term_issue_state(
        self, session, term_id: UUID, *, source_type_code: str
    ) -> tuple[int, int]:
        """学期出账状态：`(已出账账单数, 已生成的学期计费明细数)`。

        供 ``FeeService.issue_term_bills`` 做重复出账守卫：同一学期重复点击出账时，
        ``create_charges`` 按来源幂等不会新增明细，需要据此拒绝并给出可读提示。
        """
        bill_count = (
            await session.exec(
                select(func.count()).select_from(EduFeeBill).where(EduFeeBill.term_id == term_id)
            )
        ).one()
        charge_count = (
            await session.exec(
                select(func.count())
                .select_from(ArCharge)
                .where(
                    ArCharge.source_type_code == source_type_code,
                    ArCharge.source_id == term_id,
                )
            )
        ).one()
        return int(bill_count), int(charge_count)

    async def term_charge_keys(
        self, session, term_id: UUID, *, source_type_code: str
    ) -> set[tuple[UUID, UUID]]:
        """该学期已生成的计费明细键集合：`{(学生ID, 收费项目ID)}`，供试算（dry_run）判重。"""
        rows = (
            await session.exec(
                select(ArCharge.source_line_id, ArCharge.fee_item_id).where(
                    ArCharge.source_type_code == source_type_code,
                    ArCharge.source_id == term_id,
                    ArCharge.status_code != "cancelled",
                )
            )
        ).all()
        return {(row[0], row[1]) for row in rows}

    async def term_charge_standard_keys(self, session, term_id, source_type_code):
        rows = (await session.exec(select(ArCharge.source_line_id, ArCharge.fee_standard_id).where(
            ArCharge.source_type_code == source_type_code, ArCharge.source_id == term_id,
            ArCharge.status_code != "cancelled", ArCharge.fee_standard_id.is_not(None)))).all()
        return {(student_id, standard_id) for student_id, standard_id in rows}

    async def term_plan_rows(self, session, user, permission: str):
        """学期出账看板：每个学期已出的账单与学生数、金额汇总。

        分为两句查询再在 Python 合并：学期表可能没有账单（未出账），
        用 outer join 时 ``ArBill`` 的软删除 / 数据范围条件会退化成
        inner join 把「未出账」的学期整行筛掉。
        """
        terms = await self.terms(
            session, org_condition=org_column_scope_condition(EduTerm.org_id, user, permission)
        )
        aggregated = (
            await session.exec(
                select(
                    EduFeeBill.term_id,
                    func.count(func.distinct(EduFeeBill.student_id)),
                    func.count(ArBill.id),
                    func.coalesce(func.sum(ArBill.total_amount), 0),
                    func.coalesce(func.sum(ArBill.adjusted_amount), 0),
                    func.coalesce(func.sum(ArBill.paid_amount), 0),
                    func.coalesce(func.sum(ArBill.balance_amount), 0),
                )
                .select_from(ArBill)
                .join(EduFeeBill, EduFeeBill.bill_id == ArBill.id)
                .where(
                    ArBill.status_code.not_in(("draft", "voided")),
                    EduFeeBill.term_id.is_not(None),
                    *scoped_conditions(ArBill, user, permission),
                )
                .group_by(EduFeeBill.term_id)
            )
        ).all()
        return terms, {row[0]: row[1:] for row in aggregated}

    async def fee_items_with_standard(self, session, *, limit: int = 500):
        """收费项目 + 当前标准价（取最近生效的一条），供「学期出账」直接带出单价。"""
        rows = (
            await session.exec(
                select(ArFeeItem, ArFeeStandard)
                .join(
                    ArFeeStandard,
                    (ArFeeStandard.fee_item_id == ArFeeItem.id) & ArFeeStandard.deleted_at.is_(None),
                    isouter=True,
                )
                .where(ArFeeItem.deleted_at.is_(None), ArFeeItem.is_active.is_(True))
                .order_by(ArFeeItem.item_no, ArFeeStandard.valid_from.desc())
                .limit(limit)
            )
        ).all()
        latest: dict[UUID, tuple] = {}
        for item, standard in rows:
            latest.setdefault(item.id, (item, standard))
        return [latest[key] for key in sorted(latest, key=lambda k: latest[k][0].item_no)]

    # ─────────────────────────── 选项 ───────────────────────────

    async def terms(self, session, *, limit: int = 100, org_condition=None):
        """学期列表；``org_condition`` 用于把「下拉可选项」收窄到当前用户可访问的组织。"""
        statement = (
            select(EduTerm)
            .where(EduTerm.deleted_at.is_(None), EduTerm.is_active.is_(True))
            .order_by(EduTerm.start_date.desc())
            .limit(limit)
        )
        if org_condition is not None:
            statement = statement.where(org_condition)
        return list((await session.exec(statement)).all())

    async def terms_by_ids(self, session, term_ids: list[UUID]):
        if not term_ids:
            return {}
        rows = (await session.exec(select(EduTerm).where(EduTerm.id.in_(term_ids)))).all()
        return {row.id: row for row in rows}

    async def academic_years(self, session, *, limit: int = 50):
        return list(
            (
                await session.exec(
                    select(EduAcademicYear)
                    .where(EduAcademicYear.deleted_at.is_(None))
                    .order_by(EduAcademicYear.start_date.desc())
                    .limit(limit)
                )
            ).all()
        )

    async def majors(self, session, *, org_condition=None, limit: int = 200):
        conditions = [EduMajor.deleted_at.is_(None), EduMajor.is_active.is_(True)]
        if org_condition is not None:
            conditions.append(org_condition)
        return list(
            (
                await session.exec(
                    select(EduMajor).where(*conditions).order_by(EduMajor.major_no).limit(limit)
                )
            ).all()
        )

    async def billing_organizations(self, session, user):
        query = select(SysOrg).where(
            *scoped_conditions(SysOrg, user, "education:fee:plan"),
            SysOrg.is_active.is_(True), SysOrg.org_type_code.in_((*SCHOOL_LEVEL_TYPES, ORG_TYPE_CAMPUS)),
        ).order_by(SysOrg.org_name, SysOrg.id)
        return (await session.exec(query)).all()

    async def classes(self, session, *, limit: int = 500, org_condition=None):
        conditions = [EduClass.deleted_at.is_(None), EduClass.is_active.is_(True)]
        if org_condition is not None:
            conditions.append(org_condition)
        return list(
            (
                await session.exec(
                    select(EduClass)
                    .where(*conditions)
                    .order_by(EduClass.class_name)
                    .limit(limit)
                )
            ).all()
        )

    async def fee_items(self, session, *, limit: int = 500) -> list[ArFeeItem]:
        return list(
            (
                await session.exec(
                    select(ArFeeItem)
                    .where(ArFeeItem.deleted_at.is_(None), ArFeeItem.is_active.is_(True))
                    .order_by(ArFeeItem.item_no)
                    .limit(limit)
                )
            ).all()
        )


class _EmptyParams:
    """给 detail 查询用的空参数对象（所有可选过滤项都为 None）。"""

    page = 1
    page_size = 1
    status_code = None
    term_id = None
    class_id = None
    major_id = None
    only_arrears = False
    keyword = None


fee_repository = FeeRepository()

__all__ = ["FeeRepository", "fee_repository"]
