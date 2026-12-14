"""收费管理查询契约：学生权限限定入口，AR 只读投影；写入只拥有教育表。"""
from app.framework.datetime_local import local_now
from datetime import date
from sqlalchemy import func, or_, delete, true
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from app.modules.ar.models import ArAccount, ArBill, ArBillLine, ArFeeStandard, ArFeeItem, ArPayment, ArRefund
from app.modules.masterdata.models import MdPerson
from .models import EduStudent, EduClass, EduClassMember, EduRegistration, EduMajor, EduTerm
from .fee_models import EduFeeAccount, EduFeeStandardScope
from .fee_management_models import EduFeeIssueBatch, EduFeePlan, EduFeeArrangement, EduFeeOccurrence, EduFeeStandardTarget, EduFeeCheckout, EduFeeDeferral


class FeeManagementRepository:
    async def academic_years(self, session, org_id):
        from .models import EduAcademicYear
        return (await session.exec(select(EduAcademicYear).where(EduAcademicYear.org_id == org_id,
            EduAcademicYear.deleted_at.is_(None)))).all()

    async def standard_arrangement_exists(self, session, ident):
        return (await session.exec(select(EduFeeArrangement.id).join(EduFeePlan, EduFeePlan.id == EduFeeArrangement.plan_id).where(EduFeeArrangement.fee_standard_id == ident, EduFeePlan.deleted_at.is_(None)).limit(1))).first() is not None

    async def student_residences(self, session, org_id, student_ids):
        """Same residence fact as student archives, restricted to authorized plan students."""
        from .dormitory_models import EduDormAssignment
        boarding = set((await session.exec(select(EduDormAssignment.student_id).join(
            EduStudent, EduStudent.id == EduDormAssignment.student_id).where(
            EduStudent.org_id == org_id, EduStudent.id.in_(student_ids),
            EduStudent.deleted_at.is_(None), EduDormAssignment.checkout_at.is_(None)))).all())
        return {sid: 'boarding' if sid in boarding else 'day' for sid in student_ids}

    async def lock_issue_deferral_groups(self,session,user,org_id,group_ids):
        from .fee_treatment_models import EduFeeTreatmentGroup
        return list((await session.exec(select(EduFeeTreatmentGroup.id).where(EduFeeTreatmentGroup.id.in_(group_ids),EduFeeTreatmentGroup.org_id==org_id,
            *scoped_conditions(EduFeeTreatmentGroup,user,'education:fee:plan')).order_by(EduFeeTreatmentGroup.id).with_for_update())).all())

    async def waiver_groups(self, session, user, org_id, group_ids):
        from app.framework.db.models import utc_now
        from .fee_treatment_models import EduFeeTreatmentGroup as Group, EduFeeTreatmentMember as Member
        now = utc_now()
        groups = (await session.exec(select(Group).where(Group.org_id == org_id, Group.id.in_(group_ids),
            *scoped_conditions(Group, user, 'education:fee:plan')))).all()
        result = {g.id: {'name': g.group_name, 'students': set()} for g in groups}
        if result:
            members = (await session.exec(select(Member.group_id, Member.student_id).where(
                Member.org_id == org_id, Member.group_id.in_(result), Member.valid_from <= now,
                or_(Member.valid_to.is_(None), Member.valid_to > now)))).all()
            for group_id, student_id in members:
                result[group_id]['students'].add(student_id)
        return result

    def student_query(self, user, permission, keyword=None, class_id=None, grade_level=None):
        q = select(EduStudent, MdPerson.full_name).outerjoin(MdPerson, (MdPerson.party_id == EduStudent.party_id) & MdPerson.deleted_at.is_(None)).where(
            *scoped_conditions(EduStudent, user, permission))
        if keyword:
            q = q.where(or_(EduStudent.student_no.ilike(f"%{keyword}%"), MdPerson.full_name.ilike(f"%{keyword}%")))
        if class_id or grade_level is not None:
            members=select(EduClassMember.student_id).join(EduClass, EduClass.id==EduClassMember.class_id).where(
                EduClassMember.valid_from<=local_now().date(),
                or_(EduClassMember.valid_to.is_(None),EduClassMember.valid_to>local_now().date()),
                EduClass.org_id==EduStudent.org_id,*scoped_conditions(EduClass,user,permission))
            if class_id:members=members.where(EduClassMember.class_id==class_id)
            if grade_level is not None:members=members.where(EduClass.grade_level==grade_level)
            q=q.where(EduStudent.id.in_(members))
        return q

    async def student(self, session, student_id, user, permission):
        return (await session.exec(self.student_query(user, permission).where(EduStudent.id == student_id))).first()

    async def student_filter_options(self,session,user):
        rows=(await session.exec(select(EduClass).where(EduClass.is_active.is_(True),
            *scoped_conditions(EduClass,user,'education:fee:view')).order_by(EduClass.grade_level,EduClass.class_name,EduClass.id))).all()
        return [dict(value=str(row.id),label=row.class_name,grade_level=row.grade_level) for row in rows]

    async def students(self, session, params, user):
        q = self.student_query(user, "education:fee:view", params.keyword, params.class_id, params.grade_level)
        if params.only_arrears:
            owed = select(EduFeeAccount.student_id).join(ArBill, ArBill.account_id == EduFeeAccount.account_id).where(
                ArBill.status_code.not_in(("draft", "voided")), ArBill.balance_amount > 0,
                *scoped_conditions(ArBill, user, "education:fee:view"))
            if params.year_month:
                from .fee_management_rules import add_months
                start = date.fromisoformat(params.year_month + "-01")
                owed = owed.join(ArBillLine, ArBillLine.bill_id == ArBill.id).where(ArBillLine.service_start < add_months(start, 1),
                    ArBillLine.service_end > start, ArBillLine.amount_snapshot-ArBillLine.adjusted_amount-ArBillLine.paid_amount > 0)
            q = q.where(EduStudent.id.in_(owed))
        total = (await session.exec(select(func.count()).select_from(q.subquery()))).one()
        rows = (await session.exec(q.order_by(EduStudent.student_no, EduStudent.id).offset((params.page-1)*params.page_size).limit(params.page_size))).all()
        return rows, total

    async def facts(self, session, ids, user, permission="education:fee:view", year_month=None):
        q = select(EduFeeAccount.student_id, ArBill, ArBillLine, ArFeeItem, EduFeeOccurrence).join(
            ArAccount, ArAccount.id == EduFeeAccount.account_id).join(ArBill, ArBill.account_id == ArAccount.id).join(
            ArBillLine, ArBillLine.bill_id == ArBill.id).join(ArFeeItem, ArFeeItem.id == ArBillLine.fee_item_id).outerjoin(
            EduFeeOccurrence, EduFeeOccurrence.bill_line_id == ArBillLine.id).where(
            EduFeeAccount.student_id.in_(ids), ArAccount.deleted_at.is_(None),
            ArBill.org_id == EduFeeAccount.org_id, ArBillLine.org_id == ArBill.org_id,
            ArBill.status_code.not_in(("draft", "voided")), *scoped_conditions(ArBill, user, permission))
        if year_month:
            from .fee_management_rules import add_months
            start = date.fromisoformat(year_month + "-01")
            end = add_months(start, 1)
            q = q.where(ArBillLine.service_start < end, ArBillLine.service_end > start)
        rows = list((await session.exec(q.order_by(ArBill.due_date, ArBill.id, ArBillLine.line_no))).all())
        deferrals = (await session.exec(select(EduFeeDeferral).where(EduFeeDeferral.bill_line_id.in_([row[2].id for row in rows]))
            .order_by(EduFeeDeferral.created_at.desc(), EduFeeDeferral.id.desc()))).all()
        latest = {}
        for row in deferrals:
            latest.setdefault(row.bill_line_id, row)
        return [(sid, bill, line, item, latest.get(line.id, occurrence)) for sid, bill, line, item, occurrence in rows]

    async def accounts(self, session, ids):
        return list((await session.exec(select(EduFeeAccount.student_id, ArAccount).join(ArAccount, ArAccount.id == EduFeeAccount.account_id).where(
            EduFeeAccount.student_id.in_(ids), ArAccount.deleted_at.is_(None), ArAccount.org_id == EduFeeAccount.org_id))).all())

    async def prepaid(self, session, account_ids, user, permission):
        return list((await session.exec(select(ArPayment).where(ArPayment.account_id.in_(account_ids),
            ArPayment.status_code == "succeeded", *scoped_conditions(ArPayment, user, permission)))).all())

    async def prepaid_reservations(self, session, payment_ids):
        rows = (await session.exec(select(ArRefund.payment_id, func.sum(ArRefund.amount)).where(
            ArRefund.payment_id.in_(payment_ids), ArRefund.bill_line_id.is_(None),
            ArRefund.status_code.in_(("pending_approval", "approved"))).group_by(ArRefund.payment_id))).all()
        return dict(rows)

    async def issue_classes(self, session, student_ids):
        return list((await session.exec(select(EduClassMember.student_id,EduClass.id,EduClass.class_name).join(EduClass,EduClass.id==EduClassMember.class_id).where(
            EduClassMember.student_id.in_(student_ids),EduClassMember.valid_from<=local_now().date(),
            or_(EduClassMember.valid_to.is_(None),EduClassMember.valid_to>local_now().date()),EduClass.deleted_at.is_(None)))).all())

    async def class_labels(self, session, ids):
        rows = (await session.exec(select(EduClassMember.student_id, EduClass.class_name).join(EduClass, EduClass.id == EduClassMember.class_id).join(EduStudent, EduStudent.id == EduClassMember.student_id).where(
            EduClassMember.student_id.in_(ids), EduClassMember.valid_from <= local_now().date(),
            or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > local_now().date()), EduClass.deleted_at.is_(None), EduClass.org_id == EduStudent.org_id))).all()
        result = {}
        for ident, name in rows:
            result.setdefault(ident, set()).add(name)
        return {ident: "、".join(sorted(names)) for ident, names in result.items()}

    async def terms(self, session, org_id):
        return list((await session.exec(select(EduTerm).where(EduTerm.org_id == org_id,
            EduTerm.deleted_at.is_(None), EduTerm.is_active.is_(True)).order_by(EduTerm.start_date))).all())

    async def arrangements(self, session, ids=None, plan_id=None, lock=False):
        q = select(EduFeeArrangement, EduFeePlan, ArFeeItem).join(EduFeePlan, EduFeePlan.id == EduFeeArrangement.plan_id).join(
            ArFeeItem, ArFeeItem.id == EduFeeArrangement.fee_item_id).where(EduFeePlan.deleted_at.is_(None))
        if ids is not None:
            q = q.where(EduFeeArrangement.student_id.in_(ids))
        if plan_id:
            q = q.where(EduFeeArrangement.plan_id == plan_id)
        q = q.order_by(EduFeeArrangement.id)
        if lock:
            q = q.with_for_update(of=EduFeeArrangement)
        return list((await session.exec(q)).all())

    async def occurrences(self, session, arrangement_ids, include_withdrawn=False):
        q = select(EduFeeOccurrence).where(EduFeeOccurrence.arrangement_id.in_(arrangement_ids))
        if not include_withdrawn:
            q = q.where(EduFeeOccurrence.withdrawn_at.is_(None))
        return list((await session.exec(q.order_by(EduFeeOccurrence.id))).all())

    async def plan_issue_counts(self, session, ids):
        return dict((await session.exec(select(EduFeeArrangement.plan_id, func.count(EduFeeOccurrence.id))
            .join(EduFeeOccurrence, EduFeeOccurrence.arrangement_id == EduFeeArrangement.id)
            .where(EduFeeArrangement.plan_id.in_(ids), or_(EduFeeOccurrence.bill_line_id.is_not(None), EduFeeOccurrence.charge_id.is_not(None))).group_by(EduFeeArrangement.plan_id))).all())

    async def plan_content(self, session, plan_id, keyword, page, page_size):
        q = select(EduFeeArrangement, ArFeeItem.item_name, EduStudent.student_no, MdPerson.full_name).join(
            ArFeeItem, ArFeeItem.id == EduFeeArrangement.fee_item_id).join(EduStudent, EduStudent.id == EduFeeArrangement.student_id).outerjoin(
            MdPerson, (MdPerson.party_id == EduStudent.party_id) & MdPerson.deleted_at.is_(None)).where(EduFeeArrangement.plan_id == plan_id)
        if keyword:
            q = q.where(or_(EduStudent.student_no.ilike(f"%{keyword}%"), MdPerson.full_name.ilike(f"%{keyword}%")))
        total = (await session.exec(select(func.count()).select_from(q.subquery()))).one()
        rows = list((await session.exec(q.order_by(EduStudent.student_no, ArFeeItem.item_name, EduFeeArrangement.id)
            .offset((page-1)*page_size).limit(page_size))).all())
        return rows, total

    async def issue_batches(self, session, plan_id):
        return list((await session.exec(select(EduFeeIssueBatch).where(EduFeeIssueBatch.plan_id == plan_id)
            .order_by(EduFeeIssueBatch.created_at.desc()))).all())

    async def batch(self, session, ident):
        return (await session.exec(select(EduFeeIssueBatch).where(EduFeeIssueBatch.id == ident).with_for_update())).first()

    async def plan_students(self, session, ids, user):
        return list((await session.exec(self.student_query(user, "education:fee:plan").where(EduStudent.id.in_(ids)))).all())

    async def occurrence_bills(self, session, occurrences):
        ids = [o.bill_line_id for o in occurrences if o.bill_line_id]
        return list((await session.exec(select(ArBillLine.id, ArBill.id).join(ArBill, ArBill.id == ArBillLine.bill_id)
            .where(ArBillLine.id.in_(ids)))).all())


    async def plan(self, session, plan_id, lock=False):
        q = select(EduFeePlan).where(EduFeePlan.id == plan_id, EduFeePlan.deleted_at.is_(None))
        return (await session.exec(q.with_for_update() if lock else q)).first()

    async def plans(self, session, user):
        return list((await session.exec(select(EduFeePlan).where(*scoped_conditions(EduFeePlan, user, "education:fee:plan"))
            .order_by(EduFeePlan.created_at.desc()))).all())

    async def standards(self, session, ids, org_id, user):
        return list((await session.exec(select(ArFeeStandard, ArFeeItem).join(ArFeeItem, ArFeeItem.id == ArFeeStandard.fee_item_id).where(
            ArFeeStandard.id.in_(ids), ArFeeStandard.org_id == org_id, ArFeeStandard.deleted_at.is_(None),
            ArFeeItem.org_id == org_id, ArFeeItem.deleted_at.is_(None), ArFeeItem.is_active.is_(True),
            *scoped_conditions(ArFeeStandard, user, "education:fee:plan")))).all())

    async def targets(self, session, standard_ids):
        return list((await session.exec(select(EduFeeStandardTarget).where(EduFeeStandardTarget.fee_standard_id.in_(standard_ids)))).all())

    async def replace_targets(self, session, standard, body, user):
        from app.core.exceptions import AppException
        for model, ids in ((EduMajor, body.major_ids), (EduClass, body.class_ids), (EduStudent, body.student_ids)):
            if not ids:
                continue
            found = (await session.exec(select(model.id).where(model.id.in_(ids), model.org_id == standard.org_id,
                *scoped_conditions(model, user, "ar_fee_standard:manage")))).all()
            if set(found) != set(ids):
                raise AppException("适用对象不存在、机构不一致或不在授权范围内", 403)
        await session.exec(delete(EduFeeStandardTarget).where(EduFeeStandardTarget.fee_standard_id == standard.id))
        for column, ids in (("major_id", body.major_ids), ("class_id", body.class_ids), ("student_id", body.student_ids)):
            for ident in ids:
                session.add(EduFeeStandardTarget(org_id=standard.org_id, fee_standard_id=standard.id,
                    created_by=user.user_id, **{column: ident}))
        await session.flush()

    async def add(self, session, row):
        session.add(row)
        await session.flush()
        return row

    async def save(self, session, row):
        session.add(row)
        await session.flush()
        return row

    async def arrangement(self, session, arrangement_id):
        return (await session.exec(select(EduFeeArrangement).join(EduFeePlan, EduFeePlan.id == EduFeeArrangement.plan_id).where(EduFeeArrangement.id == arrangement_id, EduFeePlan.deleted_at.is_(None)).with_for_update(of=EduFeeArrangement))).first()

    async def refundable(self, session, refund_id):
        return (await session.exec(select(ArRefund).where(ArRefund.id == refund_id))).first()

    async def checkout(self, session, request_key):
        return (await session.exec(select(EduFeeCheckout).where(EduFeeCheckout.request_key == request_key))).first()

    async def lock_students(self, session, ids):
        await session.exec(select(EduStudent).where(EduStudent.id.in_(ids)).order_by(EduStudent.id).with_for_update())

    async def students_for_classes(self, session, ids, user, org_id):
        return set((await session.exec(select(EduClassMember.student_id).join(EduClass, EduClass.id == EduClassMember.class_id).where(
            EduClass.id.in_(ids), EduClass.org_id == org_id, *scoped_conditions(EduClass, user, "education:fee:plan"),
            EduClassMember.valid_from <= local_now().date(), or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > local_now().date())))).all())

    async def refunds(self, session, account_id, user):
        return list((await session.exec(select(ArRefund).where(ArRefund.account_id == account_id,
            *scoped_conditions(ArRefund, user, "ar_refund:manage")).order_by(ArRefund.created_at.desc()))).all())

    async def reusable_item(self, session, org_id, item_type_code, refundable):
        if item_type_code not in ("tuition", "accommodation", "textbook", "meal", "living"):
            return None
        return (await session.exec(select(ArFeeItem).where(ArFeeItem.org_id == org_id,
            ArFeeItem.item_type_code == item_type_code, ArFeeItem.is_refundable == refundable,
            ArFeeItem.is_active.is_(True), ArFeeItem.deleted_at.is_(None)).order_by(ArFeeItem.created_at, ArFeeItem.id).limit(1))).first()

    async def options(self, session, user, permission, org_id=None, keyword="", *, include_standards=True):
        from app.modules.organization.models import SysOrg
        from app.auth.scope_filters import org_column_scope_condition
        org_condition = org_column_scope_condition(SysOrg.id, user, permission)
        orgs = (await session.exec(select(SysOrg).where(SysOrg.deleted_at.is_(None), SysOrg.is_active.is_(True),
            (org_condition if org_condition is not None else true())).order_by(SysOrg.org_name))).all()
        result = {"orgs": [dict(value=str(o.id), label=o.org_name) for o in orgs]}
        if org_id not in {o.id for o in orgs}:
            return dict(**result, classes=[], majors=[], students=[], standards=[], fee_items=[], treatment_groups=[], academic_years=[], student_total=0)
        classes = (await session.exec(select(EduClass).where(EduClass.org_id == org_id,
            EduClass.is_active.is_(True), *scoped_conditions(EduClass, user, permission)).order_by(EduClass.class_name))).all()
        majors = (await session.exec(select(EduMajor).where(EduMajor.org_id == org_id,
            EduMajor.is_active.is_(True), *scoped_conditions(EduMajor, user, permission)).order_by(EduMajor.major_name))).all()
        query = self.student_query(user, permission, keyword).where(EduStudent.org_id == org_id)
        total = (await session.exec(select(func.count()).select_from(query.subquery()))).one()
        students = (await session.exec(query.order_by(EduStudent.student_no).limit(100))).all()
        standards, items = [], []
        if include_standards:
            standards = (await session.exec(select(ArFeeStandard, ArFeeItem).join(ArFeeItem, ArFeeItem.id == ArFeeStandard.fee_item_id).where(
                ArFeeStandard.org_id == org_id, ArFeeStandard.currency_code == "CNY", ArFeeStandard.price_model_code == "flat",
                ArFeeStandard.deleted_at.is_(None), ArFeeItem.deleted_at.is_(None), ArFeeItem.is_active.is_(True),
                *scoped_conditions(ArFeeStandard, user, permission)).order_by(ArFeeItem.item_name, ArFeeStandard.standard_name))).all()
            items = (await session.exec(select(ArFeeItem).where(ArFeeItem.org_id == org_id,
                ArFeeItem.deleted_at.is_(None), ArFeeItem.is_active.is_(True),
                *scoped_conditions(ArFeeItem, user, permission)).order_by(ArFeeItem.item_name))).all()
        from .fee_treatment_models import EduFeeTreatmentGroup
        from .models import EduAcademicYear
        years = (await session.exec(select(EduAcademicYear).where(EduAcademicYear.org_id == org_id,
            *scoped_conditions(EduAcademicYear, user, permission)).order_by(EduAcademicYear.start_date.desc()))).all()
        groups = (await session.exec(select(EduFeeTreatmentGroup).where(EduFeeTreatmentGroup.org_id == org_id,
            *scoped_conditions(EduFeeTreatmentGroup, user, permission)).order_by(EduFeeTreatmentGroup.group_name))).all()
        return dict(**result, academic_years=[dict(value=str(y.id), label=y.academic_year_no,
            start_date=y.start_date, end_date=y.end_date) for y in years],
            treatment_groups=[dict(value=str(g.id), label=g.group_name) for g in groups],
            classes=[dict(value=str(c.id), label=c.class_name) for c in classes],
            majors=[dict(value=str(m.id), label=m.major_name) for m in majors],
            students=[dict(value=str(s.id), label=f"{s.student_no} {name or ''}") for s, name in students], student_total=total,
            standards=[dict(value=str(s.id), label=f"{item.item_name} / {s.standard_name} / {s.unit_price} 元 / {dict(once='一次性', month='每月', quarter='每季', term='每学期', academic_year='每学年', year='每12个月').get(s.billing_cycle_code, s.billing_cycle_code)}") for s, item in standards],
            fee_items=[dict(value=str(item.id), label=item.item_name, item_type_code=item.item_type_code,
                is_refundable=item.is_refundable) for item in items])

    async def planning_students(self, session, body, user):
        from .fee_repository import fee_repository
        allowed = (await session.exec(self.student_query(user, "education:fee:plan").where(EduStudent.org_id == body.org_id))).all()
        allowed_ids = {student.id for student, _ in allowed}
        if body.student_ids and not set(body.student_ids) <= allowed_ids:
            from app.core.exceptions import AppException
            raise AppException("所选学生不存在或不在计划操作范围内", 403)
        rows = await fee_repository.billable_students(session, org_id=body.org_id, class_ids=body.class_ids,
            cohort=body.cohort, grade_level=body.grade_level, limit=5001)
        from app.core.exceptions import AppException
        if len(rows) > 5000:
            raise AppException("单次计划超过 5000 名学生，请按班级分批发布", 409)
        selected = set(body.student_ids) if body.student_ids else allowed_ids
        result = [row for row in rows if row[0].id in selected and row[0].id in allowed_ids]
        ids = [row[0].id for row in result]
        if len(ids) != len(set(ids)):
            raise AppException("学生存在多条当前班级或学籍关系，请先修正关系后再发布收费计划", 409)
        return result


repository = FeeManagementRepository()
