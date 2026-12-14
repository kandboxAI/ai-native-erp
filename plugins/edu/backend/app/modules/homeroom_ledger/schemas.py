from datetime import date as Date
from decimal import Decimal
from typing import Literal
from uuid import UUID
from pydantic import BaseModel, Field, model_validator
from app.modules.class_log.schemas import Input
from app.framework.datetime_local import local_now
from .items import ITEMS

class RecordSave(Input):
    class_id: UUID
    date: Date
    bucket: Literal["quant", "routine"]
    item_key: str = Field(default="", max_length=32)
    score: Decimal = Field(ge=-1000, le=1000, max_digits=6, decimal_places=2, allow_inf_nan=False)
    note: str = Field(default="", max_length=5000)
    request_id: UUID
    expected_version: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def business(self):
        if self.date > local_now().date(): raise ValueError("不能登记未来日期的督察记录")
        if self.score == 0: raise ValueError("分值不能为0，请填写加分或扣分")
        if (self.bucket == "quant" and not self.item_key) or (self.item_key and self.item_key not in dict(ITEMS[self.bucket])):
            raise ValueError("请选择该账本对应的考核项目；班级量化必须选择项目")
        return self

class RecordQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    keyword: str = Field(default="", max_length=128)
    month: str | None = Field(default=None, pattern=r"^\d{4}-(?:0[1-9]|1[0-2])$")
    class_id: UUID | None = None
    bucket: Literal["quant", "routine"] | None = None
    item_key: str | None = Field(default=None, max_length=32)
    date_from: Date | None = None
    date_to: Date | None = None

    @model_validator(mode="after")
    def valid_filters(self):
        if self.month:
            try: Date.fromisoformat(self.month+"-01")
            except ValueError: raise ValueError("月份无效")
        if self.date_from and self.date_to and self.date_from > self.date_to: raise ValueError("开始日期不能晚于结束日期")
        if self.item_key and (not self.bucket or self.item_key not in dict(ITEMS[self.bucket])): raise ValueError("请先选择账本及对应项目")
        return self
