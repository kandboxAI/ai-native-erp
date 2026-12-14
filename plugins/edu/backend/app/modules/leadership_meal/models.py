"""领导陪餐记录与受保护照片。"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Index, Text, text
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


class LeadershipMealRecord(SQLModel, table=True):
    __tablename__ = "edu_safe_leadership_meal"
    __table_args__ = (
        Index(
            "uk_edu_safe_leadership_meal_submitter_date_meal",
            "org_id",
            "created_by",
            "service_date",
            "meal_type_code",
            unique=True,
            postgresql_where=text("deleted_at is null"),
        ),
        {"comment": "领导午餐、晚餐陪餐打卡记录"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    service_date: date = Field(nullable=False, index=True, sa_column_kwargs={"comment": '供餐日期'})
    meal_type_code: str = Field(max_length=16, nullable=False, index=True, sa_column_kwargs={"comment": '餐次；字典 meal_type'})
    leader_names: str = Field(max_length=500, nullable=False, sa_column_kwargs={"comment": '陪餐人员姓名快照；敏感：个人信息'})
    location_id: UUID | None = Field(
        default=None, foreign_key="md_location.id", ondelete="RESTRICT", index=True,
        sa_column_kwargs={"comment": "就餐位置；引用 md_location.id；历史记录可为空，不按旧地点文本自动关联"},
    )
    dining_location: str | None = Field(default=None, max_length=200, sa_column_kwargs={"comment": "历史就餐地点快照；停止采集，仅保留旧记录，不再由接口返回"})
    school_name_snapshot: str | None = Field(default=None, max_length=128,
        sa_column_kwargs={"comment": "学校名称；快照：提交时 org_id 对应组织名称；历史未记录时为空"})
    menu_plan_id: UUID | None = Field(default=None, foreign_key="fac_canteen_procurement_plan.id", ondelete="RESTRICT",
        sa_column_kwargs={"comment": "本次食品来源食谱计划；引用 fac_canteen_procurement_plan.id；无食谱手填及历史记录为空"})
    food_names_snapshot: str | None = Field(default=None, sa_type=Text,
        sa_column_kwargs={"comment": "陪餐食品名称汇总；按选择顺序以换行连接食品明细名称快照；历史未记录时为空；自由文本默认不向 AI 发布"})
    dining_summary: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": '陪餐情况说明；自由文本，默认不向 AI 发布'})
    issues: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": '发现问题；自由文本，默认不向 AI 发布'})
    reporter_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '提交时填报人姓名快照；敏感：个人信息'})
    submitted_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": '提交时间'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("填报人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class LeadershipMealLeader(SQLModel, table=True):
    __tablename__ = "edu_safe_leadership_meal_leader"
    __table_args__ = (
        Index("uk_edu_safe_leadership_meal_leader_record_id_user_id", "record_id", "user_id", unique=True),
        {"comment": "领导陪餐参与账号：一行代表一条陪餐记录中的一位领导，保留提交时姓名和选择顺序"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    record_id: UUID = Field(foreign_key="edu_safe_leadership_meal.id", ondelete="CASCADE",
        nullable=False, sa_column_kwargs={"comment": "陪餐记录；引用 edu_safe_leadership_meal.id"})
    user_id: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", index=True,
        nullable=False, sa_column_kwargs={"comment": "陪餐领导租户账号；引用 sys_user.id"})
    user_name_snapshot: str = Field(max_length=128, nullable=False,
        sa_column_kwargs={"comment": "陪餐领导姓名；快照：提交时账号显示名称；敏感：个人信息"})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "选择顺序，从零开始"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class LeadershipMealFood(SQLModel, table=True):
    __tablename__ = "edu_safe_leadership_meal_food"
    __table_args__ = (
        Index("uk_edu_safe_leadership_meal_food_record_id_sort_no", "record_id", "sort_no", unique=True),
        Index("uk_edu_safe_leadership_meal_food_record_id_recipe_id", "record_id", "recipe_id", unique=True),
        {"comment": "陪餐食品明细：一行表示一次陪餐选择的一种食谱食品或无食谱时手填的一种食品"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT", index=False)
    record_id: UUID = Field(foreign_key="edu_safe_leadership_meal.id", ondelete="CASCADE", nullable=False,
        sa_column_kwargs={"comment": "所属陪餐记录；引用 edu_safe_leadership_meal.id"})
    recipe_id: UUID | None = Field(default=None, foreign_key="fac_canteen_recipe.id", ondelete="RESTRICT", index=True,
        sa_column_kwargs={"comment": "来源菜谱；引用 fac_canteen_recipe.id；无食谱手填时为空"})
    food_name_snapshot: str = Field(max_length=200, nullable=False,
        sa_column_kwargs={"comment": "食品名称；快照：当餐食谱名称或手填名称；自由文本默认不向 AI 发布"})
    sort_no: int = Field(nullable=False, sa_column_kwargs={"comment": "食品顺序，从零开始"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


__all__ = ["LeadershipMealRecord", "LeadershipMealLeader", "LeadershipMealFood"]

