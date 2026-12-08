from typing import Literal
from pydantic import BaseModel, Field

# ───────── 欠费提醒 ─────────
class FeeReminderItem(BaseModel):
    item_name: str = Field(..., max_length=64)
    amount: float = Field(..., ge=0)


class FeeReminderStudent(BaseModel):
    student_id: str = Field(..., max_length=64, description="edu_student.id；非 UUID 时按姓名匹配")
    student_name: str = Field(..., max_length=64)
    class_name: str = Field(default="", max_length=64)
    items: list[FeeReminderItem] = Field(..., min_length=1)


class FeeReminderPayload(BaseModel):
    create_followup_todo: bool = False
    todo_round_key: str | None = Field(default=None, min_length=1, max_length=64)
    mode: Literal["self", "all"]
    class_name: str = Field(default="", max_length=64)
    students: list[FeeReminderStudent] = Field(..., min_length=1, max_length=500)


class FeeReminderResult(BaseModel):
    student_count: int
    delivered_count: int
    unmatched_names: list[str] = Field(default_factory=list)
    failed_names: list[str] = Field(default_factory=list)
