from datetime import date
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field


class EmployeeCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    org_id: UUID
    user_id: UUID
    employee_no: str = Field(min_length=1, max_length=64)
    employee_type_code: str = Field(min_length=1, max_length=64)
    hire_date: date


class AssignmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    employee_id: UUID
    position_id: UUID
    is_primary: bool = False
