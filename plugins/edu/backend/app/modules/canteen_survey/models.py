"""菜品、餐次调研、答卷与销量表模型。"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Index, Numeric, Text, text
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
)


class CanteenDish(SQLModel, table=True):
    __tablename__ = "edu_eval_canteen_dish"
    __table_args__ = (
        Index("uk_edu_eval_canteen_dish_org_no", "org_id", "dish_no", unique=True, postgresql_where=text("deleted_at is null")),
        Index(
            "uk_edu_eval_canteen_dish_org_recipe_id",
            "org_id",
            "recipe_id",
            unique=True,
            postgresql_where=text("recipe_id is not null and deleted_at is null"),
        ),
        {"comment": "食堂菜品档案"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    recipe_id: UUID | None = Field(
        default=None,
        foreign_key="fac_canteen_recipe.id",
        ondelete="RESTRICT",
        index=False,
        nullable=True,
        sa_column_kwargs={"comment": "来源菜谱；引用 fac_canteen_recipe.id，手工菜品为空"},
    )
    dish_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": '菜品编号'})
    dish_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '菜品名称'})
    category_code: str = Field(default="other", max_length=32, nullable=False, sa_column_kwargs={"comment": '分类；字典 canteen_dish_category'})
    description: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": '说明；自由文本，默认不向 AI 发布'})
    is_active: bool = bool_field("是否启用", default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class CanteenSurvey(SQLModel, table=True):
    __tablename__ = "edu_eval_canteen_survey"
    __table_args__ = (
        Index("uk_edu_eval_canteen_survey_org_date_meal", "org_id", "service_date", "meal_type_code", unique=True, postgresql_where=text("deleted_at is null")),
        Index("uk_edu_eval_canteen_survey_qr_token", "qr_token", unique=True),
        {"comment": "按日期和餐次开展的菜品口味调研"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    title: str = Field(max_length=160, nullable=False, sa_column_kwargs={"comment": '标题'})
    service_date: date = Field(nullable=False, sa_column_kwargs={"comment": '供餐日期'})
    meal_type_code: str = Field(max_length=16, nullable=False, sa_column_kwargs={"comment": '餐次；字典 meal_type'})
    meal_standard: Decimal = Field(sa_type=Numeric(10, 2), nullable=False, sa_column_kwargs={"comment": '每餐标准金额，单位：元'})
    start_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": '开放时间'})
    end_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": '截止时间'})
    status_code: str = Field(default="draft", max_length=16, nullable=False, sa_column_kwargs={"comment": '调研状态；字典 canteen_survey_status'})
    qr_token: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": '扫码访问随机凭据；敏感：机密，不向 AI 发布'})
    published_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '发布时间'})
    closed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": '关闭时间'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class CanteenSurveyDish(SQLModel, table=True):
    __tablename__ = "edu_eval_canteen_survey_dish"
    __table_args__ = (Index("uk_edu_eval_canteen_survey_dish", "survey_id", "dish_id", unique=True),{'comment': '调研菜品：一行表示一条调研菜品。'})

    id: UUID = id_field()
    org_id: UUID = org_field()
    survey_id: UUID = Field(foreign_key="edu_eval_canteen_survey.id", index=True, nullable=False, sa_column_kwargs={"comment": '调研；引用 edu_eval_canteen_survey.id'})
    dish_id: UUID = Field(foreign_key="edu_eval_canteen_dish.id", index=True, nullable=False, sa_column_kwargs={"comment": '菜品；引用 edu_eval_canteen_dish.id'})
    dish_no_snapshot: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": '提交时菜品编号快照'})
    dish_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '提交时菜品名称快照'})
    category_code_snapshot: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": '提交时菜品分类快照'})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": '显示顺序，数值越小越靠前'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class CanteenSubmission(SQLModel, table=True):
    __tablename__ = "edu_eval_canteen_submission"
    __table_args__ = (Index("uk_edu_eval_canteen_submission_survey_student", "survey_id", "student_id", unique=True),{'comment': '调研答卷：一行表示一条调研答卷。'})

    id: UUID = id_field()
    org_id: UUID = org_field()
    survey_id: UUID = Field(foreign_key="edu_eval_canteen_survey.id", index=True, nullable=False, sa_column_kwargs={"comment": '调研；引用 edu_eval_canteen_survey.id'})
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, nullable=False, sa_column_kwargs={"comment": '学生；引用 edu_student.id'})
    respondent_user_id: UUID = Field(foreign_key="sys_user.id", index=True, nullable=False, sa_column_kwargs={"comment": '答卷提交用户；引用 sys_user.id'})
    class_id_snapshot: UUID | None = Field(default=None, foreign_key="edu_class.id", index=True, sa_column_kwargs={"comment": '提交时班级标识快照；历史口径'})
    class_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '提交时班级名称快照；历史口径'})
    grade_level_snapshot: int | None = Field(default=None, sa_column_kwargs={"comment": '提交时年级快照；历史口径'})
    overall_rating: int | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": '本餐整体满意度，1至5分；可选，空值表示未填写'})
    comment: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": '评价意见；自由文本，默认不向 AI 发布'})
    submitted_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": '提交时间'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class CanteenDishRating(SQLModel, table=True):
    __tablename__ = "edu_eval_canteen_dish_rating"
    __table_args__ = (Index("uk_edu_eval_canteen_dish_rating_submission_dish", "submission_id", "survey_dish_id", unique=True),{'comment': '菜品评价明细：一行表示一条菜品评价明细。'})

    id: UUID = id_field()
    org_id: UUID = org_field()
    submission_id: UUID = Field(foreign_key="edu_eval_canteen_submission.id", index=True, nullable=False, sa_column_kwargs={"comment": '调研答卷；引用 edu_eval_canteen_submission.id'})
    survey_dish_id: UUID = Field(foreign_key="edu_eval_canteen_survey_dish.id", index=True, nullable=False, sa_column_kwargs={"comment": '调研菜品；引用 edu_eval_canteen_survey_dish.id'})
    overall_rating: int = Field(nullable=False, sa_column_kwargs={"comment": '总体评价分值，按问卷量表计分'})
    saltiness_code: str | None = Field(default=None, max_length=16, nullable=True, sa_column_kwargs={"comment": '咸淡评价；字典 canteen_saltiness；空值表示未填写'})
    oiliness_code: str | None = Field(default=None, max_length=16, nullable=True, sa_column_kwargs={"comment": '油腻评价；字典 canteen_oiliness；空值表示未填写'})
    temperature_rating: int | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": '温度评价，1至5分；空值表示未填写'})
    portion_rating: int | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": '分量评价，1至5分；空值表示未填写'})
    appearance_rating: int | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": '外观评价，1至5分；空值表示未填写'})
    wish_repeat: bool | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": '是否希望再次供应该菜品；空值表示未填写；沿用旧接口字段'})
    comment: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": '评价意见；自由文本，默认不向 AI 发布'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class CanteenSale(SQLModel, table=True):
    __tablename__ = "edu_eval_canteen_sale"
    __table_args__ = (Index("uk_edu_eval_canteen_sale_org_date_meal_dish", "org_id", "service_date", "meal_type_code", "dish_id", unique=True),{'comment': '菜品销售日报明细：一行表示一条菜品销售日报明细。'})

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    service_date: date = Field(nullable=False, sa_column_kwargs={"comment": '供餐日期'})
    meal_type_code: str = Field(max_length=16, nullable=False, sa_column_kwargs={"comment": '餐次；字典 meal_type'})
    dish_id: UUID = Field(foreign_key="edu_eval_canteen_dish.id", index=True, nullable=False, sa_column_kwargs={"comment": '菜品；引用 edu_eval_canteen_dish.id'})
    supplied_quantity: int = Field(nullable=False, sa_column_kwargs={"comment": '供应份数'})
    sold_quantity: int = Field(nullable=False, sa_column_kwargs={"comment": '销售份数'})
    remaining_quantity: int = Field(nullable=False, sa_column_kwargs={"comment": '剩余份数'})
    source_code: str = Field(default="excel", max_length=16, nullable=False, sa_column_kwargs={"comment": '数据来源；字典 canteen_sale_source'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("导入人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


__all__ = ["CanteenDish", "CanteenSurvey", "CanteenSurveyDish", "CanteenSubmission", "CanteenDishRating", "CanteenSale"]
