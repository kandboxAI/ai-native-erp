"""食堂菜谱采购计划表模型。

食材主数据继续复用 ``md_item``；本模块只补充食材营养、可食率和采购换算等食堂属性。
计划中的菜单、采购量和营养结果以 JSONB 快照保存，避免后续修改基础配方时污染历史计划。
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, ForeignKeyConstraint, Index, Numeric, Text, column, func, text
from sqlalchemy.dialects.postgresql import JSONB, ExcludeConstraint
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    bool_field,
    created_at_field,
    deleted_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
    utc_now,
)


class CanIngredientProfile(SQLModel, table=True):
    """食材营养与采购参数；与唯一物料主数据一一对应。"""

    __tablename__ = "fac_canteen_ingredient_profile"
    __table_args__ = (
        Index("uk_fac_canteen_ingredient_profile_item_id", "item_id", unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "食材营养与采购参数；营养值按每100克可食部分记录。"},
    )

    id: UUID = id_field()
    item_id: UUID = Field(foreign_key="md_item.id", index=True, nullable=False, sa_column_kwargs={"comment": "物料"})
    food_category: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "食材分类"})
    edible_rate: Decimal = Field(default=Decimal("1"), sa_type=Numeric(8, 5), nullable=False, sa_column_kwargs={"comment": "可食率；0至1"})
    loss_rate: Decimal = Field(default=Decimal("0"), sa_type=Numeric(8, 5), nullable=False, sa_column_kwargs={"comment": "加工损耗率；0至1"})
    purchase_rounding_jin: Decimal = Field(default=Decimal("1"), sa_type=Numeric(10, 3), nullable=False, sa_column_kwargs={"comment": "散称采购向上取整步长（斤）"})
    stock_unit_to_kg: Decimal = Field(default=Decimal("1"), sa_type=Numeric(12, 6), nullable=False, sa_column_kwargs={"comment": "一个库存基本单位折合千克"})
    is_whole_package_purchase: bool = bool_field("是否按整包装采购；历史档案默认沿用原取整步长")
    manual_purchase_price: Decimal | None = Field(default=None, sa_type=Numeric(18, 2), nullable=True, sa_column_kwargs={"comment": "手工采购价；元/库存基本单位；价格优先级最高"})
    energy_kcal: Decimal | None = Field(default=None, sa_type=Numeric(12, 3), nullable=True, sa_column_kwargs={"comment": "能量 kcal/100g"})
    protein_g: Decimal | None = Field(default=None, sa_type=Numeric(12, 3), nullable=True, sa_column_kwargs={"comment": "蛋白质 g/100g"})
    fat_g: Decimal | None = Field(default=None, sa_type=Numeric(12, 3), nullable=True, sa_column_kwargs={"comment": "脂肪 g/100g"})
    carbohydrate_g: Decimal | None = Field(default=None, sa_type=Numeric(12, 3), nullable=True, sa_column_kwargs={"comment": "碳水化合物 g/100g"})
    calcium_mg: Decimal | None = Field(default=None, sa_type=Numeric(12, 3), nullable=True, sa_column_kwargs={"comment": "钙 mg/100g"})
    iron_mg: Decimal | None = Field(default=None, sa_type=Numeric(12, 3), nullable=True, sa_column_kwargs={"comment": "铁 mg/100g"})
    zinc_mg: Decimal | None = Field(default=None, sa_type=Numeric(12, 3), nullable=True, sa_column_kwargs={"comment": "锌 mg/100g"})
    vitamin_a_ug: Decimal | None = Field(default=None, sa_type=Numeric(12, 3), nullable=True, sa_column_kwargs={"comment": "维生素A μgRAE/100g"})
    vitamin_b1_mg: Decimal | None = Field(default=None, sa_type=Numeric(12, 3), nullable=True, sa_column_kwargs={"comment": "维生素B1 mg/100g"})
    vitamin_b2_mg: Decimal | None = Field(default=None, sa_type=Numeric(12, 3), nullable=True, sa_column_kwargs={"comment": "维生素B2 mg/100g"})
    vitamin_c_mg: Decimal | None = Field(default=None, sa_type=Numeric(12, 3), nullable=True, sa_column_kwargs={"comment": "维生素C mg/100g"})
    dietary_fiber_g: Decimal | None = Field(default=None, sa_type=Numeric(12, 3), nullable=True, sa_column_kwargs={"comment": "膳食纤维 g/100g"})
    nutrient_source: str | None = Field(default=None, max_length=255, nullable=True, sa_column_kwargs={"comment": "营养数据来源"})
    is_nutrition_complete: bool = bool_field("营养数据是否完整", default=False)
    is_active: bool = bool_field("是否启用", default=True)
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={"comment": "备注"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class CanIngredientAnalysisJob(SQLModel, table=True):
    """租户共享食材的后台营养分析任务。"""

    __tablename__ = "fac_canteen_ingredient_analysis_job"
    __table_args__ = (
        Index("uk_fac_canteen_ingredient_analysis_job_item_id", "item_id", unique=True),
        Index("idx_fac_canteen_ingredient_analysis_job_due", "status_code", "next_attempt_at"),
        {"comment": "食材营养分析任务；一行记录一个租户共享物料的分析进度及待复核结果。"},
    )

    id: UUID = id_field()
    item_id: UUID = Field(foreign_key="md_item.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "待分析的共享物料"})
    status_code: str = Field(default="pending", max_length=64, nullable=False, sa_column_kwargs={"comment": "任务状态；字典 fac_canteen_ingredient_analysis_status"})
    attempt_count: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "已领取处理次数"})
    next_attempt_at: datetime = Field(default_factory=utc_now, sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": "下次可领取时间；处理期间表示租约结束时间"})
    result_json: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, nullable=False, sa_column_kwargs={"comment": "分析结果；含营养字段建议、来源及复核原因，遵循 IngredientAnalysisResult 结构"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；后台自动排队为空", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；后台自动推进为空", ondelete="SET NULL")
    flex_form: dict[str, Any] = flex_form_field()


class CanRecipe(SQLModel, table=True):
    """菜谱主表。"""

    __tablename__ = "fac_canteen_recipe"
    __table_args__ = (
        Index("uk_fac_canteen_recipe_recipe_name", "recipe_name", unique=True, postgresql_where=text("deleted_at is null")),
        {"comment": "食堂菜谱；配方按每人净用量维护。"},
    )

    id: UUID = id_field()
    recipe_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "菜品名称"})
    meal_type: str = Field(default="lunch_dinner", max_length=32, nullable=False, sa_column_kwargs={"comment": "适用餐次：breakfast/lunch/dinner/lunch_dinner/all"})
    slot_type: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": "菜品槽位：staple/big_meat/secondary_meat/vegetable/soup/breakfast"})
    target_group: str = Field(default="both", max_length=32, nullable=False, sa_column_kwargs={"comment": "适用人群：student/staff/both"})
    cooking_method: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={"comment": "烹饪方式"})
    formula_source: str = Field(default="system_reference", max_length=64, nullable=False, sa_column_kwargs={"comment": "配方来源"})
    is_formula_confirmed: bool = bool_field("配方是否经后勤确认", default=False)
    is_active: bool = bool_field("是否启用", default=True)
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "排序"})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={"comment": "备注"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class CanRecipeIngredient(SQLModel, table=True):
    """菜谱配方行；净用量单位为克/人。"""

    __tablename__ = "fac_canteen_recipe_ingredient"
    __table_args__ = (
        Index("uk_fac_canteen_recipe_ingredient_recipe_id_item_id", "recipe_id", "item_id", unique=True),
        {"comment": "菜谱配方食材；每人净用量。"},
    )

    id: UUID = id_field()
    recipe_id: UUID = Field(foreign_key="fac_canteen_recipe.id", index=True, nullable=False, sa_column_kwargs={"comment": "菜谱"})
    item_id: UUID = Field(foreign_key="md_item.id", index=True, nullable=False, sa_column_kwargs={"comment": "食材物料"})
    net_quantity_g: Decimal = Field(sa_type=Numeric(12, 3), nullable=False, sa_column_kwargs={"comment": "每人净用量（克）"})
    is_seasoning: bool = bool_field("是否调味料", default=False)
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "排序"})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={"comment": "备注"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")


class CanProcurementPlan(SQLModel, table=True):
    """菜谱采购计划；菜单、营养和采购明细均保存生成时快照。"""

    __tablename__ = "fac_canteen_procurement_plan"
    __table_args__ = (
        Index("uk_fac_canteen_procurement_plan_plan_no", "plan_no", unique=True),
        ForeignKeyConstraint(
            ["source_plan_id"], ["fac_canteen_procurement_plan.id"],
            name="fk_fac_canteen_procurement_plan_source_plan_id", ondelete="RESTRICT",
        ),
        Index("idx_fac_canteen_procurement_plan_source_plan_id", "source_plan_id"),
        Index(
            "uk_fac_canteen_procurement_plan_org_warehouse_daily",
            "org_id", "warehouse_id", "start_date", unique=True,
            postgresql_where=text("source_plan_id is not null and deleted_at is null and status_code <> 'cancelled'"),
        ),
        CheckConstraint(
            "source_plan_id IS NULL OR (start_date = end_date AND warehouse_id IS NOT NULL AND source_plan_id <> id)",
            name="daily_period",
            info={"compare_check": True, "check_sql_equivalents": (
                # PG pretty反射省略AND子式的冗余括号；AND优先级高于OR。
                "source_plan_id IS NULL OR start_date = end_date AND warehouse_id IS NOT NULL AND source_plan_id <> id",
                "(source_plan_id IS NULL) OR ((start_date = end_date) AND (warehouse_id IS NOT NULL) AND (source_plan_id <> id))",
                "((source_plan_id IS NULL) OR ((start_date = end_date) AND (warehouse_id IS NOT NULL) AND (source_plan_id <> id)))",
            )},
        ),
        ExcludeConstraint(
            ("org_id", "="),
            (func.daterange(column("start_date"), column("end_date"), "[]"), "&&"),
            where=text(
                "deleted_at is null "
                "and source_plan_id is null "
                "and status_code in ('confirmed', 'purchasing', 'completed')"
            ),
            using="gist",
            name="ex_fac_canteen_procurement_plan_org_period_official",
        ),
        {"comment": "按日期范围生成的学生营养菜谱与食材采购计划。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    source_plan_id: UUID | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "日采购引用的周期菜谱计划；空值表示独立菜谱计划，同租户同组织同仓库"})
    plan_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "计划编号"})
    plan_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "计划名称"})
    start_date: date = Field(nullable=False, sa_column_kwargs={"comment": "开始日期"})
    end_date: date = Field(nullable=False, sa_column_kwargs={"comment": "结束日期"})
    status_code: str = Field(default="draft", max_length=32, nullable=False, sa_column_kwargs={"comment": "状态：draft/confirmed/purchasing/completed/cancelled"})
    budget_amount: Decimal = Field(sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={"comment": "计划周期总预算"})
    estimated_amount: Decimal = Field(default=Decimal("0"), sa_type=Numeric(18, 2), nullable=False, sa_column_kwargs={"comment": "预计采购金额"})
    warehouse_id: UUID | None = Field(default=None, foreign_key="inv_warehouse.id", index=True, nullable=True, sa_column_kwargs={"comment": "食堂仓库"})
    standard_code: str = Field(default="WS/T 554-2017", max_length=64, nullable=False, sa_column_kwargs={"comment": "营养标准编号"})
    standard_age_group: str = Field(default="15-17", max_length=32, nullable=False, sa_column_kwargs={"comment": "营养标准年龄组"})
    default_student_male_count: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "默认男生就餐人数"})
    default_student_female_count: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "默认女生就餐人数"})
    default_staff_count: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "默认教职工就餐人数"})
    menu_snapshot: list[dict[str, Any]] = Field(default_factory=list, sa_type=JSONB, nullable=False, sa_column_kwargs={"server_default": text("'[]'::jsonb"), "comment": "每日餐次、菜品及选择比例快照"})
    procurement_snapshot: list[dict[str, Any]] = Field(default_factory=list, sa_type=JSONB, nullable=False, sa_column_kwargs={"server_default": text("'[]'::jsonb"), "comment": "食材需求、库存、买量与入库量快照"})
    nutrition_snapshot: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, nullable=False, sa_column_kwargs={"server_default": text("'{}'::jsonb"), "comment": "营养指标及达标情况快照"})
    generation_config: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, nullable=False, sa_column_kwargs={"server_default": text("'{}'::jsonb"), "comment": "生成参数与标准版本快照"})
    inbound_order_ids: list[str] = Field(default_factory=list, sa_type=JSONB, nullable=False, sa_column_kwargs={"server_default": text("'[]'::jsonb"), "comment": "关联采购入库单ID"})
    confirmed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={"comment": "确认时间"})
    confirmed_by: UUID | None = Field(default=None, foreign_key="sys_user.id", index=True, nullable=True, sa_column_kwargs={"comment": "确认人"})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={"comment": "备注"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()

