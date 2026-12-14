"""核验接口不接受客户端的组织、学生和考勤结果。"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .attendance_schemas import AttendanceQuery


class ReviewQuery(AttendanceQuery):
    review_status_code: Literal["open", "processing", "closed"] | None = None
    only_mine: bool = False
    only_overdue: bool = False
    only_unassigned: bool = False
    review_id: UUID | None = None


class ReviewAction(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    action: Literal["followup", "contact", "close", "reopen", "assign"]
    expected_version_no: int = Field(ge=1)
    note: str = Field(min_length=1, max_length=2000)
    assignee_user_id: UUID | None = None
    conclusion_code: Literal["verified", "corrected", "leave", "other"] | None = None
    student_location: str | None = Field(default=None, max_length=500)
    is_location_confirmed: bool = False
    needs_parent_contact: bool | None = None
    contact_result: str | None = Field(default=None, max_length=1000)
    is_parent_contact_completed: bool = False

    @model_validator(mode="after")
    def validate_action(self):
        if self.action == "assign" and self.assignee_user_id is None:
            raise ValueError("请选择负责人")
        if self.action == "contact" and not self.contact_result:
            raise ValueError("请填写联系结果；未接通应记录跟进，不能记为完成联系")
        if self.action == "close" and not self.conclusion_code:
            raise ValueError("请选择核验结论")
        return self
