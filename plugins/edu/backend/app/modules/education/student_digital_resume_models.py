"""学生数字简历的项目证据、用途授权与操作审计。"""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import DateTime, Index, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    bool_field,
    created_at_field,
    deleted_at_field,
    id_field,
    org_field,
    updated_at_field,
)


class EduStudentDigitalEvidence(SQLModel, table=True):
    __tablename__ = "edu_stu_digital_evidence"
    __table_args__ = (
        Index("idx_edu_stu_digital_evidence_student_status", "student_id", "status_code"),
        Index(
            "uk_edu_stu_digital_evidence_student_ai_run",
            "student_id",
            "ai_run_ref",
            unique=True,
            postgresql_where=text("ai_run_ref IS NOT NULL"),
        ),
        Index(
            "uk_edu_stu_digital_evidence_student_auto_session",
            "student_id",
            "ai_session_ref",
            unique=True,
            postgresql_where=text("archive_origin_code = 'assistant' AND ai_session_ref IS NOT NULL"),
        ),
        {"comment": "学生数字简历自提交项目及成长证据；不保存智能体对话正文。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, nullable=False, ondelete="RESTRICT", sa_column_kwargs={"comment": "学生档案 ID，引用 edu_student.id。"})
    evidence_type_code: str = Field(max_length=16, nullable=False, sa_column_kwargs={"comment": "证据类型：project 或 growth"})
    title: str = Field(max_length=160, nullable=False, sa_column_kwargs={"comment": "证据标题。"})
    summary: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "证据摘要，可能包含个人信息。"})
    contribution: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "学生在活动中的本人贡献或职责。"})
    result: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "学生提交的成果说明。"})
    activity_start_date: date | None = Field(
        default=None,
        nullable=True,
        sa_column_kwargs={"comment": "项目或成长事件开始日期"},
    )
    activity_end_date: date | None = Field(
        default=None,
        nullable=True,
        sa_column_kwargs={"comment": "项目或成长事件结束日期"},
    )
    participants: list[str] = Field(
        default_factory=list,
        sa_type=JSONB,
        nullable=False,
        sa_column_kwargs={"server_default": text("'[]'::jsonb"), "comment": "参与者角色或经授权展示的姓名"},
    )
    # Legacy columns remain mapped to preserve existing data; new flows do not read or write them.
    student_task: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "历史字段，已停止采集"})
    action_process: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "历史字段，已停止采集"})
    capability_tags: list[str] = Field(
        default_factory=list,
        sa_type=JSONB,
        nullable=False,
        sa_column_kwargs={"server_default": text("'[]'::jsonb"), "comment": "经核验的能力标签"},
    )
    evidence_links: list[str] = Field(
        default_factory=list,
        sa_type=JSONB,
        nullable=False,
        sa_column_kwargs={"server_default": text("'[]'::jsonb"), "comment": "项目佐证链接，仅允许 HTTP(S)"},
    )
    ai_used: bool = bool_field("是否使用生成式 AI", default=False)
    ai_usage_summary: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": "AI使用范围及学生核验说明；不存储对话正文"})
    ai_session_ref: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "学生主动提供的不透明会话引用"})
    ai_run_ref: str | None = Field(default=None, max_length=36, sa_column_kwargs={"comment": "自动归档草稿来源的智能体运行 ID"})
    archive_origin_code: str = Field(default="student", max_length=16, nullable=False, sa_column_kwargs={"comment": "档案来源：student 或 assistant"})
    status_code: str = Field(default="draft", max_length=16, nullable=False, sa_column_kwargs={"comment": "证据核验状态"})
    submitted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "学生提交核验的时间。"})
    reviewed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "最近审核操作的时间。"})
    reviewed_by: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="SET NULL", sa_column_kwargs={"comment": "审核人 ID，引用 sys_user.id。"})
    reviewer_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "审核时的审核人显示名快照。"})
    review_note: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": "审核意见，可能包含个人信息。"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")


class EduStudentDigitalResumeConsent(SQLModel, table=True):
    __tablename__ = "edu_stu_digital_resume_consent"
    __table_args__ = (
        Index(
            "uk_edu_stu_digital_resume_consent_source",
            "student_id",
            "source_type_code",
            "source_id",
            "purpose_code",
            unique=True,
        ),
        {"comment": "学生对具体成长证据用途的当前授权状态。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, nullable=False, ondelete="RESTRICT", sa_column_kwargs={"comment": "学生档案 ID，引用 edu_student.id。"})
    source_type_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": "授权或审计涉及的证据类型。"})
    source_id: UUID = Field(nullable=False, sa_column_kwargs={"comment": "关联的证据标识，按证据类型解析。"})
    purpose_code: str = Field(default="resume", max_length=16, nullable=False, sa_column_kwargs={"comment": "学生授权的使用目的。"})
    is_granted: bool = bool_field("是否授权用于简历", default=False)
    granted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "学生确认授权的时间。"})
    revoked_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "学生撤销授权的时间，空值表示当前授权未撤销。"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")


