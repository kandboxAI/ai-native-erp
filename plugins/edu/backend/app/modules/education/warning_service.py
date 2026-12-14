"""预警生成、帮扶状态流转和通知编排；查询与持久化交给 Repository。"""
import logging
from datetime import timedelta
from hashlib import sha256
from types import SimpleNamespace

from app.core.exceptions import AppException
from app.framework.db.ids import uuid7
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.datetime_local import local_now
from app.modules.notification_center.service import notify

from . import warning_repository as repo
from . import warning_source_repository as source
from .warning_models import EduWarnTicket as Ticket, EduWarnRule
from .warning_help_models import EduWarningBasis as Basis, EduWarningHelpPlan as Plan, EduWarningHelpMeasure as Measure, EduWarningHelpReview as Review
from .warning_rules import ACTIVE_STATUSES, CLOSED, OPEN, FOLLOWING, REVIEWING, RULES, recovered_attendance, rule_description, validate_closure

logger = logging.getLogger(__name__)


async def sync_ticket(session, ticket, term, facts=None, days=None):
    """保留首次依据快照；仅在依据或解除条件变化时使既有复查失效。"""
    bases = await repo.bases(session, ticket)
    config = ticket.rule_snapshot or repo.settings(None, ticket.rule_code)
    if facts is None:
        facts, days = await source.facts(session, ticket, term, config["threshold_value"], bases)
    # 已关闭来源不重新加入后续帮扶单；当前单自己的依据继续正常核验。
    excluded = set()
    for previous in await repo.student_tickets(session, ticket.student_id, ticket.org_id):
        if previous.id != ticket.id and previous.rule_code == ticket.rule_code and previous.status_code == CLOSED:
            excluded.update(b.basis_key for b in await repo.bases(session, previous))
    facts = [fact for fact in facts if fact.key not in excluded]
    # 来源查询没有排序保证；同一批事实换了返回顺序，不应被认作依据变更。
    facts = sorted(facts, key=lambda fact: fact.key)
    keys = {fact.key for fact in facts}
    by_key = {basis.basis_key: basis for basis in bases}
    changed = False
    for fact in facts:
        if fact.key not in by_key:
            basis = Basis(org_id=ticket.org_id, ticket_id=ticket.id, basis_key=fact.key,
                description_snapshot=fact.description, occurred_date_snapshot=fact.occurred_date,
                **{fact.source_field: fact.source_id})
            await repo.save(session, basis)
            bases.append(basis)
            changed = True
    for basis in bases:
        resolved = basis.basis_key not in keys
        if basis.is_resolved != resolved:
            basis.is_resolved = resolved
            repo.touch(basis, None)
            changed = True
    ready = not facts
    if ticket.rule_code == "absence_streak":
        after = max((basis.occurred_date_snapshot for basis in bases if basis.occurred_date_snapshot), default=ticket.trigger_date)
        ready = not facts and recovered_attendance(days or [], after, config["recovery_days"])
    if ticket.is_ready_to_close != ready:
        ticket.is_ready_to_close = ready
        changed = True
    current = {"window": "触发学期内的已确认业务数据", "courses": [fact.description for fact in facts],
        "can_close": "是" if ready else "否", "count": len(facts)}
    if ticket.evidence != current:
        ticket.evidence = current
        changed = True
    if changed:
        ticket.review_invalidated_at = utc_now()
        if ticket.status_code == REVIEWING:
            ticket.status_code = FOLLOWING
        ticket.summary = "风险条件已消除，请完成复查后结案。" if ready else (
            "；".join(fact.description for fact in facts) or "等待足够的正常考勤记录证明恢复。")
        if facts:
            ticket.last_hit_at = utc_now()
        repo.touch(ticket, None)
        await repo.save(session, ticket)
    return facts


