"""排课前预检查（开课计划、任课教师能力与排课配置、场地、联班组与周课时负荷）
与**自动排课求解**（需求 3 / B-3）。

自动排课的口径与用法见 :mod:`.scheduling_solver`；本模块只负责
「取上下文 → 跑求解 → 把结果落成课表条目」这段编排。
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context

from .scheduling_solver import ScheduleSolver, SolveOptions
from .timetable_repository import timetable_repository
from .timetable_service import resolve_school_org
from .scheduling_rules import is_joint
from .course_room_rules import allows_single_lab_period
from .self_study_rule import arrange as arrange_self_study, schedule_rows, solve_with_patrols, selected_classes, result_patrols

LAB_ROOM_TYPES = {"computer_lab", "training_room"}

PERM_SOLVE = "education:schedule:solve"


class SchedulingPrecheckService:
    @staticmethod
    def _issue(issues: list[dict[str, Any]], severity: str, code: str, message: str, offering_nos: list[str]) -> None:
        issues.append({"severity": severity, "code": code, "message": message, "offering_nos": sorted(set(offering_nos))})

    async def precheck(self, payload: dict[str, Any], current_user: AuthenticatedUser) -> dict[str, Any]:
        try:
            org_id = await resolve_school_org(current_user, "education:list", payload.get("org_id"))
        except ValueError as exc:
            raise AppException("学校ID格式不正确") from exc

        async with get_session_context() as session:
            if payload.get("term_id"):
                try:
                    term = await timetable_repository.term(session, org_id, UUID(str(payload["term_id"])))
                except ValueError as exc:
                    raise AppException("学期ID格式不正确") from exc
            else:
                term = await timetable_repository.current_term(session, org_id)
            if term is None:
                raise AppException("未找到要检查的学期，请先设置当前学期")
            context = await timetable_repository.load_context(session, org_id, term.id)
            profiles = context.teacher_profiles
            capabilities = await timetable_repository.teacher_capabilities(session, org_id)

        rule_enabled = lambda code: context.rules[code].is_active if code in context.rules else True  # noqa: E731
        offerings = ScheduleSolver.selected_offerings(context, self._solve_options(payload))
        issues: list[dict[str, Any]] = []
        weekly_load: dict[UUID, int] = defaultdict(int)
        counted_joint: set[tuple[str, UUID, UUID]] = set()
        joint_groups: dict[str, list[Any]] = defaultdict(list)
        teacher_codes: dict[UUID, list[str]] = defaultdict(list)

        for offering in offerings:
            code = offering.offering_no
            course = context.courses.get(offering.course_id)
            student_class = context.classes.get(offering.class_id)
            lead_id = context.lead_of(offering.id)
            assistant_id = context.assistant_of(offering.id)
            periods = offering.weekly_periods or 0

            if offering.weekly_periods is None:
                self._issue(issues, "hard", "MISSING_WEEKLY_PERIODS", f"{code} 尚未填写周课时", [code])
            if lead_id is None:
                self._issue(issues, "hard", "MISSING_LEAD_TEACHER", f"{code} 尚未指定主讲教师", [code])
            else:
                teacher_codes[lead_id].append(code)
                if (lead_id, offering.course_id) not in capabilities:
                    self._issue(issues, "hard", "LEAD_TEACHER_NOT_QUALIFIED", f"{code} 的主讲教师未配置该课程的授课能力", [code])
                profile = profiles.get(lead_id)
                if profile is None:
                    self._issue(issues, "hard", "MISSING_TEACHER_PROFILE", f"{code} 的主讲教师尚未建立排课配置", [code])
                elif offering.delivery_mode_code == "offline" and not profile.can_teach_offline:
                    self._issue(issues, "hard", "OFFLINE_NOT_ALLOWED", f"{code} 的主讲教师未启用线下授课", [code])
                elif offering.delivery_mode_code in {"online", "online_joint"} and not profile.can_teach_online:
                    self._issue(issues, "hard", "ONLINE_NOT_ALLOWED", f"{code} 的主讲教师未启用线上授课", [code])
            if assistant_id:
                teacher_codes[assistant_id].append(code)

            if offering.target_scope_code == "major_group":
                link = context.class_majors.get(offering.class_major_id)
                if link is None or link.class_id != offering.class_id:
                    self._issue(issues, "hard", "INVALID_CLASS_MAJOR", f"{code} 的专业分组不属于所选班级", [code])

            needs_lab = offering.is_lab_required if offering.is_lab_required is not None else bool(course and course.is_lab_required)
            consecutive = offering.consecutive_periods or (course.default_consecutive_periods if course else None) or 1
            room = context.rooms.get(offering.fixed_room_id) if offering.fixed_room_id else None
            if rule_enabled("LAB_CONSECUTIVE") and needs_lab and not allows_single_lab_period(course) and consecutive < 2:
                self._issue(issues, "hard", "LAB_NOT_CONSECUTIVE", f"{code} 为上机课，至少需要两节连排", [code])
            if (needs_lab or getattr(course,"required_room_type_code",None) or context.course_room_ids.get(offering.course_id)) and not ScheduleSolver(context)._room_candidates(offering):
                self._issue(issues, "hard", "LAB_ROOM_REQUIRED", f"{code} 没有满足类型、适用名单及容量要求的可用场地", [code])
            from .course_room_rules import expected_students
            expected = expected_students(context,offering)
            if rule_enabled("ROOM_CAPACITY") and room is not None and room.capacity is not None and room.capacity < expected:
                self._issue(issues, "hard", "ROOM_CAPACITY_EXCEEDED", f"{code} 预计 {expected} 人，超过场地容量 {room.capacity}", [code])
            if (
                rule_enabled("CLASS_FIXED_ROOM")
                and course
                and course.course_type_code in {"public", "self_study"}
                and student_class
                and student_class.default_room_id
                and offering.fixed_room_id != student_class.default_room_id
            ):
                self._issue(issues, "soft", "USE_CLASS_DEFAULT_ROOM", f"{code} 为公共课或自习，建议使用班级固定教室", [code])
            senior = student_class is not None and (student_class.grade_level or 0) >= 3
            if rule_enabled("SENIOR_LAB_FIRST") and needs_lab and senior and (offering.priority or 0) < 80:
                self._issue(issues, "soft", "SENIOR_LAB_PRIORITY", f"{code} 为三年级上机课，建议将优先级调至 80 以上", [code])
            if rule_enabled("SENIOR_FOUR_PERIODS") and course and course.course_type_code == "professional" and senior and consecutive < 4:
                self._issue(issues, "soft", "SENIOR_FOUR_PERIODS", f"{code} 为三年级专业课，建议四节连排", [code])

            if lead_id:
                if is_joint(offering):
                    joint_groups[offering.joint_group_no].append(offering)
                    key = (offering.joint_group_no, lead_id, offering.course_id)
                    if key not in counted_joint:
                        weekly_load[lead_id] += periods
                        counted_joint.add(key)
                else:
                    weekly_load[lead_id] += periods
            if assistant_id:
                assistant_key = (offering.joint_group_no, assistant_id, offering.course_id)
                if not is_joint(offering) or assistant_key not in counted_joint:
                    weekly_load[assistant_id] += periods
                    if is_joint(offering):
                        counted_joint.add(assistant_key)

        for group_no, group in joint_groups.items():
            codes = [row.offering_no for row in group]
            signatures = {(context.lead_of(row.id), row.course_id, row.weekly_periods, row.delivery_mode_code) for row in group}
            if len(group) < 2:
                self._issue(issues, "soft", "JOINT_GROUP_SINGLE_CLASS", f"联班组 {group_no} 目前只有一个班级", codes)
            if rule_enabled("ONLINE_JOINT_LIMIT") and len(signatures) > 1:
                self._issue(issues, "hard", "JOINT_GROUP_INCONSISTENT", f"联班组 {group_no} 的主讲教师、课程、周课时或授课方式不一致", codes)
            profile = profiles.get(context.lead_of(group[0].id))
            if group[0].delivery_mode_code == "online_joint" and rule_enabled("ONLINE_JOINT_LIMIT") and profile and profile.max_online_classes and len(group) > profile.max_online_classes:
                self._issue(
                    issues,
                    "hard",
                    "ONLINE_CLASS_LIMIT_EXCEEDED",
                    f"联班组 {group_no} 共 {len(group)} 个班，超过主讲教师上限 {profile.max_online_classes}",
                    codes,
                )
            assistants = [context.assistant_of(row.id) for row in group if context.assistant_of(row.id)]
            if group[0].delivery_mode_code == "online_joint" and rule_enabled("NO_RESOURCE_CONFLICT") and len(assistants) != len(set(assistants)):
                self._issue(issues, "hard", "JOINT_ASSISTANT_CONFLICT", f"联班组 {group_no} 中同一协助教师不能同时管理多个班级", codes)

        if rule_enabled("PROFESSIONAL_FIRST"):
            def course_type(row):
                course = context.courses.get(row.course_id)
                return course.course_type_code if course else None

            public_priority = max((row.priority or 0 for row in offerings if course_type(row) in {"public", "self_study"}), default=-1)
            low = [row for row in offerings if course_type(row) == "professional" and (row.priority or 0) <= public_priority]
            if low:
                self._issue(issues, "soft", "PROFESSIONAL_FIRST", "部分专业课优先级未高于公共课，建议先排专业课", [row.offering_no for row in low])

        for teacher_id, load in weekly_load.items():
            profile = profiles.get(teacher_id)
            limit = profile.max_weekly_periods if profile and profile.max_weekly_periods else None
            if limit is None:
                continue
            if load > limit:
                name = context.teacher_name(teacher_id) or "教师"
                self._issue(issues, "hard", "WEEKLY_LOAD_EXCEEDED", f"{name} 周课时 {load}，超过上限 {limit}", teacher_codes[teacher_id])

        hard = sum(issue["severity"] == "hard" for issue in issues)
        soft = sum(issue["severity"] == "soft" for issue in issues)
        return {
            "valid": hard == 0,
            "term_id": str(term.id),
            "term_name": term.term_name,
            "summary": {"offerings": len(offerings), "hard": hard, "soft": soft},
            "issues": issues,
        }

    # ─────────────── 自动排课（B-3） ───────────────

    @staticmethod
    def _uuid(value: Any, label: str) -> UUID:
        try:
            return value if isinstance(value, UUID) else UUID(str(value))
        except (TypeError, ValueError) as exc:
            raise AppException(f"{label}格式不正确") from exc

    async def _solving_context(self, session, org_id: UUID, payload: dict[str, Any], *, for_update=False):
        """取求解所需的一切：学期、课表上下文、草稿方案的已有条目。

        ⚠️ **学期以课表方案为准**，不要回退到当前学期做校验。
        旧实现先取当前学期、再校验 ``plan.term_id == term.id``，
        于是「给下学期的草稿方案排课」会报「课表方案不属于该学期」——
        但这是**正常需求**（下学期课表常常提前排），且报错文案会让人误以为
        是自己学期选错了。

        优先级：显式传的 ``term_id`` > 方案的 ``term_id`` > 当前学期。
        """
        plan = None
        entries: list[Any] = []
        if payload.get("plan_id"):
            plan = await timetable_repository.plan(
                session, org_id, self._uuid(payload["plan_id"], "方案ID"), for_update=for_update
            )
            if plan is None:
                raise AppException("课表方案不存在", status_code=404)
            if plan.status_code != "draft":
                raise AppException("只有草稿方案可以执行自动排课")
            entries = await timetable_repository.list_entries(session, org_id, plan.id)

        if payload.get("term_id"):
            try:
                term = await timetable_repository.term(
                    session, org_id, UUID(str(payload["term_id"]))
                )
            except ValueError as exc:
                raise AppException("学期ID格式不正确") from exc
        elif plan is not None:
            # 以方案的学期为准：自动排课的作用范围本来就是「这个方案要排的课」
            term = await timetable_repository.term(session, org_id, plan.term_id)
        else:
            term = await timetable_repository.current_term(session, org_id)
        if term is None:
            raise AppException("未找到要排课的学期，请先设置当前学期")
        if plan is not None and plan.term_id != term.id:
            # 只有「显式传了 term_id 且与方案不符」才报错（前端应保持两者一致）
            plan_term = await timetable_repository.term(session, org_id, plan.term_id)
            plan_label = plan_term.term_name if plan_term else str(plan.term_id)
            raise AppException(f"所选学期与课表方案不一致：课表方案属于「{plan_label}」")
        context = await timetable_repository.load_context(session, org_id, term.id, solver_reference=True)
        if context is None:
            raise AppException("学期不存在")
        return term, context, plan, entries

    @staticmethod
    def _solve_options(payload: dict[str, Any]) -> SolveOptions:
        from pydantic import ValidationError
        # Keep invalid selectors from silently broadening the solve to the whole school.
        try:
            class_ids={UUID(str(value)) for value in (payload.get("class_ids") or [])}
            offering_ids={UUID(str(value)) for value in (payload.get("offering_ids") or [])}
            maximum=int(payload["max_periods_per_offering"]) if payload.get("max_periods_per_offering") else None
            if maximum is not None and maximum < 1:
                raise ValueError()
        except (TypeError, ValueError, ValidationError) as exc:
            raise AppException("排课班级、开课计划或课时上限格式不正确") from exc
        return SolveOptions(
            class_ids=class_ids, offering_ids=offering_ids,
            max_periods_per_offering=maximum,
        )

    @staticmethod
    def _prepare_entries(context, entries, options, replace):
        if options.class_ids - context.classes.keys() or options.offering_ids - context.offerings.keys():
            raise AppException("所选班级或开课计划不属于当前学校、学期")
        selected = {row.id for row in ScheduleSolver.selected_offerings(context, options)}
        stale = [row.id for row in entries if replace and row.source_code == "automatic" and row.offering_id in selected]
        return [row for row in entries if row.id not in set(stale)], stale

    async def solve_preview(self, payload: dict[str, Any], current_user: AuthenticatedUser) -> dict[str, Any]:
        """试算：只跑求解不落库，返回解法、未排原因与占用率。

        主任务书 B-P1定的口径是「单年级试点 + 人工确认」，所以前端默认走试算，
        教务科确认后再点「应用到课表」。
        """
        if PERM_SOLVE not in current_user.permissions:
            raise AppException(f"缺少权限：{PERM_SOLVE}", status_code=403)
        org_id = await resolve_school_org(current_user, PERM_SOLVE, payload.get("org_id"))
        async with get_session_context() as session:
            term, context, plan, entries = await self._solving_context(session, org_id, payload)
        options = self._solve_options(payload)
        entries, _ = self._prepare_entries(context, entries, options, payload.get("replace", False))
        result = await asyncio.to_thread(solve_with_patrols, context, entries, options)
        patrols, issues = result_patrols(context,entries,result,options,str(plan.id) if plan else '')
        result.diagnostics.extend(issues)
        return {
            "term_id": str(term.id),
            "term_name": term.term_name,
            "plan_id": str(plan.id) if plan else None,
            "plan_name": plan.plan_name if plan else None,
            **result.as_dict(),
            "self_study": {"arranged_periods": len(patrols), "issues": issues},
        }

    async def solve_apply(self, payload: dict[str, Any], current_user: AuthenticatedUser) -> dict[str, Any]:
        """把试算结果应用到草稿课表方案（``source_code=automatic``）。

        - 已有的**手工条目不动**，求解时它们已作为占用参与冲突计算；
        - ``replace=true`` 时先清掉本方案里 ``source_code=automatic`` 的旧自动条目再重排；
        - 落库后再跑一次 ``timetable_service.validate_plan``，把真实校验结果一并返回。
        """
        from .timetable_service import timetable_service

        if PERM_SOLVE not in current_user.permissions:
            raise AppException(f"缺少权限：{PERM_SOLVE}", status_code=403)
        if not payload.get("plan_id"):
            raise AppException("请选择要写入的草稿课表方案")
        org_id = await resolve_school_org(current_user, PERM_SOLVE, payload.get("org_id"))
        async with get_session_context() as session:
            term, context, plan, entries = await self._solving_context(session, org_id, payload, for_update=True)
            options = self._solve_options(payload)
            entries, stale = self._prepare_entries(context, entries, options, payload.get("replace", False))
            result = await asyncio.to_thread(solve_with_patrols, context, entries, options)
            patrols, patrol_issues = result_patrols(context,entries,result,options,str(plan.id))
            result.diagnostics.extend(patrol_issues)
            if result.stats.get('engine')=='cp_sat' and not result.stats.get('complete'):
                raise AppException(result.diagnostics[0]['message'] if result.diagnostics else '尚未找到完整课表，原课表保留',409)
            if stale and not result.blocks:
                raise AppException("本次没有生成新课块，已保留原有自动条目；请先处理未排原因后重试")
            try:
                if stale:
                    await timetable_repository.delete_entries_by_ids(session, stale)
                created = 0
                for block in result.blocks:
                    for index, offering_id in enumerate(block.offering_ids):
                        room_id = block.rooms[index] if index < len(block.rooms) else block.rooms[0]
                        await timetable_repository.add_entry(
                            session,
                            {
                                "org_id": org_id,
                                "plan_id": plan.id,
                                "offering_id": offering_id,
                                "weekday": block.weekday,
                                "start_slot_id": block.start_slot_id,
                                "consecutive_periods": block.consecutive_periods,
                                "room_id": room_id,
                                "week_pattern_code": "every",
                                "source_code": "automatic",
                                "remark": f"自动排课（得分 {block.score}）",
                                "created_by": current_user.user_id,
                                "updated_by": current_user.user_id,
                            },
                        )
                        created += 1
                # Validate every newly produced entry before committing any deletion or insertion.
                all_rows = await timetable_repository.list_entries(session, org_id, plan.id)
                entry_data = [timetable_service._entry_data(row, context) for row in all_rows]
                kept_ids = {row.id for row in entries}
                hard = [issue for candidate in entry_data if candidate["id"] not in kept_ids
                    for issue in timetable_service._validate_candidate(candidate,
                        [row for row in entry_data if row["id"] != candidate["id"]], context)
                    if issue["severity"] == "hard"]
                if hard:
                    await session.rollback()
                    raise AppException("自动排课结果未通过校验，未保存：" + "；".join(issue["message"] for issue in hard[:3]))
                from .lesson_resource_service import ensure_plan_bookings
                await ensure_plan_bookings(session, current_user, org_id, plan.id)
                await session.commit()
            except IntegrityError as exc:
                await session.rollback()
                raise AppException("自动排课结果与已有条目冲突，请调整后重试", status_code=409) from exc
            plan_id = str(plan.id)

        selected = {row.id for row in ScheduleSolver.selected_offerings(context, options)}
        validation = await timetable_service.validate_plan(plan_id, current_user, offering_ids=selected)
        return {
            "plan_id": plan_id,
            "term_id": str(term.id),
            "term_name": term.term_name,
            "applied": created,
            "validation": validation,
            **result.as_dict(),
            "self_study": {"arranged_periods": len(patrols), "issues": patrol_issues},
        }

    async def capacity_report(self, payload: dict[str, Any], current_user: AuthenticatedUser) -> dict[str, Any]:
        """只读试排，按所选班级返回需求、覆盖量、缺口及准备问题。"""
        org_id = await resolve_school_org(current_user, PERM_SOLVE, payload.get("org_id"))
        async with get_session_context() as session:
            term, context, plan, entries = await self._solving_context(session, org_id, payload)
        options = self._solve_options(payload)
        entries, _ = self._prepare_entries(context, entries, options, payload.get("replace", False))
        solver = ScheduleSolver(context, entries)
        result = await asyncio.to_thread(solve_with_patrols, context, entries, options)
        patrols, patrol_issues = result_patrols(context,entries,result,options,str(plan.id) if plan else '')
        result.diagnostics.extend(patrol_issues)
        selected = ScheduleSolver.selected_offerings(context, options)
        required = sum(int(row.weekly_periods or 0) for row in selected if row.status_code == "ready")
        class_count = len({row.class_id for row in selected})
        capacity = sum(row.is_teaching for row in solver.slots) * 5 * class_count
        summary = capacity_summary(context, entries, result, options, solver.slots)
        return {
            **summary,
            "term_id": str(term.id),
            "term_name": term.term_name,
            "class_count": class_count,
            "slots_per_day": result.stats["occupancy"]["slots_per_day"],
            "required_periods": required,
            "weekly_capacity": capacity,
            "occupancy": result.stats["occupancy"],
            "blocked_reasons": result.stats["blocked_reasons"],
            "unplaced": [item.as_dict() for item in result.unplaced],
            "diagnostics": result.diagnostics,
            "self_study": {"arranged_periods": len(patrols), "issues": patrol_issues},
        }


scheduling_service = SchedulingPrecheckService()


def capacity_summary(context, entries, result, options, slots):
    """按开课计划累计课时；分组需求用最大组计算班级时段需求下限。"""
    selected = ScheduleSolver.selected_offerings(context, options)
    scheduled = defaultdict(int)
    for entry in entries:
        scheduled[entry.offering_id] += int(entry.consecutive_periods or 1)
    for block in result.blocks:
        for offering_id in block.offering_ids:
            scheduled[offering_id] += block.consecutive_periods
    grouped = defaultdict(list)
    for row in selected:
        grouped[row.class_id].append(row)
    normal_capacity = sum(slot.is_teaching for slot in slots) * 5
    rows = []
    for class_id, offerings in grouped.items():
        required = sum(int(row.weekly_periods or 0) for row in offerings)
        placed = sum(min(int(row.weekly_periods or 0), scheduled[row.id]) for row in offerings)
        normal_whole = 0
        normal_groups = defaultdict(int)
        for row in offerings:
            course = context.courses.get(row.course_id)
            if not course or course.course_type_code not in {"public", "professional"}:
                continue
            periods = int(row.weekly_periods or 0)
            if row.target_scope_code == "major_group":
                normal_groups[row.class_major_id] += periods
            else:
                normal_whole += periods
        rows.append({
            "class_id": str(class_id),
            "class_name": context.classes[class_id].class_name,
            "offering_count": len(offerings),
            "required_periods": required,
            "scheduled_periods": placed,
            "remaining_periods": max(0, required - placed),
            "normal_required_periods": normal_whole + max(normal_groups.values(), default=0),
            "normal_capacity": normal_capacity,
        })
    rows.sort(key=lambda row: (-row["remaining_periods"], row["class_name"]))
    return {
        "selected_offerings": len(selected),
        "scheduled_periods": sum(row["scheduled_periods"] for row in rows),
        "remaining_periods": sum(row["remaining_periods"] for row in rows),
        "skipped": result.skipped,
        "classes": rows,
    }


__all__ = ["PERM_SOLVE", "scheduling_service"]
