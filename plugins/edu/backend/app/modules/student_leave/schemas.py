from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.db.pagination import PageParams
from app.framework.datetime_pydantic import CoerceDatetimeQueryMixin, DisplayDatetimeJsonMixin

ApplicantType = Literal["student", "parent", "homeroom"]  # 字典 edu_leave_applicant_type
LeaveStatus = Literal["draft", "submitted", "approved", "rejected", "cancelled", "returned"]  # 字典 edu_leave_status
LeaveScope = Literal["on_campus", "off_campus"]


class ReturnCheckIn(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy: float = Field(gt=0, le=10000)


class ReturnCheckInSetting(BaseModel):
    location_id: UUID
    radius_m: float = Field(gt=0, le=5000)
    max_accuracy_m: float = Field(gt=0, le=1000)


class StoredReturnCheckInSetting(ReturnCheckInSetting):
    location_org_id: UUID


class GateScan(BaseModel):
    token: str = Field(min_length=1, max_length=2048)


class StudentLeaveCreate(CoerceDatetimeQueryMixin):
    can_use_in_portrait: bool | None = None
    __coerce_datetime_fields__ = ("from_at", "to_at")

    student_id: UUID
    leave_type_code: str = Field(..., max_length=64)
    leave_scope_code: LeaveScope = "off_campus"
    from_at: datetime
    to_at: datetime
    reason: str = Field(..., min_length=1, max_length=500)
    applicant_type_code: ApplicantType | None = None
    attachment_file_id: UUID | None = None
    starter_choices: dict[str, list[UUID]] | None = None


class StudentLeaveUpdate(CoerceDatetimeQueryMixin):
    can_use_in_portrait: bool | None = None
    """被驳回后修改原单（修改后可重新发起审批）。"""

    __coerce_datetime_fields__ = ("from_at", "to_at")

    leave_type_code: str | None = Field(default=None, max_length=64)
    from_at: datetime | None = None
    to_at: datetime | None = None
    reason: str | None = Field(default=None, min_length=1, max_length=500)
    attachment_file_id: UUID | None = None


class StudentLeaveExtensionCreate(CoerceDatetimeQueryMixin):
    __coerce_datetime_fields__ = ("to_at",)
    to_at: datetime
    reason: str = Field(min_length=1, max_length=500)


class StudentLeaveExtensionItem(DisplayDatetimeJsonMixin):
    __display_datetime_fields__ = ("previous_to_at", "to_at", "created_at")
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    previous_to_at: datetime
    to_at: datetime
    reason: str
    status_code: str
    wf_instance_id: UUID | None = None
    created_at: datetime

    @computed_field
    @property
    def is_overdue(self) -> bool:
        return self.created_at > self.previous_to_at


class StudentLeaveCancelBody(BaseModel):
    comment: str | None = Field(default=None, max_length=500)


class StudentLeaveListQuery(PageParams):
    status_code: LeaveStatus | None = None
    leave_type_code: str | None = None
    applicant_type_code: ApplicantType | None = None
    class_id: UUID | None = None
    student_id: UUID | None = None
    mine_pending: bool = Field(default=False, description="只看待我审批的请假")


class StudentLeaveApprovalLog(BaseModel):
    at: str | None = None
    actor: str = ""
    action: str = ""
    note: str = ""


class StudentLeaveItem(DisplayDatetimeJsonMixin):
    can_use_in_portrait: bool = True
    __display_datetime_fields__ = ("from_at", "to_at", "returned_at", "created_at", "updated_at", "return_reminder_closed_at")
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    org_id: UUID
    request_no: str
    student_id: UUID
    student_no: str | None = None
    student_name: str | None = None
    student_avatar_url: str | None = None
    class_id: UUID
    class_name_snapshot: str | None = None
    leave_type_code: str
    leave_scope_code: LeaveScope | None = None
    from_at: datetime
    to_at: datetime
    leave_days: float
    reason: str | None = None
    applicant_type_code: str
    applicant_user_id: UUID
    applicant_name: str | None = None
    status_code: str
    returned_at: datetime | None = None
    return_reminder_count: int = 0
    return_reminder_closed_at: datetime | None = None
    return_reminder_closed_by: UUID | None = None
    return_reminder_close_reason: str | None = None
    wf_instance_id: UUID | None = None
    current_task_name: str | None = None
    attachment_file_id: UUID | None = None
    created_at: datetime
    updated_at: datetime
    can_extend: bool = False
    can_check_in: bool = False
    guardian_confirmation_task_id: UUID | None = None
    guardian_consent_files: list[dict] = Field(default_factory=list)
    extensions: list[StudentLeaveExtensionItem] = Field(default_factory=list)
    approval_logs: list[StudentLeaveApprovalLog] = Field(default_factory=list)