async def refresh_one(session, ticket):
    if ticket.status_code == CLOSED:
        return
    term = await source.term_by_id(session, ticket.term_id, ticket.org_id) if ticket.term_id else None
    if term is None:
        current = await source.terms(session, ticket.org_id)
        # 旧单只绑定首次触发日所在学期，不能拿新学期数据自动解除旧问题。
        term = next((item for item in current if item.start_date <= ticket.trigger_date <= item.end_date), None)
        if term:
            ticket.term_id = term.id
            ticket.rule_snapshot = ticket.rule_snapshot or repo.settings(None, ticket.rule_code)
    if term is None:
        if ticket.is_ready_to_close:
            ticket.is_ready_to_close = False
            ticket.review_invalidated_at = utc_now()
            if ticket.status_code == REVIEWING:
                ticket.status_code = FOLLOWING
            repo.touch(ticket, None)
        return
    await sync_ticket(session, ticket, term)


async def scan_student(session, student, class_id, term, rules):
    tickets = await repo.student_tickets(session, student.id, term.org_id)
    for ticket in tickets:
        if ticket.status_code in ACTIVE_STATUSES:
            await refresh_one(session, ticket)
    for rule in RULES:
        setting = rules.get(rule.code)
        if setting is not None and not setting.is_enabled:
            continue
        if any(ticket.rule_code == rule.code and ticket.status_code in ACTIVE_STATUSES for ticket in tickets):
            continue
        config = repo.settings(setting, rule.code)
        context = SimpleNamespace(rule_code=rule.code, student_id=student.id, class_id=class_id, org_id=term.org_id)
        historical_bases = []
        for previous in tickets:
            if previous.rule_code == rule.code:
                historical_bases.extend(await repo.bases(session, previous))
        facts, days = await source.facts(session, context, term, config["threshold_value"], historical_bases)
        # 已结案/作废的同一批来源不反复派单；新的来源才开启下一轮。
        old_keys = {basis.basis_key for basis in historical_bases}
        legacy_closed_at = max((ticket.closed_at for ticket in tickets if ticket.rule_code == rule.code
            and ticket.status_code == CLOSED and ticket.closed_at and not historical_bases), default=None)
        if not any(fact.key not in old_keys and (legacy_closed_at is None or fact.changed_at is not None and fact.changed_at > legacy_closed_at) for fact in facts):
            continue
        ticket = Ticket(org_id=term.org_id, ticket_no=f"WR-{local_now():%Y%m%d}-{str(uuid7())[-12:]}",
            student_id=student.id, class_id=class_id, term_id=term.id, rule_code=rule.code,
            category=rule.category, level=rule.level, status_code=OPEN, trigger_date=local_now().date(),
            summary="规则命中，待核实", evidence={}, owner_name="待分派", rule_snapshot=config,
            due_at=utc_now() + timedelta(hours=config["response_hours"]))
        owner = await repo.default_assignee(session, ticket, facts)
        if owner:
            ticket.assignee_user_id, ticket.owner_name = owner.id, owner.display_name or "责任教师"
        await repo.save(session, ticket)
        await sync_ticket(session, ticket, term, facts, days)
        repo.log(session, ticket, None, "规则命中生成预警；" + ("已分派责任人" if owner else "待管理人员分派"))


def notification_event_key(ticket, kind, due):
    """保留已使用的短键；超长键对完整内容取摘要，满足通知中心 128 字符契约。"""
    key = f"student_warning:{ticket.id}:{ticket.assignee_user_id}:{kind}:{due}"
    return key if len(key) <= 128 else f"student_warning:{sha256(key.encode('utf-8')).hexdigest()}"


