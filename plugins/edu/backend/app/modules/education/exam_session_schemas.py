"""排考（需求 3 / B-3）请求模型。"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from uuid import UUID
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


def _positive_int(value):
    """pydantic 的 ``int`` 收小数会 422，数值入口统一做四舍五入。"""
    if isinstance(value, float):
        return int(round(value))
    if isinstance(value, str) and value.strip().replace(".", "", 1).isdigit():
        return int(round(float(value)))
    return value


class ExamSessionWrite(BaseModel):
    """单个考试场次的排考（手工排定 / 修改）。"""

    exam_id: UUID
    offering_id: UUID
    session_date: date
    start_slot_id: UUID
    consecutive_periods: int = Field(default=1, ge=1, le=8)
    room_id: UUID | None = None
    invigilator_teacher_id: UUID | None = Field(
        default=None, description="不传则自动取该开课计划的主讲教师"
    )
    full_score: Decimal = Field(default=Decimal("100"), gt=0, le=1000)
    remark: str | None = Field(default=None, max_length=500)
    schedule_source_key: Literal['formal_calendar', 'legacy_weekly', 'approved_actual'] = 'formal_calendar'
    school_timezone: str | None = Field(default=None, max_length=100)

    @model_validator(mode='after')
    def require_actual_timezone(self):
        if self.schedule_source_key == 'approved_actual' and not self.school_timezone:
            raise ValueError('使用批准实际课次排考时须显式提供学校时区')
        return self

    _round_periods = field_validator("consecutive_periods", mode="before")(_positive_int)


class ExamSessionAutoPlan(BaseModel):
    """一键排考：把一次考试按一节课铺到考试时间窗内。

    需求原文「将考试时间段按一节课排入课表」——``slot_ids`` 为空表示由服务层按
    「当天该班占用最少」自动挑节次；指定后只在此范围内挑。
    """

    exam_id: UUID
    schedule_source_key: Literal['formal_calendar', 'legacy_weekly', 'approved_actual'] = 'formal_calendar'
    school_timezone: str | None = Field(default=None, max_length=100)

    @model_validator(mode='after')
    def require_actual_timezone(self):
        if self.schedule_source_key == 'approved_actual' and not self.school_timezone:
            raise ValueError('使用批准实际课次排考时须显式提供学校时区')
        return self
    start_date: date | None = Field(default=None, description="不传取考试开始日期")
    end_date: date | None = Field(default=None, description="不传取考试结束日期")
    slot_ids: list[UUID] | None = Field(default=None, description="可用的开始节次；为空表示全部可排节次")
    room_ids: list[UUID] | None = Field(default=None, description="可用考场；为空表示按班级固定教室/任意可用场地")
    full_score: Decimal = Field(default=Decimal("100"), gt=0, le=1000)
    invigilator_teacher_id: UUID | None = None
    offering_ids: list[UUID] | None = Field(default=None, description="限定排考的开课计划；为空表示本次考试范围内全部")
    generate_sheets: bool = Field(default=True, description="是否同时生成成绩单（需求：自动生成考试成绩）")
    overwrite: bool = Field(default=False, description="已排定的场次是否覆盖重排")


class ExamSessionQuery(BaseModel):
    exam_id: UUID | None = None
    offering_id: UUID | None = None
    from_date: date | None = None
    to_date: date | None = None
    status_code: str | None = None
    # 排考一次可产生数十上百行（一门课一场），列表必须分页；
    # 上限 200 与 materials/items 同档，其余主数据一律 100。
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=200)

    _round_page = field_validator("page", "page_size", mode="before")(_positive_int)


class ExamSessionStatusWrite(BaseModel):
    status_code: str = Field(..., max_length=64, description="字典 edu_exam_session_status")
    remark: str | None = Field(default=None, max_length=500)


__all__ = [
    "ExamSessionAutoPlan",
    "ExamSessionQuery",
    "ExamSessionStatusWrite",
    "ExamSessionWrite",
]
