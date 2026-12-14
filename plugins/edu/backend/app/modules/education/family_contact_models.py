"""家校二次联系：一条需要家长确认的通知，至多一张未完成的电话联系任务。"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Index, Text, text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    created_at_field,
    deleted_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
)


class EduFamilyContact(SQLModel, table=True):
    """家校联系任务：一行是班主任因家长未绑定或未确认而需要电话联系的一次任务。"""

    __tablename__ = "edu_family_contact"
    __table_args__ = (
        Index(
            "uk_edu_family_contact_open_notification",
            "notification_id",
            unique=True,
            postgresql_where=text("status_code = 'open' AND deleted_at IS NULL"),
        ),
        {"comment": "家校联系任务：一行是班主任因家长未绑定或未确认而需要电话联系的一次任务。系统不外发短信。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    notification_id: UUID = Field(foreign_key="ntf_notification.id", index=True, nullable=False, sa_column_kwargs={"comment": "对应的站内通知"})
    student_id: UUID | None = Field(default=None, foreign_key="edu_student.id", index=True, nullable=True, sa_column_kwargs={"comment": "学生；按班级发送且不需要确认时为空"})
    class_id: UUID | None = Field(default=None, foreign_key="edu_class.id", index=True, nullable=True, sa_column_kwargs={"comment": "班级"})
    assignee_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", index=True, nullable=True, sa_column_kwargs={"comment": "班主任的租户用户；没有账号时为空"})
    due_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": "应联系时间"})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "状态；open 待联系，closed 已完成"})
    reason_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "原因；unbound 未绑定家长，unconfirmed 逾期未确认"})
    result_note: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={"comment": "电话联系结果"})
    closed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={"comment": "完成时间"})
    closed_by: UUID | None = audit_user_field("完成人")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；系统任务创建时为空")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；与删除时间同时出现")
    flex_form: dict[str, Any] = flex_form_field("扩展字段；默认 {}")
