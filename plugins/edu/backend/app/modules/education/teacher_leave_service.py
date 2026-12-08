"""教师请假（需求 4 / B-4）业务服务。

流程
----
```
教师发起 ──► submitted ──► 教务科审批 ──┬─► approved（同事务逐节生成调代课单）
                │                       └─► rejected
                └──► withdrawn（教师撤回）
                                     draft（草稿，服务层内部状态）
```

闭环：审批通过 ⇒ 为每节受影响课次生成 ``edu_sched_change``
（代课 → ``substitute``；无候选 ⇒ 改自习 ``self_study``）⇒ 通知代课教师与教务科。
这是需求「请假后系统联动排课数据」的落点；改代课单本身由调课模块的状态机负责，
本模块通过调课公开服务生成**已通过**安排并回指``leave_item_id``，
同一审批事务复验执行日课表、冲突、资源及审批留痕，不再二次审批。
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.db.list_sorting import sort_list_records
from app.framework.datetime_local import local_now, to_local_datetime
from app.framework.db.session import get_session_context

from . import teacher_leave_repository as repo
from .evaluation_support import notify, parse_uuid
from .notification_content import notice_time
from .substitute_recommender import (
    build_recommendation_payload,
    rank_candidates,
)
from .teacher_leave_models import EduTeacherLeave, EduTeacherLeaveItem
from .teacher_leave_schemas import (
    TeacherLeaveCreate,
    TeacherLeaveItemsWrite,
    TeacherLeaveQuery,
    TeacherLeaveReview,
)
from .timetable_repository import timetable_repository
from .timetable_service import resolve_school_org

PERM_VIEW = "education:teacher-leave:view"
PERM_APPLY = "education:teacher-leave:apply"
PERM_APPROVE = "education:teacher-leave:approve"

STATUS_LABELS = {
    "draft": "草稿",
    "submitted": "待审批",
    "approved": "已批准",
    "rejected": "已驳回",
    "withdrawn": "已撤回",
}
ARRANGE_LABELS = {
    "pending": "听从安排",
    "substitute": "已指定代课",
    "self_study": "改自习",
    "cancel": "取消本节",
}
LEAVE_TYPE_LABELS = {
    "sick": "病假", "personal": "事假", "annual": "年假", "marriage": "婚假",
    "bereavement": "丧假", "maternity": "产假", "official": "公假/出差", "other": "其他",
}
# 这些类型在工资核算时不扣薪（年假/婚假/丧假/产假/公假），仅病假事假按规则扣
PAID_LEAVE_TYPES = {"annual", "marriage", "bereavement", "maternity", "official"}

EDITABLE_STATUSES = {"draft", "returned"}
RESUBMIT_STATUSES = {"withdrawn", "rejected"}
LEAVE_NO_PREFIX = "QJ"


def _num(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


class TeacherLeaveService:
    # ───────────────纯函数（便于测试） ───────────────

    @staticmethod
    def working_days(from_at: datetime, to_at: datetime) -> Decimal:
        """请假天数：按工作日计（周一至周五），跨整周才可能 > 5。

        学校口径：周末不上课也不扣薪，所以「周五下午到周一上午」只算 2 天。
        """
        start, end = to_local_datetime(from_at).date(), to_local_datetime(to_at).date()
        if end < start:
            return Decimal("0")
        total = 0
        current = start
        while current <= end:
            if current.isoweekday() < 6:
                total += 1
            current = current + timedelta(days=1)
        return Decimal(total)

    @staticmethod
    def _leave_no() -> str:
        return f"{LEAVE_NO_PREFIX}{local_now():%Y%m%d}{uuid4().hex[:4].upper()}"

    # ─────────────── 教师侧 ───────────────

    async def _current_teacher(self, session, user):
        """当前登录人对应的教师档案。

        口径：教师认人靠 ``md_person.user_id → sys_user.id``（**不按角色编号**），
        复用本人课次读取所用的账号/人员/教师关联，仅查询当前账号。
        """
        from .homework_repository import homework_repository
        current=await homework_repository.current_teacher(session,user)
        return current[0] if current else None

    async def create(self, payload: TeacherLeaveCreate, user, *, submit: bool = True, leave_id: str | None = None) -> dict[str, Any]:
        """发起请假。课次默认按已发布课表自动展开。"""
        start_at, end_at = to_local_datetime(payload.from_at), to_local_datetime(payload.to_at)
        if start_at.date()<local_now().date():
            raise AppException('不能针对过去日期新增请假，请从今天或之后的日期发起申请',409)
        # 组织取「本人主组织 / 第一个有当前学期的可访问组织」——教师可能挂在校区上，
        # 而课表与开课计划挂在学校侧，两边要对齐（与排课、调课同一口径）。
        org_id = await resolve_school_org(user, PERM_APPLY)
        async with get_session_context() as session:
            previous = None
            if leave_id:
                previous = await self._load_editable(session, leave_id, user, perm=PERM_APPLY, allow_approve=False)
                if previous.status_code not in RESUBMIT_STATUSES:
                    raise AppException("只有已撤回或已驳回的请假单可以修订后重新提交", 409)
            await timetable_repository.lock_terms_for_dates(session,org_id,start_at.date(),end_at.date())
            teacher = await self._current_teacher(session, user)
            if teacher is None:
                raise AppException("当前账号没有对应的教师档案，无法发起请假")
            if teacher.org_id != org_id or (previous and previous.org_id != org_id):
                raise AppException("教师或请假单不属于当前学校", 403)

            overlapping = await repo.overlaps(session, teacher.id, start_at, end_at)
            if overlapping:
                raise AppException(
                    f"该时段已有请假单 {overlapping[0].leave_no}（{STATUS_LABELS.get(overlapping[0].status_code)}），"
                    "不能重复申请",
                    409,
                )

            values = dict(
                leave_type_code=payload.leave_type_code,
                from_at=start_at,
                to_at=end_at,
                leave_days=self.working_days(start_at, end_at),
                reason=payload.reason,
                attachment_file_id=previous.attachment_file_id if previous else payload.attachment_file_id,
                status_code="submitted" if submit else "draft",
                submitted_at=local_now() if submit else None,
                updated_by=user.user_id,
            )
            if previous:
                leave = await repo.update_leave(session, previous, {
                    **values, "reviewed_at": None, "reviewed_by": None, "review_note": None,
                })
                await repo.clear_items(session, leave.id)
            else:
                leave = await repo.create_leave(session, EduTeacherLeave(
                    org_id=org_id, leave_no=self._leave_no(), teacher_id=teacher.id,
                    created_by=user.user_id, **values,
                ))

            items = payload.items
            cache=self._calendar_cache(start_at,end_at)
            if items is None:
                items = await self._auto_items(session, org_id, teacher.id, start_at, end_at, user,calendar_cache=cache)
            if len({(i.schedule_entry_id,i.occurrence_date) for i in items})!=len(items):
                raise AppException('同一天存在重复课次，请先核对实际安排后重新提交',409)
            for item in items:
                lesson=await self._validate_item_version(session,org_id,teacher.id,item,start_at,end_at,user,calendar_cache=cache)
                # 兜底：请假人不能给自己代课
                if (
                    item.arrange_code == "substitute"
                    and item.substitute_teacher_id is not None
                    and str(item.substitute_teacher_id) == str(teacher.id)
                ):
                    raise AppException("不能安排请假人本人代课自己的课")
                await repo.add_item(session, EduTeacherLeaveItem(
                    org_id=org_id, leave_id=leave.id,
                    schedule_entry_id=item.schedule_entry_id,
                    occurrence_date=item.occurrence_date,
                    occurrence_date_source=item.occurrence_date_source,
                    period_count=lesson['consecutive_periods'],
                    arrange_code=item.arrange_code,
                    substitute_teacher_id=item.substitute_teacher_id,
                    is_required=item.is_required,
                    remark=item.remark,
                    created_by=user.user_id, updated_by=user.user_id,
                ))
            if submit:
                await self._notify_submitted(session, leave)
            await session.commit()
            return await self.detail(str(leave.id), user)

    @staticmethod
    def _calendar_cache(start,end):
        first,last=to_local_datetime(start).date(),to_local_datetime(end).date()
        return {'date_from':first,'date_to':min(last,first+timedelta(days=120)),'range_to':last}

    async def _validate_item_version(self,session,org_id,teacher_id,item,start,end,user,*,calendar_cache=None):
        first=to_local_datetime(start).date() if isinstance(start,datetime) else start
        last=to_local_datetime(end).date() if isinstance(end,datetime) else end
        if not first<=item.occurrence_date<=last:
            raise AppException('请假课次日期不在本次请假区间内',422)
        ctx=await repo.entry_context(session,item.schedule_entry_id)
        if ctx is None or ctx['entry'].org_id!=org_id or ctx['offering'].org_id!=org_id:
            raise AppException('请假课次不属于当前学校',403)
        plan=await timetable_repository.current_published_plan(session,org_id,ctx['offering'].term_id,on_date=item.occurrence_date)
        if plan is None or plan.id!=ctx['entry'].plan_id:
            raise AppException(f'{item.occurrence_date}已使用其他课表，请按该日期重新选择请假课次',409)
        from .schedule_action_calendar_service import read_action_day,teaching_lessons
        context=await timetable_repository.load_context(session,org_id,ctx['offering'].term_id,item.occurrence_date)
        permission=PERM_APPROVE if PERM_APPROVE in user.permissions else PERM_APPLY
        payload=await read_action_day(session,user=user,org_id=org_id,day=item.occurrence_date,
            permission=permission,context=context,class_ids={ctx['offering'].class_id},calendar_cache=calendar_cache)
        matches=[r for r in teaching_lessons(payload) if r['id']==str(item.schedule_entry_id)
            and str(teacher_id) in {r.get('lead_teacher_id'),r.get('assistant_teacher_id')}]
        if len(matches)>1:raise AppException('同一天该课程存在多个实际课次，请先核对具体安排，不能按单一课次提交',409)
        lesson=matches[0] if matches else None
        if lesson is None:raise AppException('所选日期已停课、调整或不再由该教师授课，请刷新请假课次',409)
        if isinstance(start,datetime) and isinstance(end,datetime):
            from .schedule_action_calendar_service import lesson_interval
            begin,finish=lesson_interval(lesson,item.occurrence_date)
            if begin>=to_local_datetime(end) or finish<=to_local_datetime(start):
                raise AppException('该课次不在本次请假的具体时间段内',409)
        return lesson

    async def _auto_items(self, session, org_id: UUID, teacher_id: UUID, start_at, end_at, user,*,calendar_cache=None) -> list:
        """按执行日期正式日历取本人实际授课，包含版本、停调课和代课。"""
        from .schedule_action_calendar_service import read_action_day,teaching_lessons,lesson_interval
        from .teacher_leave_schemas import TeacherLeaveItemWrite
        rows=[]
        if calendar_cache is None:calendar_cache=self._calendar_cache(start_at,end_at)
        day=start_at.date()
        while day<=end_at.date():
            term=await timetable_repository.term_on_date(session,org_id,day)
            plan=await timetable_repository.current_published_plan(session,org_id,term.id,on_date=day) if term else None
            if plan is None:
                raise AppException(f'{day}没有正式课表，无法确定请假课次，请先检查该日期的课表')
            context=await timetable_repository.load_context(session,org_id,term.id,day)
            if context is None:raise AppException('课表上下文不存在')
            payload=await read_action_day(session,user=user,org_id=org_id,day=day,permission=PERM_APPLY,context=context,calendar_cache=calendar_cache)
            for lesson in teaching_lessons(payload):
                if str(teacher_id) not in {lesson.get('lead_teacher_id'),lesson.get('assistant_teacher_id')}:continue
                begin,finish=lesson_interval(lesson,day)
                if begin>=end_at or finish<=start_at:continue
                rows.append(TeacherLeaveItemWrite(schedule_entry_id=UUID(lesson['id']),occurrence_date=day,arrange_code='pending'))
            day+=timedelta(days=1)
        return rows

    async def arrange_items(self, leave_id: str, payload: TeacherLeaveItemsWrite, user) -> dict[str, Any]:
        """安排受影响课次的代课 / 改自习（教师自助或教务科代办）。"""
        async with get_session_context() as session:
            leave = await self._load_editable(session, leave_id, user, perm=PERM_APPLY, allow_approve=True)
            if leave.status_code not in {'submitted','draft','returned'}:
                raise AppException('已审批的请假安排不能修改，请保留原记录',409)
            await timetable_repository.lock_terms_for_dates(session,leave.org_id,to_local_datetime(leave.from_at).date(),to_local_datetime(leave.to_at).date())
            existing = {(row.schedule_entry_id,row.occurrence_date): row for row in await repo.items(session, leave.id)}
            cache=self._calendar_cache(leave.from_at,leave.to_at)
            by_key = set(existing)
            for item in payload.items:
                key = (item.schedule_entry_id, item.occurrence_date)
                if key not in by_key:
                    raise AppException("提交的课次不属于该请假单")
                row = existing[key]
                await self._validate_item_version(session,leave.org_id,leave.teacher_id,row,
                    leave.from_at,leave.to_at,user,calendar_cache=cache)
                # 兜底：请假人不能给自己代课（前端下拉已过滤，这里防直调接口绕过）
                if (
                    item.arrange_code == "substitute"
                    and item.substitute_teacher_id is not None
                    and str(item.substitute_teacher_id) == str(leave.teacher_id)
                ):
                    raise AppException("不能安排请假人本人代课自己的课")
                await repo.update_item(session, row, {
                    "arrange_code": item.arrange_code,
                    "substitute_teacher_id": item.substitute_teacher_id,
                    "is_required": item.is_required,
                    "remark": item.remark,
                    "updated_by": user.user_id,
                })
            await repo.update_leave(session, leave, {"updated_by": user.user_id})
            await session.commit()
        return await self.detail(leave_id, user)

    async def withdraw(self, leave_id: str, user) -> dict[str, Any]:
        """教师撤回（仅待审批可撤）。"""
        async with get_session_context() as session:
            leave = await self._load_editable(session, leave_id, user, perm=PERM_APPLY, allow_approve=False)
            if leave.status_code != "submitted":
                raise AppException("只有待审批的请假单可以撤回")
            leave = await repo.update_leave(session, leave, {
                "status_code": "withdrawn", "updated_by": user.user_id,
            })
            await session.commit()
        return await self.detail(leave_id, user)

    # ─────────────── 教务科侧 ───────────────

    async def review(self, leave_id: str, payload: TeacherLeaveReview, user) -> dict[str, Any]:
        """教务科单级审批。通过时同事务逐节生成调代课单。"""
        async with get_session_context() as session:
            leave = await repo.leave(session, parse_uuid(leave_id, "请假单ID"), for_update=True,user=user,permission=PERM_APPROVE)
            if leave is None:
                raise AppException("请假单不存在", 404)
            if leave.status_code != "submitted":
                raise AppException("只有待审批的请假单可以审批")
            now = local_now()
            if payload.approved:
                await timetable_repository.lock_terms_for_dates(session,leave.org_id,to_local_datetime(leave.from_at).date(),to_local_datetime(leave.to_at).date())
                generated = await self._generate_changes(session, leave, user)
                leave = await repo.update_leave(session, leave, {
                    "status_code": "approved",
                    "reviewed_at": now,
                    "reviewed_by": user.user_id,
                    "review_note": payload.review_note,
                    "updated_by": user.user_id,
                })
                await self._notify_approved(session, leave, generated)
            else:
                leave = await repo.update_leave(session, leave, {
                    "status_code": "rejected",
                    "reviewed_at": now,
                    "reviewed_by": user.user_id,
                    "review_note": payload.review_note,
                    "updated_by": user.user_id,
                })
                await self._notify_rejected(session, leave)
            await session.commit()
        return await self.detail(leave_id, user)

    async def _generate_changes(self, session, leave: EduTeacherLeave, user) -> list[dict[str, Any]]:
        from .schedule_notice_service import batch_schedule_updates
        async with batch_schedule_updates(session, org_id=leave.org_id, business_type='teacher_leave',
            business_id=leave.id, event_key=f'leave:{leave.id}:approved', actor_id=user.user_id,
            observer_scene_key='education.schedule_change',
            title='教师请假已批准，相关课次安排已更新'):
            return await self._generate_change_items(session, leave, user)

    async def _generate_change_items(self, session, leave: EduTeacherLeave, user) -> list[dict[str, Any]]:
        """为每个受影响课次生成调代课单。

        - 已指定代课教师：生成已通过的代课安排；
        - 明确改自习：生成已通过的自习安排；
        - 听从安排：审批前必须由教务明确处理，不自动选人或改自习。
        """
        rows = await repo.items(session, leave.id)
        generated: list[dict[str, Any]] = []
        missing: list[str] = []
        cache=self._calendar_cache(leave.from_at,leave.to_at)

        for row in rows:
            if row.arrange_code in ("cancel",):
                await repo.update_item(session, row, {"updated_by": user.user_id})
                continue
            if row.arrange_code == "self_study":
                change = await self._make_change(session, leave, row, "self_study", None, user,calendar_cache=cache)
                generated.append(change)
                continue
            if row.arrange_code == "substitute" and row.substitute_teacher_id:
                change = await self._make_change(
                    session, leave, row, "substitute", row.substitute_teacher_id, user,calendar_cache=cache
                )
                generated.append(change)
                continue
            # “听从安排”必须由审批人明确处理，不自动选人或默认为自习。
            missing.append(f"{row.occurrence_date:%m-%d}")

        if missing:
            raise AppException(
                f"以下课次尚未安排，请选择代课教师或明确改自习后再审批："
                f"{'、'.join(missing[:8])}{'…' if len(missing) > 8 else ''}"
            )
        return generated

    async def _make_change(self, session, leave, row, change_type: str, counterpart_id, user,*,calendar_cache=None) -> dict[str, Any]:
        """在请假审批事务内生成已通过安排，无需再审批一次。"""
        await self._validate_item_version(session,leave.org_id,leave.teacher_id,row,
            leave.from_at,leave.to_at,user,calendar_cache=calendar_cache)
        from .schedule_change_service import schedule_change_service
        change = await schedule_change_service.create_approved_from_leave(session,dict(
            org_id=leave.org_id,
            # UUIDv7高位是时间，相近创建的课次不能截取前8位作为唯一编号。
            change_no=f"QJTK-{row.id.hex}",
            change_type_code=change_type,
            original_entry_id=row.schedule_entry_id,
            original_date=row.occurrence_date,
            applicant_teacher_id=leave.teacher_id,
            counterpart_teacher_id=counterpart_id,
            reason=f"请假代课：{LEAVE_TYPE_LABELS.get(leave.leave_type_code, leave.leave_type_code)}（{leave.leave_no}）",
            submitted_at=local_now(),
            leave_item_id=row.id,
            created_by=user.user_id,
            updated_by=user.user_id,
        ), user)
        await repo.update_item(session, row, {
            "arrange_code": "substitute" if change_type == "substitute" else "self_study",
            "schedule_change_id": change.id,
            "updated_by": user.user_id,
        })
        return {"change_id": str(change.id), "change_no": change.change_no, "type": change_type}

    # ─────────────── 代课推荐 ───────────────

    async def recommend_for_item(self, session, leave, row, user,*,calendar_cache=None) -> dict[str, Any]:
        """某一节受影响课次的代课推荐。"""
        await self._validate_item_version(session,leave.org_id,leave.teacher_id,row,
            leave.from_at,leave.to_at,user,calendar_cache=calendar_cache)
        ctx = await repo.entry_context(session, row.schedule_entry_id)
        if ctx is None:
            raise AppException("课表条目不存在")
        offering = ctx["offering"]
        course = ctx["course"]
        entry = ctx["entry"]
        result = await self._recommend(
            session, leave.org_id, entry, offering, course, row.occurrence_date,
            exclude_teacher_id=leave.teacher_id,user=user,calendar_cache=calendar_cache,
        )
        await repo.update_item(session, row, {
            "recommended_teacher_id": UUID(result["candidates"][0]["teacher_id"]) if result["candidates"] else None,
            "updated_by": user.user_id,
        })
        result["entry_label"] = f"{course.course_name} · {row.occurrence_date:%Y-%m-%d}"
        return result

    async def _recommend(self, session, org_id: UUID, entry, offering, course, day: date, *, exclude_teacher_id: UUID, user,calendar_cache=None,permission=None) -> dict[str, Any]:
        term = await timetable_repository.term(session, org_id, offering.term_id)
        if term is None:
            raise AppException("开课计划所属学期不存在")
        context = await timetable_repository.load_context(session, org_id, offering.term_id,day)
        if context is None:
            raise AppException("课表上下文不存在")
        entries = await timetable_repository.list_entries(
            session, org_id, (await timetable_repository.current_published_plan(session, org_id, offering.term_id,on_date=day)).id
        )
        from .schedule_action_calendar_service import read_action_day,teaching_lessons,dated_entry,lesson_interval
        permission=permission or (PERM_APPROVE if PERM_APPROVE in user.permissions else PERM_APPLY)
        actual=await read_action_day(session,user=user,org_id=org_id,day=day,permission=permission,context=context,calendar_cache=calendar_cache)
        raw={str(r.id):r for r in entries}
        entries=[]
        for lesson in teaching_lessons(actual):
            if lesson['id'] not in raw:continue
            row=dated_entry(raw[lesson['id']],lesson);entries.append(row)
        actual_entry=next((r for r in entries if r.id==entry.id),None)
        if actual_entry is None:raise AppException('所选日期已停课或该课程已调整，请刷新请假课次',409)
        entry=actual_entry
        source_lesson=next(r for r in teaching_lessons(actual) if r['id']==str(entry.id))
        begin,finish=lesson_interval(source_lesson,day)

        capability_map = await repo.course_capabilities(session, course.id, org_id=org_id)
        # 已批准的请假教师本人不能被推荐；同时排除他人在同期的请假
        unavailable_ids = set()
        for other in await repo.approved_between(
            session, list(context.teachers), day, day
        ):
            if other.org_id == org_id and to_local_datetime(other.from_at)<finish and to_local_datetime(other.to_at)>begin:
                unavailable_ids.add(other.teacher_id)

        candidates, excluded = rank_candidates(
            entry=entry,
            day=day,
            context=context,
            exclude_teacher_id=exclude_teacher_id,
            course_teacher_ids=set(context.offering_teachers.get(offering.id, {}).values()),
            capability_map=capability_map,
            profiles={},
            require_online=False,
            online_class_count=1,
            entries=entries,
            teacher_assignments=await repo.substitute_assignments(session, org_id, offering.term_id, day),
            unavailable_teacher_ids=unavailable_ids,
        )
        return build_recommendation_payload(candidates, excluded, entry_label=course.course_name)

    async def recommend(self, leave_id: str, schedule_entry_id: str, day: date, user, *, limit: int | None = None) -> dict[str, Any]:
        """推荐接口（教务科在审批页点「推荐代课教师」）。"""
        async with get_session_context() as session:
            permission=PERM_APPROVE if PERM_APPROVE in user.permissions else PERM_APPLY
            leave = await repo.leave(session, parse_uuid(leave_id, "请假单ID"),user=user,permission=permission)
            if leave is None:
                raise AppException("请假单不存在", 404)
            rows = await repo.items(session, leave.id)
            target = next(
                (row for row in rows
                 if str(row.schedule_entry_id) == str(schedule_entry_id)
                 and row.occurrence_date == day),
                None,
            )
            if target is None:
                raise AppException("该课次不属于此请假单")
            result = await self.recommend_for_item(session, leave, target, user)
            await session.commit()
        if limit is not None:
            result["candidates"] = result["candidates"][:limit]
        return result

    # ─────────────── 读取 ───────────────

    async def list_leaves(self, params: TeacherLeaveQuery, user) -> dict[str, Any]:
        from .scope import head_teacher_class_ids  # noqa: F401  - 保持 scope 导入的一致性

        async with get_session_context() as session:
            teacher_ids = None
            rows = await repo.list_leaves(
                session,
                org_id=await resolve_school_org(user,PERM_VIEW),
                user=user,
                created_by_user_id=user.user_id if params.mine else None,
                status_codes=[params.status_code] if params.status_code else None,
                teacher_ids=teacher_ids or ([params.teacher_id] if params.teacher_id else None),
                leave_type_codes=[params.leave_type_code] if params.leave_type_code else None,
                from_date=params.from_date,
                to_date=params.to_date,
                keyword=params.keyword,
            )
            total = len(rows)
            start = (params.page - 1) * params.page_size
            page = sort_list_records(rows, model=EduTeacherLeave)[start : start + params.page_size]
            items = await self._serialize(session, page, with_items=False,user=user)
        return {"items": items, "total": total, "page": params.page, "page_size": params.page_size}

    async def detail(self, leave_id: str, user) -> dict[str, Any]:
        async with get_session_context() as session:
            leave = await repo.leave(session, parse_uuid(leave_id, "请假单ID"),user=user)
            if leave is None:
                raise AppException("请假单不存在", 404)
            self._ensure_visible(leave, user)
            return (await self._serialize(session, [leave], with_items=True,user=user))[0]

    def _ensure_visible(self, leave, user) -> None:
        ensure_org_access(user,leave.org_id,PERM_VIEW)
        if PERM_APPROVE not in user.permissions and leave.created_by!=user.user_id:
            raise AppException("请假单不存在", 404)

    async def _serialize(self, session, leaves: list[EduTeacherLeave], *, with_items: bool,user) -> list[dict[str, Any]]:
        result = []
        counts = await repo.item_counts(session, [leave.id for leave in leaves], user) if not with_items else {}
        # 姓名回显同样不能按「有关联账号」过滤：请假人/代课人大多没有账号，
        # 过滤掉会让 teacher_name / substitute_teacher_name 直接变成 None。
        teacher_rows=[]
        for org_id in {leave.org_id for leave in leaves}:
            teacher_rows.extend(await repo.teachers_for_substitute(session,org_id))
        name_by_id = {teacher_id: teacher_no for teacher_id, teacher_no, _name in teacher_rows}
        label_by_id = {teacher_id: name for teacher_id, teacher_no, name in teacher_rows}
        for leave in leaves:
            data: dict[str, Any] = {
                "can_arrange":leave.status_code=='submitted' and (leave.created_by==user.user_id or PERM_APPROVE in user.permissions),
                "can_withdraw":leave.status_code=='submitted' and leave.created_by==user.user_id and PERM_APPLY in user.permissions,
                "can_resubmit": leave.status_code in RESUBMIT_STATUSES and leave.created_by == user.user_id and PERM_APPLY in user.permissions,
                "id": str(leave.id),
                "leave_no": leave.leave_no,
                "teacher_id": str(leave.teacher_id),
                "teacher_no": name_by_id.get(leave.teacher_id),
                "teacher_name": label_by_id.get(leave.teacher_id),
                "leave_type_code": leave.leave_type_code,
                "leave_type_label": LEAVE_TYPE_LABELS.get(leave.leave_type_code, leave.leave_type_code),
                # 工资核算口径：不扣薪的类型在这里就标出来，核算页不用再维护一份映射
                "is_paid_leave": leave.leave_type_code in PAID_LEAVE_TYPES,
                "from_at": to_local_datetime(leave.from_at).isoformat(),
                "to_at": to_local_datetime(leave.to_at).isoformat(),
                "leave_days": _num(leave.leave_days),
                "reason": leave.reason,
                "attachment_file_id": str(leave.attachment_file_id) if leave.attachment_file_id else None,
                "status_code": leave.status_code,
                "status_label": STATUS_LABELS.get(leave.status_code, leave.status_code),
                "submitted_at": leave.submitted_at.isoformat() if leave.submitted_at else None,
                "reviewed_at": leave.reviewed_at.isoformat() if leave.reviewed_at else None,
                "review_note": leave.review_note,
                "updated_at": leave.updated_at.isoformat() if leave.updated_at else None,
            }
            if not with_items:
                data.update(counts.get(UUID(str(leave.id)), {"item_count": 0, "arranged_count": 0, "period_count": 0}))
            if with_items:
                rows = await repo.items(session, leave.id)
                ctx_cache: dict[UUID, dict[str, Any]] = {}
                items = []
                for row in rows:
                    ctx = ctx_cache.get(row.schedule_entry_id)
                    if ctx is None:
                        ctx = await repo.entry_context(session, row.schedule_entry_id)
                        ctx_cache[row.schedule_entry_id] = ctx
                    context = ctx or {}
                    entry = context.get("entry")
                    course = context.get("course")
                    data_class = context.get("class")
                    items.append({
                        "id": str(row.id),
                        "schedule_entry_id": str(row.schedule_entry_id),
                        "occurrence_date": row.occurrence_date.isoformat(),
                        "occurrence_date_source": row.occurrence_date_source,
                        "course_name": course.course_name if course else None,
                        "class_name": data_class.class_name if data_class else None,
                        "period_count": row.period_count,
                    "weekday": row.occurrence_date.isoweekday(),
                        "arrange_code": row.arrange_code,
                        "arrange_label": ARRANGE_LABELS.get(row.arrange_code, row.arrange_code),
                        "substitute_teacher_id": str(row.substitute_teacher_id) if row.substitute_teacher_id else None,
                        "substitute_teacher_name": label_by_id.get(row.substitute_teacher_id),
                        "recommended_teacher_id": str(row.recommended_teacher_id) if row.recommended_teacher_id else None,
                        "schedule_change_id": str(row.schedule_change_id) if row.schedule_change_id else None,
                        "is_required": row.is_required,
                        "remark": row.remark,
                    })
                data["items"] = items
                data["item_count"] = len(items)
                # 请假人本人不能当自己的代课教师。推荐算法已排除，这里把排除集显式带给前端，
                # 让下拉也过滤掉（否则会出现「班主任演示给自己代课」这种荒谬选项）。
                data["substitute_exclude_ids"] = [str(leave.teacher_id)]
                data["arranged_count"] = sum(
                    1 for item in items if item["arrange_code"] in ("substitute", "self_study", "cancel")
                )
                data["period_count"] = sum(item["period_count"] for item in items)
            result.append(data)
        return result

    async def approved_leave_rows(
        self, session, teacher_id: UUID, start: date, end: date
    ) -> list[dict[str, Any]]:
        """核算期内的已批准请假（供工资核算用）。

        返回统一结构 ``{leave_type_code, from_at, to_at, period_count}``，与核算引擎解耦。

        ⚠️ ``period_count`` 是**请假单审批时锁定的实际课次数**（连排课一节记 2~4），
        取自 ``edu_teacher_leave_item`` 汇总 —— 这是「按课时扣款」的正确口径。

        为什么不能用「天数 × 固定单价」凑：半天请假的``from_at/to_at`` 只要同一天，
        按日期累加都是 1 天 ⇒ 半天和全天扣一样多。而请假审批时系统**已经按时间段
        展开出了受影响课次**（并据此生成代课/改自习单），课次数是现成的精确数据。

        之所以取**快照**而不是实时查课表：请假审批后若又调课，历史工资单不能跟着变。
        """
        rows = await repo.approved_between(session, [teacher_id], start, end)
        result: list[dict[str, Any]] = []
        for row in rows:
            period_count = await repo.period_count_by_leave(session, row.id)
            result.append(
                {
                    "leave_type_code": row.leave_type_code,
                    "from_at": row.from_at,
                    "to_at": row.to_at,
                    # 没有课次明细的老数据退回「按天」：至少不是 0，避免漏扣
                    "period_count": period_count,
                }
            )
        return result

    async def options(self, user) -> dict[str, Any]:
        """下拉选项：请假类型 + 状态 + 教师。

        ⚠️ ``teachers`` 供**代课教师选择**用，必须包含**全部在岗教师**（不要求有登录账号）。
        若按「有关联账号」过滤，演示库会出现「推荐了演示人员31、代课下拉里却只有班主任演示和任课教师演示」
        的错位，选中推荐项后 el-select 找不到对应 option 只能显示成一串 UUID。
        """
        async with get_session_context() as session:
            rows = await repo.teachers_for_substitute(session,await resolve_school_org(user,PERM_VIEW))
            teachers = [
                {"value": str(teacher_id), "label": repo.substitute_label(teacher_no, name)}
                for teacher_id, teacher_no, name in rows
            ]
        return {
            "leave_types": [
                {"value": code, "label": label} for code, label in LEAVE_TYPE_LABELS.items()
            ],
            "statuses": [
                {"value": code, "label": label} for code, label in STATUS_LABELS.items()
            ],
            "teachers": teachers,
        }

    # ─────────────── 内部 ───────────────

    async def _load_editable(self, session, leave_id: str, user, *, perm: str, allow_approve: bool) -> EduTeacherLeave:
        permission=PERM_APPROVE if allow_approve and PERM_APPROVE in user.permissions else perm
        leave = await repo.leave(session, parse_uuid(leave_id, "请假单ID"), for_update=True,user=user,permission=permission)
        if leave is None:
            raise AppException("请假单不存在", 404)
        if leave.status_code not in EDITABLE_STATUSES | RESUBMIT_STATUSES | {"submitted", "approved"}:
            raise AppException("当前状态不允许修改")
        teacher = await self._current_teacher(session, user)
        if teacher is not None and leave.teacher_id == teacher.id and leave.created_by==user.user_id:
            return leave
        if allow_approve and PERM_APPROVE in user.permissions:
            return leave
        raise AppException("只能处理本人发起的请假单", 403)

    async def _notify_submitted(self, session, leave: EduTeacherLeave) -> None:
        """提交后通知教务科（按 ``teacher-leave:approve`` 权限订阅）。"""
        name = await repo.leave_teacher_name(session, leave) or "申请教师"
        at = notice_time(leave.submitted_at)
        kind = LEAVE_TYPE_LABELS.get(leave.leave_type_code, "请假")
        await notify(
            session,
            scene_code="education.teacher_leave.submitted",
            business_type="teacher_leave",
            business_id=leave.id,
            event_key=f"education.teacher_leave.submitted:{leave.id}:{leave.submitted_at.isoformat()}",
            org_id=leave.org_id,
            payload={
                "title": f"{name}的请假申请待审批",
                "content": f"{name}{'于' + at if at else ''}提交{kind}申请：请假时间为{notice_time(leave.from_at)}至{notice_time(leave.to_at)}，共{_num(leave.leave_days)}天。请审批并核对受影响的课次。",
                "redirect_url": "/education/teacher-leaves",
            },
        )

    async def _notify_approved(self, session, leave: EduTeacherLeave, generated: list[dict[str, Any]]) -> None:
        if generated:
            return  # 有课次安排时已汇总发送，申请教师包含在生效通知收件人中。
        substitutes = sum(1 for item in generated if item["type"] == "substitute")
        self_study = sum(1 for item in generated if item["type"] == "self_study")
        await notify(
            session,
            scene_code="education.teacher_leave.approved",
            business_type="teacher_leave",
            business_id=leave.id,
            event_key=f"education.teacher_leave.approved:{leave.id}",
            org_id=leave.org_id,
            payload={
                "title": "请假已批准",
                "content": (
                    f"请假单 {leave.leave_no} 已批准；"
                    f"已安排代课 {substitutes} 节、改自习 {self_study} 节，请核对课表"
                ),
                "redirect_url": "/education/teacher-leaves",
            },
        )

    async def _notify_rejected(self, session, leave: EduTeacherLeave) -> None:
        await notify(
            session,
            scene_code="education.teacher_leave.rejected",
            business_type="teacher_leave",
            business_id=leave.id,
            event_key=f"education.teacher_leave.rejected:{leave.id}:{leave.reviewed_at.isoformat()}",
            org_id=leave.org_id,
            payload={
                "title": "请假被驳回",
                "content": f"请假单 {leave.leave_no} 未获批准：{leave.review_note or ''}",
                "redirect_url": "/education/teacher-leaves",
            },
        )


teacher_leave_service = TeacherLeaveService()

__all__ = ["ARRANGE_LABELS", "LEAVE_TYPE_LABELS", "PAID_LEAVE_TYPES", "PERM_APPLY", "PERM_APPROVE", "PERM_VIEW", "STATUS_LABELS", "TeacherLeaveService", "teacher_leave_service"]