class EduStudentDigitalResumeVersion(SQLModel, table=True):
    __tablename__ = "edu_stu_digital_resume_version"
    __table_args__ = (
        Index("idx_edu_stu_digital_resume_version_student_time", "student_id", "created_at"),
        {"comment": "AI定制简历版本及所用成长证据快照。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, nullable=False, ondelete="RESTRICT", sa_column_kwargs={"comment": "学生档案 ID，引用 edu_student.id。"})
    destination_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": "定制简历或视频的使用场景。"})
    target_position: str = Field(max_length=160, nullable=False, sa_column_kwargs={"comment": "学生选择的目标岗位。"})
    competency_needs: list[str] = Field(default_factory=list, sa_type=JSONB, nullable=False, sa_column_kwargs={"comment": "目标岗位需要的能力描述列表。"})
    source_refs: list[dict] = Field(default_factory=list, sa_type=JSONB, nullable=False, sa_column_kwargs={"comment": "形成记录时所用证据的引用快照。"})
    resume_content: dict = Field(sa_type=JSONB, nullable=False, sa_column_kwargs={"comment": "冻结的结构化简历内容，含学生个人信息。"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("生成人")


class EduStudentDigitalResumeVideo(SQLModel, table=True):
    __tablename__ = "edu_stu_digital_resume_video"
    __table_args__ = (
        Index(
            "idx_edu_stu_digital_resume_video_student_created",
            "student_id",
            "created_at",
        ),
        Index(
            "idx_edu_stu_digital_resume_video_status_started",
            "status_code",
            "started_at",
        ),
        {"comment": "学生点击生成的数字简历视频任务及私有成片路径。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    student_id: UUID = Field(
        foreign_key="edu_student.id",
        index=True,
        nullable=False,
        ondelete="RESTRICT",
        sa_column_kwargs={"comment": "学生档案 ID，引用 edu_student.id。"},
    )
    destination_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": "定制简历或视频的使用场景。"})
    target_position: str = Field(default="", max_length=160, nullable=False, sa_column_kwargs={"comment": "学生选择的目标岗位。"})
    status_code: str = Field(
        default="queued",
        max_length=16,
        nullable=False,
        sa_column_kwargs={"comment": "视频任务状态：queued、generating、ready 或 failed"},
    )
    progress: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "任务进度，单位为百分比。"})
    attempt_count: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": "任务已尝试执行的次数。"})
    started_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "本轮视频生成开始时间。"})
    completed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "视频任务最近一次结束时间。"})
    duration_seconds: int = Field(default=120, nullable=False, sa_column_kwargs={"comment": "视频时长，单位为秒。"})
    source_refs: list[dict] = Field(default_factory=list, sa_type=JSONB, nullable=False, sa_column_kwargs={"comment": "形成记录时所用证据的引用快照。"})
    video_script: dict = Field(default_factory=dict, sa_type=JSONB, nullable=False, sa_column_kwargs={"comment": "生成视频所用脚本及结构化参数。"})
    video_storage_key: str | None = Field(default=None, max_length=512, sa_column_kwargs={"comment": "私有存储中的视频对象键。"})
    error_message: str | None = Field(default=None, max_length=256, sa_column_kwargs={"comment": "向任务所有者提供的失败摘要。"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("触发生成的学生")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("最后更新人")


class EduStudentDigitalResumeAudit(SQLModel, table=True):
    __tablename__ = "edu_stu_digital_resume_audit"
    __table_args__ = (
        Index("idx_edu_stu_digital_resume_audit_student_time", "student_id", "created_at"),
        {"comment": "学生数字简历提交、核验、授权、撤销及导出操作审计。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, nullable=False, ondelete="RESTRICT", sa_column_kwargs={"comment": "学生档案 ID，引用 edu_student.id。"})
    source_type_code: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": "授权或审计涉及的证据类型。"})
    source_id: UUID | None = Field(default=None, sa_column_kwargs={"comment": "关联的证据标识，按证据类型解析。"})
    action_code: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": "触发审计的业务操作。"})
    target_title: str = Field(max_length=160, nullable=False, sa_column_kwargs={"comment": "执行时所涉业务对象的标题快照。"})
    actor_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "执行时的操作人显示名称快照。"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("操作人")
