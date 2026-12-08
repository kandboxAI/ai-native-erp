"""教务报表服务：把 9 种报表装配成前端 ``reports/index.vue`` 需要的 ``{columns, rows}``。

权限口径：
- 考勤/成绩/联系方式类报表 → 需要 ``education:list``（路由层已校验），数据范围按学生收窄；
- 学费类报表（``student-fee`` / ``program-fee``）→ 额外需要 **``education:fee:view`` + ``ar_report:view``**，
  避免任课教师看到收费总额（需求 88）。
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from app.core.exceptions import AppException
from app.framework.db.session import get_session_context

from .report_repository import report_repository as repo

ZERO = Decimal("0")

PERM_LIST = "education:list"
PERM_FEE_VIEW = "education:fee:view"
PERM_FEE_REPORT = "ar_report:view"
PERM_FEE_EXPORT = "ar_report:export"

FEE_REPORTS = frozenset({"student-fee", "program-fee"})
REPORT_TYPES = (
    "absent",
    "monthly-attendance",
    "batch-attendance",
    "course-assessment",
    "final-grades",
    "plan-status",
    "student-fee",
    "program-fee",
    "contact",
)

MAX_DAYS = 31
MAX_ROWS = 3000


def _money(value) -> str:
    return f"{Decimal(str(value or 0)):.2f}"


def _text(value) -> str:
    return "" if value is None else str(value)


def _has(user, permission: str) -> bool:
    return permission in (user.permissions or [])


class EduReportService:
    # ─────────────────────────── 入口 ───────────────────────────

    async def report(
        self,
        report_type: str,
        user,
        *,
        export: bool = False,
        term_id=None,
        class_id=None,
        exam_id=None,
        start: date | None = None,
        end: date | None = None,
        status: str | None = None,
    ) -> dict:
        if report_type not in REPORT_TYPES:
            raise AppException(f"不支持的报表类型：{report_type}", status_code=400)
        if report_type in FEE_REPORTS:
            if not (_has(user, PERM_FEE_VIEW) and _has(user, PERM_FEE_REPORT)):
                raise AppException("无权查看收费报表", status_code=403)
            if export and not _has(user, PERM_FEE_EXPORT):
                raise AppException("无权导出收费报表", status_code=403)
        elif not _has(user, PERM_LIST):
            # 路由层放行「education:list 或 education:fee:view」，
            # 学费类报表以外的教务报表在这里补回 education:list 闸门。
            raise AppException("无权查看教务报表", status_code=403)

        async with get_session_context() as session:
            handlers = {
                "absent": self._absent,
                "monthly-attendance": self._monthly_attendance,
                "batch-attendance": self._batch_attendance,
                "course-assessment": self._course_assessment,
                "final-grades": self._final_grades,
                "plan-status": self._plan_status,
                "student-fee": self._student_fee,
                "program-fee": self._program_fee,
                "contact": self._contact,
            }
            return await handlers[report_type](
                session, user, term_id=term_id, class_id=class_id, exam_id=exam_id, start=start, end=end, status=status
            )

    # ─────────────────────────── 考勤 ───────────────────────────

    async def _absent(self, session, user, *, start=None, end=None, class_id=None, status=None, **_):
        labels = await repo.dict_map(session, "edu_attendance_status")
        statuses = (status,) if status else ("absent",)
        rows = await repo.attendance_rows(
            session, user, PERM_LIST, statuses=statuses, start=start, end=end, class_id=class_id
        )
        return {
            "columns": ["学生", "班级", "日期", "状态"],
            "rows": [
                [
                    _text(full_name),
                    _text(class_name),
                    _text(session_date),
                    labels.get(status_code, _text(status_code)),
                ]
                for status_code, session_date, _student_no, full_name, class_name in rows
            ],
        }

    async def _monthly_attendance(self, session, user, *, start=None, end=None, class_id=None, **_):
        today = date.today()
        start = start or today.replace(day=1)
        end = end or today
        if end < start:
            start, end = end, start
        if (end - start).days + 1 > MAX_DAYS:
            end = start + timedelta(days=MAX_DAYS - 1)
        days = [start + timedelta(days=offset) for offset in range((end - start).days + 1)]

        labels = await repo.dict_map(session, "edu_attendance_status")
        rows = await repo.attendance_rows(session, user, PERM_LIST, start=start, end=end, class_id=class_id)
        cells: dict[str, dict[date, str]] = {}
        info: dict[str, tuple[str, str]] = {}
        for status_code, session_date, student_no, full_name, class_name in rows:
            key = _text(student_no) or _text(full_name)
            info.setdefault(key, (_text(full_name), _text(class_name)))
            mark = labels.get(status_code, _text(status_code))
            cells.setdefault(key, {})[session_date] = mark[:1] if mark else "-"
        return {
            "columns": ["学生", "班级", *[day.isoformat() for day in days]],
            "rows": [
                [info[key][0], info[key][1], *[cells.get(key, {}).get(day, "-") for day in days]]
                for key in sorted(info, key=lambda item: (info[item][1], info[item][0]))
            ],
        }

    async def _batch_attendance(self, session, user, *, start=None, end=None, **_):
        rows = await repo.batch_attendance_rows(session, user, PERM_LIST, start=start, end=end)
        buckets: dict[str, dict[str, int]] = {}
        for class_name, status_code, count in rows:
            bucket = buckets.setdefault(_text(class_name), {"present": 0, "absent": 0, "on_leave": 0})
            if status_code in bucket:
                bucket[status_code] += int(count or 0)
            elif status_code == "late" or status_code == "early_leave":
                bucket["present"] += int(count or 0)
        return {
            "columns": ["班级", "出勤", "缺勤", "请假"],
            "rows": [
                [name, bucket["present"], bucket["absent"], bucket["on_leave"]]
                for name, bucket in sorted(buckets.items())
            ],
        }

    # ─────────────────────────── 成绩 ───────────────────────────

    async def _course_assessment(self, session, user, *, term_id=None, exam_id=None, **_):
        labels = await repo.dict_map(session, "edu_score_level")
        rows = await repo.score_rows(session, user, PERM_LIST, term_id=term_id, exam_id=exam_id)
        return {
            "columns": ["课程", "学生", "班级", "考试", "得分", "满分", "等级"],
            "rows": [
                [
                    _text(course_name),
                    _text(full_name),
                    _text(class_name),
                    _text(exam_name),
                    "缺考" if is_absent else _text(score_value and _money(score_value).rstrip("0").rstrip(".")),
                    _text(full_score and _money(full_score).rstrip("0").rstrip(".")),
                    labels.get(level_code, _text(level_code)),
                ]
                for score_value, level_code, is_absent, _no, full_name, course_name, exam_name, _day, full_score, _st, class_name, _major in rows
            ],
        }

    async def _final_grades(self, session, user, *, term_id=None, exam_id=None, **_):
        labels = await repo.dict_map(session, "edu_score_level")
        rows = await repo.score_rows(session, user, PERM_LIST, term_id=term_id, exam_id=exam_id)
        return {
            "columns": ["学生", "专业", "课程", "班级", "总分", "满分", "等级"],
            "rows": [
                [
                    _text(full_name),
                    _text(major_name),
                    _text(course_name),
                    _text(class_name),
                    "缺考" if is_absent else _text(score_value and _money(score_value).rstrip("0").rstrip(".")),
                    _text(full_score and _money(full_score).rstrip("0").rstrip(".")),
                    labels.get(level_code, _text(level_code)),
                ]
                for score_value, level_code, is_absent, _no, full_name, course_name, _exam, _day, full_score, _st, class_name, major_name in rows
            ],
        }

    async def _plan_status(self, session, user, *, term_id=None, **_):
        rows = await repo.exam_plan_rows(session, user, PERM_LIST, term_id=term_id)
        return {
            "columns": ["考试计划", "课程", "班级", "日期", "已录成绩"],
            "rows": [
                [_text(exam_name), _text(course_name), _text(class_name), _text(day), int(entered or 0)]
                for exam_name, course_name, class_name, day, entered in rows
            ],
        }

    # ─────────────────────────── 学费 ───────────────────────────

    async def _student_fee(self, session, user, *, term_id=None, **_):
        rows = await repo.student_fee_rows(session, user, PERM_FEE_VIEW, term_id=term_id)
        return {
            "columns": ["学号", "学生", "班级", "专业", "应收", "减免", "已收", "未收", "缴费状态"],
            "rows": [
                [
                    _text(student_no),
                    _text(full_name),
                    _text(class_name) or "未分班",
                    _text(major_name) or "未分专业",
                    _money(total),
                    _money(adjusted),
                    _money(paid),
                    _money(balance),
                    "已结清" if Decimal(str(balance or 0)) <= ZERO else "欠费",
                ]
                for student_no, full_name, class_name, major_name, total, adjusted, paid, balance in rows
            ],
        }

    async def _program_fee(self, session, user, *, term_id=None, **_):
        rows = await repo.program_fee_rows(session, user, PERM_FEE_VIEW, term_id=term_id)
        result = []
        for major_name, student_count, total, adjusted, paid, balance in rows:
            total_dec = Decimal(str(total or 0))
            result.append(
                [
                    _text(major_name) or "未分专业",
                    int(student_count or 0),
                    _money(total),
                    _money(adjusted),
                    _money(paid),
                    _money(balance),
                    f"{float(Decimal(str(paid or 0)) / total_dec) * 100:.1f}%" if total_dec > ZERO else "0.0%",
                ]
            )
        return {"columns": ["专业", "学生数", "应收合计", "减免合计", "已收合计", "未收合计", "缴费完成率"], "rows": result}

    # ─────────────────────────── 联系方式 ───────────────────────────

    async def _contact(self, session, user, *, class_id=None, **_):
        rows = await repo.contact_rows(session, user, PERM_LIST, class_id=class_id)
        return {
            "columns": ["学号", "学生", "学生手机", "班级", "监护人", "监护人电话"],
            "rows": [
                [
                    _text(student_no),
                    _text(full_name),
                    _text(phone),
                    _text(class_name),
                    _text(guardian_name) if guardian_id else "未登记",
                    _text(guardian_phone_value),
                ]
                for student_no, full_name, phone, class_name, guardian_id, guardian_name, guardian_phone_value in rows
            ],
        }


service = EduReportService()

__all__ = ["EduReportService", "service", "REPORT_TYPES"]
