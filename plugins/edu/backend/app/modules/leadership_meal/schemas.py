from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


MealType = Literal["lunch", "dinner"]
MAX_PHOTOS_PER_RECORD = 3


class LeadershipMealCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    service_date: date
    meal_type_code: MealType
    leader_user_ids: list[UUID] = Field(min_length=1, max_length=20)
    menu_plan_id: UUID | None = None
    recipe_ids: list[UUID] = Field(default_factory=list, max_length=50)
    manual_food_names: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default_factory=list, max_length=50)
    dining_summary: str = Field(min_length=1, max_length=2000)
    issues: str | None = Field(default=None, max_length=2000)
    photo_ids: list[UUID] = Field(min_length=1, max_length=MAX_PHOTOS_PER_RECORD)

    @field_validator("issues")
    @classmethod
    def empty_issue_to_none(cls, value: str | None) -> str | None:
        return value or None

    @model_validator(mode="after")
    def unique_photos(self):
        if len(self.recipe_ids) != len(set(self.recipe_ids)):
            raise ValueError("陪餐食品不能重复")
        if len(self.manual_food_names) != len(set(self.manual_food_names)):
            raise ValueError("手填食品不能重复")
        if bool(self.recipe_ids) == bool(self.manual_food_names):
            raise ValueError("请选择食谱食品，或在无食谱时手填食品，两种方式不能混用")
        if self.recipe_ids and self.menu_plan_id is None:
            raise ValueError("请选择当前食谱中的食品")
        if self.manual_food_names and self.menu_plan_id is not None:
            raise ValueError("手填食品不能同时指定食谱")
        if len(self.leader_user_ids) != len(set(self.leader_user_ids)):
            raise ValueError("陪餐领导账号不能重复")
        if len(self.photo_ids) != len(set(self.photo_ids)):
            raise ValueError("现场照片不能重复")
        return self


class LeadershipMealQuery(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    service_date: date | None = None
    meal_type_code: MealType | None = None
    date_from: date | None = None
    date_to: date | None = None
    keyword: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def valid_date_range(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("开始日期不能晚于结束日期")
        return self


__all__ = ["LeadershipMealCreate", "LeadershipMealQuery", "MealType"]