async def send_notifications(session):
    for ticket in await repo.pending_notifications(session):
        plan, measures, _ = await repo.plan_data(session, ticket)
        due = repo.deadline(ticket, plan)
        overdue = due is not None and due < utc_now() and ticket.reminded_at is None
        upcoming = ticket.status_code != REVIEWING and plan is not None and due is not None and utc_now() <= due <= utc_now() + timedelta(days=1) and ticket.review_reminded_at is None
        if not ticket.is_notification_pending and not overdue and not upcoming:
            continue
        kind = "assigned" if ticket.is_notification_pending else ("overdue" if overdue else "upcoming")
        scene = "student_warning.task" if ticket.assignee_user_id else "student_warning.unassigned"
        result = await notify(session, scene_key=scene, org_id=ticket.org_id,
            recipients=[ticket.assignee_user_id] if ticket.assignee_user_id else [],
            business_type_code="edu_warn_ticket", business_id=ticket.id, source_module_code="student_affairs",
            event_key=notification_event_key(ticket, kind, due),
            redirect_url=f"/pages/student-warning/index?ticket_id={ticket.id}",
            payload={"title": {"overdue": "预警帮扶已超期", "upcoming": "帮扶计划即将复查", "assigned": "预警帮扶待处理"}[kind],
                "content": "请查看预警依据，完成核实、帮扶计划及复查。" if ticket.assignee_user_id else "有预警尚未分派，请指定具备处理权限的责任人。"})
        if result.created or result.skipped_reason == "duplicate_event":
            ticket.is_notification_pending = False
            if kind == "overdue":
                ticket.reminded_at = utc_now()
            if kind == "upcoming":
                ticket.review_reminded_at = utc_now()
            await repo.save(session, ticket)


async def reconcile_student_warnings():
    """框架按已启用 EDU 的租户隔离运行；分批提交，不读取真实库做普通开发检查。"""
    async with get_session_context() as session:
        terms = await source.terms(session)
    counts = {}
    for term in terms:
        counts[term.org_id] = counts.get(term.org_id, 0) + 1
    for term in terms:
        if counts[term.org_id] != 1:
            logger.error("组织 %s 存在多个当前学期，跳过预警生成，请先修正学期设置", term.org_id)
            continue
        after_id = None
        while True:
            async with get_session_context() as session:
                students = await source.students(session, term, after_id)
                if not students:
                    break
                rules = {row.rule_code: row for row in await repo.rule_rows(session, term.org_id)}
                for student, class_id in students:
                    await scan_student(session, student, class_id, term, rules)
                after_id = students[-1][0].id
                await session.commit()
    async with get_session_context() as session:
        # 转班、离校或无当前学期时也保留已有任务和督办，不自动结案。
        await send_notifications(session)
        await session.commit()


async def apply_resolutions(session, ticket, items):
    if not items:
        return
    if ticket.rule_code != "failing_score" or ticket.term_id is None:
        raise AppException("只有关联学期的成绩预警可关联补考或重测")
    bases = {basis.id: basis for basis in await repo.bases(session, ticket)}
    score_ids = {basis.score_id for basis in bases.values() if basis.score_id} | {item.score_id for item in items}
    rows = {row[0].id: row for row in await source.score_rows(session, ticket.student_id, ticket.org_id, score_ids=score_ids)}
    threshold = (ticket.rule_snapshot or repo.settings(None, ticket.rule_code))["threshold_value"]
    for item in items:
        basis, replacement = bases.get(item.basis_id), rows.get(item.score_id)
        original = rows.get(basis.score_id) if basis else None
        if original is None or replacement is None or not source.valid_resolution(original, replacement, threshold):
            raise AppException("复查成绩须为该学生同一课程、晚于原考核的已发布及格成绩，允许跨学期")
        basis.resolution_score_id = item.score_id
        repo.touch(basis, ticket.assignee_user_id)
        await repo.save(session, basis)


async def record_review(session, ticket, user, item, plan, measures):
    if plan is None or not measures or not ticket.verified_note:
        raise AppException("请先完成问题核实和帮扶计划")
    await apply_resolutions(session, ticket, item.resolutions)
    await refresh_one(session, ticket)
    # 达到帮扶目标且风险消除即可结束帮扶，不强制补做尚未执行的计划措施。
    passed = item.is_goal_met and ticket.is_ready_to_close
    ticket.status_code = REVIEWING if passed else FOLLOWING
    repo.touch(ticket, user.user_id)
    await repo.save(session, ticket)
    # 复查时间晚于本轮依据、计划和措施变更；结案可在同一事务中使用这条新复查。
    review = Review(org_id=ticket.org_id, ticket_id=ticket.id,
        is_goal_met=item.is_goal_met, is_source_resolved=ticket.is_ready_to_close,
        note=item.note.strip(), created_by=user.user_id)
    await repo.save(session, review)
    if passed and ticket.level == "高" and item.action == "review":
        await notify(session, scene_key="student_warning.review", org_id=ticket.org_id,
            business_type_code="edu_warn_ticket", business_id=ticket.id, source_module_code="student_affairs",
            event_key=f"warning_review:{review.id}",
            redirect_url=f"/pages/student-warning/index?ticket_id={ticket.id}",
            payload={"title": "高等级预警待复核结案", "content": "主责任人已完成复查，请在授权范围内核对并办理结案。"})
    return review


