"""排考实体（需求 3 / B-3 的「与排课系统联动排考」）。

需求原文：「与排课系统联动排考，将**考试时间段按一节课排入课表**并**自动生成考试成绩单**。」

为什么单独立表而不是给 ``edu_exam`` 加几列
--------------------------------------------
``edu_exam`` 是「一次考试」（考试类型、名称、起止日期、考试范围），全校/全年级一次只有一行；
而排考的对象是「**某开课计划在某天的某个节次**」——一门课一个班就有一场，
30 个班同一场考试就是 30 行，行级信息（日期、节次、考场、监考人、对应成绩单）
挂在考试头上无处安放，硬加列要么建一堆可空列，要么把一行拆成一堆 ``exam_id`` 相同的胖行。

因此：

- ``edu_exam``（既有，不动）：一次考试的范围与时间窗；
- ``edu_exam_session``（本文件）：一行为「某开课计划在一次考试中的一场」，
  持有日期、节次、考场、监考教师，并回指自动生成的成绩单 ``score_sheet_id``。

排考与课表的关系
----------------
- 考试**占用课表的一个节次**：排考时按「一节课」落位，并与**已发布课表**做冲突校验
  （班级 / 教师 / 考场在该节次都不能已有安排），所以考试天然是「按一节课排入课表」；
- 排考**不改写**已发布课表：``edu_sched_entry`` 是「每周固定」的常态课表，
  考试是某一天的临时安排，写进去会污染常态课表与工资课时口径；
- 监考教师默认取该开课计划的主讲教师，可在排考时改派。
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Index, Numeric, Text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    created_at_field,
    deleted_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
)


class EduExamSession(SQLModel, table=True):
    """考试场次：一行为某开课计划在一次考试中的一场考试安排。"""

    __tablename__ = "edu_exam_session"
    __table_args__ = (
        Index("uk_edu_exam_session_exam_id_offering_id", "exam_id", "offering_id", unique=True),
        Index(
            "uk_edu_exam_session_org_id_session_date_start_slot_id_room_id",
            "org_id",
            "session_date",
            "start_slot_id",
            "room_id",
            unique=True,
        ),
        Index("idx_edu_exam_session_session_date", "org_id", "session_date"),
        {'comment': '考试场次：一行为某开课计划在一次考试中的一场安排。考试按一节课占位，'
                    '与已发布课表做冲突校验；生成成绩单后回指 edu_exam_score_sheet。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    exam_id: UUID = Field(
        foreign_key="edu_exam.id", index=True, nullable=False,
        sa_column_kwargs={'comment': '考试；一次考试下每个开课计划至多一场'},
    )
    offering_id: UUID = Field(
        foreign_key="edu_sched_course_offering.id", index=True, nullable=False,
        sa_column_kwargs={'comment': '开课计划；班级、课程、教师都从这里获得，不冗余'},
    )
    session_date: date = Field(
        nullable=False,
        sa_column_kwargs={'comment': '考试日期；必须落在 edu_exam 的起止日期内'},
    )
    start_slot_id: UUID = Field(
        foreign_key="edu_time_slot.id", index=True, nullable=False,
        sa_column_kwargs={'comment': '开始节次；需求「考试时间段按一节课排入课表」，固定占 1 节'},
    )
    consecutive_periods: int = Field(
        default=1, nullable=False,
        sa_column_kwargs={'comment': '占用节数；默认 1 节（按一节课排入课表），特殊长考可放宽'},
    )
    room_id: UUID | None = Field(
        default=None, foreign_key="edu_room.id", index=True, nullable=True,
        sa_column_kwargs={'comment': '考场；为空表示沿用班级固定教室'},
    )
    invigilator_teacher_id: UUID | None = Field(
        default=None, foreign_key="edu_teacher.id", index=True, nullable=True,
        sa_column_kwargs={'comment': '监考教师；默认取开课计划主讲教师'},
    )
    full_score: Decimal = Field(
        sa_type=Numeric(18, 2), nullable=False,
        sa_column_kwargs={'comment': '满分；自动生成成绩单时快照进去，之后改标准不影响已生成的成绩单'},
    )
    score_sheet_id: UUID | None = Field(
        default=None, foreign_key="edu_exam_score_sheet.id", index=True, nullable=True,
        sa_column_kwargs={'comment': '自动生成的成绩单；为空表示尚未生成'},
    )
    status_code: str = Field(
        max_length=64, nullable=False, default="draft",
        sa_column_kwargs={'comment': '状态；字典 edu_exam_session_status。'
                                     'draft=草稿、scheduled=已排定、in_progress=进行中、closed=已结束、cancelled=已取消'},
    )
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


__all__ = ["EduExamSession"]