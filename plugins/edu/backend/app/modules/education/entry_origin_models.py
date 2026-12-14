"""EDU显式新流程的首次来源；不由旧发布或复制自动生成。"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import ForeignKeyConstraint, Index, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field, created_at_field, flex_form_field, id_field, org_field,
    updated_at_field,
)


class EduScheduleEntryOrigin(SQLModel, table=True):
    """一行是一个课表条目在一个教学模板日的不可覆盖首次来源。"""

    __tablename__ = "edu_sched_entry_origin"
    __table_args__ = (
        UniqueConstraint("org_id", "entry_id", "planned_date"),
        UniqueConstraint("plan_id", "origin_entry_id", "origin_date"),
        ForeignKeyConstraint(
            ["org_id", "origin_entry_id", "origin_date"],
            ["edu_sched_entry_origin.org_id", "edu_sched_entry_origin.entry_id",
             "edu_sched_entry_origin.planned_date"],
            name="fk_edu_sched_entry_origin_org_id_origin_entry_id_origin_date", ondelete="RESTRICT",
        ),
        Index("idx_edu_sched_entry_origin_origin_entry_id_origin_date",
              "origin_entry_id", "origin_date"),
        {"comment": "首次课次来源：一行为一个真实条目在一个教学模板日的直接首次锚；只显式登记，不覆盖或删除。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    plan_id: UUID = Field(foreign_key="edu_sched_plan.id", ondelete="RESTRICT",
                          nullable=False, sa_column_kwargs={"comment": "当前课表方案；与条目所属方案一致，用于同版同锚唯一约束"})
    entry_id: UUID = Field(foreign_key="edu_sched_entry.id", ondelete="RESTRICT", index=True,
                           nullable=False, sa_column_kwargs={"comment": "当前真实课表条目，引用edu_sched_entry"})
    planned_date: date = Field(nullable=False, sa_column_kwargs={"comment": "当前条目的教学模板日期；不是校历执行日或调课目标日"})
    origin_entry_id: UUID = Field(foreign_key="edu_sched_entry.id", ondelete="RESTRICT",
                                  nullable=False, sa_column_kwargs={"comment": "首次根条目；引用edu_sched_entry及同组织已登记的自映射根"})
    origin_date: date = Field(nullable=False, sa_column_kwargs={"comment": "首次教学模板日期；与首次根条目共同确定稳定课次身份"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("登记人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user；本能力不提供覆盖修改", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
