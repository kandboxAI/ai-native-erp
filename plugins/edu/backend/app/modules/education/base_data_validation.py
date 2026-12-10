"""基础数据的业务规则校验（service 层，不改数据库结构）。

为什么放在 service 层而不是数据库 CHECK：
- 数据库 CHECK 报错是英文的 SQL 异常，对教务不可读；
- 现有数据可能已违反新规则，加 CHECK 会让**存量数据也无法修改**；
- 迁移脚本还没纳入 Git（增量迁移不提交），每加一个 CHECK 都要动迁移链。

所以规则一律在 service 层做，返回中文提示。

规则来源：基础数据表结构优化方案（学年/学期/课程/班级四类）。
"""

from __future__ import annotations

from datetime import date
from typing import Any

from app.core.exceptions import AppException
from app.framework.db.session import get_session_context


# ─────────────────────────── 学年 ───────────────────────────


def validate_academic_year(payload: dict[str, Any]) -> None:
    """学年：日期区间合法、编号非空。"""
    start = payload.get("start_date")
    end = payload.get("end_date")
    if start and end and start > end:
        raise AppException("学年开始日期不能晚于结束日期")
    no = str(payload.get("academic_year_no") or "").strip()
    if not no:
        raise AppException("学年编号不能为空")
    if len(no) > 32:
        raise AppException("学年编号长度不能超过 32 个字符")


# ─────────────────────────── 学期 ───────────────────────────


def validate_term(payload: dict[str, Any]) -> None:
    """学期：日期区间合法、term_no/teaching_weeks 为正。"""
    start = payload.get("start_date")
    end = payload.get("end_date")
    if start and end and start > end:
        raise AppException("学期开始日期不能晚于结束日期")

    term_no = payload.get("term_no")
    if term_no is not None:
        try:
            if int(term_no) <= 0:
                raise AppException("学期序号必须大于 0")
        except (TypeError, ValueError) as exc:
            raise AppException("学期序号必须是正整数") from exc

    weeks = payload.get("teaching_weeks")
    if weeks is not None:
        try:
            if int(weeks) <= 0:
                raise AppException("教学周数必须大于 0")
        except (TypeError, ValueError) as exc:
            raise AppException("教学周数必须是正整数") from exc


async def validate_term_within_year(payload: dict[str, Any], org_id, *, session=None) -> None:
    """保存使用调用者事务并锁定学年；保留既有同租户跨校区共享规则。"""
    if session is None:
        # Compatibility for existing direct callers. Save always supplies session.
        async with get_session_context() as owned_session:
            await validate_term_within_year(payload, org_id, session=owned_session)
        return
    from .academic_period_repository import lock_year
    year_id = payload.get("academic_year_id")
    start, end = payload.get("start_date"), payload.get("end_date")
    if not year_id or start is None or end is None:
        raise AppException("请完整填写学年和学期起止日期", status_code=422)
    year = await lock_year(session, year_id)
    if year is None:
        raise AppException("所属学年不存在或已删除，请重新选择", status_code=409)
    if start < year.start_date or end > year.end_date:
        raise AppException("学期日期必须在所属学年的起止日期内", status_code=409)


async def validate_single_current_term(org_id, term_id, *, session=None) -> None:
    """在保存事务中检查当前学期；组织写锁由 interval_conflict 持有。"""
    if session is None:
        async with get_session_context() as owned_session:
            await validate_single_current_term(org_id, term_id, session=owned_session)
        return
    from .academic_period_repository import has_current_term
    if await has_current_term(session, org_id, term_id):
        raise AppException("当前已有学期被设为「当前学期」，请先取消其当前标记", status_code=409)


async def validate_year_children(payload, item_id, *, session):
    if item_id is None:
        return
    from .academic_period_repository import has_incompatible_term
    conflict = await has_incompatible_term(session, item_id, payload)
    if conflict is None:
        raise AppException("学年不存在或已删除", status_code=404)
    if conflict:
        raise AppException("学年调整会使已有学期的日期或组织引用失效，请先处理关联学期", status_code=409)


# ─────────────────────────── 课程 ───────────────────────────


def validate_course(payload: dict[str, Any]) -> None:
    """课程：编号/名称非空、连排节数为正。"""
    no = str(payload.get("course_no") or "").strip()
    if not no:
        raise AppException("课程编号不能为空")
    name = str(payload.get("course_name") or "").strip()
    if not name:
        raise AppException("课程名称不能为空")

    periods = payload.get("default_consecutive_periods")
    if periods is not None:
        try:
            if int(periods) <= 0:
                raise AppException("默认连排节数必须大于 0")
        except (TypeError, ValueError) as exc:
            raise AppException("默认连排节数必须是正整数") from exc


# ─────────────────────────── 班级 ───────────────────────────


def validate_class(payload: dict[str, Any]) -> None:
    """班级：编号/名称非空、届别格式、班级类型默认行政班。

    ``class_type_code`` 迁移期保留，但新建统一按 ``administrative``（行政班）。
    """
    no = str(payload.get("class_no") or "").strip()
    if not no:
        raise AppException("班级编号不能为空")
    name = str(payload.get("class_name") or "").strip()
    if not name:
        raise AppException("班级名称不能为空")

    cohort = str(payload.get("cohort") or "").strip()
    if cohort and not cohort.isdigit():
        raise AppException("届别必须是 4 位年份（如 2024），不能填文字")

    if not payload.get("class_type_code"):
        payload["class_type_code"] = "administrative"


# ─────────────────────────── 分发入口 ───────────────────────────

def validate_time_slot(payload: dict[str, Any]) -> None:
    start, end = payload.get("start_time"), payload.get("end_time")
    if start is None or end is None:
        return
    # 起床、熄灯等非排课作息可记录一个时间点；教学节次必须有正时长。
    point_marker = not payload.get("is_schedulable", True) and not payload.get("is_teaching", True)
    if start > end or (start == end and not point_marker):
        raise AppException("教学节次结束时间必须晚于开始时间；非排课作息可记录时间点")

_ENTITY_VALIDATORS = {
    "academicYear": validate_academic_year,
    "term": validate_term,
    "course": validate_course,
    "class": validate_class,
}

# 需要额外查库的跨字段校验
_ASYNC_VALIDATORS = {
    "term": validate_term_within_year,
}


async def validate_base_entity(
    entity: str, payload: dict[str, Any], *, org_id=None, item_id=None, session=None
) -> None:
    """基础数据保存前的统一校验入口。

    在 :meth:`EducationService.save` 写入前调用。**不修改数据库结构**，
    全部以中文提示返回。
    """
    validator = _ENTITY_VALIDATORS.get(entity)
    if validator is not None:
        validator(payload)

    async_validator = _ASYNC_VALIDATORS.get(entity)
    if async_validator is not None:
        await async_validator(payload, org_id, session=session)

    # 「当前学期」单例：新增/修改都要查冲突
    if entity == "term" and payload.get("is_current"):
        if org_id is not None:
            await validate_single_current_term(org_id, item_id, session=session)

    if entity == "academicYear" and item_id is not None:
        if session is None:
            async with get_session_context() as owned_session:
                await validate_year_children(payload, item_id, session=owned_session)
        else:
            await validate_year_children(payload, item_id, session=session)
