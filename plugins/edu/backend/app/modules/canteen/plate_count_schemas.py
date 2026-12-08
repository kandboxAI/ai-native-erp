from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MealType = Literal["breakfast", "lunch", "dinner"]


class PlateCountWrite(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_date: date
    meal_type_code: MealType
    plate_count: int = Field(strict=True, ge=0, le=1_000_000)
    expected_revision: int = Field(default=0, strict=True, ge=0)


class PlateCountReportQuery(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
