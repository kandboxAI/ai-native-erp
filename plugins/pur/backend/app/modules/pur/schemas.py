from datetime import date
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Quantity = Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=3)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NewItem(Input):
    item_no: Annotated[Name, Field(max_length=64)]
    item_name: Name
    specification: Name | None = None


class LineInput(Input):
    source_id: UUID
    item_id: UUID | None = None
    new_item: NewItem | None = None
    quantity: Quantity
    unit_price: Decimal = Field(ge=0, max_digits=18, decimal_places=2)

    @model_validator(mode="after")
    def one_item(self):
        if bool(self.item_id) == bool(self.new_item):
            raise ValueError("请选择已有物料或新建一种物料")
        return self


class OrderInput(Input):
    supplier_id: UUID
    expected_on: date
    note: str | None = Field(None, max_length=500)
    lines: list[LineInput] = Field(min_length=1, max_length=100)


class Arrival(Input):
    line_id: UUID
    warehouse_id: UUID
    delivery_no: Name
    quantity: Quantity


class Inspection(Input):
    receipt_id: UUID
    accepted_quantity: Decimal = Field(ge=0, max_digits=18, decimal_places=3)
    disposition_key: Literal["accept", "repurchase", "replace", "rework"]
    note: str | None = Field(None, max_length=500)