async def apply_action(session, ticket, user, item):
    if ticket.status_code == CLOSED:
        raise AppException("预警已关闭", status_code=409)
    note = item.note.strip()
    invalidates_review = False
    if item.action != "rejudge" and not note:
        raise AppException("请填写本次处理说明")
    if item.action == "rejudge":
        await refresh_one(session, ticket)
        return
    if item.action == "assign":
        if item.assignee_user_id is None:
            raise AppException("请选择负责人")
        previous_owner = ticket.owner_name or "待分派"
        owner = await repo.assignable(session, item.assignee_user_id, ticket.org_id)
        ticket.assignee_user_id, ticket.owner_name = owner.id, owner.display_name or "责任教师"
        note = f"{previous_owner} → {ticket.owner_name}；原因：{note}"
        ticket.is_notification_pending, ticket.reminded_at = True, None
        if ticket.due_at is None:
            ticket.due_at = utc_now() + timedelta(hours=24)
    elif item.action == "invalidate":
        ticket.status_code, ticket.conclusion_code = CLOSED, "invalid"
        ticket.close_note, ticket.closed_at, ticket.closed_by = note, utc_now(), user.user_id
    else:
        plan, measures, reviews = await repo.plan_data(session, ticket)
        if item.action == "complete_measure":
            measure = next((measure for measure in measures if measure.id == item.measure_id), None)
            if measure is None:
                raise AppException("措施不存在", status_code=404)
            if user.user_id not in {ticket.assignee_user_id, measure.executor_user_id}:
                raise AppException("只有主责任人或本措施执行人可以登记执行结果", status_code=403)
            measure.completed_at, measure.result_note = utc_now(), note
            invalidates_review = True
            repo.touch(measure, user.user_id)
            await repo.save(session, measure)
        else:
            supervisor_closing = item.action == "close" and ticket.level == "高" and repo.has_permission(user, repo.REVIEW)
            if item.action != "exception_close" and not supervisor_closing and ticket.assignee_user_id != user.user_id:
                raise AppException("请由当前主责任人处理；接手请先转派", status_code=403)
            if item.action == "verify":
                invalidates_review = ticket.verified_note != note
                ticket.verified_note = note
                if ticket.status_code == OPEN:
                    ticket.status_code = FOLLOWING
            elif item.action == "follow":
                if not ticket.verified_note:
                    raise AppException("请先核实预警")
            elif item.action == "review":
                await record_review(session, ticket, user, item, plan, measures)
            elif item.action in {"close", "exception_close"}:
                if item.action == "close" and ticket.level == "高":
                    repo.require(user, repo.REVIEW)
                    await repo.get_ticket(session, ticket.id, user, repo.REVIEW)
                if item.action == "close" and item.review_before_close:
                    # 一次提交成绩、复查、结案；失败随整个业务事务回滚，不留下半次操作。
                    repo.require(user, repo.HANDLE)
                    await repo.get_ticket(session, ticket.id, user, repo.HANDLE)
                    if ticket.assignee_user_id != user.user_id:
                        raise AppException("请由当前主责任人提交成绩并复查；复核人可对已通过的复查结案", status_code=403)
                    review = await record_review(session, ticket, user, item, plan, measures)
                    reviews = [*reviews, review]
                else:
                    await refresh_one(session, ticket)
                validate_closure(ticket, plan, measures, reviews, exceptional=item.action == "exception_close")
                ticket.status_code, ticket.conclusion_code = CLOSED, "exception" if item.action == "exception_close" else "resolved"
                ticket.close_note, ticket.closed_at, ticket.closed_by = note, utc_now(), user.user_id
    if item.action != "review":
        if ticket.status_code != CLOSED and invalidates_review:
            ticket.review_invalidated_at = utc_now()
            if ticket.status_code == REVIEWING:
                ticket.status_code = FOLLOWING
        repo.touch(ticket, user.user_id)
        await repo.save(session, ticket)
    action_label = "复查并达标结案" if item.action == "close" and item.review_before_close else {"assign": "分派/转派", "verify": "核实问题", "follow": "记录跟进", "review": "阶段复查", "close": "达标结案", "exception_close": "主管特殊结案", "invalidate": "误报作废", "complete_measure": "登记措施执行"}.get(item.action, item.action)
    if item.action == "close":
        unfinished = sum(measure.completed_at is None for measure in measures)
        if unfinished:
            action_label += f"（保留 {unfinished} 项未完成措施，未登记为已完成）"
    log = repo.log(session, ticket, user.user_id, f"{action_label}：{note}", item.kind_code if item.action == "follow" else "system", user.display_name or "当前用户")
    await session.flush()
    if item.notify_parent:
        if item.action != "follow" or not item.parent_message.strip():
            raise AppException("通知家长时请单独填写已确认可公开的沟通内容，并使用保存跟进")
        from .family_notice import notify_warning_parent
        student, cls = await repo.names(session, ticket)
        await notify_warning_parent(session, ticket, student, cls, log.id, item.parent_message, user.user_id)


