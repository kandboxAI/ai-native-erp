"""教师工资核算服务（需求 84 后半段 / B-1）。

取数来源（**只用已确认的业务数据**，不臆造）：
- 薪酬标准 → ``hr_payroll_salary_standard``（按核算期起始日取有效行）；
- 排课课次 → **已发布课表** ``edu_schedule_plan.status_code='published'``，
  经 ``edu_sched_entry`` 展开成实际上课日期（含单双周、跨学期截断）；
- 缺勤 / 忘打卡 / 迟到 / 早退 → ``edu_att_duty_daily``（坐班日汇总）；
- 请假 → **已批准**的 ``edu_teacher_leave``（B-4）；缺卡当天若已批准请假则不重复算缺勤；
- 扣款规则 → ``hr_payroll_deduct_rule``。

设计要点：核算结果是**快照**。来源数据后续变化（调薪、改课表、补录考勤）不影响已核算的单子，
需要重算时显式调用「重新核算」并留下操作痕迹。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import func
from sqlmodel import select

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import org_column_scope_condition
from app.core.exceptions import AppException
from app.framework.db.list_sorting import sort_list_records
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context

from . import payroll_repository as repo
from .evaluation_support import notify, parse_uuid
from .models import EduScheduleEntry, EduTeacher
from .payroll_calculation import (
    DUTY_STATUS_TO_EXCEPTION,
    DEDUCT_MODE_PER_PERIOD,
    EXCEPTION_ABSENT,
    EXCEPTION_PERSONAL_LEAVE,
    EXCEPTION_SICK_LEAVE,
    DeductionInput,
    PayrollCalculation,
    apply_deduction,
    build_period_price_or_warn,
    calculate_daily_wage,
    money,
    period_label_of,
    quantize_money,
    split_leave_days,
    working_days,
)
from .payroll_models import (
    HrPayrollDeductRule,
    HrPayrollSalaryStandard,
    HrPayrollSheet,
    HrPayrollSheetItem,
)
from .payroll_schemas import (
    PayrollCalculateRequest,
    PayrollSheetQuery,
    SalaryStandardWrite,
    DeductRuleWrite,
    PayrollReview,
)
from .substitute_recommender import occurrence_dates
from .teacher_leave_service import teacher_leave_service

PERM_VIEW = "education:payroll:view"
PERM_STANDARD = "education:payroll:standard"
PERM_CALCULATE = "education:payroll:calculate"
PERM_REVIEW = "education:payroll:review"
PERM_EXPORT = "education:payroll:export"

SHEET_STATUS_LABELS = {
    "draft": "草稿",
    "calculated": "已核算",
    "submitted": "待审批",
    "approved": "已通过",
    "rejected": "已驳回",
    "voided": "已作废",
}
EDITABLE_STATUSES = {"draft", "calculated", "rejected"}

# ── 字典默认值（首次开通时落库，便于演示与和财务室讨论） ──
DEFAULT_DEDUCT_RULES = (
    ("KG001", EXCEPTION_ABSENT, "缺勤按天扣", "per_day", Decimal("0"), 0,
     "缺勤按日薪扣；日薪 = 月薪 ÷ 当期工作日数"),
    ("KG002", "forget_punch", "忘打卡每次扣款", "fixed", Decimal("50"), 3,
     "忘打卡 3 次以内不扣款，之后每次扣 50 元"),
    ("KG003", EXCEPTION_PERSONAL_LEAVE, "事假按课时扣", "per_period", Decimal("0"), 0,
     "事假按课时单价扣；课时单价 = 月薪 ÷ 当期排课课次"),
    ("KG004", EXCEPTION_SICK_LEAVE, "病假按天扣", "per_day", Decimal("0"), 0,
     "病假按日薪扣，年假/婚假/丧假/产假/公假不扣"),
)


class PayrollService:
    # ═══════════════════ 薪酬标准 ═══════════════════

    @staticmethod
    async def _scope_org_ids(session, user, permission: str) -> list[UUID]:
        """薪酬数据所属的组织集合。

        ⚠️ **不能用 ``user.org_id``**：管理员的主组织是**根组织**，而教师、
        薪酬标准、扣款规则都挂在**学校/校区侧**组织 ⇒ 按主组织查会得到 0 条
        （表现为「刚配好的标准一刷新就没了」）。

        口径：权限范围不限（管理员）时，取**实际存在薪酬数据的组织**；
        否则取权限可访问的组织。
        """
        allowed = await repo.writable_org_ids(session, user, permission)
        if allowed is not None:
            return sorted(allowed)
        orgs = set(await repo.teacher_org_ids(session))
        orgs |= set(await repo.salary_standard_org_ids(session))
        orgs |= set(await repo.deduct_rule_org_ids(session))
        return sorted(orgs)

    async def list_standards(self, params: PayrollSheetQuery, user) -> dict[str, Any]:
        async with get_session_context() as session:
            org_ids = await self._scope_org_ids(session, user, PERM_STANDARD)
            rows = [
                row
                for org_id in org_ids
                for row in await repo.salary_standards(session, org_id=org_id, params=params)
            ]
            items = sort_list_records(await self._serialize_standards(session, rows))
        return {"items": items, "total": len(items), "page": 1, "page_size": len(items) or 1}

    async def save_standard(self, payload: SalaryStandardWrite, user, standard_id: str | None = None) -> dict[str, Any]:
        from .payroll_calculation import validate_standard

        validate_standard(payload)
        async with get_session_context() as session, session.begin():
            teacher = await session.get(EduTeacher, payload.teacher_id)
            if teacher is None or teacher.deleted_at is not None:
                raise AppException("教师不存在", 404)
            existing = await repo.salary_standard(session, payload.teacher_id, payload.valid_from)
            if existing is not None and (standard_id is None or str(existing.id) != str(standard_id)):
                raise AppException("该教师在此生效日期已有薪酬标准，请改为调整生效日期", 409)

            if standard_id:
                row = await repo.salary_standard_by_id(session, parse_uuid(standard_id, "薪酬标准ID"))
                if row is None:
                    raise AppException("薪酬标准不存在", 404)
                # 调薪语义：原行关闭有效期 + 新增一行，历史工资单仍能按原标准回溯
                if str(row.teacher_id) != str(payload.teacher_id):
                    raise AppException("不能把薪酬标准改挂到其他教师", 400)
                if row.valid_from != payload.valid_from:
                    raise AppException("生效日期不可修改；调薪请新增一条并关闭原行", 400)
                for field, value in _standard_fields(payload).items():
                    setattr(row, field, value)
                row.updated_by = user.user_id
                session.add(row)
                await session.flush()
                result = row
            else:
                result = HrPayrollSalaryStandard(
                    org_id=teacher.org_id,
                    created_by=user.user_id,
                    updated_by=user.user_id,
                    **_standard_fields(payload),
                )
                session.add(result)
                await session.flush()
                await self._close_previous(session, result)
        return await self._standard_detail(str(result.id), user)

    async def _close_previous(self, session, current: HrPayrollSalaryStandard) -> None:
        """新增一条标准时，自动关闭上一条的失效日期（左闭右开，不留空档也不重叠）。"""
        rows = (
            await session.exec(
                select(HrPayrollSalaryStandard)
                .where(
                    HrPayrollSalaryStandard.teacher_id == current.teacher_id,
                    HrPayrollSalaryStandard.org_id == current.org_id,
                    HrPayrollSalaryStandard.deleted_at.is_(None),
                    HrPayrollSalaryStandard.valid_from < current.valid_from,
                )
                .order_by(HrPayrollSalaryStandard.valid_from.desc())
            )
        ).all()
        if not rows:
            return
        previous = rows[0]
        # 已核算过的期间不能被改口径：把失效日期卡在最近一次核算期起始日之前
        latest = await repo.latest_calculated_period_start(session, current.teacher_id)
        boundary = current.valid_from - timedelta(days=1)
        if latest is not None and latest >= current.valid_from:
            raise AppException(
                f"该教师在 {latest} 已有核算过的工资单，不能从该日期之后改薪酬标准；"
                "请先作废该期工资单",
                409,
            )
        previous.valid_to = boundary
        previous.updated_by = current.created_by
        session.add(previous)

    async def _standard_detail(self, standard_id: str, user) -> dict[str, Any]:
        async with get_session_context() as session:
            row = await repo.salary_standard_by_id(session, parse_uuid(standard_id, "薪酬标准ID"))
            if row is None:
                raise AppException("薪酬标准不存在", 404)
            return (await self._serialize_standards(session, [row]))[0]

    async def delete_standard(self, standard_id: str, user) -> None:
        async with get_session_context() as session, session.begin():
            row = await repo.salary_standard_by_id(session, parse_uuid(standard_id, "薪酬标准ID"))
            if row is None:
                raise AppException("薪酬标准不存在", 404)
            if await repo.latest_calculated_period_start(session, row.teacher_id) is not None:
                raise AppException("该标准已被工资核算单引用，不能删除；请改为停用或新增一条", 409)
            row.deleted_at = local_now()
            row.deleted_by = user.user_id
            session.add(row)

    async def _serialize_standards(self, session, rows) -> list[dict[str, Any]]:
        names = await repo.teacher_names(session, [row.teacher_id for row in rows])
        return [
            {
                "id": str(row.id),
                "teacher_id": str(row.teacher_id),
                "teacher_no": names.get(row.teacher_id, {}).get("teacher_no"),
                "teacher_name": names.get(row.teacher_id, {}).get("full_name"),
                "base_salary": float(row.base_salary),
                "position_allowance": float(row.position_allowance),
                "performance_base": float(row.performance_base),
                "pay_cycle_code": row.pay_cycle_code,
                "valid_from": row.valid_from.isoformat(),
                "valid_to": row.valid_to.isoformat() if row.valid_to else None,
                "is_active": row.is_active,
                "remark": row.remark,
            }
            for row in rows
        ]

    # ═══════════════════ 扣款规则 ═══════════════════

    async def list_rules(self, user) -> dict[str, Any]:
        async with get_session_context() as session:
            # ⚠️ 不能用 user.org_id：管理员主组织是根组织，规则挂在学校侧 ⇒ 查不到
            org_ids = await self._scope_org_ids(session, user, PERM_STANDARD)
            rows = [row for org_id in org_ids for row in await repo.deduct_rules(session, org_id=org_id)]
            items = [
                {
                    "id": str(row.id),
                    "rule_no": row.rule_no,
                    "rule_name": row.rule_name,
                    "exception_type_code": row.exception_type_code,
                    "deduct_mode": row.deduct_mode,
                    "deduct_amount": float(row.deduct_amount),
                    "free_times": row.free_times,
                    "is_active": row.is_active,
                    "remark": row.remark,
                }
                for row in rows
            ]
        return {"items": items, "total": len(items), "page": 1, "page_size": len(items) or 1}

    async def save_rule(self, payload: DeductRuleWrite, user, rule_id: str | None = None) -> dict[str, Any]:
        from .payroll_calculation import validate_rule

        validate_rule(payload)
        async with get_session_context() as session, session.begin():
            if rule_id:
                row = await repo.deduct_rule_by_id(session, parse_uuid(rule_id, "扣款规则ID"))
                if row is None:
                    raise AppException("扣款规则不存在", 404)
            else:
                # ⚠️ org_id 必须与读取口径一致：若这里写 user.org_id（根组织）而
                # list_rules 按学校组织查，就会「保存成功但列表看不到」。
                # 统一用「已存在的扣款规则所在组织」，没有则退回教师所在组织。
                scope_orgs = await self._scope_org_ids(session, user, PERM_STANDARD)
                row = HrPayrollDeductRule(
                    org_id=scope_orgs[0] if scope_orgs else user.org_id,
                    rule_no=payload.rule_no,
                    created_by=user.user_id, updated_by=user.user_id,
                )
                session.add(row)
            row.rule_name = payload.rule_name
            row.exception_type_code = payload.exception_type_code
            row.deduct_mode = payload.deduct_mode
            row.deduct_amount = money(payload.deduct_amount)
            row.free_times = payload.free_times
            row.is_active = payload.is_active
            row.remark = payload.remark
            row.updated_by = user.user_id
            session.add(row)
            await session.flush()
        return {"id": str(row.id), "rule_no": row.rule_no}

    async def delete_rule(self, rule_id: str, user) -> None:
        async with get_session_context() as session, session.begin():
            row = await repo.deduct_rule_by_id(session, parse_uuid(rule_id, "扣款规则ID"))
            if row is None:
                raise AppException("扣款规则不存在", 404)
            row.deleted_at = local_now()
            row.deleted_by = user.user_id
            session.add(row)

    async def ensure_default_rules(self, org_id: UUID) -> int:
        """首次开通时落默认扣款规则（幂等）。演示与和财务室讨论都从这4 条起步。"""
        async with get_session_context() as session, session.begin():
            existing = (
                await session.exec(
                    select(HrPayrollDeductRule).where(
                        HrPayrollDeductRule.org_id == org_id,
                        HrPayrollDeductRule.deleted_at.is_(None),
                    )
                )
            ).all()
            known = {row.exception_type_code for row in existing}
            created = 0
            for rule_no, exception_type, rule_name, mode, amount, free_times, remark in DEFAULT_DEDUCT_RULES:
                if exception_type in known:
                    continue
                session.add(HrPayrollDeductRule(
                    org_id=org_id, rule_no=rule_no, exception_type_code=exception_type,
                    rule_name=rule_name, deduct_mode=mode, deduct_amount=amount,
                    free_times=free_times, is_active=True, remark=remark,
                ))
                created += 1
        return created

    # ═══════════════════ 核算 ═══════════════════

    async def calculate(self, payload: PayrollCalculateRequest, user) -> dict[str, Any]:
        """核算一批教师的某期间工资。结果落 ``hr_payroll_sheet`` + 扣款明细。"""
        if payload.period_end < payload.period_start:
            raise AppException("核算期间结束日期不能早于开始日期")
        teachers = [payload.teacher_id] if payload.teacher_id else await self._target_teachers(payload, user)
        if not teachers:
            raise AppException("没有可核算的教师：所选范围内没有已配置薪酬标准的在任教师")

        results = []
        skipped = []
        async with get_session_context() as session, session.begin():
            for teacher_id in teachers:
                calculation = await self._calculate_one(session, teacher_id, payload, user)
                if calculation is None:
                    skipped.append(str(teacher_id))
                    continue
                sheet = await self._persist(session, teacher_id, calculation, user, replace=payload.recalculate)
                results.append(await self._serialize_sheet(session, sheet))
        return {
            "items": results,
            "skipped_count": len(skipped),
            "period_label": period_label_of(payload.period_start, payload.period_end),
        }

    async def _target_teachers(self, payload: PayrollCalculateRequest, user) -> list[UUID]:
        """待核算教师：所选组织范围内**已配置有效薪酬标准**的在任教师。"""
        async with get_session_context() as session:
            rows = (
                await session.exec(
                    select(EduTeacher.id, EduTeacher.org_id)
                    .join(HrPayrollSalaryStandard, HrPayrollSalaryStandard.teacher_id == EduTeacher.id)
                    .where(
                        EduTeacher.deleted_at.is_(None),
                        EduTeacher.is_active.is_(True),
                        HrPayrollSalaryStandard.deleted_at.is_(None),
                        HrPayrollSalaryStandard.is_active.is_(True),
                        HrPayrollSalaryStandard.valid_from <= payload.period_end,
                    )
                    .distinct()
                )
            ).all()
            allowed_orgs = await repo.writable_org_ids(session, user, PERM_CALCULATE)
            # 没有组织范围约束（如管理员 org_access_mode_code='all'）时不过滤
            if allowed_orgs is None:
                return [UUID(str(row[0])) for row in rows]
            return [
                UUID(str(row[0]))
                for row in rows
                if UUID(str(row[1])) in allowed_orgs
            ]

    async def _calculate_one(
        self, session, teacher_id: UUID, payload: PayrollCalculateRequest, user
    ) -> PayrollCalculation | None:
        standard = await repo.salary_standard(session, teacher_id, payload.period_start)
        if standard is None:
            # ⚠️ 期间内**某一天**生效的标准都该用于核算。原来只看 ``period_start``，
            # 标准生效日在月中（如 10/19 生效、核算 10/01~10/31）就会被判为「无标准」
            # 而静默跳过，教师明明配了标准却看不到工资单。
            # 口径：期间内任意一天命中即算有标准；跨期调薪则取**期间最后一天**的标准
            #（工资单按期末口径结算，与「历史单据仍按原标准回溯」一致）。
            standard = await repo.salary_standard(session, teacher_id, payload.period_end)
            if standard is None:
                return None
        teacher = await session.get(EduTeacher, teacher_id)
        if teacher is None or teacher.deleted_at is not None or not teacher.is_active:
            return None

        calculation = PayrollCalculation(
            period_start=payload.period_start,
            period_end=payload.period_end,
            period_label=period_label_of(payload.period_start, payload.period_end),
            base_salary=money(standard.base_salary),
            position_allowance=money(standard.position_allowance),
            performance_base=money(standard.performance_base),
            manual_adjust_amount=money(payload.manual_adjust_amount),
        )
        duty_days = working_days(payload.period_start, payload.period_end)
        calculation.duty_days = Decimal(duty_days)

        # 1) 排课课次（已发布课表，展开成实际日期）
        calculation.period_count = await self._count_periods(
            session, standard.org_id, teacher_id, payload
        )
        calculation = build_period_price_or_warn(calculation)
        daily_wage = calculate_daily_wage(calculation.base_salary, duty_days)

        # 2) 考勤（缺勤/ 忘打卡 / 迟到 / 早退）
        occurrence = await self._duty_occurrences(
            session, teacher_id, payload.period_start, payload.period_end
        )
        calculation.absent_days = occurrence.get("absent", Decimal("0"))
        calculation.forget_punch_times = int(occurrence.get("forget_punch", Decimal("0")))

        # 3) 请假（已批准，B-4）：缺卡当天若已批假则不计缺勤，避免「请假还罚」
        leave_rows = await teacher_leave_service.approved_leave_rows(
            session, teacher_id, payload.period_start, payload.period_end
        )
        leave_charged, leave_unpaid, leave_dates = split_leave_days(
            leave_rows, payload.period_start, payload.period_end
        )
        calculation.leave_days = leave_charged
        calculation.unpaid_leave_days = leave_unpaid
        # ⚠️ 请假类异常的扣款次数改用**实际课次数**（`period_count` 快照），不是天数。
        # 半天请假若只排 2 节，按天数累加是 1 天 ⇒ 扣 1 个课时单价，少扣一半；
        # 而请假审批时系统已按时间段展开出受影响课次（并据此生成代课/改自习单），
        # 课次数是现成的精确数据（`edu_teacher_leave_item.period_count`）。
        occurrence[EXCEPTION_PERSONAL_LEAVE] = await self._leave_periods_by_type(
            leave_rows, "personal", payload.period_start, payload.period_end
        )
        occurrence[EXCEPTION_SICK_LEAVE] = await self._leave_periods_by_type(
            leave_rows, "sick", payload.period_start, payload.period_end
        )
        if leave_dates:
            # 缺勤扣掉已批假的天数（缺勤是按天算的，此处仍用天数抵扣）
            occurrence["absent"] = max(
                ZERO_DECIMAL, occurrence.get("absent", Decimal("0")) - leave_charged
            )

        # 4) 逐条套扣款规则
        rules = await repo.deduct_rules(session, org_id=standard.org_id, only_active=True)
        # 缺勤若按「课时」扣，需要回到课表算当天实际排课节数（纯缺勤没有任何单据可依）
        absent_periods = Decimal("0")
        absent_periods_ready = False
        for rule in rules:
            count = occurrence.get(rule.exception_type_code, Decimal("0"))
            if (
                rule.deduct_mode == DEDUCT_MODE_PER_PERIOD
                and rule.exception_type_code == EXCEPTION_ABSENT
            ):
                if not absent_periods_ready:
                    absent_dates = await self._absent_dates(
                        session, teacher_id, payload.period_start, payload.period_end
                    )
                    # 已批假的天已从 absent 里抵扣掉，课次也要同步扣掉，避免「请假仍扣课时」
                    absent_dates -= set(leave_dates)
                    absent_periods = await self._absent_period_count(
                        session,
                        standard.org_id,
                        teacher_id,
                        absent_dates,
                        payload.period_start,
                        payload.period_end,
                    )
                    absent_periods_ready = True
                count = absent_periods
            if count <= ZERO_DECIMAL:
                continue
            calculation.deductions.append(
                apply_deduction(
                    DeductionInput(
                        rule_id=rule.id,
                        rule_no=rule.rule_no,
                        rule_name=rule.rule_name,
                        exception_type_code=rule.exception_type_code,
                        deduct_mode=rule.deduct_mode,
                        deduct_amount=money(rule.deduct_amount),
                        free_times=rule.free_times,
                        occurrence_count=count,
                        occurrence_note=_occurrence_note(
                            rule.exception_type_code,
                            count,
                            calculation,
                            rule.deduct_mode,
                        ),
                    ),
                    period_price=calculation.period_price,
                    daily_wage=daily_wage,
                )
            )
        return calculation

    async def _count_periods(self, session, org_id: UUID, teacher_id: UUID, payload: PayrollCalculateRequest) -> Decimal:
        """核算期内**实际**排课课次：已发布课表 → 条目 → 展开日期 → 落在工作日。"""
        entries = await repo.published_entries_of_teacher(session, org_id, teacher_id)
        if not entries:
            return Decimal("0")
        total = Decimal("0")
        for entry, term in entries:
            for day in occurrence_dates(entry, term, payload.period_start, payload.period_end):
                if day.isoweekday() < 6:
                    total += Decimal(entry.consecutive_periods or 1)
        return total

    async def _duty_occurrences(self, session, teacher_id: UUID, start: date, end: date) -> dict[str, Decimal]:
        """从坐班日汇总统计考勤异常次数（按**天**计）。"""
        rows = await repo.duty_daily_between(session, teacher_id, start, end)
        result: dict[str, Decimal] = {}
        for row in rows:
            exception = DUTY_STATUS_TO_EXCEPTION.get(row.status_code or "")
            if exception is None:
                continue
            result[exception] = result.get(exception, Decimal("0")) + Decimal("1")
        return result

    async def _absent_dates(self, session, teacher_id: UUID, start: date, end: date) -> set[date]:
        """核算期内被记为「缺勤」的具体日期集合。"""
        rows = await repo.duty_daily_between(session, teacher_id, start, end)
        return {
            row.duty_date
            for row in rows
            if (row.status_code or "") == "absent" and row.duty_date
        }

    async def _absent_period_count(
        self,
        session,
        org_id: UUID,
        teacher_id: UUID,
        absent_dates: set[date],
        start: date,
        end: date,
    ) -> Decimal:
        """缺勤日对应的**实际排课节数**合计（供「按课时扣」的缺勤规则用）。

        缺勤与请假是两套独立来源：
        - 请假有 ``edu_teacher_leave_item`` 快照，可直接读 ``period_count``；
        - **纯缺勤（没请假）没有任何单据**，只能回到课表算 ——
          已发布课表条目 → ``occurrence_dates`` 展开成具体日期 → 落在缺勤日
          → 累加 ``consecutive_periods``（连排课按节数计）。

        所以扣款规则选「按课时扣」时，缺勤也必须能算出课次，否则会退化成 0（完全不扣）。
        """
        if not absent_dates:
            return Decimal("0")
        entries = await repo.published_entries_of_teacher(session, org_id, teacher_id)
        total = Decimal("0")
        for entry, term in entries:
            for day in occurrence_dates(entry, term, start, end):
                if day in absent_dates:
                    total += Decimal(entry.consecutive_periods or 1)
        if total > ZERO_DECIMAL:
            return total
        # 缺勤日当天没排课（或压根没有已发布课表）⇒ 退回「1 天算 1 课时」，
        # 绝不能返回 0 —— 那会让「缺勤按课时扣」这条规则完全落空。
        return Decimal(len(absent_dates))

    @staticmethod
    @staticmethod
    async def _leave_periods_by_type(
        leave_rows, leave_type_code: str, period_start: date, period_end: date
    ) -> Decimal:
        """某类请假在核算期内的**扣款次数**（= 实际课次数）。

        与 :func:`_leave_days_by_type` 的区别：
        - 天数口径（``leave_days``/ 缺勤抵扣）按日期累加；
        - **扣款次数口径**用请假单锁定的 ``period_count``（课次数快照）。

        为什么扣款要用课次数：请假支持**按时间段**，半天请假的``from_at/to_at``
        仍在同一天，按日期累加恒为 1 天 ⇒ 半天与全天扣一样多，不公平。
        而``edu_teacher_leave_item.period_count`` 就是审批时按时间段展开出的真实课次数
        （连排课一节记 2~4 节），是最精确的口径。

        老数据（无课次明细，``period_count`` 缺失或为 0）退回按天计，
        保证不会因为历史数据缺字段而漏扣。
        """
        subset = [row for row in leave_rows if row["leave_type_code"] == leave_type_code]
        if not subset:
            return ZERO_DECIMAL
        total = Decimal("0")
        charged_days, unpaid_days, _days = split_leave_days(
            subset, period_start, period_end
        )
        for row in subset:
            # 落在核算期外的课次不计（跨月请假时 period_count 是整单的）
            if not (period_start <= row["from_at"].date() <= period_end):
                continue
            total += Decimal(str(row.get("period_count") or 0))
        if total > ZERO_DECIMAL:
            return total
        # 老数据没有课次明细 ⇒ 退回按天计
        return charged_days + unpaid_days

    async def _persist(
        self, session, teacher_id: UUID, calculation: PayrollCalculation, user, *, replace: bool
    ) -> HrPayrollSheet:
        """落库核算结果（快照）。``replace=True`` 表示重新核算，覆盖未审批的旧单。"""
        existing = await repo.sheet_by_period(session, teacher_id, calculation.period_start)
        if existing is not None:
            if existing.status_code in ("submitted", "approved"):
                raise AppException(
                    f"工资单 {existing.sheet_no} 已{'审批通过' if existing.status_code == 'approved' else '提交审批'}，"
                    "不能重新核算；如需修改请先驳回或作废",
                    409,
                )
            # ⚠️ 已作废的单要**复活**，不能原样返回。
            # 原来这里 `if not replace: return existing` 会把 voided 单直接返回，
            # 既不改状态也不写数据 ⇒ 用户「作废后重新核算」得到的是一张还是 voided 的单，
            # 列表按 status_code != 'voided' 过滤 ⇒ 看起来「重新核算没有任何反应」。
            if not replace and existing.status_code != "voided":
                return existing
            await repo.delete_sheet_items(session, existing.id)
            sheet = existing
            sheet.status_code = "draft"
            sheet.review_note = None
        else:
            teacher = await session.get(EduTeacher, teacher_id)
            sheet = HrPayrollSheet(
                org_id=teacher.org_id if teacher else user.org_id,
                sheet_no=f"GZ{local_now():%Y%m%d}{uuid4().hex[:4].upper()}",
                teacher_id=teacher_id,
                teacher_name_snapshot=_teacher_name(teacher),
                status_code="draft",
                created_by=user.user_id,
            )
            session.add(sheet)

        sheet.period_start = calculation.period_start
        sheet.period_end = calculation.period_end
        sheet.period_label = calculation.period_label
        sheet.base_salary = calculation.base_salary
        sheet.position_allowance = calculation.position_allowance
        sheet.performance_base = calculation.performance_base
        sheet.period_count = calculation.period_count
        sheet.period_price = calculation.period_price
        sheet.duty_days = calculation.duty_days
        sheet.absent_days = calculation.absent_days
        sheet.leave_days = calculation.leave_days
        sheet.unpaid_leave_days = calculation.unpaid_leave_days
        sheet.forget_punch_times = calculation.forget_punch_times
        sheet.gross_amount = calculation.gross_amount
        sheet.manual_adjust_amount = calculation.manual_adjust_amount
        sheet.deduct_amount = calculation.deduct_amount
        sheet.net_amount = calculation.net_amount
        sheet.calculation_detail = calculation.as_dict()
        sheet.calculated_at = local_now()
        sheet.status_code = "calculated"
        # 作废单复活时清掉上一轮的审批痕迹，避免时间线自相矛盾
        # （作废后又「审批通过」会出现 approved_at 早于 calculated_at）
        sheet.submitted_at = None
        sheet.approved_at = None
        sheet.approved_by = None
        sheet.updated_by = user.user_id
        session.add(sheet)
        await session.flush()

        for item in calculation.deductions:
            session.add(HrPayrollSheetItem(
                org_id=sheet.org_id, sheet_id=sheet.id, rule_id=item.rule_id,
                rule_no_snapshot=item.rule_no, rule_name_snapshot=item.rule_name,
                exception_type_code=item.exception_type_code,
                occurrence_count=item.occurrence_count, free_count=item.free_count,
                deduct_mode=item.deduct_mode, unit_amount=item.unit_amount,
                amount=item.amount, detail=item.detail,
                created_by=user.user_id, updated_by=user.user_id,
            ))
        await session.flush()
        return sheet

    # ═══════════════════ 查询与审批 ═══════════════════

    async def list_sheets(self, params: PayrollSheetQuery, user) -> dict[str, Any]:
        async with get_session_context() as session:
            # ⚠️ 不能用 user.org_id：管理员主组织是根组织，工资单挂在教师所在组织
            rows, total = await self._query_sheets(session, user, params)
            items = [await self._serialize_sheet(session, sheet, with_items=False) for sheet in rows]
        return {"items": items, "total": total, "page": params.page, "page_size": params.page_size}

    async def _query_sheets(self, session, user, params: PayrollSheetQuery):
        """按可见组织范围查工资单：管理员不限组织时跨全部薪酬组织查。"""
        org_ids = await self._scope_org_ids(session, user, PERM_VIEW)
        return await repo.sheets(
            session,
            org_id=org_ids[0] if org_ids else user.org_id,
            params=params,
            org_ids=org_ids or None,
        )

    async def sheet_detail(self, sheet_id: str, user) -> dict[str, Any]:
        async with get_session_context() as session:
            sheet = await repo.sheet_by_id(session, parse_uuid(sheet_id, "工资单ID"))
            if sheet is None:
                raise AppException("工资单不存在", 404)
            return await self._serialize_sheet(session, sheet, with_items=True)

    async def _serialize_sheet(self, session, sheet: HrPayrollSheet, *, with_items: bool = True) -> dict[str, Any]:
        data = {
            "id": str(sheet.id),
            "sheet_no": sheet.sheet_no,
            "teacher_id": str(sheet.teacher_id),
            "teacher_name": sheet.teacher_name_snapshot,
            "period_start": sheet.period_start.isoformat(),
            "period_end": sheet.period_end.isoformat(),
            "period_label": sheet.period_label,
            "base_salary": float(sheet.base_salary),
            "position_allowance": float(sheet.position_allowance),
            "performance_base": float(sheet.performance_base),
            "manual_adjust_amount": float(sheet.manual_adjust_amount),
            "gross_amount": float(sheet.gross_amount),
            "period_count": float(sheet.period_count),
            "period_price": float(sheet.period_price),
            "duty_days": float(sheet.duty_days),
            "absent_days": float(sheet.absent_days),
            "leave_days": float(sheet.leave_days),
            "unpaid_leave_days": float(sheet.unpaid_leave_days),
            "forget_punch_times": sheet.forget_punch_times,
            "deduct_amount": float(sheet.deduct_amount),
            "net_amount": float(sheet.net_amount),
            "status_code": sheet.status_code,
            "status_label": SHEET_STATUS_LABELS.get(sheet.status_code, sheet.status_code),
            "calculated_at": sheet.calculated_at.isoformat() if sheet.calculated_at else None,
            "submitted_at": sheet.submitted_at.isoformat() if sheet.submitted_at else None,
            "approved_at": sheet.approved_at.isoformat() if sheet.approved_at else None,
            "review_note": sheet.review_note,
            "warnings": list((sheet.calculation_detail or {}).get("warnings") or []),
        }
        if with_items:
            data["deductions"] = [
                {
                    "id": str(item.id),
                    "rule_no": item.rule_no_snapshot,
                    "rule_name": item.rule_name_snapshot,
                    "exception_type_code": item.exception_type_code,
                    "occurrence_count": float(item.occurrence_count),
                    "free_count": float(item.free_count),
                    "deduct_mode": item.deduct_mode,
                    "unit_amount": float(item.unit_amount),
                    "amount": float(item.amount),
                    "detail": item.detail,
                }
                for item in await repo.sheet_items(session, sheet.id)
            ]
        return data

    async def submit(self, sheet_id: str, user) -> dict[str, Any]:
        return await self._transition(sheet_id, user, "submitted")

    async def review(self, sheet_id: str, payload: PayrollReview, user) -> dict[str, Any]:
        if not payload.approved and not (payload.review_note or "").strip():
            raise AppException("驳回时必须填写原因")
        return await self._transition(
            sheet_id, user, "approved" if payload.approved else "rejected",
            review_note=payload.review_note,
        )

    async def void_sheet(self, sheet_id: str, user) -> dict[str, Any]:
        return await self._transition(sheet_id, user, "voided", review_note="作废")

    async def _transition(
        self, sheet_id: str, user, target: str, *, review_note: str | None = None
    ) -> dict[str, Any]:
        async with get_session_context() as session, session.begin():
            sheet = await repo.sheet_by_id(session, parse_uuid(sheet_id, "工资单ID"), for_update=True)
            if sheet is None:
                raise AppException("工资单不存在", 404)
            now = local_now()
            if target == "submitted":
                if sheet.status_code not in EDITABLE_STATUSES:
                    raise AppException("当前状态不允许提交")
                sheet.status_code = "submitted"
                sheet.submitted_at = now
            elif target in ("approved", "rejected"):
                if sheet.status_code != "submitted":
                    raise AppException("只有待审批的工资单可以审批")
                sheet.status_code = target
                sheet.approved_at = now
                sheet.approved_by = user.user_id
                sheet.review_note = review_note
            else:  # voided
                if sheet.status_code == "approved":
                    raise AppException("已审批通过的工资单不能作废")
                sheet.status_code = "voided"
                sheet.review_note = review_note or "作废"
            sheet.updated_by = user.user_id
            session.add(sheet)
            await session.flush()
            if target == "approved":
                await notify(
                    session,
                    scene_code="education.payroll.approved",
                    business_type="payroll_sheet",
                    business_id=sheet.id,
                    event_key=f"education.payroll.approved:{sheet.id}",
                    org_id=sheet.org_id,
                    payload={
                        "title": "工资核算已通过",
                        "content": f"{sheet.teacher_name_snapshot} {sheet.period_label} 工资已核定，实发 {sheet.net_amount} 元",
                        "redirect_url": "/finance/payroll",
                    },
                )
        return await self.sheet_detail(sheet_id, user)

    async def summary(self, params: PayrollSheetQuery, user) -> dict[str, Any]:
        """期间汇总：总应发 / 总扣款 / 总实发，供演示时直接看整体盘子。"""
        async with get_session_context() as session:
            rows, total = await self._query_sheets(session, user, params)
            gross = sum((money(row.gross_amount) for row in rows), Decimal("0"))
            deduct = sum((money(row.deduct_amount) for row in rows), Decimal("0"))
            net = sum((money(row.net_amount) for row in rows), Decimal("0"))
            return {
                "teacher_count": total,
                "gross_amount": float(quantize_money(gross)),
                "deduct_amount": float(quantize_money(deduct)),
                "net_amount": float(quantize_money(net)),
                "avg_net_amount": float(quantize_money(net / total)) if total else 0.0,
            }

    async def export(self, params: PayrollSheetQuery, user) -> tuple[str, bytes]:
        """导出工资表（按列表展示字段，与需求 B-6 的导出口径一致）。"""
        from io import BytesIO

        from openpyxl import Workbook
        from openpyxl.utils import get_column_letter

        async with get_session_context() as session:
            rows, _ = await self._query_sheets(session, user, params)
            items = [await self._serialize_sheet(session, row, with_items=True) for row in rows]

        headers = [
            ("teacher_name", "教师"), ("period_label", "核算期间"),
            ("base_salary", "月薪基数"), ("position_allowance", "岗位津贴"),
            ("performance_base", "绩效基数"), ("manual_adjust_amount", "手工调整"),
            ("gross_amount", "应发合计"), ("period_count", "排课课次"),
            ("period_price", "课时单价"), ("duty_days", "应出勤天数"),
            ("absent_days", "缺勤天数"), ("leave_days", "扣薪请假"),
            ("unpaid_leave_days", "不扣薪请假"), ("forget_punch_times", "忘打卡"),
            ("deduct_amount", "扣款合计"), ("net_amount", "实发合计"),
            ("status_label", "状态"),
        ]
        wb = Workbook()
        ws = wb.active
        ws.title = "工资核算"
        for col, (_, label) in enumerate(headers, start=1):
            ws.cell(row=1, column=col, value=label)
            ws.column_dimensions[get_column_letter(col)].width = 14
        for row_idx, item in enumerate(items, start=2):
            for col, (key, _) in enumerate(headers, start=1):
                value = item.get(key)
                if isinstance(value, float):
                    cell = ws.cell(row=row_idx, column=col, value=value)
                    cell.number_format = "#,##0.00"
                else:
                    ws.cell(row=row_idx, column=col, value="" if value is None else str(value))
        buf = BytesIO()
        wb.save(buf)
        label = params.period_label or "工资核算"
        return f"{label}.xlsx", buf.getvalue()

    async def options(self, user) -> dict[str, Any]:
        """下拉选项：教师 + 工资单状态。

        ⚠️ 教师下拉列**全部在岗教师**，不是「已配过薪酬标准的」——
        这个接口同时服务于「新增薪酬标准」表单，而新增正是要选**还没有标准**的教师。
        若只列已配置的，新教师在库里没有标准 ⇒ 下拉为空 ⇒ 提示「请先在此新增」，
        但下拉里根本没有他可选，形成死循环（需求反馈的 bug）。
        已配置过的在 label 上标注「已配置」，方便辨识但不排除。
        """
        async with get_session_context() as session:
            # ⚠️ 「不限组织」（管理员）时**不能**回退成 user.org_id：
            # admin 的主组织是根组织，而教师挂在校区/学校侧 ⇒ 会查到 0 人。
            candidates = await self._scope_org_ids(session, user, PERM_VIEW)
            standards = [
                row
                for org_id in candidates
                for row in await repo.salary_standards(session, org_id=org_id)
            ]
            configured = {row.teacher_id for row in standards}
            teacher_rows: list[dict] = []
            for candidate in candidates:
                teacher_rows.extend(await repo.teacher_options(session, candidate))
            teachers = [
                {
                    "value": str(row["teacher_id"]),
                    "label": f"{_teacher_option(row)}{'（已配置）' if row['teacher_id'] in configured else ''}",
                    "configured": row["teacher_id"] in configured,
                }
                for row in sorted(teacher_rows, key=_teacher_option)
            ]
        return {
            "teachers": teachers,
            "statuses": [
                {"value": code, "label": label} for code, label in SHEET_STATUS_LABELS.items()
            ],
        }


ZERO_DECIMAL = Decimal("0")


def _standard_fields(payload: SalaryStandardWrite) -> dict[str, Any]:
    return {
        "teacher_id": payload.teacher_id,
        "base_salary": money(payload.base_salary),
        "position_allowance": money(payload.position_allowance),
        "performance_base": money(payload.performance_base),
        "pay_cycle_code": payload.pay_cycle_code,
        "valid_from": payload.valid_from,
        "valid_to": payload.valid_to,
        "is_active": payload.is_active,
        "remark": payload.remark,
    }


def _occurrence_note(
    exception_type: str,
    count: Decimal,
    calculation: PayrollCalculation,
    deduct_mode: str = "",
) -> str:
    """命中次数的可读说明（带正确单位，避免出现「4 次次」）。

    ⚠️ 请假与缺勤的单位**取决于扣款方式**：
    - ``per_period``（按课时扣）⇒ 次数是**课次数**，写「4 课时」；
    - ``per_day``（按天扣）⇒ 是天数，写「1 天」。
    同一批数据两种口径，写错单位会让财务对不上账。
    """
    is_leave = exception_type in (EXCEPTION_PERSONAL_LEAVE, EXCEPTION_SICK_LEAVE)
    # 请假与缺勤都可能按「课时」扣（请假读 leave_item.period_count，
    # 缺勤回课表算当天排课节数），单位随扣款方式变，不能一律写「天」。
    by_period = deduct_mode == DEDUCT_MODE_PER_PERIOD
    if by_period and (is_leave or exception_type == EXCEPTION_ABSENT):
        return f"{_plain(count)} 课时"
    if is_leave or exception_type == EXCEPTION_ABSENT:
        return f"{_plain(count)} 天"
    return f"{_plain(count)} 次"


def _plain(value: Decimal) -> str:
    return f"{money(value):g}"


def _teacher_name(teacher) -> str:
    return teacher.teacher_no if teacher else ""


def _teacher_option(info: dict | None) -> str:
    if not info:
        return ""
    return f"{info.get('teacher_no')} · {info.get('full_name') or ''}"


payroll_service = PayrollService()

__all__ = ["PERM_CALCULATE", "PERM_EXPORT", "PERM_REVIEW", "PERM_STANDARD", "PERM_VIEW", "PayrollService", "SHEET_STATUS_LABELS", "payroll_service"]
