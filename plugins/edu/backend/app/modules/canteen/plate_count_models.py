"""餐后点盘登记；每个组织、日期和餐次保留一份总数。"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field, created_at_field, flex_form_field, id_field,
    org_field, updated_at_field,
)


class CanteenPlateCount(SQLModel, table=True):
    __tablename__ = "fac_canteen_plate_count"
    __table_args__ = (
        UniqueConstraint("org_id", "service_date", "meal_type_code",
                         name="uk_fac_canteen_plate_count_org_date_meal"),
        CheckConstraint("plate_count >= 0", name="plate_count_nonnegative"),
        CheckConstraint("revision > 0", name="revision_positive"),
        {"comment": "食堂点盘登记：一行为一个组织某日某餐的盘子总数；一盘折算一就餐人次，不做跨餐人员去重。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    service_date: date = Field(nullable=False, sa_column_kwargs={"comment": "就餐日期；按北京时间登记"})
    meal_type_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": "供餐餐次；字典 meal_type"})
    plate_count: int = Field(nullable=False, sa_column_kwargs={"comment": "盘子总数（个）；一盘折算一就餐人次，0表示已填报无人就餐"})
    revision: int = Field(default=1, nullable=False, sa_column_kwargs={"comment": "记录修订号；每次修改递增，用于阻止并发覆盖"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用 sys_user.id", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用 sys_user.id", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