class WarningService:
    async def options(self, user):
        async with get_session_context() as session:
            return await repo.options(session, user)

    async def list(self, user, params):
        async with get_session_context() as session:
            return await repo.list_warnings(session, user, params)

    async def detail(self, ticket_id, user):
        async with get_session_context() as session:
            ticket = await repo.get_ticket(session, ticket_id, user)
            data = await repo.detail(session, ticket, user)
            if ticket.rule_code == "failing_score" and ticket.term_id:
                bases = await repo.bases(session, ticket)
                rows = await source.score_rows(session, ticket.student_id, ticket.org_id, ticket.term_id)
                originals = {row[0].id: row for row in rows}
                course_ids = {originals[basis.score_id][3].id for basis in bases if basis.score_id in originals}
                candidates = await source.score_rows(session, ticket.student_id, ticket.org_id,
                    course_ids=course_ids) if course_ids else []
                threshold = (ticket.rule_snapshot or repo.settings(None, ticket.rule_code))["threshold_value"]
                by_basis = {}
                for basis in bases:
                    original = originals.get(basis.score_id)
                    by_basis[str(basis.id)] = [{"value": str(score.id),
                        "label": f"{course.course_name} · {exam.exam_name} · {exam.end_date or exam.start_date or '日期未设置'} · {score.score_value}/{sheet.full_score}"}
                        for score, sheet, exam, course in candidates if original is not None
                        and source.valid_resolution(original, (score, sheet, exam, course), threshold)]
                for basis in data["bases"]:
                    basis["score_options"] = by_basis.get(basis["id"], [])
                # 兼容旧客户端的汇总字段；当前两端使用每条依据自身的候选。
                data["score_options"] = list({option["value"]: option for options in by_basis.values() for option in options}.values())
            return data

    async def act(self, item, user):
        permission = {"assign": repo.ASSIGN, "exception_close": repo.REVIEW, "invalidate": repo.REVIEW}.get(item.action, repo.HANDLE)
        async with get_session_context() as session:
            if item.action == "close":
                ticket = await repo.ticket_by_no(session, item.name, user, repo.LIST)
                permission = repo.REVIEW if ticket.level == "高" else repo.HANDLE
                await repo.get_ticket(session, ticket.id, user, permission)
            else:
                ticket = await repo.ticket_by_no(session, item.name, user, permission)
            await apply_action(session, ticket, user, item)
            data = await repo.detail(session, ticket, user)
            await session.commit()
            return data

    async def save_plan(self, ticket_id, item, user):
        async with get_session_context() as session:
            ticket = await repo.get_ticket(session, ticket_id, user, repo.HANDLE, lock=True)
            if ticket.status_code == CLOSED or ticket.assignee_user_id != user.user_id:
                raise AppException("只有未关闭预警的主责任人可以维护计划", status_code=403)
            if not ticket.verified_note:
                raise AppException("请先完成问题核实")
            plan, existing, _ = await repo.plan_data(session, ticket)
            if not existing and not item.measures:
                raise AppException("计划至少需要一条帮扶措施")
            for measure in item.measures:
                await repo.assignable(session, measure.executor_user_id, ticket.org_id)
            if any(measure.due_date > item.review_date for measure in existing if measure.completed_at is None):
                raise AppException("复查日期不能早于未完成措施的截止日期")
            if plan is None:
                plan = Plan(org_id=ticket.org_id, ticket_id=ticket.id, goal=item.goal, criteria=item.criteria,
                    start_date=item.start_date, review_date=item.review_date, created_by=user.user_id)
            else:
                if not item.measures and all(getattr(plan, key) == getattr(item, key)
                        for key in ("goal", "criteria", "start_date", "review_date")):
                    # 原样保存不写审计时间，也不让已通过的复查失效。
                    return await repo.detail(session, ticket, user)
                plan.goal, plan.criteria = item.goal, item.criteria
                plan.start_date, plan.review_date = item.start_date, item.review_date
            repo.touch(plan, user.user_id)
            await repo.save(session, plan)
            for measure in item.measures:
                await repo.save(session, Measure(org_id=ticket.org_id, plan_id=plan.id, **measure.model_dump(), created_by=user.user_id, updated_by=user.user_id))
            ticket.status_code, ticket.reminded_at = FOLLOWING, None
            ticket.review_reminded_at = None
            ticket.review_invalidated_at = utc_now()
            repo.touch(ticket, user.user_id)
            await repo.save(session, ticket)
            repo.log(session, ticket, user.user_id, f"保存计划：目标 {item.goal}；达标条件 {item.criteria}；复查 {item.review_date}；新增措施 {len(item.measures)} 项", display_name=user.display_name or "当前用户")
            data = await repo.detail(session, ticket, user)
            await session.commit()
            return data

    async def rules(self, user):
        repo.require(user, repo.LIST)
        async with get_session_context() as session:
            rows = await repo.rule_rows(session, user.org_id)
            found = {row.rule_code: row for row in rows}
            return {"list": [{"name": rule.code, "org_id": str(user.org_id) if user.org_id else None,
                "category": rule.category, "title": rule.title, "level": rule.level,
                "description": rule_description(rule.code, repo.settings(found.get(rule.code), rule.code)), "enabled": found[rule.code].is_enabled if rule.code in found else True,
                **repo.settings(found.get(rule.code), rule.code)} for rule in RULES],
                "can_manage": repo.has_permission(user, repo.RULE)}

    async def save_rule(self, item, user):
        repo.require(user, repo.RULE)
        org_id = item.org_id or user.org_id
        if org_id is None:
            raise AppException("请选择所属组织")
        # 规则按组织维护；通过现有数据范围校验，不能客户端指定任意 org_id。
        async with get_session_context() as session:
            from app.auth.scope_filters import ensure_org_access
            ensure_org_access(user, org_id, repo.RULE)
            row = next((row for row in await repo.rule_rows(session, org_id) if row.rule_code == item.name), None)
            if row is None:
                row = EduWarnRule(org_id=org_id, rule_code=item.name, created_by=user.user_id)
            row.is_enabled, row.threshold_value = item.enabled, item.threshold_value
            row.recovery_days, row.response_hours, row.review_days = item.recovery_days, item.response_hours, item.review_days
            repo.touch(row, user.user_id)
            await repo.save(session, row)
            await session.commit()
        return await self.rules(user)


warning_service = WarningService()
