"""教育学费（L3）业务服务：学期批量出账、缴费登记、学费单/收款/欠费与收费进度。

设计依据：``docs/foundation-platform/ar-billing-design.md`` §6.3 / §6.4。

职责边界
--------
- **写 L2 一律走 ``ar`` 的公开服务**（``ensure_account`` / ``create_charges`` / ``issue_bills`` /
  ``record_payment``），本层只负责教育维度：谁要交、交多少、属于哪个学期。
- 教育维度的落库：收费账户写 ``edu_fee_account``，账单写 ``edu_fee_bill``（学生、学期、学年）。
- 重复执行是幂等的：``create_charges`` 按（来源类型、学期、学生、收费项目）去重；
  ``issue_bills`` 只处理还没出账的计费明细；``edu_fee_bill`` 已存在则跳过。
- **但「幂等」不等于「可以反复点」**：同一学期第二次点击时若收费计划新增了项目，
  会为新增项目**另开一张账单**（一个学生两张账单）。因此 ``issue_term_bills`` 增加
  显式守卫——本次没有新增应收就直接 409；出账时按 ``charge_ids`` 精确出账，
  不再用 ``account_ids`` 把账户下其它来源的待出账明细卷进来（串单）。
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from uuid import NAMESPACE_URL, UUID, uuid5

from sqlmodel import select

from app.auth.scope_filters import ensure_org_access, org_column_scope_condition, resolve_write_org_id
from app.core.exceptions import AppException
from app.framework.db.list_sorting import sort_list_records
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.ar.models import ArAccount, ArBill, ArFeeStandard
from app.modules.ar.repository import repository as ar_repository
from app.modules.ar.schemas import ChargeInput
from app.modules.ar.service import CHARGE_PENDING, fee_standard_item, money, service as ar_service

from .fee_models import EduFeeAccount, EduFeeBill, EduFeeStandardScope
from .todo_types import publish_term_collection_todos
from .fee_issue_notifications import notify_issued_fees
from .fee_repository import fee_repository as repo
from .fee_standard_scope import (
    applicable_major_ids,
    major_in_scope,
    scope_major_payload,
)
from .models import EduClass, EduMajor, EduTerm
from .organization_rules import ensure_campus_org

PERM_FEE_STANDARD = "ar_fee_standard:list"
PERM_FEE_STANDARD_WRITE = "ar_fee_standard:manage"

PERM_VIEW = "education:fee:view"
# 学期出账的写权限：必须与 `catalog_fee.PERMISSIONS` 及路由依赖保持一致，
# 否则 `resolve_write_org_id` 取不到该权限的数据范围会直接 403（数据范围未配置）。
PERM_PLAN = "education:fee:plan"
# 缴费登记（需求 87：仅财务可登记）
PERM_PAYMENT = "ar_payment:manage"

# 教育模块向 L2 登记的计费来源类型（ar-billing-design §6.2）
SOURCE_TYPE_TERM_TUITION = "edu_term_tuition"
SOURCE_TYPE_MONTH_FEE = "edu_month_fee"

# 需求 88：小程序端展示的缴费状态（不含金额，只有状态）
FEE_STATUS_LABELS = {
    "no_bill": "未出账",
    "unpaid": "未缴纳",
    "partial": "部分缴纳",
    "paid": "已缴清",
}
# 排序：欠费优先
FEE_STATUS_ORDER = ["unpaid", "partial", "no_bill", "paid"]

BILL_STATUS_LABELS = {
    "draft": "草稿",
    "unpaid": "未缴",
    "partially_paid": "部分缴纳",
    "paid": "已缴清",
    "waived": "已免除",
    "refunded": "已退费",
    "voided": "已作废",
}

ZERO = Decimal("0")


def _money(value) -> Decimal:
    return Decimal(str(value if value is not None else 0))


def _month_end(month: date) -> date:
    if month.day != 1 or month.year >= 9999:
        raise AppException("请选择有效的账单月份", 422)
    return date(month.year + (month.month == 12), month.month % 12 + 1, 1)


def bill_status_label(code: str | None) -> str:
    return BILL_STATUS_LABELS.get(code or "", code or "")


# ══════════════════════════════════════════════════════════════════════════
# 序列化（贴近前端 education/list 的 entity 字段）
# ══════════════════════════════════════════════════════════════════════════


def fee_row(bill: ArBill, ext: EduFeeBill | None, student, person, edu_class, major, term_name=None,
            lines: list | None = None) -> dict:
    """学费单列表项。"""
    primary = lines[0][1].item_name if lines else None
    if lines and len(lines) > 1:
        primary = f"{primary} 等 {len(lines)} 项"
    return {
        "id": str(bill.id),
        "name": bill.bill_no,
        "bill_no": bill.bill_no,
        "student_id": str(ext.student_id) if ext else None,
        "student_no": getattr(student, "student_no", None),
        "student_name": getattr(person, "full_name", None),
        "class_name": getattr(edu_class, "class_name", None),
        "major_name": getattr(major, "major_name", None),
        "item_name": primary,
        "period_label": bill.period_label,
        "term_name": term_name or bill.period_label,
        "grand_total": _money(bill.total_amount),
        "adjusted_amount": _money(bill.adjusted_amount),
        "paid_amount": _money(bill.paid_amount),
        "outstanding_amount": _money(bill.balance_amount),
        "status": bill_status_label(bill.status_code),
        "status_code": bill.status_code,
        "due_date": bill.due_date.isoformat() if bill.due_date else None,
        "bill_date": bill.bill_date.isoformat() if bill.bill_date else None,
        "sales_invoice": None,
    }


def payment_row(payment, account, student, person) -> dict:
    """收款记录列表项。

    需求 87（口径 F-4）：**「线上交 / 线下交」不另建列**，由 ``pay_method_code``
    （字典 ``ar_pay_method``：现金 / 支付宝 / 微信 / 银行转账 / 刷卡）派生为
    ``pay_channel_code`` + ``pay_channel_label``。派生规则集中在 ``fee_export.PAY_CHANNEL_OFFLINE_METHODS``
    （**只有现金是线下**），
    列表与导出共用同一份口径。
    """
    from .fee_export import PAY_CHANNEL_LABELS, pay_channel

    channel = pay_channel(payment.pay_method_code)
    return {
        "id": str(payment.id),
        "name": payment.payment_no,
        "payment_no": payment.payment_no,
        # 退费（需求 86）需要 account_id + payment_id，列表必须带出；仅 account_no 无法构造退费单
        "account_id": str(account.id),
        "student_id": str(student.id) if student is not None else None,
        "student_no": getattr(student, "student_no", None),
        "student_name": getattr(person, "full_name", None),
        "account_no": getattr(account, "account_no", None),
        "amount": _money(payment.amount),
        "unallocated_amount": _money(payment.unallocated_amount),
        "mode": payment.pay_method_code,
        "pay_method_code": payment.pay_method_code,
        "pay_channel_code": channel,
        "pay_channel_label": PAY_CHANNEL_LABELS[channel],
        "payment_date": payment.paid_at.isoformat() if payment.paid_at else None,
        "reference": payment.channel_trade_no,
        "status_code": payment.status_code,
    }


# ══════════════════════════════════════════════════════════════════════════
# 服务
# ══════════════════════════════════════════════════════════════════════════


class FeeService:
    # ─────────────────────── 公开：供其它 L3 模块在同一事务内调用 ───────────────────────

    async def ensure_student_account(self, session, student, *, created_by: UUID | None = None) -> ArAccount:
        """取得或创建学生的收费账户，并写 ``edu_fee_account``（幂等，户号默认取学号）。"""
        existing = await repo.account_of_student(session, student.id)
        if existing:
            return existing[0]
        account = await ar_service.ensure_account(
            session, org_id=student.org_id, party_id=student.party_id,
            account_type_code="student", account_no=student.student_no,
            account_name=student.student_no, opened_on=date.today(), created_by=created_by,
        )
        ext = EduFeeAccount(account_id=account.id, org_id=student.org_id, student_id=student.id,
                            created_by=created_by, updated_by=created_by)
        await repo_ext_add(session, ext)
        return account

    async def issue_term_bills(
        self,
        session,
        *,
        org_id: UUID,
        term=None,
        month: date | None = None,
        items: list,
        bill_date: date,
        due_date: date | None = None,
        scope: dict | None = None,
        apply_prepaid: bool = False,
        dry_run: bool = False,
        created_by: UUID | None = None,
    ) -> dict:
        """按学期批量出账；返回统计（金额、张数、账单 ID）。

        ``items``：``TermBillItem`` 列表，金额由教育侧算好传给 L2。
        ``scope``：``billable_students`` 的筛选参数（班级、届、年级、专业、学习形式、关键字）。
        """
        if month is not None:
            period_id = uuid5(NAMESPACE_URL, f"education:monthly-billing:{org_id}:{month:%Y-%m}")
            source_type = SOURCE_TYPE_MONTH_FEE
            period_start, period_end = month, _month_end(month)
            period_label = f"{month.year}年{month.month}月"
        elif term is not None and term.org_id == org_id:
            period_id, source_type = term.id, SOURCE_TYPE_TERM_TUITION
            period_start, period_end = getattr(term, "start_date", None), getattr(term, "end_date", None)
            period_label = getattr(term, "term_name", "")
        else:
            raise AppException("学期不属于当前组织", 409)
        effective_date = month or bill_date
        scope = dict(scope or {})
        scope.pop("org_id", None)
        students = await repo.billable_students(session, org_id=org_id, **scope)
        if not students:
            return {"student_count": 0, "charge_count": 0, "bill_count": 0,
                    "total_amount": ZERO, "bill_ids": []}

        # 收费标准适用范围（edu_fee_standard_scope）：按专业、届、年级、学习形式收窄
        standard_ids = [item.fee_standard_id for item in items if item.fee_standard_id]
        for item in items:
            if month and not item.fee_standard_id:
                raise AppException("月度出账必须选择月度收费标准", 422)
            fee_item = await ar_repository.fee_item(session, item.fee_item_id)
            if fee_item is None or fee_item.org_id != org_id or not fee_item.is_active:
                raise AppException("所选收费项目不可用或不属于当前机构", 403)
            if item.fee_standard_id:
                standard = await ar_repository.fee_standard(session, item.fee_standard_id, lock=True)
                if standard is None or standard.org_id != org_id or standard.fee_item_id != item.fee_item_id:
                    raise AppException("收费标准与项目或机构不匹配", 403)
                if (standard.billing_cycle_code == "month") != bool(month):
                    raise AppException("月度收费标准只用于月度出账，学期出账请选择其他周期标准", 409)
                if standard.valid_from > effective_date or (standard.valid_to and standard.valid_to <= effective_date):
                    raise AppException(f"收费标准 {standard.standard_name} 在计费基准日尚未生效或已失效", 409)
                if month and (_money(item.unit_price) != _money(standard.unit_price) or _money(item.quantity) != 1):
                    raise AppException("月度出账按有效收费标准单价计收一个月，请刷新收费标准", 409)
        scopes = await repo.standard_scopes(session, standard_ids)

        planned: list[tuple] = []  # (student, person, edu_class, registration, item)
        matched_items = {}
        for student, person, edu_class, registration, class_major in students:
            for index, item in enumerate(items):
                item_scope = scopes.get(item.fee_standard_id) if item.fee_standard_id else None
                if not _scope_matches(item_scope, edu_class, registration, class_major, student):
                    continue
                key = (student.id, item.fee_item_id)
                if key in matched_items:
                    if matched_items[key] != index:
                        raise AppException("同一学生匹配到同一收费项目的多个标准，请核对勾选范围", 409)
                    continue
                matched_items[key] = index
                planned.append((student, person, edu_class, registration, item))

        # 标准变更类型或可退设置时会保留旧项目；同一标准本学期已计费的学生不得再收一次。
        issued_standards = await repo.term_charge_standard_keys(session, period_id, source_type)
        original_planned_count = len(planned)
        planned_student_ids = {row[0].id for row in planned}
        planned = [row for row in planned if not row[4].fee_standard_id
                   or (row[0].id, row[4].fee_standard_id) not in issued_standards]
        if dry_run:
            # 试算要区分「本次新增」与「已出账」：否则重复点击时预览永远显示全额，
            # 用户点确认后才被守卫拒绝，体验断裂。
            issued = await repo.term_charge_keys(
                session, period_id, source_type_code=source_type
            )
            new_planned = [
                row for row in planned if (row[0].id, row[4].fee_item_id) not in issued
            ]
            new_student_ids = {row[0].id for row in new_planned}
            return {
                "student_count": len(new_student_ids),
                "skipped_student_count": len(planned_student_ids - new_student_ids),
                "charge_count": len(new_planned),
                "bill_count": 0,
                "total_amount": _money(
                    sum((_money(row[4].unit_price) * _money(row[4].quantity) for row in new_planned), ZERO)
                ),
                "bill_ids": [],
                "issued_charge_count": original_planned_count - len(new_planned),
            }

        # 1) 账户
        accounts: dict[UUID, ArAccount] = {}
        for student, *_rest in planned:
            if student.id not in accounts:
                accounts[student.id] = await self.ensure_student_account(session, student, created_by=created_by)

        # 2) 计费明细（幂等）
        charges = []
        for student, _person, _cls, _cm, item in planned:
            account = accounts[student.id]
            charges.append(ChargeInput(
                account_id=account.id, fee_item_id=item.fee_item_id,
                fee_standard_id=item.fee_standard_id, description=item.description,
                quantity=_money(item.quantity), unit_price=_money(item.unit_price),
                charge_date=bill_date, service_start=period_start,
                service_end=period_end, source_type_code=source_type,
                source_id=period_id, source_line_id=student.id,
            ))
        created = await ar_service.create_charges(
            session, org_id=org_id, items=charges, created_by=created_by
        )

        # 2.5) 重复出账守卫：create_charges 按（来源类型、学期、学生、收费项目）幂等，
        # 重复点击时返回的都是已出账（billed）的明细 ⇒ 本次「没有新增应收」，直接拒绝，
        # 避免同一个学期被反复开票（曾出现 52 名学生 104 张账单，后加的收费项目被另开一张）。
        new_charges = [row for row in created if row.status_code == CHARGE_PENDING]
        if not new_charges:
            if month:
                return {"student_count": 0, "charge_count": 0, "bill_count": 0, "total_amount": ZERO,
                        "bill_ids": [], "issued_charge_count": original_planned_count}
            bill_count, charge_count = await repo.term_issue_state(
                session, period_id, source_type_code=source_type
            )
            raise AppException(
                f"该学期已出账（{bill_count} 张账单 / {charge_count} 条应收明细），"
                "本次没有新增应收；如需重新出账请先作废或冲回原账单",
                409,
            )

        # 3) 出账：只处理本次生成的明细。
        # 传 account_ids 会把账户下**其它来源**的待出账明细一并卷进新账单（串单），
        # 因此改成按 charge_ids 精确出账。
        bills = await ar_service.issue_bills(
            session, org_id=org_id, bill_date=bill_date, charge_ids=[row.id for row in new_charges],
            due_date=due_date, period_start=period_start,
            period_end=period_end, period_label=period_label,
            apply_prepaid=apply_prepaid, created_by=created_by,
        )

        # 4) 写教育维度（账单 → 学生、学期、学年）
        student_by_account = {account.id: student_id for student_id, account in accounts.items()}
        class_by_student = {student.id: classroom for student, _, classroom, *_ in planned if classroom is not None}
        issued_by_class = defaultdict(list)
        for bill in bills:
            student_id = student_by_account.get(bill.account_id)
            if student_id is None:
                continue
            existing = await session.get(EduFeeBill, bill.id)
            if existing is not None:
                continue
            await repo_ext_add(session, EduFeeBill(
                bill_id=bill.id, org_id=org_id, student_id=student_id, term_id=term.id if term else None,
                academic_year_id=term.academic_year_id if term else None, created_by=created_by, updated_by=created_by,
            ))
            classroom = class_by_student.get(student_id)
            if classroom is not None:
                issued_by_class[(classroom.id, classroom.class_name)].append(bill.id)
        return {
            "student_count": len({b.account_id for b in bills}),
            "charge_count": len(new_charges),
            "bill_count": len(bills),
            "total_amount": _money(sum((_money(b.total_amount) for b in bills), ZERO)),
            "bill_ids": [b.id for b in bills],
            "issued_by_class": issued_by_class,
            "issued_charge_count": original_planned_count - len(planned) + len(created) - len(new_charges),
        }

    # ─────────────────────────── 面向接口 ───────────────────────────

    async def issue_term_bills_api(self, body, user):
        return await self._issue_bills_api(body, user)

    async def issue_month_bills_api(self, body, user):
        return await self._issue_bills_api(body, user, month=body.month)

    async def _issue_bills_api(self, body, user, *, month=None):
        """学期批量出账（接口入口）。

        ``org_id`` 必须取 **学期所属组织**，不能用 ``resolve_write_org_id(user, None, ...)``
        取用户自身绑定的组织：内置管理员（``org_access_mode_code='all'``）绑定的是学校根组织，
        而学期挂在 ``east_campus`` 等校区上，直接用用户组织会命中
        「学期不属于当前组织」→ 409。改为先用学期组织做一次可访问性校验。
        """
        async with get_session_context() as session, session.begin():
            term = None
            if month:
                org_id = resolve_write_org_id(user, body.org_id, PERM_PLAN)
                await ensure_campus_org(session, user, org_id)
                period_label = f"{month.year}年{month.month}月"
            else:
                terms = await repo.terms_by_ids(session, [body.term_id])
                term = terms.get(body.term_id)
                if term is None:
                    raise AppException("学期不存在", 404)
                org_id = resolve_write_org_id(user, term.org_id, PERM_PLAN)
                period_label = term.term_name
            result = await self.issue_term_bills(
                session, org_id=org_id, term=term, month=month, items=body.items, bill_date=body.bill_date,
                due_date=body.due_date,
                scope={
                    "class_ids": body.class_ids, "cohort": body.cohort,
                    "grade_level": body.grade_level, "major_ids": body.major_ids,
                    "study_mode_code": body.study_mode_code, "keyword": body.keyword,
                },
                apply_prepaid=body.apply_prepaid, dry_run=body.dry_run, created_by=user.user_id,
            )
            if not body.dry_run:
                await notify_issued_fees(session, org_id=org_id, period_label=period_label,
                    bill_ids=result.get("bill_ids", []), issued_by_class=result.get("issued_by_class", {}), created_by=user.user_id)
                await publish_term_collection_todos(
                    session, org_id=org_id, term_name=period_label, due_date=body.due_date,
                    issued_by_class=result.get("issued_by_class", {}), created_by=user.user_id,
                )
        return {
            "student_count": result["student_count"],
            "charge_count": result["charge_count"],
            "issued_charge_count": result.get("issued_charge_count", 0),
            "skipped_student_count": result.get("skipped_student_count", 0),
            "bill_count": result["bill_count"],
            "total_amount": result["total_amount"],
            "bill_ids": [str(bill_id) for bill_id in result["bill_ids"]],
            "dry_run": body.dry_run,
        }

    @staticmethod
    def _bill_term_id(bill, ext) -> UUID | None:
        """在校生读 edu_fee_bill；招生申请学费单读账单 flex_form.term_id。"""
        if ext is not None and ext.term_id:
            return ext.term_id
        raw = (bill.flex_form or {}).get("term_id")
        if not raw:
            return None
        try:
            return UUID(str(raw))
        except (TypeError, ValueError):
            return None

    async def student_fee_list(self, params, user):
        async with get_session_context() as session:
            rows, total = await repo.student_bills(session, params, user, PERM_VIEW)
            bill_ids = [row[0].id for row in rows]
            lines_map = await repo.bill_lines(session, bill_ids)
            from .fee_deferral_repository import bill_deferral_details
            deferrals = await bill_deferral_details(session, bill_ids)
            term_ids = [tid for bill, ext, *_ in rows if (tid := self._bill_term_id(bill, ext))]
            terms = await repo.terms_by_ids(session, term_ids)
            items = []
            for bill, ext, student, person, edu_class, major in rows:
                lines = lines_map.get(bill.id, [])
                term = terms.get(self._bill_term_id(bill, ext))
                items.append(fee_row(bill, ext, student, person, edu_class, major,
                                     term_name=term.term_name if term else None, lines=lines) | dict(
                    deferred_amount=sum((row['amount'] for row in deferrals.get(bill.id, [])), ZERO),
                    deferrals=deferrals.get(bill.id, [])))
            return {"items": items, "total": total, "page": params.page, "page_size": params.page_size}

    async def student_bill_detail(self, bill_id: UUID, user):
        async with get_session_context() as session:
            row = await repo.student_bill(session, bill_id, user, PERM_VIEW)
            if row is None:
                raise AppException("学费单不存在", 404)
            bill, ext, student, person, edu_class, major = row
            lines = (await repo.bill_lines(session, [bill.id])).get(bill.id, [])
            term_id = self._bill_term_id(bill, ext)
            terms = await repo.terms_by_ids(session, [term_id] if term_id else [])
            term = terms.get(term_id) if term_id else None
            data = fee_row(bill, ext, student, person, edu_class, major,
                           term_name=term.term_name if term else None, lines=lines)
            data["lines"] = [
                {
                    "id": str(line.id), "line_no": line.line_no,
                    "fee_item_name": item.item_name if item else None,
                    "description": line.description,
                    "amount_snapshot": _money(line.amount_snapshot),
                    "adjusted_amount": _money(line.adjusted_amount),
                    "paid_amount": _money(line.paid_amount),
                    "outstanding_amount": _money(line.amount_snapshot) - _money(line.adjusted_amount) - _money(line.paid_amount),
                }
                for line, item in lines
            ]
            return data

    async def payment_record_list(self, params, user):
        async with get_session_context() as session:
            rows, total = await repo.payment_records(session, params, user, PERM_VIEW)
            items = [payment_row(payment, account, student, person) for payment, account, student, person in rows]
            return {"items": items, "total": total, "page": params.page, "page_size": params.page_size}

    async def register_payment(self, body, user):
        """缴费登记（需求 87）：在校生按学生收款；招生申请学费单按账单账户收款。"""
        from .models import EduStudent

        async with get_session_context() as session, session.begin():
            if body.student_id is None and body.bill_id is None:
                raise AppException("请指定学生或学费单")
            if body.student_id is None:
                bill = await session.get(ArBill, body.bill_id)
                # ArBill 无软删字段，作废靠 status_code
                if bill is None or bill.status_code in ("voided", "draft"):
                    raise AppException("学费单不存在或已作废", 404)
                org_id = resolve_write_org_id(user, bill.org_id, PERM_PAYMENT)
                account = await session.get(ArAccount, bill.account_id)
                if account is None or account.deleted_at is not None:
                    raise AppException("收费账户不存在", 404)
                if account.account_type_code != "applicant":
                    raise AppException("请按学生登记这笔学费")
                payment = await ar_service.record_payment(
                    session, org_id=org_id, account_id=account.id, amount=body.amount,
                    pay_method_code=body.pay_method_code, currency_code=body.currency_code,
                    paid_at=body.paid_at, payer_party_id=body.payer_party_id, payer_name=body.payer_name,
                    channel_trade_no=body.channel_trade_no, auto_allocate=body.auto_allocate,
                    created_by=user.user_id,
                )
                return {
                    "id": str(payment.id), "payment_no": payment.payment_no,
                    "student_id": None, "bill_id": str(bill.id), "account_id": str(account.id),
                    "amount": _money(payment.amount),
                    "unallocated_amount": _money(payment.unallocated_amount),
                    "pay_method_code": payment.pay_method_code,
                    "paid_at": payment.paid_at.isoformat() if payment.paid_at else None,
                    "status_code": payment.status_code,
                }
            student = await session.get(EduStudent, body.student_id)
            if student is None or student.deleted_at is not None:
                raise AppException("学生不存在", 404)
            # 收款账户与账单都挂在学生所属组织上；写入前校验当前用户可写该组织。
            org_id = resolve_write_org_id(user, student.org_id, PERM_PAYMENT)
            account = await self.ensure_student_account(session, student, created_by=user.user_id)
            payment = await ar_service.record_payment(
                session, org_id=org_id, account_id=account.id, amount=body.amount,
                pay_method_code=body.pay_method_code, currency_code=body.currency_code,
                paid_at=body.paid_at, payer_party_id=body.payer_party_id, payer_name=body.payer_name,
                channel_trade_no=body.channel_trade_no, auto_allocate=body.auto_allocate,
                created_by=user.user_id,
            )
            payload = {
                "id": str(payment.id), "payment_no": payment.payment_no,
                "student_id": str(student.id), "account_id": str(account.id),
                "amount": _money(payment.amount),
                "unallocated_amount": _money(payment.unallocated_amount),
                "pay_method_code": payment.pay_method_code,
                "paid_at": payment.paid_at.isoformat() if payment.paid_at else None,
                "status_code": payment.status_code,
            }
        return payload

    # ── 登记后手工核销（需求 87 收尾） ───────────────────────────────────────
    # 写路径全部委托 L2 `ar_service`，本层只做权限闸门与路由收口（L2 表不经 L3 直接改）。

    async def payment_allocation_plan(self, payment_id, user):
        """核销视图：收款余额 + 该账户下可核销明细 + 已核销记录。"""
        return await ar_service.allocation_plan(payment_id, user)

    async def allocate_payment(self, payment_id, body, user):
        """把收款的预收余额手工核销到指定账单明细。"""
        return await ar_service.allocate_payment(payment_id, body.items, user)

    async def reverse_allocation(self, allocation_id, user):
        """冲回一条核销。"""
        return await ar_service.allocation_reverse(allocation_id, user)

    async def fee_progress(self, user, params=None):
        async with get_session_context() as session:
            term_id = getattr(params, "term_id", None)
            rows = await repo.class_progress(session, user, PERM_VIEW, term_id=term_id)
            items = [
                {
                    "class_id": str(row[0]), "class_name": row[1], "cohort": row[2], "grade_level": row[3],
                    "student_count": int(row[4] or 0), "bill_count": int(row[5] or 0),
                    "total_amount": _money(row[6]), "adjusted_amount": _money(row[7]),
                    "paid_amount": _money(row[8]), "balance_amount": _money(row[9]),
                    "collect_rate": (
                        float(_money(row[8]) / _money(row[6])) if _money(row[6]) > ZERO else 0.0
                    ),
                }
                for row in rows
            ]
            summary = {
                "class_count": len(items),
                "student_count": sum(item["student_count"] for item in items),
                "total_amount": sum((item["total_amount"] for item in items), ZERO),
                "paid_amount": sum((item["paid_amount"] for item in items), ZERO),
                "balance_amount": sum((item["balance_amount"] for item in items), ZERO),
            }
            summary["collect_rate"] = (
                float(summary["paid_amount"] / summary["total_amount"]) if summary["total_amount"] > ZERO else 0.0
            )
            return {"items": items, "summary": summary}

    async def dashboard_summary(self, user):
        if not {PERM_VIEW, "ar_report:view"}.issubset(user.permissions):
            raise AppException("无权查看学费经营汇总", 403)
        async with get_session_context() as session:
            rows = await repo.dashboard_summary(session, user)
        if len(rows) > 1:
            raise AppException("学费单存在多种币种，不能直接合计金额，请先核对账单币种", 409)
        currency, count, paid, balance, deferred = rows[0] if rows else ("CNY", 0, ZERO, ZERO, ZERO)
        summary = {"bill_count": int(count), "paid_amount": _money(paid),
                   "balance_amount": _money(balance), "currency_code": currency,
                   "deferred_amount": _money(deferred), "period_label": "全部学期", "updated_at": utc_now()}
        from .fee_snapshot import tuition_snapshot
        summary["ai_snapshot"] = tuition_snapshot(summary, user)
        return summary

    async def arrears_list(self, params, user):
        async with get_session_context() as session:
            rows, total = await repo.arrears(session, params, user, PERM_VIEW)
            lines_map = await repo.bill_lines(session, [row[0].id for row in rows])
            items = [
                fee_row(bill, ext, student, person, edu_class, major,
                        lines=lines_map.get(bill.id, []), term_name=None)
                for bill, ext, student, person, edu_class, major in rows
            ]
            return {"items": items, "total": total, "page": params.page, "page_size": params.page_size}

    async def class_fee_status(self, user, class_id: UUID | None = None):
        """需求 88：班主任看本班学生的缴费 / 欠费状态。

        口径要点
        --------
        - **只认班主任身份**：按 ``scope.head_teacher_class_ids`` 取本班，非班主任返回
          ``is_head_teacher=False``（不回退到任课班级，避免扩大可见面）；
        - **不返回金额**：只回「已缴清 / 部分缴纳 / 未缴纳 / 未出账」状态与人数汇总，
          满足「班主任不能查看收费总额」；
        - 状态由账单金额推导，与 L2 的账单状态机一致（``balance_amount`` 为欠费口径）。
        """
        async with get_session_context() as session:
            classes = await repo.head_teacher_classes(session, user)
            if not classes:
                return {
                    "is_head_teacher": False,
                    "classes": [],
                    "class_id": None,
                    "class_name": None,
                    "items": [],
                    "summary": {"student_count": 0, "paid_count": 0, "partial_count": 0, "unpaid_count": 0, "no_bill_count": 0},
                }
            selected = None
            if class_id is not None:
                selected = next((row for row in classes if row[0] == class_id), None)
                if selected is None:
                    raise AppException("无权查看该班级缴费情况", status_code=403)
            if selected is None:
                selected = classes[0]
            class_ids = [selected[0]]
            students = await repo.class_students(session, class_ids)
            student_ids = [row[0] for row in students]
            bill_rows = await repo.student_bill_status(session, student_ids)

            # 每个学生：已收合计、欠费合计 → 状态（金额只用于推导，不下发）
            paid_map: dict[UUID, Decimal] = {}
            balance_map: dict[UUID, Decimal] = {}
            for student_id, paid, balance in bill_rows:
                key = UUID(str(student_id))
                paid_map[key] = paid_map.get(key, ZERO) + _money(paid)
                balance_map[key] = balance_map.get(key, ZERO) + _money(balance)

            def status_of(student_id: UUID) -> str:
                if student_id not in balance_map:
                    return "no_bill"
                if balance_map[student_id] <= ZERO:
                    return "paid"
                if paid_map.get(student_id, ZERO) > ZERO:
                    return "partial"
                return "unpaid"

            items = []
            for student_id, student_no, full_name, _class_id, class_name in students:
                key = UUID(str(student_id))
                items.append(
                    {
                        "student_id": str(key),
                        "student_no": student_no,
                        "student_name": full_name,
                        "class_name": class_name,
                        "status": status_of(key),
                        "status_label": FEE_STATUS_LABELS[status_of(key)],
                    }
                )
            # 欠费的排前面，便于班主任优先催收
            items.sort(key=lambda item: FEE_STATUS_ORDER.index(item["status"]))

            def count_of(status: str) -> int:
                return sum(1 for item in items if item["status"] == status)

            return {
                "is_head_teacher": True,
                "classes": [{"id": str(row[0]), "name": row[1]} for row in classes],
                "class_id": str(selected[0]),
                "class_name": selected[1],
                "items": items,
                "summary": {
                    "student_count": len(items),
                    "paid_count": count_of("paid"),
                    "partial_count": count_of("partial"),
                    "unpaid_count": count_of("unpaid"),
                    "no_bill_count": count_of("no_bill"),
                },
            }

    async def options(self, user):
        async with get_session_context() as session:
            terms = await repo.terms(
                session,
                org_condition=org_column_scope_condition(EduTerm.org_id, user, PERM_VIEW),
            )
            majors = await repo.majors(
                session,
                org_condition=org_column_scope_condition(EduMajor.org_id, user, PERM_VIEW),
            )
            classes = await repo.classes(
                session, org_condition=org_column_scope_condition(EduClass.org_id, user, PERM_VIEW),
            )
            organizations = await repo.billing_organizations(session, user) if PERM_PLAN in user.permissions else []
            priced = await repo.fee_items_with_standard(session)
            return {
                "terms": [
                    {"value": str(row.id), "label": row.term_name,
                     "start_date": row.start_date.isoformat() if row.start_date else None,
                     "end_date": row.end_date.isoformat() if row.end_date else None,
                     "is_current": row.is_current, "org_id": str(row.org_id)}
                    for row in terms
                ],
                "majors": [{"value": str(row.id), "label": row.major_name} for row in majors],
                "classes": [{"value": str(row.id), "label": row.class_name, "org_id": str(row.org_id)} for row in classes],
                "organizations": [{"value": str(row.id), "label": row.org_name} for row in organizations],
                "fee_items": [
                    {
                        "value": str(item.id),
                        "label": f"{item.item_no} · {item.item_name}",
                        "item_type_code": item.item_type_code,
                        # 「学期出账」直接带出的默认价（取最近生效的标准）
                        "fee_standard_id": str(standard.id) if standard else None,
                        "unit_price": _money(standard.unit_price) if standard else None,
                    }
                    for item, standard in priced
                ],
            }

    async def term_plans(self, user):
        """学期出账看板（收费计划页）：每个学期的学生数、账单数、应收/已收/未收。"""
        async with get_session_context() as session:
            terms, aggregated = await repo.term_plan_rows(session, user, PERM_VIEW)
            items = []
            for term in terms:
                students, bills, total, adjusted, paid, balance = aggregated.get(
                    term.id, (0, 0, ZERO, ZERO, ZERO, ZERO)
                )
                bill_count = int(bills or 0)
                items.append({
                    "id": str(term.id),
                    "name": term.term_name,
                    "term_name": term.term_name,
                    "start_date": term.start_date.isoformat() if term.start_date else None,
                    "end_date": term.end_date.isoformat() if term.end_date else None,
                    "is_current": term.is_current,
                    "student_count": int(students or 0),
                    "bill_count": bill_count,
                    "grand_total": _money(total),
                    "adjusted_amount": _money(adjusted),
                    "paid_amount": _money(paid),
                    "outstanding_amount": _money(balance),
                    "status": "已出账" if bill_count else "未出账",
                })
            return {"items": items, "total": len(items), "page": 1, "page_size": len(items) or 1}

    # ── 收费标准 + 教育适用范围 ──

    async def _major_labels(self, session, major_ids: list[UUID]) -> dict[UUID, str]:
        if not major_ids:
            return {}
        rows = (
            await session.exec(select(EduMajor).where(EduMajor.id.in_(major_ids)))
        ).all()
        return {row.id: row.major_name for row in rows if row.deleted_at is None}

    def _standard_with_scope(
        self,
        row: ArFeeStandard,
        scope: EduFeeStandardScope | None,
        major_names: dict[UUID, str] | None = None,
        fee_item=None,
    ) -> dict:
        item = fee_standard_item(row)
        item.update({"item_type_code": fee_item.item_type_code if fee_item else None,
                     "is_refundable": fee_item.is_refundable if fee_item else None})
        allowed = applicable_major_ids(scope)
        ids = sorted(allowed, key=str) if allowed is not None else []
        names = major_names or {}
        item.update({
            "major_ids": [str(ident) for ident in ids],
            "major_names": [names[ident] for ident in ids if ident in names],
            "major_label": "、".join(names[ident] for ident in ids if ident in names) or "全部专业",
        })
        from .fee_standard_scope import target_ids
        item.update({"org_id": str(row.org_id), "grade_level": scope.grade_level if scope else None,
            "cohort": scope.cohort if scope else None, "priority": scope.priority if scope else 0,
            "class_ids": [str(x) for x in target_ids(scope, "class_id")],
            "student_ids": [str(x) for x in target_ids(scope, "student_id")]})
        from .fee_standard_scope import scope_type, SCOPE_LABELS
        key = scope_type(scope)
        item.update(scope_type_key=key, scope_label=SCOPE_LABELS[key],
            treatment_group_id=str(scope.treatment_group_id) if scope and getattr(scope, "treatment_group_id", None) else None)
        item["scope_description"] = {
            "all": "全体学生", "grade": f"{scope.grade_level if scope else ''} 年级",
            "major": item["major_label"], "grade_major": f"{scope.grade_level if scope else ''} 年级 / {item['major_label']}",
            "class": "、".join(getattr(scope, "_class_names", [])) or f"{len(item['class_ids'])} 个指定班级",
            "student": "、".join(o["label"] for o in getattr(scope, "_student_options", [])) or "指定学生",
            "treatment": getattr(scope, "_treatment_group_name", "特殊待遇名单"),
        }[key]
        item["student_options"] = getattr(scope, "_student_options", [])
        if scope and scope.cohort:
            item["scope_description"] = f"{scope.cohort} 级 / {item['scope_description']}"
        return item

    async def _upsert_standard_scope(self, session, *, standard: ArFeeStandard, body, user) -> EduFeeStandardScope:
        for major_id in body.major_ids or []:
            major = await session.get(EduMajor, major_id)
            if major is None or major.deleted_at is not None or major.org_id != standard.org_id:
                raise AppException("适用专业不存在或不属于当前学校/校区", 404)
        scope = await repo.standard_scope(session, standard.id)
        if scope is None:
            scope = EduFeeStandardScope(
                fee_standard_id=standard.id,
                org_id=standard.org_id,
                created_by=user.user_id,
            )
        major_id, major_flex = scope_major_payload(body.major_ids)
        scope.major_id = major_id
        scope.cohort = body.cohort
        scope.grade_level = body.grade_level
        scope.priority = body.priority
        scope.treatment_group_id = body.treatment_group_id
        if body.treatment_group_id:
            from .fee_treatment_repository import repository as treatments
            group = await treatments.group(session, body.treatment_group_id, user)
            if group is None or group.org_id != standard.org_id:
                raise AppException("特殊待遇名单不存在或不在当前机构授权范围内", 403)
        scope.study_mode_code = None
        scope.flex_form = {key: value for key, value in (scope.flex_form or {}).items() if key != "major_ids"}
        scope.updated_by = user.user_id
        scope.updated_at = utc_now()
        session.add(scope)
        await session.flush()
        from .fee_management_repository import repository as management
        await management.replace_targets(session, standard, body, user)
        return scope

    async def _assert_scope_not_overlapping(self, session, *, standard: ArFeeStandard, body, exclude_id=None):
        overlapped = await repo.overlapping_standards(
            session,
            org_id=standard.org_id,
            fee_item_id=standard.fee_item_id,
            major_ids=body.major_ids or None,
            valid_from=standard.valid_from,
            valid_to=standard.valid_to,
            exclude_id=exclude_id,
        )
        if overlapped:
            from .fee_standard_scope import target_ids, specificity
            from types import SimpleNamespace
            candidate = SimpleNamespace(grade_level=body.grade_level, cohort=body.cohort, major_id=None,
                treatment_group_id=body.treatment_group_id,
                flex_form={"major_ids": [str(x) for x in body.major_ids]}, priority=body.priority,
                _targets=[SimpleNamespace(student_id=x, class_id=None, major_id=None) for x in body.student_ids]
                    + [SimpleNamespace(class_id=x, student_id=None, major_id=None) for x in body.class_ids])
            scopes = await repo.standard_scopes(session, [row.id for row in overlapped])
            conflicts = []
            for row in overlapped:
                other = scopes.get(row.id)
                if specificity(other) != specificity(candidate) or bool(other and other.cohort is not None) != (body.cohort is not None) or (other.priority if other else 0) != body.priority:
                    continue
                if other and any(getattr(other, field) is not None and getattr(body, field) is not None
                    and getattr(other, field) != getattr(body, field) for field in ("grade_level", "cohort")):
                    continue
                if other and other.treatment_group_id and body.treatment_group_id and other.treatment_group_id != body.treatment_group_id:
                    continue  # 不同待遇名单可维护规则，发布时对同时入组的学生检查同级冲突。
                if any(target_ids(other, field) and target_ids(candidate, field) and
                    not target_ids(other, field) & target_ids(candidate, field) for field in ("student_id", "class_id")):
                    continue
                conflicts.append(row)
            overlapped = conflicts
        if overlapped:
            names = "、".join(row.standard_name for row in overlapped[:3])
            raise AppException(f"同一适用专业与有效期内已有收费标准：{names}", 409)

    async def fee_standard_list(self, params, user):
        async with get_session_context() as session:
            from app.auth.scope_filters import scoped_conditions

            conditions = list(scoped_conditions(ArFeeStandard, user, PERM_FEE_STANDARD))
            if params.fee_item_id:
                conditions.append(ArFeeStandard.fee_item_id == params.fee_item_id)
            if params.billing_cycle_code:
                conditions.append(ArFeeStandard.billing_cycle_code == params.billing_cycle_code)
            if params.keyword:
                conditions.append(ArFeeStandard.standard_name.ilike(f"%{params.keyword.strip()}%"))
            # 先取范围内全部标准，再按专业集合过滤后分页（标准数量通常不大）
            rows = list(
                (
                    await session.exec(
                        select(ArFeeStandard)
                        .where(*conditions)
                        .order_by(ArFeeStandard.valid_from.desc(), ArFeeStandard.id.desc())
                    )
                ).all()
            )
            scopes = await repo.standard_scopes(session, [row.id for row in rows])
            if params.scope_type_key:
                from .fee_standard_scope import scope_type
                rows = [row for row in rows if scope_type(scopes.get(row.id)) == params.scope_type_key]
            if params.major_id is not None:
                rows = [row for row in rows if major_in_scope(scopes.get(row.id), params.major_id)]
            if params.item_type_code:
                types = await repo.standard_items(session, [row.fee_item_id for row in rows])
                rows = [row for row in rows if types.get(row.fee_item_id) and types[row.fee_item_id].item_type_code == params.item_type_code]
            total = len(rows)
            start = (params.page - 1) * params.page_size
            page_rows = sort_list_records(rows, model=ArFeeStandard)[start : start + params.page_size]
            all_major_ids: list[UUID] = []
            for row in page_rows:
                allowed = applicable_major_ids(scopes.get(row.id))
                if allowed:
                    all_major_ids.extend(allowed)
            names = await self._major_labels(session, all_major_ids)
            await repo.scope_display(session, [scopes[row.id] for row in page_rows if row.id in scopes], user, PERM_FEE_STANDARD)
            fee_items = await repo.standard_items(session, [row.fee_item_id for row in page_rows])
            items = [
                self._standard_with_scope(row, scopes.get(row.id), names, fee_items.get(row.fee_item_id))
                for row in page_rows
            ]
            return {"items": items, "total": total, "page": params.page, "page_size": params.page_size}

    async def fee_standard_detail(self, fee_standard_id: UUID, user):
        async with get_session_context() as session:
            row = await ar_repository.fee_standard(session, fee_standard_id)
            if row is None:
                raise AppException("收费标准不存在", 404)
            ensure_org_access(user, row.org_id, PERM_FEE_STANDARD)
            scope = await repo.standard_scope(session, row.id)
            if scope:
                await repo.scope_display(session, [scope], user, PERM_FEE_STANDARD)
            allowed = applicable_major_ids(scope)
            names = await self._major_labels(session, list(allowed or []))
            return self._standard_with_scope(row, scope, names, await ar_repository.fee_item(session, row.fee_item_id))

    async def _standard_fee_item(self, session, body, user, org_id, existing_id=None):
        previous_id = body.fee_item_id or existing_id
        previous = await ar_repository.fee_item(session, previous_id) if previous_id else None
        if previous_id and (previous is None or previous.org_id != org_id or not previous.is_active):
            raise AppException("收费项目不存在、已停用或不属于当前机构", 403)
        if not body.item_type_code:
            return previous
        refundable = body.is_refundable if body.is_refundable is not None else (previous.is_refundable if previous else False)
        if previous and previous.item_type_code == body.item_type_code and previous.is_refundable == refundable:
            return previous
        if previous is None:
            from .fee_management_repository import repository as management
            shared = await management.reusable_item(session, org_id, body.item_type_code, refundable)
            if shared:
                return shared
        return await ar_service.create_fee_item_in_session(
            session, org_id=org_id, item_name={"tuition": "学费", "accommodation": "住宿费", "textbook": "教材费", "meal": "餐费", "living": "生活费"}.get(body.item_type_code, body.standard_name.strip()), item_type_code=body.item_type_code,
            is_refundable=refundable, created_by=user.user_id,
            unit_code=previous.unit_code if previous else None,
            default_tax_rate=previous.default_tax_rate if previous else None,
        )

    async def standard_choices(self, user, *, term_id, bill_date, month=None, org_id=None,
                               keyword="", page=1, page_size=20):
        async with get_session_context() as session:
            if month:
                if not org_id or term_id:
                    raise AppException("月度出账请选择学校或校区及账单月份", 422)
                _month_end(month)
                org_id = resolve_write_org_id(user, org_id, PERM_PLAN)
                await ensure_campus_org(session, user, org_id)
            else:
                if not term_id or org_id:
                    raise AppException("学期出账请选择学期", 422)
                terms = await repo.terms_by_ids(session, [term_id])
                term = terms.get(term_id)
                if term is None:
                    raise AppException("学期不存在", 404)
                org_id = resolve_write_org_id(user, term.org_id, PERM_PLAN)
            rows, total = await repo.standard_choices(
                session, user, org_id, month or bill_date, keyword, page, page_size, monthly=bool(month),
            )
            scopes = await repo.standard_scopes(session, [row.id for row, _ in rows])
            major_ids = {id for scope in scopes.values() for id in (applicable_major_ids(scope) or [])}
            names = await self._major_labels(session, list(major_ids))
            return {"items": [dict(self._standard_with_scope(row, scopes.get(row.id), names, item),
                item_name=item.item_name, item_no=item.item_no) for row, item in rows],
                "total": total, "page": page, "page_size": page_size}

    async def fee_standard_create(self, body, user):
        async with get_session_context() as session, session.begin():
            org_id = resolve_write_org_id(user, body.org_id, PERM_FEE_STANDARD_WRITE)
            fee_item = await self._standard_fee_item(session, body, user, org_id)
            row = ArFeeStandard(
                org_id=org_id,
                fee_item_id=fee_item.id,
                standard_name=body.standard_name.strip(),
                price_model_code=body.price_model_code,
                unit_price=money(body.unit_price),
                currency_code=body.currency_code,
                billing_cycle_code=body.billing_cycle_code,
                valid_from=body.valid_from,
                valid_to=body.valid_to,
                created_by=user.user_id,
                updated_by=user.user_id,
            )
            await self._assert_scope_not_overlapping(session, standard=row, body=body)
            await ar_service.save_fee_standard_in_session(session, row, is_new=True)
            await self._upsert_standard_scope(session, standard=row, body=body, user=user)
            fee_standard_id = row.id
        return await self.fee_standard_detail(fee_standard_id, user)

    async def fee_standard_delete(self, fee_standard_id: UUID, user):
        from .fee_management_repository import repository as management_repository
        async with get_session_context() as session, session.begin():
            row = await ar_repository.fee_standard(session, fee_standard_id, lock=True)
            if row is None:
                raise AppException("收费标准不存在", 404)
            ensure_org_access(user, row.org_id, PERM_FEE_STANDARD_WRITE)
            if await management_repository.standard_arrangement_exists(session, fee_standard_id):
                raise AppException("该收费标准已用于收费计划，不能删除，请保留历史并另建正确标准", 409)
            return await ar_service.delete_fee_standard_in_session(session, fee_standard_id, user)

    async def fee_standard_update(self, fee_standard_id: UUID, body, user):
        async with get_session_context() as session, session.begin():
            row = await ar_repository.fee_standard(session, fee_standard_id, lock=True)
            if row is None:
                raise AppException("收费标准不存在", 404)
            ensure_org_access(user, row.org_id, PERM_FEE_STANDARD_WRITE)
            fee_item = await self._standard_fee_item(session, body, user, row.org_id, existing_id=row.fee_item_id)
            row.fee_item_id = fee_item.id
            row.standard_name = body.standard_name.strip()
            row.price_model_code = body.price_model_code
            row.unit_price = money(body.unit_price)
            row.currency_code = body.currency_code
            row.billing_cycle_code = body.billing_cycle_code
            row.valid_from = body.valid_from
            row.valid_to = body.valid_to
            row.updated_by = user.user_id
            row.updated_at = utc_now()
            await self._assert_scope_not_overlapping(session, standard=row, body=body, exclude_id=row.id)
            await ar_service.save_fee_standard_in_session(session, row)
            await self._upsert_standard_scope(session, standard=row, body=body, user=user)
        return await self.fee_standard_detail(fee_standard_id, user)


def _scope_matches(scope, edu_class, registration, class_major, student=None) -> bool:
    """收费标准适用范围匹配：按专业、年级、届、班级与指定学生匹配；同维度并集、不同维度交集。

    专业取学生学籍。届/年级/学习形式列保留兼容，有值时仍校验。
    """
    if scope is None:
        return True
    from .fee_standard_scope import target_ids
    if getattr(scope, "treatment_group_id", None) and (student is None or student.id not in getattr(scope, "_treatment_student_ids", set())):
        return False
    if target_ids(scope, "class_id") and (edu_class is None or edu_class.id not in target_ids(scope, "class_id")):
        return False
    if target_ids(scope, "student_id") and (student is None or student.id not in target_ids(scope, "student_id")):
        return False
    major_id = registration.major_id if registration is not None else None
    if not major_in_scope(scope, major_id):
        return False
    cohort = getattr(registration, "cohort", None) if registration is not None else None
    if cohort is None and edu_class is not None:
        cohort = getattr(edu_class, "cohort", None)
    if scope.cohort and cohort != scope.cohort:
        return False
    if scope.grade_level and (edu_class is None or edu_class.grade_level != scope.grade_level):
        return False
    if scope.study_mode_code:
        mode = None
        if registration is not None and registration.study_mode_code:
            mode = registration.study_mode_code
        elif class_major is not None:
            mode = class_major.study_mode_code
        if mode != scope.study_mode_code:
            return False
    return True


async def repo_ext_add(session, row):
    """L3 扩展表写入（本层自己的表，与 L2 无关）。"""
    session.add(row)
    await session.flush()
    return row


service = FeeService()

__all__ = ["FeeService", "service", "bill_status_label"]
