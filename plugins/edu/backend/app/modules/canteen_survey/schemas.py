from __future__ import annotations

from calendar import monthrange
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

MealType = Literal["breakfast", "lunch", "dinner"]


class DishWrite(BaseModel):
    org_id: UUID | None = None
    dish_no: str = Field(min_length=1, max_length=64)
    dish_name: str = Field(min_length=1, max_length=128)
    category_code: str = Field(default="other", max_length=32)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool = True

    @field_validator("dish_no", "dish_name", mode="before")
    @classmethod
    def strip_required(cls, value):
        return str(value or "").strip()


class DishListQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=200)
    org_id: UUID | None = None
    keyword: str | None = Field(default=None, max_length=128)
    category_code: str | None = None
    is_active: bool | None = None


class DishSyncRequest(BaseModel):
    org_id: UUID


class MealMenuQuery(BaseModel):
    service_date: date
    meal_type_code: MealType
    org_id: UUID


class SurveyWrite(BaseModel):
    org_id: UUID | None = None
    title: str | None = Field(default=None, max_length=160)
    service_date: date
    meal_type_code: MealType
    meal_standard: Decimal = Field(gt=0, max_digits=10, decimal_places=2)
    start_at: datetime
    end_at: datetime
    dish_ids: list[UUID] = Field(min_length=1)

    @field_validator("dish_ids")
    @classmethod
    def unique_dishes(cls, value):
        if len(value) != len(set(value)):
            raise ValueError("同一菜品不能重复添加")
        return value

    @model_validator(mode="after")
    def validate_period(self):
        if self.end_at <= self.start_at:
            raise ValueError("截止时间必须晚于开始时间")
        return self


class SurveyListQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=200)
    date_from: date | None = None
    date_to: date | None = None
    meal_type_code: MealType | None = None
    status_code: Literal["draft", "published", "closed"] | None = None
    keyword: str | None = Field(default=None, max_length=128)


class DishRatingWrite(BaseModel):
    survey_dish_id: UUID
    overall_rating: int = Field(ge=1, le=5)
    saltiness_code: Literal["light", "suitable", "salty"] | None = None
    oiliness_code: Literal["light", "suitable", "oily"] | None = None
    temperature_rating: int | None = Field(default=None, ge=1, le=5)
    portion_rating: int | None = Field(default=None, ge=1, le=5)
    appearance_rating: int | None = Field(default=None, ge=1, le=5)
    wish_repeat: bool | None = None
    comment: str | None = Field(default=None, max_length=500)


class SubmissionWrite(BaseModel):
    overall_rating: int | None = Field(default=None, ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)
    ratings: list[DishRatingWrite] = Field(min_length=1)

    @field_validator("ratings")
    @classmethod
    def unique_ratings(cls, value):
        ids = [item.survey_dish_id for item in value]
        if len(ids) != len(set(ids)):
            raise ValueError("同一道菜不能重复评价")
        return value


class AnalyticsQuery(BaseModel):
    month: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    date_from: date | None = None
    date_to: date | None = None
    meal_type_code: MealType | None = None
    dish_id: UUID | None = None
    group_by: Literal["class", "grade"] | None = None

    @model_validator(mode="after")
    def resolve_period(self):
        if self.month:
            first = date.fromisoformat(f"{self.month}-01")
            last = first.replace(day=monthrange(first.year, first.month)[1])
            if (self.date_from and self.date_from != first) or (self.date_to and self.date_to != last):
                raise ValueError("月份与日期范围不一致")
            self.date_from, self.date_to = first, last
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("结束日期不能早于开始日期")
        return self


__all__ = ["AnalyticsQuery", "DishListQuery", "DishRatingWrite", "DishSyncRequest", "DishWrite", "MealMenuQuery", "SubmissionWrite", "SurveyListQuery", "SurveyWrite"]
