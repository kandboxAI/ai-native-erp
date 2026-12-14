"""考试与成绩：考试安排、成绩登记单（录入、提交、审核发布、退回、撤回）、发布后修改留痕、等级规则、学生与家长查询。"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID, uuid4

from sqlmodel import select

from app.auth.dependencies import require_plugin_enabled
from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import (
    ensure_org_access,
    org_column_scope_condition,
    resolve_effective_data_scope,
    resolve_write_org_id,
    scoped_conditions,
)
from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime, local_now, to_naive_local_datetime
from app.framework.db.session import get_session_context
from app.framework.db.tenant import get_tenant_schema

from .notification_content import notice_time

from .evaluation_support import _fmt, alive, has_permission, notify, parse_uuid
from .grade_excel import GradeImportRow, parse_grade_workbook
from .grade_models import (
    EduExam,
    EduScore,
    EduScoreHistory,
    EduScoreItemConfig,
    EduScoreItemValue,
    EduScoreLevelRule,
    EduScoreSheet,
)
from .grade_repository import grade_repository
from .grade_schemas import (
    ExamListQuery,
    ExamWrite,
    ScoreCorrection,
    ScoreItemConfigWrite,
    ScoreLevelRulesWrite,
    ScoresWrite,
    ScoreSheetCreate,
    ScoreSheetListQuery,
)
from .models import EduOfferingTeacher

PERM_VIEW = "education:grade:view"
PERM_ENTRY = "education:grade:entry"
PERM_REVIEW = "education:grade:review"
PERM_CONFIG = "education:grade:config"
PERM_MOBILE = "education:grade:mobile"

STATUS_LABELS = {
    "draft": "草稿",
    "pending_review": "待审核",
    "published": "已发布",
    "returned": "已退回",
    "withdrawn": "已撤回",
}
EDITABLE_STATUSES = {"draft", "returned", "withdrawn"}
TARGET_TYPE = "score"
ZERO = Decimal("0")
DEFAULT_LEVEL_RULES = (
    ("excellent", "优秀", Decimal("90"), Decimal("100")),
    ("good", "良好", Decimal("80"), Decimal("89.9")),
    ("pass", "及格", Decimal("60"), Decimal("79.9")),
    ("fail", "不及格", Decimal("0"), Decimal("59.9")),
)

# 需求 6 给出的专业课默认口径：「卷面（理论+实操）占 60%、平时表现（课堂表现）占 40%」。
# 教师新建分项配置时可以直接「套用默认」，也可以完全自定义。
DEFAULT_SCORE_ITEMS: tuple[dict[str, Any], ...] = (
    {"item_code": "paper", "item_name": "卷面", "weight_ratio": Decimal("60"),
     "full_score": Decimal("100"), "sort_no": 1, "is_required": True},
    {"item_code": "class_performance", "item_name": "课堂表现", "weight_ratio": Decimal("40"),
     "full_score": Decimal("100"), "sort_no": 2, "is_required": True},
)

# 导入成绩时「所学专业」的历史别名：专业全称 → 可接受的其它写法。
# 只登记确有历史简称的专业，避免把校验放宽成模糊匹配。
_MAJOR_ALIASES: dict[str, tuple[str, ...]] = {
    "电子商务": ("电商",),
    "跨境电子商务": ("电商", "跨境电商"),
    "国际经济与贸易": ("国贸",),
    "计算机科学与技术": ("计算机", "计科"),
}


def _today() -> date:
    return local_now().date()


def _num(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


def _import_clears_absent(existing_student_ids: set[UUID], imported_student_ids: set[UUID], *, overwrite: bool) -> bool:
    """Excel 导入后是否要清空「本次未出现」的学生成绩。

    背景：成绩单建单时会按**全班在册学生**铺好空行，所以 ``existing`` 天然是整个班。
    旧实现无条件清空未出现的学生 ⇒ 教师分批导入第二批时，第一批已录的成绩会被抹掉
    （需求反馈的 bug）。

    ⚠️ 「分批导入第二批」与「全表导出后删掉某行重导」在服务端**信息上不可区分**
    （两种情况下 Excel 都只是成绩单学生的一个子集），因此不靠猜，改由教师显式声明：

    - ``overwrite=False``（默认，增量导入）：永不清空，未涉及的学生成绩原样保留；
    - ``overwrite=True``（全表覆盖）：以本次 Excel 为准，清空未出现的学生。
    """
    if overwrite:
        return bool(existing_student_ids)
    return False


class GradeService:
    # ───────── 计算（纯函数，便于测试） ─────────
    @staticmethod
    def _score(value: Decimal | None, full_score: Decimal | None = None) -> Decimal | None:
        if value is None:
            return None
        result = Decimal(value).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        upper = Decimal(full_score) if full_score is not None else Decimal("100")
        if result < 0 or result > upper:
            raise AppException(f"成绩必须在0至{_fmt(upper)}之间")
        return result

    @staticmethod
    def _normalize_term(value: str) -> str:
        return value.replace("季学期", "").replace("学期", "").strip()

    @staticmethod
    def _level(score_value: Decimal | None, full_score: Decimal, rules) -> str | None:
        """按百分制折算后匹配等级规则（R-SCORE-04）。"""
        if score_value is None:
            return None
        percent = (Decimal(score_value) * 100 / Decimal(full_score)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
        for rule in rules:
            if Decimal(rule.min_score) <= percent <= Decimal(rule.max_score):
                return rule.level_code
        return None

    @staticmethod
    def _ranks(scores) -> dict[UUID, int]:
        ranked = sorted(
            (row for row in scores if row.score_value is not None and not row.is_absent),
            key=lambda item: Decimal(item.score_value),
            reverse=True,
        )
        result: dict[UUID, int] = {}
        previous = None
        previous_rank = 0
        for index, row in enumerate(ranked, 1):
            if previous is None or Decimal(row.score_value) != previous:
                previous_rank = index
                previous = Decimal(row.score_value)
            result[row.id] = previous_rank
        return result

    # ───────── 需求 6：分项加权合成总成绩 ─────────

    @staticmethod
    def _compose_score(configs, values: dict[UUID, Decimal | None]) -> Decimal | None:
        """按占比把各分项得分加权合成总成绩（返回百分制，保留一位小数）。

        口径
        ----
        每个分项先按自己的满分**折算成百分制**（``item_value / full_score * 100``），
        再乘占比累加。这样「卷面满分 100、课堂表现满分 5」也能正确合成，
        不要求各分项满分相等。

        - 全部必录分项都没录 ⇒ 返回 ``None``（该生成绩未定，提交校验会拦下）；
        - 允许留空的分项按 0 计入（教师还没评，不该把总成绩也拖成空）；
        - 配置合计不为 100 时按实际合计归一，避免「配置写错 ⇒ 总成绩凭空缩水」。

        ``configs`` 需带 ``id`` / ``weight_ratio`` / ``full_score``；
        ``values`` 是 ``{item_config_id: 得分}``。
        """
        usable = [row for row in configs if Decimal(row.full_score) > 0]
        if not usable:
            return None
        entered = [row for row in usable if values.get(row.id) is not None]
        if not entered:
            return None
        # 分母用**已录入分项**的占比之和：未录入的可选分项不参与，
        # 否则总成绩会随「录了几项」上下浮动（录得越少分越低）。
        weight_sum = sum((Decimal(row.weight_ratio) for row in entered), Decimal("0"))
        if weight_sum <= ZERO:
            return None

        percent = sum(
            (
                Decimal(values[row.id]) * Decimal("100") / Decimal(row.full_score)
                * (Decimal(row.weight_ratio) / weight_sum)
                for row in entered
            ),
            Decimal("0"),
        )
        return percent.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)

    @staticmethod
    def _validate_weights(configs) -> list:
        """校验分项占比合计为 100（schema 已校验，这里再兜一层，纯函数便于测试）。"""
        if not configs:
            return []
        total = sum((Decimal(row.weight_ratio) for row in configs), Decimal("0"))
        if total != Decimal("100"):
            raise AppException(f"各分项占比合计必须为 100，当前为 {total.normalize()}")
        return sorted(configs, key=lambda row: (row.sort_no, row.item_code))

    @staticmethod
    def _validate_rules(payload: ScoreLevelRulesWrite) -> list:
        ordered = sorted([item.model_copy() for item in payload.rules], key=lambda item: item.min_score)
        if ordered[0].min_score != 0 or ordered[-1].max_score != 100:
            raise AppException("等级规则必须完整覆盖0至100分")
        for index, item in enumerate(ordered):
            if item.min_score > item.max_score:
                raise AppException(f"{item.level_label or item.level_code}的分数区间无效")
            if index:
                previous = ordered[index - 1]
                # 教务常用的整数分段 0-59、60-74，按一位小数成绩连续覆盖。
                if (item.min_score == previous.max_score + 1
                    and item.min_score == item.min_score.to_integral_value()
                    and previous.max_score == previous.max_score.to_integral_value()):
                    previous.max_score = item.min_score - Decimal("0.1")
                if item.min_score != previous.max_score + Decimal("0.1"):
                    raise AppException(f"{item.level_label or item.level_code}最低分为{item.min_score}，应为{previous.max_score + Decimal('0.1')}；等级区间不能重叠或留空")
        return ordered

    # ───────── 组装输出 ─────────
    async def _labels(self, session, dict_code: str) -> dict[str, str]:
        return dict(await grade_repository.dict_labels(session, dict_code))

    async def _sheet_items(self, session, sheets: list[EduScoreSheet], *, with_counts: bool = True, user=None) -> list[dict[str, Any]]:
        offerings = await grade_repository.offerings(session, [row.offering_id for row in sheets])
        classes = await grade_repository.classes(session, [row.class_id for row in offerings.values()])
        courses = await grade_repository.courses(session, [row.course_id for row in offerings.values()])
        terms = await grade_repository.terms(session, [row.term_id for row in offerings.values()])
        exams = {row.exam_id: await grade_repository.exam(session, row.exam_id) for row in sheets}
        teachers = await grade_repository.teachers(session, [row.teacher_id for row in sheets])
        counts = await grade_repository.score_counts(session, [row.id for row in sheets]) if with_counts else {}
        item_configs = await grade_repository.item_configs_for_sheets(session, sheets)
        exam_types = await self._labels(session, "edu_exam_type")
        result = []
        current_teacher = await grade_repository.current_teacher(session,user) if user is not None else None
        for row in sheets:
            offering = offerings.get(row.offering_id)
            class_row = classes.get(offering.class_id) if offering else None
            course = courses.get(offering.course_id) if offering else None
            term = terms.get(offering.term_id) if offering else None
            exam = exams.get(row.exam_id)
            teacher = teachers.get(row.teacher_id) if row.teacher_id else None
            total, entered = counts.get(row.id, (0, 0))
            result.append(
                {
                    "can_edit": bool(user is not None and has_permission(user, PERM_ENTRY) and row.status_code in EDITABLE_STATUSES and (
                        await self._may_edit_sheet(session,row,user,current_teacher))),
                    "id": str(row.id),
                    "sheet_no": row.sheet_no,
                    "org_id": str(row.org_id),
                    "exam_id": str(row.exam_id),
                    "exam_name": exam.exam_name if exam else None,
                    "exam_type_code": exam.exam_type_code if exam else None,
                    "exam_type_label": exam_types.get(exam.exam_type_code, exam.exam_type_code) if exam else None,
                    "offering_id": str(row.offering_id),
                    "term_id": str(term.id) if term else None,
                    "term_name": term.term_name if term else None,
                    "class_id": str(class_row.id) if class_row else None,
                    "class_no": class_row.class_no if class_row else None,
                    "class_name": class_row.class_name if class_row else None,
                    "course_id": str(course.id) if course else None,
                    "course_no": course.course_no if course else None,
                    "course_name": course.course_name if course else None,
                    "teacher_id": str(row.teacher_id) if row.teacher_id else None,
                    "teacher_name": teacher["name"] if teacher else None,
                    "item_count": len(item_configs[row.id]),
                    "full_score": _num(row.full_score),
                    "source_code": row.source_code,
                    "status_code": row.status_code,
                    "status_label": STATUS_LABELS.get(row.status_code, row.status_code),
                    "student_count": total,
                    "entered_count": entered,
                    "submitted_at": format_display_datetime(row.submitted_at),
                    "published_at": format_display_datetime(row.published_at),
                    "updated_at": format_display_datetime(row.updated_at),
                }
            )
        return result

    async def _detail(self, session, sheet: EduScoreSheet, user=None, *, include_history: bool = True) -> dict[str, Any]:
        result = (await self._sheet_items(session, [sheet],user=user))[0]
        scores = await grade_repository.scores(session, sheet.id)
        students = await grade_repository.student_rows(session, [row.student_id for row in scores])
        levels = await self._labels(session, "edu_score_level")
        ranks = self._ranks(scores)

        # 只展示本次考试当前生效的分项及对应得分。
        configs = (await grade_repository.item_configs_for_sheets(session, [sheet]))[sheet.id]
        config_ids = {row.id for row in configs}
        values_map = await grade_repository.item_values(session, [row.id for row in scores])
        result["score_items"] = [
            {
                "id": str(row.id),
                "item_code": row.item_code,
                "item_name": row.item_name,
                "weight_ratio": float(row.weight_ratio),
                "full_score": float(row.full_score),
                "sort_no": row.sort_no,
                "is_required": row.is_required,
                "remark": row.remark,
            }
            for row in configs
        ]
        result["has_items"] = bool(configs)

        result["scores"] = [
            {
                "id": str(row.id),
                "student_id": str(row.student_id),
                "student_no": students.get(row.student_id, {}).get("student_no"),
                "student_name": students.get(row.student_id, {}).get("name"),
                "score_value": _num(row.score_value), "can_use_in_portrait": row.can_use_in_portrait,
                "score_level_code": row.score_level_code,
                "score_level_label": levels.get(row.score_level_code, row.score_level_code) if row.score_level_code else None,
                "is_absent": row.is_absent,
                "is_makeup": row.is_makeup,
                "remark": row.remark,
                "rank": ranks.get(row.id),
                # 分项得分：按配置顺序返回，前端直接渲染成一组输入框
                "item_values": {
                    str(item.item_config_id): _num(item.item_value)
                    for item in values_map.get(row.id, [])
                    if item.item_config_id in config_ids
                },
                "item_remarks": {
                    str(item.item_config_id): item.remark
                    for item in values_map.get(row.id, [])
                    if item.item_config_id in config_ids and item.remark
                },
            }
            for row in scores
        ]
        if not include_history:
            return result
        audits = await grade_repository.audits(session, [sheet.id], business_only=True)
        result["audits"] = audits
        result["last_reason"] = next(
            (item["content"] for item in reversed(audits) if item["content"] and ("退回" in item["content"] or "撤回" in item["content"])),
            None,
        )
        history = await self._score_history_page(session, sheet.id, page=1, page_size=20)
        result["histories"] = history["items"]
        result["histories_total"] = history["total"]
        return result

    async def _score_history_page(self, session, sheet_id: UUID, *, page: int, page_size: int):
        histories, total = await grade_repository.histories(session, sheet_id, page=page, page_size=page_size)
        actor_names = await grade_repository.user_names(session, [row.actor_user_id for row, _ in histories])
        students = await grade_repository.student_rows(session, [student_id for _, student_id in histories])
        items = [
            {
                "id": str(row.id),
                "score_id": str(row.score_id),
                "student_name": students.get(student_id, {}).get("name"),
                "old_score_value": _num(row.old_score_value),
                "new_score_value": _num(row.new_score_value),
                "reason": row.reason,
                "actor_user_id": str(row.actor_user_id),
                "actor_name": actor_names.get(row.actor_user_id),
                "created_at": format_display_datetime(row.created_at),
            }
            for row, student_id in histories
        ]
        return {"items": items, "total": total, "page": page, "page_size": page_size}

    # ───────── 选项 ─────────
    async def options(self, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            teacher = await grade_repository.current_teacher(session, user)
            can_review = has_permission(user, PERM_REVIEW)
            can_entry = has_permission(user, PERM_ENTRY)
            org_condition = org_column_scope_condition(EduExam.org_id, user, PERM_VIEW)
            # 「能不能录」只看权限键，不绑「是不是教师档案」——
            # 否则教务科/管理员（有 entry 但无 edu_teacher 记录）会连按钮都渲染不出来。
            # 但开课下拉仍按身份收敛：能审的全量；本人任课的按任课过滤；
            # 两者都没有（无教师档案且无 review）时不下拉，避免把全校开课计划摊给一个只读用户。
            offering_rows = await grade_repository.offering_options(
                session,
                teacher_id=teacher.id if teacher else None,
                all_offerings=can_review or (teacher is None and can_entry),
                org_scope=[],
            )
            terms = await grade_repository.term_options(session)
            exams = await grade_repository.list_exams(session, ExamListQuery(), [org_condition] if org_condition is not None else [])
            exam_types = await grade_repository.dict_labels(session, "edu_exam_type", active_only=True)
            exam_scopes = await grade_repository.dict_labels(session, "edu_exam_scope", active_only=True)
            levels = await grade_repository.dict_labels(session, "edu_score_level", active_only=True)
        type_labels = dict(exam_types)
        return {
            "terms": [
                {"value": str(term.id), "label": f"{year_no} {term.term_name}" if year_no else term.term_name, "academic_year_no": year_no, "term_name": term.term_name, "is_current": term.is_current}
                for term, year_no in terms
            ],
            "exams": [
                {
                    "value": str(row.id),
                    "label": row.exam_name,
                    "term_id": str(row.term_id),
                    "exam_type_code": row.exam_type_code,
                    "exam_type_label": type_labels.get(row.exam_type_code, row.exam_type_code),
                }
                for row in exams
            ],
            "exam_types": [{"value": code, "label": name} for code, name in exam_types],
            "exam_scopes": [{"value": code, "label": name} for code, name in exam_scopes],
            "score_levels": [{"value": code, "label": name} for code, name in levels],
            "offerings": [
                {
                    "value": str(offering.id),
                    "label": f"{term.term_name} / {class_row.class_name} / {course.course_name}",
                    "term_id": str(term.id),
                    "class_id": str(class_row.id),
                    "class_name": class_row.class_name,
                    "course_id": str(course.id),
                    "course_name": course.course_name,
                }
                for offering, term, class_row, course in offering_rows
            ],
            "can_enter": can_entry,
            "can_review": can_review,
            "can_config": has_permission(user, PERM_CONFIG),
            "can_export": has_permission(user, "education:grade:export"),
            # 供前端提示：有权录但没有教师档案（教务科/管理员代录），只能改自己名下或教务代录的单
            "has_teacher_identity": teacher is not None,
        }

    # ───────── 考试 ─────────
    @staticmethod
    def _exam_dict(row: EduExam, type_labels: dict[str, str]) -> dict[str, Any]:
        return {
            "id": str(row.id),
            "org_id": str(row.org_id),
            "term_id": str(row.term_id),
            "exam_type_code": row.exam_type_code,
            "exam_type_label": type_labels.get(row.exam_type_code, row.exam_type_code),
            "exam_name": row.exam_name,
            "start_date": row.start_date.isoformat() if row.start_date else None,
            "end_date": row.end_date.isoformat() if row.end_date else None,
            "scope_code": row.scope_code,
            "updated_at": format_display_datetime(row.updated_at),
        }

    async def list_exams(self, query: ExamListQuery, user: AuthenticatedUser) -> list[dict[str, Any]]:
        async with get_session_context() as session:
            rows = await grade_repository.list_exams(session, query, scoped_conditions(EduExam, user, PERM_VIEW))
            labels = await self._labels(session, "edu_exam_type")
        return [self._exam_dict(row, labels) for row in rows]

    async def _validate_exam(self, session, payload: ExamWrite) -> None:
        if await grade_repository.term(session, payload.term_id) is None:
            raise AppException("学期不存在")
        if payload.exam_type_code not in await self._labels(session, "edu_exam_type"):
            raise AppException("考试类型无效")
        scopes = await self._labels(session, "edu_exam_scope")
        if scopes and payload.scope_code not in scopes:
            raise AppException("考试范围无效")

    async def save_exam(self, payload: ExamWrite, user: AuthenticatedUser, exam_id: str | None = None) -> dict[str, Any]:
        async with get_session_context() as session:
            await self._validate_exam(session, payload)
            data = payload.model_dump()
            if exam_id:
                row = await grade_repository.exam(session, parse_uuid(exam_id, "考试ID"), for_update=True)
                if row is None:
                    raise AppException("考试不存在", status_code=404)
                ensure_org_access(user, row.org_id, PERM_CONFIG)
                row = await grade_repository.update(session, row, {**data, "updated_by": user.user_id})
            else:
                org_id = resolve_write_org_id(user, None, PERM_CONFIG)
                row = await grade_repository.add(session, EduExam(**data, org_id=org_id, created_by=user.user_id, updated_by=user.user_id))
            await session.commit()
            return self._exam_dict(row, await self._labels(session, "edu_exam_type"))

    async def delete_exam(self, exam_id: str, user: AuthenticatedUser) -> dict[str, bool]:
        async with get_session_context() as session:
            row = await grade_repository.exam(session, parse_uuid(exam_id, "考试ID"), for_update=True)
            if row is None:
                raise AppException("考试不存在", status_code=404)
            ensure_org_access(user, row.org_id, PERM_CONFIG)
            if await grade_repository.exam_has_sheets(session, row.id):
                raise AppException("该考试已有成绩单，不能删除")
            await grade_repository.update(session, row, {"deleted_at": local_now(), "deleted_by": user.user_id})
            await session.commit()
        return {"deleted": True}

    # ───────── 成绩单 ─────────
    async def list_sheets(self, query: ScoreSheetListQuery, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            rows, total = await grade_repository.list_sheets(session, query, scoped_conditions(EduScoreSheet, user, PERM_VIEW))
            items = await self._sheet_items(session, rows,user=user)
        return {"list": items, "total": total, "page": query.page, "page_size": query.page_size}

    async def mobile_published_filters(self, user: AuthenticatedUser):
        async with get_session_context() as session:
            rows = await grade_repository.published_sheet_filters(session, scoped_conditions(EduScoreSheet, user, PERM_VIEW))
        return [{"class_id": str(class_id), "class_name": class_name, "course_id": str(course_id), "course_name": course_name}
                for class_id, class_name, course_id, course_name in rows]

    async def mobile_published_detail(self, sheet_id: str, user: AuthenticatedUser):
        async with get_session_context() as session:
            scope = [*scoped_conditions(EduScoreSheet, user, PERM_VIEW), EduScoreSheet.status_code == "published"]
            sheet = await grade_repository.sheet(session, parse_uuid(sheet_id, "成绩单ID"), scope)
            if sheet is None:
                raise AppException("成绩单未发布、已撤回或无权查看", status_code=404)
            return await self._detail(session, sheet, user, include_history=False)

    async def _visible_sheet(self, session, sheet_id: str, user: AuthenticatedUser) -> EduScoreSheet:
        row = await grade_repository.sheet(session, parse_uuid(sheet_id, "成绩单ID"), scoped_conditions(EduScoreSheet, user, PERM_VIEW))
        if row is None:
            raise AppException("成绩单不存在或无权查看", status_code=404)
        return row

    async def detail(self, sheet_id: str, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            return await self._detail(session, await self._visible_sheet(session, sheet_id, user),user)

    async def score_history(self, sheet_id: str, user: AuthenticatedUser, *, page: int, page_size: int):
        async with get_session_context() as session:
            sheet = await self._visible_sheet(session, sheet_id, user)
            return await self._score_history_page(session, sheet.id, page=page, page_size=page_size)

    async def export_scores(self, sheet_id, user):
        if not has_permission(user, "education:grade:export") or not has_permission(user, PERM_VIEW):
            raise AppException("缺少成绩导出权限",status_code=403)
        from .grade_excel import build_grade_export
        detail=await self.detail(sheet_id,user)
        return build_grade_export(detail)

    async def _audit(self, session, sheet: EduScoreSheet, user: AuthenticatedUser, action_code: str, content: str) -> None:
        await grade_repository.add_audit(
            session,
            org_id=sheet.org_id,
            actor_user_id=user.user_id,
            action_code=action_code,
            content=content,
            target_id=sheet.id,
            target_type_code=TARGET_TYPE,
        )

    async def _require_teacher(self, session, user: AuthenticatedUser):
        """取当前账号的教师档案。

        ⚠️ 只有**任课教师本人**才有教师档案；教务科 / 管理员账号通常没有 ``edu_teacher`` 记录
        （``demo_seed`` 只把教师演示账号挂成教师）。因此这里返回 ``None`` 表示「无本人教师身份」，
        由调用方按权限决定是否允许**教务代录**，不再直接抛错。
        """
        return await grade_repository.current_teacher(session, user)

    @staticmethod
    async def _may_handle_offering(session, user: AuthenticatedUser, teacher, offering) -> bool:
        """能否维护该开课计划的成绩：任课教师本人，或有录入权限的教务/管理员代录。"""
        if teacher is not None and await grade_repository.is_offering_teacher(session, offering.id, teacher.id):
            return True
        # 无本人教师身份（教务科 / 管理员）时，按权限键放行代录；
        # 有教师档案但不是该开课任课教师的，一律拒绝（防止跨班抢录）。
        return teacher is None and has_permission(user, PERM_ENTRY)

    async def _sheet_owner_teacher(self, session, offering) -> UUID:
        """成绩单的维护人（teacher_id）：代录时挂该开课计划的主持教师，保证单据有归属。"""
        lead = (
            await session.exec(
                select(EduOfferingTeacher)
                .where(EduOfferingTeacher.offering_id == offering.id, *alive(EduOfferingTeacher))
                .order_by(
                    EduOfferingTeacher.teacher_role_code.desc(),
                    EduOfferingTeacher.created_at,
                )
                .limit(1)
            )
        ).first()
        if lead is None:
            raise AppException("该开课计划没有任课教师，无法确定成绩单维护人")
        return lead.teacher_id

    async def _sheet_students(self, session, offering) -> list[UUID]:
        term = await grade_repository.term(session, offering.term_id)
        if term is None:
            raise AppException("开课计划所属学期不存在")
        return await grade_repository.class_member_student_ids(session, offering.class_id, term.start_date, term.end_date)

    @staticmethod
    def _sheet_no() -> str:
        return f"CJ{local_now():%Y%m%d%H%M%S}{uuid4().hex[:4].upper()}"

    async def initialize_exam_sheet(self, session, *, user: AuthenticatedUser,
                                    org_id: UUID, exam_id: UUID, offering_id: UUID,
                                    invigilator_teacher_id: UUID | None,
                                    full_score: Decimal) -> UUID | None:
        """排考专用同事务初始化；仅返回ID，None明确表示学期无学生未建单。

        调用方负责事务及场次反链。保留学期相交名单，不代表考生冻结；
        已有单据（包括已发布）绝不同步名单、教师或满分。
        """
        permission = "education:exam-schedule:manage"
        await require_plugin_enabled("edu")(user)
        if (get_tenant_schema() != user.tenant_schema or not isinstance(user.user_id, UUID)
                or not isinstance(org_id, UUID) or permission not in user.permissions
                or resolve_effective_data_scope(user, permission) not in {"all", "organization"}):
            raise AppException("排考初始化成绩需要同租户考务权限及完整组织范围", status_code=403)
        ensure_org_access(user, org_id, permission)
        exam = await grade_repository.exam(session, exam_id)
        offering = await grade_repository.offering(session, offering_id)
        if (exam is None or offering is None or exam.org_id != org_id or offering.org_id != org_id
                or offering.status_code == "disabled"):
            raise AppException("考试或开课计划无效或不属于当前组织", status_code=404)
        if exam.term_id != offering.term_id:
            raise AppException("考试与开课计划不在同一学期")
        term = await grade_repository.term(session, offering.term_id)
        if term is None:
            raise AppException("开课计划所属学期不存在")
        if term.org_id != org_id:
            raise AppException("开课计划所属学期不属于当前组织")
        existing = await grade_repository.sheet_by_offering_exam(session, offering.id, exam.id)
        if existing is not None:
            if existing.org_id != org_id:
                raise AppException("已有成绩单组织与排考不一致")
            return existing.id
        if not full_score.is_finite() or not 0 < full_score <= 1000:
            raise AppException("考试满分必须大于0且不超过1000")
        students = await grade_repository.class_member_student_ids(
            session, offering.class_id, term.start_date, term.end_date)
        if not students:
            return None
        owner_id = invigilator_teacher_id or await grade_repository.exam_sheet_lead_teacher(session, offering.id)
        if owner_id is not None and not await grade_repository.exam_sheet_teacher_exists(session, owner_id, org_id):
            raise AppException("成绩单维护教师不存在或不属于当前组织")
        sheet = await grade_repository.add(session, EduScoreSheet(
            org_id=org_id, sheet_no=self._sheet_no(), offering_id=offering.id, exam_id=exam.id,
            teacher_id=owner_id, full_score=full_score, source_code="manual", status_code="draft",
            has_own_score_item_config=True,
            created_by=user.user_id, updated_by=user.user_id))
        await grade_repository.add_exam_sheet_scores(session, sheet, students, user.user_id)
        return sheet.id

    async def create_sheet(self, payload: ScoreSheetCreate, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            teacher = await self._require_teacher(session, user)
            exam = await grade_repository.exam(session, payload.exam_id)
            offering = await grade_repository.offering(session, payload.offering_id)
            if exam is None or offering is None:
                raise AppException("考试或开课计划无效")
            if exam.term_id != offering.term_id:
                raise AppException("考试与开课计划不在同一学期")
            if not await self._may_handle_offering(session, user, teacher, offering):
                raise AppException("只能录入本人任课的开课计划的成绩")
            ensure_org_access(user, offering.org_id, PERM_ENTRY)
            existing = await grade_repository.sheet_by_offering_exam(session, offering.id, exam.id)
            if existing:
                return await self._detail(session, existing, user)
            students = await self._sheet_students(session, offering)
            if not students:
                raise AppException("该班级在本学期没有在班学生")
            # 教务代录时单据挂该开课计划的主持教师，代录人记在 created_by 里
            owner_id = teacher.id if teacher is not None else await self._sheet_owner_teacher(session, offering)
            sheet = await grade_repository.add(
                session,
                EduScoreSheet(
                    org_id=offering.org_id,
                    sheet_no=self._sheet_no(),
                    offering_id=offering.id,
                    exam_id=exam.id,
                    teacher_id=owner_id,
                    full_score=payload.full_score,
                    has_own_score_item_config=True,
                    source_code="manual",
                    status_code="draft",
                    created_by=user.user_id,
                    updated_by=user.user_id,
                ),
            )
            for student_id in students:
                session.add(EduScore(org_id=sheet.org_id, sheet_id=sheet.id, student_id=student_id, created_by=user.user_id, updated_by=user.user_id))
            await session.flush()
            await self._audit(session, sheet, user, "create", "创建成绩单" if teacher is not None else "教务代录创建成绩单")
            await session.commit()
            return await self._detail(session, sheet, user)

    async def _owned_editable(self, session, sheet_id: str, user: AuthenticatedUser) -> EduScoreSheet:
        sheet = await grade_repository.sheet(session, parse_uuid(sheet_id, "成绩单ID"), for_update=True)
        if sheet is None:
            raise AppException("成绩单不存在", status_code=404)
        ensure_org_access(user,sheet.org_id,PERM_ENTRY)
        teacher = await self._require_teacher(session, user)
        if not await self._may_edit_sheet(session,sheet,user,teacher):
            raise AppException("只能修改本人任课的成绩单", status_code=403)
        if sheet.status_code == "published":
            raise AppException("本次考试的成绩单已发布，请先撤回这张成绩单再修改", status_code=409)
        if sheet.status_code not in EDITABLE_STATUSES:
            raise AppException("成绩单已提交，当前状态不允许修改", status_code=409)
        return sheet

    @staticmethod
    async def _may_edit_sheet(session,sheet,user,teacher):
        if not has_permission(user,PERM_ENTRY):
            return False
        return (teacher is None or sheet.teacher_id == teacher.id
            or await grade_repository.is_offering_teacher(session,sheet.offering_id,teacher.id))

    async def _write_history(self, session, sheet: EduScoreSheet, score: EduScore, old_value, reason: str, user: AuthenticatedUser, *, detail_snapshot: dict[str, Any] | None = None) -> None:
        await grade_repository.add(
            session,
            EduScoreHistory(
                org_id=sheet.org_id,
                score_id=score.id,
                old_score_value=old_value,
                new_score_value=score.score_value,
                reason=reason,
                actor_user_id=user.user_id,
                created_by=user.user_id,
                detail_snapshot=detail_snapshot or {},
            ),
        )

    # ───────── 需求 6：分项配置维护 ─────────

    async def _item_config_view(self, session, sheet, configs) -> dict[str, Any]:
        exam = await grade_repository.exam(session, sheet.exam_id)
        return {
            "sheet_id": str(sheet.id),
            "exam_name": exam.exam_name if exam else None,
            "has_items": bool(configs),
            "items": [
                {
                    "id": str(row.id),
                    "item_code": row.item_code,
                    "item_name": row.item_name,
                    "weight_ratio": float(row.weight_ratio),
                    "full_score": float(row.full_score),
                    "sort_no": row.sort_no,
                    "is_required": row.is_required,
                    "remark": row.remark,
                }
                for row in configs
            ],
        }

    async def item_configs(self, sheet_id: str, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            sheet = await self._visible_sheet(session, sheet_id, user)
            configs = (await grade_repository.item_configs_for_sheets(session, [sheet]))[sheet.id]
            return await self._item_config_view(session, sheet, configs)

    async def save_item_configs(self, sheet_id: str, payload: ScoreItemConfigWrite, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            # 与成绩录入、审核和撤回使用同一成绩单锁。
            sheet = await self._owned_editable(session, sheet_id, user)
            new_rows = self._validate_weights([
                EduScoreItemConfig(
                    org_id=sheet.org_id, offering_id=sheet.offering_id, sheet_id=sheet.id,
                    **item.model_dump(), created_by=user.user_id, updated_by=user.user_id,
                )
                for item in payload.items
            ])
            previous = (await grade_repository.item_configs_for_sheets(session, [sheet]))[sheet.id]
            configs = await grade_repository.replace_item_configs(session, sheet, previous, new_rows, user.user_id)
            if configs:
                await self._recalculate_configured_scores(session, sheet, configs, user)
            await self._audit(session, sheet, user, "update", "修改本次考试的成绩分项与占比")
            result = await self._item_config_view(session, sheet, configs)
            await session.commit()
            return result

    async def _recalculate_configured_scores(self, session, sheet, configs, user) -> None:
        scores = await grade_repository.scores(session, sheet.id)
        values_by_score = await grade_repository.item_values(session, [row.id for row in scores])
        for row in scores:
            old_value = row.score_value
            values = {item.item_config_id: item.item_value for item in values_by_score.get(row.id, [])}
            for config in configs:
                value = values.get(config.id)
                if not row.is_absent and value is not None and value > config.full_score:
                    raise AppException(f"「{config.item_name}」已有得分 {_fmt(value)} 超过调整后的满分，请先调整已录得分")
            new_value = None if row.is_absent else self._compose_score(configs, values)
            if old_value == new_value:
                continue
            await grade_repository.update(session, row, {
                "score_value": new_value, "score_level_code": None, "updated_by": user.user_id,
            })
            if old_value is not None or sheet.published_at is not None:
                await self._write_history(session, sheet, row, old_value, "调整本次考试成绩分项与占比", user)

    # ───────── 分项得分写入 ─────────

    async def _apply_item_values(
        self,
        session,
        sheet: EduScoreSheet,
        configs: list,
        score: EduScore,
        items: list,
        user: AuthenticatedUser,
    ) -> tuple[Decimal | None, dict[str, Any]]:
        """写入一名学生的分项得分，返回 ``(合成总成绩, 分项变更快照)``。"""
        if not configs:
            return None, {}
        config_by_id = {row.id: row for row in configs}
        incoming = {item.item_config_id: item for item in items}
        unknown = set(incoming) - set(config_by_id)
        if unknown:
            raise AppException("提交的分项不属于这张成绩单，请刷新后重新录入")

        existing = {
            row.item_config_id: row
            for row in (await grade_repository.item_values(session, [score.id])).get(score.id, [])
        }
        rows: list[EduScoreItemValue] = []
        snapshot_items: list[dict[str, Any]] = []
        values: dict[UUID, Decimal | None] = {}
        for config in configs:
            payload_item = incoming.get(config.id)
            old_row = existing.get(config.id)
            if payload_item is None and old_row is None:
                # 未录入且无历史：仍然建行（值为空），保证「必录未录」能被提交校验拦住
                pass
            raw = payload_item.item_value if payload_item is not None else (old_row.item_value if old_row else None)
            value = None if raw is None else Decimal(raw).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
            if value is not None and value > Decimal(config.full_score):
                raise AppException(
                    f"{config.item_name}得分 {value} 超过该项满分 {_fmt(Decimal(config.full_score))}"
                )
            values[config.id] = value
            rows.append(
                EduScoreItemValue(
                    org_id=sheet.org_id,
                    score_id=score.id,
                    item_config_id=config.id,
                    item_name_snapshot=config.item_name,
                    item_value=value,
                    remark=payload_item.remark if payload_item is not None else (old_row.remark if old_row else None),
                    created_by=user.user_id,
                    updated_by=user.user_id,
                )
            )
            old_value = old_row.item_value if old_row else None
            if old_value != value or (old_row is not None and old_row.item_name_snapshot != config.item_name):
                snapshot_items.append(
                    {
                        "item_code": config.item_code,
                        "item_name": config.item_name,
                        "weight_ratio": float(config.weight_ratio),
                        "full_score": float(config.full_score),
                        "old_value": _num(old_value),
                        "new_value": _num(value),
                    }
                )
        await grade_repository.upsert_item_values(session, rows)
        return self._compose_score(configs, values), {"items": snapshot_items} if snapshot_items else {}

    async def _missing_required_items(self, session, configs: list, scores: list[EduScore]) -> list[str]:
        """提交审核前找出「必录分项未评分」的学生，返回可读提示。"""
        if not configs:
            return []
        required = [row for row in configs if row.is_required]
        if not required:
            return []
        values_map = await grade_repository.item_values(session, [row.id for row in scores])
        students = await grade_repository.student_rows(
            session, [row.student_id for row in scores]
        )
        problems: list[str] = []
        for score in scores:
            if score.is_absent:
                continue
            recorded = {
                item.item_config_id: item.item_value
                for item in values_map.get(score.id, [])
            }
            missing = [row.item_name for row in required if recorded.get(row.id) is None]
            if missing:
                name = students.get(score.student_id, {}).get("name", "")
                problems.append(f"{name}（缺{'、'.join(missing)}）")
        return problems

    async def save_scores(self, sheet_id: str, payload: ScoresWrite, user: AuthenticatedUser, *, submit: bool) -> dict[str, Any]:
        async with get_session_context() as session:
            sheet = await self._owned_editable(session, sheet_id, user)
            scores = await grade_repository.scores(session, sheet.id)
            by_student = {row.student_id: row for row in scores}
            unknown = {item.student_id for item in payload.scores} - set(by_student)
            if unknown:
                raise AppException("提交内容包含不属于该成绩单的学生")
            configs = (await grade_repository.item_configs_for_sheets(session, [sheet]))[sheet.id]
            was_published = sheet.published_at is not None
            for item in payload.scores:
                row = by_student[item.student_id]
                if item.can_use_in_portrait is not None and row.can_use_in_portrait != item.can_use_in_portrait:
                    row.can_use_in_portrait = item.can_use_in_portrait
                    from .student_portrait_scope_service import invalidate_sources
                    await invalidate_sources(session, [row.student_id], row.org_id, user.user_id)
                old_value = row.score_value
                if configs:
                    # 分项模式：总成绩由各分项按占比加权合成，教师不直接填总分
                    value, snapshot = await self._apply_item_values(
                        session, sheet, configs, row, item.items, user
                    )
                else:
                    value, snapshot = self._score(item.score_value, sheet.full_score), {}
                await grade_repository.update(
                    session,
                    row,
                    {
                        "score_value": value,
                        "is_absent": item.is_absent,
                        "is_makeup": item.is_makeup,
                        "remark": item.remark,
                        "score_level_code": None,
                        "updated_by": user.user_id,
                    },
                )
                if was_published and (old_value != value or snapshot):
                    await self._write_history(
                        session, sheet, row, old_value, payload.reason or "撤回后重新录入", user,
                        detail_snapshot=snapshot,
                    )
            old_status = sheet.status_code
            if submit:
                # 分项模式下「总成绩为空」有两种成因：必录分项没录，或全部都没录。
                # 先给必录分项的具体提示，再退回总成绩层面的提示。
                item_problems = await self._missing_required_items(session, configs, scores)
                if item_problems:
                    raise AppException(
                        f"有 {len(item_problems)} 名学生的必录分项还没评分："
                        f"{'、'.join(item_problems[:5])}"
                        + ("…" if len(item_problems) > 5 else "")
                    )
                missing = [row for row in scores if row.score_value is None and not row.is_absent]
                if missing:
                    names = await grade_repository.student_rows(session, [row.student_id for row in missing[:5]])
                    preview = "、".join(item["name"] for item in names.values())
                    raise AppException(f"仍有{len(missing)}名学生未录入成绩：{preview}")
                sheet = await grade_repository.update(
                    session, sheet, {"status_code": "pending_review", "submitted_at": local_now(), "updated_by": user.user_id}
                )
                action = "重新提交审核" if old_status in {"returned", "withdrawn"} else "提交审核"
                await self._audit(session, sheet, user, "submit", f"{action}（{STATUS_LABELS[old_status]} → 待审核）")
                await self._notify_submitted(session, sheet, user)
            else:
                await grade_repository.update(session, sheet, {"updated_by": user.user_id})
                await self._audit(session, sheet, user, "update", "保存草稿")
            await session.commit()
            return await self._detail(session, sheet, user)

    async def _notify_submitted(self, session, sheet: EduScoreSheet, user: AuthenticatedUser) -> None:
        info = (await self._sheet_items(session, [sheet], with_counts=False))[0]
        names = await grade_repository.user_names(session, [user.user_id])
        submitter = names.get(user.user_id) or info['teacher_name'] or "提交人"
        klass, course, exam = info['class_name'] or '相关班级', info['course_name'] or '相关课程', info['exam_name'] or '考试'
        await notify(session, scene_code="education.grade.submitted", business_type="score_sheet", business_id=sheet.id,
            event_key=f"education.grade.submitted:{sheet.id}:{uuid4().hex}", org_id=sheet.org_id,
            payload={"title": f"{klass}《{course}》成绩待审核",
                "content": f"{submitter}于{notice_time(sheet.submitted_at)}提交了{klass}《{course}》的{exam}成绩，请审核，审核通过后将发布成绩。",
                "redirect_url": "/education/exam-grades"})

    async def _recipients(self, session, sheet: EduScoreSheet) -> list[UUID]:
        scores = await grade_repository.scores(session, sheet.id)
        student_ids = [row.student_id for row in scores]
        students = await grade_repository.student_rows(session, student_ids)
        user_ids = [item["user_id"] for item in students.values() if item.get("user_id")]
        user_ids.extend(await grade_repository.guardian_user_ids(session, student_ids, _today()))
        return list(dict.fromkeys(user_ids))

    async def _teacher_user_ids(self, session, sheet: EduScoreSheet) -> list[UUID]:
        if sheet.teacher_id is None:
            return []
        teacher = (await grade_repository.teachers(session, [sheet.teacher_id])).get(sheet.teacher_id)
        return [teacher["user_id"]] if teacher and teacher.get("user_id") else []

    async def _reviewable(self, session, sheet_id: str, user: AuthenticatedUser) -> EduScoreSheet:
        sheet = await grade_repository.sheet(session, parse_uuid(sheet_id, "成绩单ID"), for_update=True)
        if sheet is None:
            raise AppException("成绩单不存在", status_code=404)
        ensure_org_access(user, sheet.org_id, PERM_REVIEW)
        return sheet

    async def review(self, sheet_id: str, approved: bool, reason: str | None, user: AuthenticatedUser) -> dict[str, Any]:
        if not approved and not reason:
            raise AppException("退回时必须填写原因")
        async with get_session_context() as session:
            sheet = await self._reviewable(session, sheet_id, user)
            if sheet.status_code != "pending_review":
                raise AppException("只有待审核成绩单可以审核")
            now = local_now()
            info = (await self._sheet_items(session, [sheet], with_counts=False))[0]
            if approved:
                rules = await grade_repository.level_rules(session, sheet.org_id, now.date())
                for row in await grade_repository.scores(session, sheet.id):
                    level = None if row.is_absent else self._level(row.score_value, sheet.full_score, rules)
                    await grade_repository.update(session, row, {"score_level_code": level, "updated_by": user.user_id})
                sheet = await grade_repository.update(session, sheet, {"status_code": "published", "published_at": now, "updated_by": user.user_id})
                await self._audit(session, sheet, user, "approve", f"审核并发布{('：' + reason) if reason else ''}")
                await notify(
                    session,
                    scene_code="education.grade.published",
                    business_type="score_sheet",
                    business_id=sheet.id,
                    event_key=f"education.grade.published:{sheet.id}:{now.isoformat()}",
                    org_id=sheet.org_id,
                    payload={
                        "title": f"{info['exam_name']}成绩已发布",
                        "content": f"{info['class_name']}《{info['course_name']}》成绩已发布，请及时查看。",
                        "redirect_url": "/pages/grades/index",
                        "class_name": info["class_name"],
                    },
                    recipients={"students": await self._recipients(session, sheet)},
                )
            else:
                sheet = await grade_repository.update(session, sheet, {"status_code": "returned", "updated_by": user.user_id})
                await self._audit(session, sheet, user, "approve", f"审核退回：{reason}")
                await notify(
                    session,
                    scene_code="education.grade.result",
                    business_type="score_sheet",
                    business_id=sheet.id,
                    event_key=f"education.grade.result:{sheet.id}:{now.isoformat()}",
                    org_id=sheet.org_id,
                    payload={
                        "title": "成绩单审核退回",
                        "content": f"{info['class_name']}《{info['course_name']}》成绩单已退回：{reason}",
                        "redirect_url": "/education/exam-grades",
                    },
                    recipients={"teacher": await self._teacher_user_ids(session, sheet)},
                )
            await session.commit()
            return await self._detail(session, sheet, user)

    async def withdraw(self, sheet_id: str, reason: str | None, user: AuthenticatedUser) -> dict[str, Any]:
        if not reason:
            raise AppException("撤回发布必须填写原因")
        async with get_session_context() as session:
            sheet = await self._reviewable(session, sheet_id, user)
            if sheet.status_code != "published":
                raise AppException("只有已发布成绩单可以撤回")
            info = (await self._sheet_items(session, [sheet], with_counts=False))[0]
            recipients = [*await self._recipients(session, sheet), *await self._teacher_user_ids(session, sheet)]
            sheet = await grade_repository.update(session, sheet, {"status_code": "withdrawn", "updated_by": user.user_id})
            await self._audit(session, sheet, user, "update", f"撤回发布：{reason}")
            await notify(
                session,
                scene_code="education.grade.withdrawn",
                business_type="score_sheet",
                business_id=sheet.id,
                event_key=f"education.grade.withdrawn:{sheet.id}:{local_now().isoformat()}",
                org_id=sheet.org_id,
                payload={
                    "title": "成绩发布已撤回",
                    "content": f"{info['class_name']}《{info['course_name']}》成绩已撤回：{reason}",
                    "redirect_url": "/pages/grades/index",
                },
                recipients={"students": recipients},
            )
            await session.commit()
            return await self._detail(session, sheet, user)

    async def correct_score(self, sheet_id: str, payload: ScoreCorrection, user: AuthenticatedUser) -> dict[str, Any]:
        """发布后修改成绩（R-SCORE-03）：由具有审核权限的人执行，写入成绩修改历史。"""
        async with get_session_context() as session:
            sheet = await self._reviewable(session, sheet_id, user)
            if sheet.status_code != "published":
                raise AppException("只有已发布成绩单可以修改单个成绩，未发布的请直接编辑")
            score = await grade_repository.score(session, payload.score_id, for_update=True)
            if score is None or score.sheet_id != sheet.id:
                raise AppException("成绩不存在", status_code=404)
            if payload.can_use_in_portrait is not None and score.can_use_in_portrait != payload.can_use_in_portrait:
                score.can_use_in_portrait = payload.can_use_in_portrait
                from .student_portrait_scope_service import invalidate_sources
                await invalidate_sources(session, [score.student_id], score.org_id, user.user_id)
            configs = (await grade_repository.item_configs_for_sheets(session, [sheet]))[sheet.id]
            old_value = score.score_value
            snapshot: dict[str, Any] = {}
            if configs:
                # 分项模式：只改分项，总成绩重算后连同分项快照一起留痕
                value, snapshot = await self._apply_item_values(
                    session, sheet, configs, score, payload.items, user
                )
                if value is None and not payload.is_absent:
                    raise AppException("请填写至少一项分项得分，或标记缺考")
            else:
                value = None if payload.is_absent else self._score(payload.score_value, sheet.full_score)
                if value is None and not payload.is_absent:
                    raise AppException("请填写成绩或标记缺考")
            publish_day = to_naive_local_datetime(sheet.published_at).date() if sheet.published_at else _today()
            rules = await grade_repository.level_rules(session, sheet.org_id, publish_day)
            await grade_repository.update(
                session,
                score,
                {
                    "score_value": value,
                    "is_absent": payload.is_absent,
                    "score_level_code": None if payload.is_absent else self._level(value, sheet.full_score, rules),
                    "updated_by": user.user_id,
                },
            )
            await self._write_history(
                session, sheet, score, old_value, payload.reason, user, detail_snapshot=snapshot
            )
            await self._audit(session, sheet, user, "update", f"修改已发布成绩：{_num(old_value)} → {_num(value)}；{payload.reason}")
            await session.commit()
            return await self._detail(session, sheet, user)

    # ───────── Excel 全表导入 ─────────
    async def import_workbook(self, exam_id: UUID, content: bytes, filename: str, user: AuthenticatedUser, *, overwrite: bool = False) -> dict[str, Any]:
        """Excel 导入成绩。

        ``overwrite=False``（默认）= 增量导入：只写 Excel 里出现的学生，
        成绩单上其他学生已有的成绩**原样保留**（教师分批录入用这个）。
        ``overwrite=True`` = 全表覆盖：以本次 Excel 为准，清空未出现的学生。
        """
        parsed, errors = parse_grade_workbook(content)
        if errors:
            return {"valid": False, "rows": len(parsed), "created": 0, "updated": 0, "failed": len(errors), "errors": errors}
        async with get_session_context() as session:
            teacher = await self._require_teacher(session, user)
            exam = await grade_repository.exam(session, exam_id)
            if exam is None:
                raise AppException("考试不存在")
            exam_term = await grade_repository.term(session, exam.term_id)
            terms = await grade_repository.term_options(session)
            resolved: list[tuple[GradeImportRow, Any, Any, UUID | None]] = []
            seen: set[tuple[str, str, str]] = set()
            for item in parsed:
                term = next(
                    (
                        row
                        for row, year_no in terms
                        if (year_no or "") == item.academic_year_no and self._normalize_term(row.term_name) == self._normalize_term(item.term_name)
                    ),
                    None,
                )
                if term is None:
                    errors.append({"row": item.row, "field": "学期", "message": f"未找到学年{item.academic_year_no}、学期{item.term_name}"})
                    continue
                if exam_term is not None and term.id != exam_term.id:
                    errors.append({"row": item.row, "field": "学期", "message": f"所选考试属于“{exam_term.term_name}”"})
                    continue
                class_row = await grade_repository.class_by_no(session, item.class_no, exam.org_id)
                if class_row is None:
                    errors.append({"row": item.row, "field": "班级号", "message": f"班级号{item.class_no}不存在"})
                    continue
                course = await grade_repository.course_by_no(session, item.course_no, exam.org_id)
                if course is None:
                    errors.append({"row": item.row, "field": "课程号", "message": f"课程号{item.course_no}不存在"})
                    continue
                if course.course_name.strip() != item.course_name:
                    errors.append({"row": item.row, "field": "课程名称", "message": f"课程号{item.course_no}对应课程名称应为“{course.course_name}”"})
                offering = await grade_repository.offering_by_scope(session, term.id, class_row.id, course.id)
                if offering is None:
                    errors.append({"row": item.row, "field": "课程号", "message": "该学期未找到对应的开课计划"})
                    continue
                if not await self._may_handle_offering(session, user, teacher, offering):
                    errors.append({"row": item.row, "field": "课程号", "message": "该学期班级课程不属于当前教师任课范围"})
                    continue
                students = await grade_repository.student_in_class_by_name(session, class_row.id, item.student_name, term.start_date, term.end_date)
                if len(students) != 1:
                    message = "名册中有重名学生，请改为页面录入" if students else f"班级{item.class_no}名册中未找到“{item.student_name}”"
                    errors.append({"row": item.row, "field": "学生姓名", "message": message})
                    continue
                major = await grade_repository.registration_major(session, students[0])
                filled = item.major_name.strip()
                if major is None:
                    errors.append({"row": item.row, "field": "所学专业", "message": "该生学籍未设置专业"})
                    continue
                accepted = {value for value in (major.major_name, major.major_no) if value}
                accepted.update(_MAJOR_ALIASES.get(major.major_name, ()))
                if filled not in accepted:
                    label = f"{major.major_name}（{major.major_no}）" if major.major_no else major.major_name
                    errors.append({"row": item.row, "field": "所学专业", "message": f"该生学籍专业为“{label}”"})
                    continue
                key = (item.class_no, item.course_no, item.student_name)
                if key in seen:
                    errors.append({"row": item.row, "field": "学生姓名", "message": "同一班级课程中学生重复"})
                seen.add(key)
                resolved.append((item, offering, class_row, students[0]))
            groups: dict[UUID, list[tuple[GradeImportRow, Any, Any, UUID | None]]] = defaultdict(list)
            for item in resolved:
                groups[item[1].id].append(item)
            for offering_id in sorted(groups, key=str):
                items = groups[offering_id]
                existing = await grade_repository.sheet_by_offering_exam(session, offering_id, exam.id, for_update=True)
                if existing and existing.status_code not in EDITABLE_STATUSES:
                    errors.append({"row": items[0][0].row, "field": "成绩", "message": f"{items[0][2].class_name}的成绩单已提交或发布，禁止覆盖"})
                if existing and existing.has_own_score_item_config:
                    configs = (await grade_repository.item_configs_for_sheets(session, [existing]))[existing.id]
                    if configs:
                        errors.append({"row": items[0][0].row, "field": "成绩",
                                       "message": f"{items[0][2].class_name}的成绩单使用分项计分，请在成绩单中录入分项得分"})
                if existing and teacher is not None and existing.teacher_id not in (None, teacher.id):
                    errors.append({"row": items[0][0].row, "field": "成绩", "message": f"{items[0][2].class_name}的成绩单由其他教师维护"})
            if errors:
                return {"valid": False, "rows": len(parsed), "created": 0, "updated": 0, "failed": len(errors), "errors": errors}

            batch_id = uuid4()
            created = updated = 0
            cleared_total = 0
            # 教务代录（无本人教师档案）时，按开课计划归集本人名下的导入草稿清理
            stale_owner_ids = [teacher.id] if teacher is not None else [
                owner for owner in {await self._sheet_owner_teacher(session, items[0][1]) for items in groups.values()}
            ]
            # 清理上一批导入遗留、且**一个成绩都没录**的空草稿单。
            # ⚠️ 绝不能因为「本次 Excel 里没有这个开课计划」就删单——教师分批导入时，
            # 上一批的成绩单不在本次 groups 里，删掉就等于把已录成绩整单销毁。
            for owner_id in stale_owner_ids:
                for stale in await grade_repository.draft_import_sheets(session, owner_id, exam.id):
                    if stale.offering_id in groups:
                        continue
                    counts = await grade_repository.score_counts(session, [stale.id])
                    total, _entered = counts.get(stale.id, (0, 0))
                    if total == 0:
                        await grade_repository.delete_sheet(session, stale)
            for offering_id, items in groups.items():
                offering = items[0][1]
                owner_id = teacher.id if teacher is not None else await self._sheet_owner_teacher(session, offering)
                sheet = await grade_repository.sheet_by_offering_exam(session, offering_id, exam.id, for_update=True)
                if sheet is None:
                    sheet = await grade_repository.add(
                        session,
                        EduScoreSheet(
                            org_id=offering.org_id,
                            sheet_no=self._sheet_no(),
                            offering_id=offering_id,
                            exam_id=exam.id,
                            teacher_id=owner_id,
                            full_score=Decimal("100"),
                            has_own_score_item_config=True,
                            source_code="import",
                            status_code="draft",
                            import_batch_id=batch_id,
                            created_by=user.user_id,
                            updated_by=user.user_id,
                        ),
                    )
                    created += 1
                else:
                    sheet = await grade_repository.update(
                        session,
                        sheet,
                        {"source_code": "import", "import_batch_id": batch_id, "status_code": "draft", "submitted_at": None, "updated_by": user.user_id},
                    )
                    updated += 1
                existing_scores = {row.student_id: row for row in await grade_repository.scores(session, sheet.id)}
                imported_students = set()
                for imported, _, _, student_id in items:
                    imported_students.add(student_id)
                    row = existing_scores.get(student_id)
                    if row is None:
                        row = await grade_repository.add(
                            session,
                            EduScore(org_id=sheet.org_id, sheet_id=sheet.id, student_id=student_id, created_by=user.user_id),
                        )
                    old_value = row.score_value
                    await grade_repository.update(
                        session,
                        row,
                        {"score_value": imported.score_value, "is_absent": False, "score_level_code": None, "updated_by": user.user_id},
                    )
                    if sheet.published_at is not None and old_value != imported.score_value:
                        await self._write_history(session, sheet, row, old_value, f"Excel导入覆盖：{filename}", user)
                # 只在「全表覆盖」时才清空未出现在 Excel 里的学生（见 ``_import_clears_absent``）。
                # 默认增量导入：保留未涉及学生的原有成绩，避免分批录入时互相抹掉。
                cleared = 0
                if _import_clears_absent(set(existing_scores), imported_students, overwrite=overwrite):
                    for student_id, row in existing_scores.items():
                        if student_id not in imported_students and row.score_value is not None:
                            await grade_repository.update(session, row, {"score_value": None, "updated_by": user.user_id})
                            cleared += 1
                    cleared_total += 1
                    scope_text = "全表覆盖导入"
                else:
                    scope_text = "增量导入（保留未涉及学生的原有成绩）"
                await self._audit(
                    session, sheet, user, "import",
                    f"Excel{scope_text}：{filename}，本次 {len(items)} 行"
                    f"{f'，清空 {cleared} 人' if cleared else ''}，批次{batch_id}",
                )
            await session.commit()
        return {
            "valid": True,
            "rows": len(parsed),
            "created": created,
            "updated": updated,
            "cleared": cleared_total,
            "mode": "overwrite" if overwrite else "incremental",
            "failed": 0,
            "batch_id": str(batch_id),
            "errors": [],
        }

    # ───────── 等级规则 ─────────
    async def get_rules(self, user: AuthenticatedUser) -> list[dict[str, Any]]:
        async with get_session_context() as session:
            org_id = resolve_write_org_id(user, None, PERM_VIEW)
            rows = await grade_repository.level_rules(session, org_id, _today())
            labels = await self._labels(session, "edu_score_level")
        return [
            {
                "id": str(row.id),
                "level_code": row.level_code,
                "level_label": row.level_label or labels.get(row.level_code, row.level_code),
                "min_score": float(row.min_score),
                "max_score": float(row.max_score),
                "valid_from": row.valid_from.isoformat(),
                "valid_to": row.valid_to.isoformat() if row.valid_to else None,
            }
            for row in rows
        ]

    async def save_rules(self, payload: ScoreLevelRulesWrite, user: AuthenticatedUser) -> list[dict[str, Any]]:
        ordered = self._validate_rules(payload)
        valid_from = payload.valid_from or _today()
        async with get_session_context() as session:
            labels = await self._labels(session, "edu_score_level")
            unknown = [item.level_code for item in ordered if labels and item.level_code not in labels]
            if unknown:
                raise AppException(f"等级无效：{'、'.join(unknown)}")
            org_id = resolve_write_org_id(user, None, PERM_CONFIG)
            await grade_repository.replace_level_rules(
                session,
                org_id,
                valid_from,
                [
                    EduScoreLevelRule(
                        org_id=org_id,
                        level_code=item.level_code,
                        level_label=item.level_label or labels.get(item.level_code),
                        min_score=item.min_score,
                        max_score=item.max_score,
                        valid_from=valid_from,
                        created_by=user.user_id,
                        updated_by=user.user_id,
                    )
                    for item in ordered
                ],
                user.user_id,
            )
            await session.commit()
        return await self.get_rules(user)

    # ───────── 学生 / 家长查看 ─────────
    async def mobile_results(self, user: AuthenticatedUser, student_id: UUID | None = None) -> dict[str, Any]:
        """移动端公共投影适配新统考来源，其他消费方可继续读取科目列表。"""
        from .exam_register_service import mobile_results
        result=await mobile_results(user,student_id)
        values=[]
        for exam in result['results']:
            for subject in exam['subjects']:
                mark=exam['scores'][subject['id']]
                values.append(dict(id=mark['mark_id'],sheet_id=exam['exam_id'],exam_name=exam['exam_name'],
                    term_name='',exam_type_label='统考',exam_type_code='',class_name=exam['class_name'],course_no='',course_name=subject['name'],
                    full_score=mark['full_score'],score_value=mark['score_value'],is_absent=mark['is_absent'],score_level_code=mark['level'],score_level_label=mark['level'],
                    published_at=exam['published_at'],followups=mark['followups'],items=mark['items']))
        return dict(students=result['students'],current_student_id=result['current_student_id'],results=values)



grade_service = GradeService()

__all__ = [
    "DEFAULT_LEVEL_RULES",
    "GradeService",
    "STATUS_LABELS",
    "grade_service",
    "_import_clears_absent",
]
