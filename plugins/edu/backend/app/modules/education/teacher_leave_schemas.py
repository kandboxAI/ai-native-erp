"""教师请假（需求 4 / B-4）请求模型。

与学生请假（``student_leave`` 模块）**完全独立**：主体是教师、审批是教务科单级、
受影响的是课次而不是学生考勤。
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.db.pagination import PageParams
from app.framework.datetime_local import to_local_datetime

MAX_LEAVE_DAYS = Decimal("365")


def _strip(value):
    return value.strip() if isinstance(value, str) else value


class TeacherLeaveCreate(BaseModel):
    """发起请假。``items`` 可不传——由服务层按课表自动展开受影响课次。"""

    leave_type_code: str = Field(..., min_length=1, max_length=64, description="字典 edu_teacher_leave_type")
    from_at: datetime
    to_at: datetime
    reason: str = Field(..., min_length=1, max_length=1000)
    attachment_file_id: UUID | None = None
    items: list[TeacherLeaveItemWrite] | None = Field(
        default=None,
        description="受影响课次；不传则由服务层按已发布课表自动展开",
    )

    _strip_reason = field_validator("reason", mode="before")(_strip)

    @model_validator(mode="after")
    def _check_range(self) -> "TeacherLeaveCreate":
        # 入参时间可能是 naive（前端不传时区），统一按上海墙钟解释，否则比较会抛 TypeError
        start, end = to_local_datetime(self.from_at), to_local_datetime(self.to_at)
        if end <= start:
            raise ValueError("结束时间必须晚于开始时间")
        if (end - start).days > int(MAX_LEAVE_DAYS):
            raise ValueError("单次请假不能超过 365 天")
        return self


class TeacherLeaveItemWrite(BaseModel):
    """一节受影响课次的处置安排。"""

    schedule_entry_id: UUID
    occurrence_date: date
    occurrence_date_source: str = Field(default="scheduled", max_length=32)
    arrange_code: str = Field(default="pending", max_length=64, description="字典 edu_teacher_leave_arrange")
    substitute_teacher_id: UUID | None = None
    is_required: bool = True
    remark: str | None = Field(default=None, max_length=500)

    _strip_remark = field_validator("remark", mode="before")(_strip)

    @model_validator(mode="after")
    def _check_arrange(self) -> "TeacherLeaveItemWrite":
        if self.arrange_code == "substitute" and self.substitute_teacher_id is None:
            self.arrange_code = "pending"
        if self.arrange_code != "substitute" and self.substitute_teacher_id is not None:
            raise ValueError("只有代课方式才能指定代课教师")
        return self


class TeacherLeaveItemsWrite(BaseModel):
    """批量安排受影响课次的代课（教务科在审批前后都用它）。"""

    items: list[TeacherLeaveItemWrite] = Field(..., min_length=1, max_length=100)


class TeacherLeaveReview(BaseModel):
    """教务科单级审批。驳回必须填原因。"""

    approved: bool
    review_note: str | None = Field(default=None, max_length=500)

    _strip_note = field_validator("review_note", mode="before")(_strip)

    @model_validator(mode="after")
    def _need_note(self) -> "TeacherLeaveReview":
        if not self.approved and not (self.review_note or "").strip():
            raise ValueError("驳回时必须填写原因")
        return self


class TeacherLeaveQuery(PageParams):
    status_code: str | None = Field(default=None, max_length=64, description="字典 edu_teacher_leave_status")
    leave_type_code: str | None = Field(default=None, max_length=64)
    teacher_id: UUID | None = None
    from_date: date | None = None
    to_date: date | None = None
    mine: bool = Field(default=False, description="只看本人请假")


class SubstituteRecommendQuery(BaseModel):
    schedule_entry_id: UUID
    occurrence_date: date
    exclude_teacher_id: UUID | None = Field(
        default=None, description="被代课教师（请假人）；不传则由服务层按课次实际任课教师推断"
    )
    limit: int = Field(default=10, ge=1, le=50)


__all__ = [
    "MAX_LEAVE_DAYS",
    "SubstituteRecommendQuery",
    "TeacherLeaveCreate",
    "TeacherLeaveItemWrite",
    "TeacherLeaveItemsWrite",
    "TeacherLeaveQuery",
    "TeacherLeaveReview",
]
