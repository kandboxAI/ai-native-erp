"""课表校历、真实审批与变更明细；所有记录留在当前租户。"""
from datetime import date, datetime, time
from typing import Any
from uuid import UUID
from sqlalchemy import DateTime, Text, UniqueConstraint, CheckConstraint, ForeignKeyConstraint, Index
from sqlmodel import Field, SQLModel
from app.framework.db.models import (id_field, org_field, created_at_field, updated_at_field,
    audit_user_field, flex_form_field)

class EduScheduleCalendarRevision(SQLModel, table=True):
    __tablename__ = "edu_sched_calendar_revision"
    __table_args__ = (
        UniqueConstraint("snapshot_id", "revision_no"),
        UniqueConstraint("id", "org_id"),
        CheckConstraint("revision_no > 0 AND exception_count_snapshot >= 0 AND coverage_to_snapshot >= coverage_from_snapshot", name="valid_coverage"),
        {"comment": "校历修订：一行为明确选择的完整学期校历基线；仅作为审批输入。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    snapshot_id: UUID = Field(foreign_key="edu_sched_plan_snapshot.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "真实课表冻结头"})
    revision_no: int = Field(nullable=False, sa_column_kwargs={"comment": "同冻结头内校历修订序号；正整数"})
    coverage_from_snapshot: date = Field(nullable=False, sa_column_kwargs={"comment": "快照：完整覆盖开始日期；含当日"})
    coverage_to_snapshot: date = Field(nullable=False, sa_column_kwargs={"comment": "快照：完整覆盖结束日期；含当日"})
    school_timezone_snapshot: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "快照：学校明确IANA时区"})
    exception_count_snapshot: int = Field(nullable=False, sa_column_kwargs={"comment": "快照：真实例外明细数；0明确无例外，不表示未配置"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建动作人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改动作人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduScheduleCalendarDay(SQLModel, table=True):
    __tablename__ = "edu_sched_calendar_day"
    __table_args__ = (
        UniqueConstraint("calendar_revision_id", "occurrence_date"),
        ForeignKeyConstraint(["calendar_revision_id", "org_id"], ["edu_sched_calendar_revision.id", "edu_sched_calendar_revision.org_id"], name="fk_edu_sched_calendar_day_revision_org", ondelete="RESTRICT"),
        {"comment": "校历例外：一行为某校历修订的一日停课或教学模板替代。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    calendar_revision_id: UUID = Field(nullable=False, sa_column_kwargs={"comment": "所属校历修订"})
    occurrence_date: date = Field(nullable=False, sa_column_kwargs={"comment": "执行日期；本修订内唯一"})
    action_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "字典 edu_sched_calendar_action"})
    teaching_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "替代教学模板日期；停课时为空"})
    reason: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "业务原因；内部自由文本，不进入AI"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建动作人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改动作人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduScheduleReviewRequest(SQLModel, table=True):
    __tablename__ = "edu_sched_review_request"
    __table_args__ = (
        UniqueConstraint("org_id", "request_key"),
        UniqueConstraint("id", "org_id"),
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="valid_period"),
        {"comment": "课表审批申请：一行为绑定确切冻结/校历/范围的真实提交，或一次课次变更提交。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    request_key: UUID = Field(nullable=False, sa_column_kwargs={"comment": "调用者幂等键；同组织唯一，不作授权"})
    request_kind_key: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": "程序标识schedule或change；不由角色名判定"})
    snapshot_id: UUID = Field(foreign_key="edu_sched_plan_snapshot.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "真实课表冻结"})
    calendar_revision_id: UUID = Field(foreign_key="edu_sched_calendar_revision.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "真实校历修订"})
    applicability_id: UUID = Field(foreign_key="edu_sched_applicability.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "真实班级及学期适用对象"})
    valid_from: date = Field(nullable=False, sa_column_kwargs={"comment": "申请生效起日；含当日"})
    valid_to: date | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "申请生效止日；不含当日"})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "字典 edu_sched_review_status"})
    submitted_by: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "真实提交人；引用sys_user；敏感：内部"})
    wf_instance_id: UUID | None = Field(default=None, foreign_key="wf_instance.id", ondelete="RESTRICT", nullable=True, sa_column_kwargs={"comment": "真实公共审批实例；由启动服务填写"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建动作人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改动作人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduScheduleReviewAction(SQLModel, table=True):
    __tablename__ = "edu_sched_review_action"
    __table_args__ = (
        {"comment": "审批动作：一行为真实申请的批准/退回/撤回及旧生效区间截止证据，保留历史。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    request_id: UUID = Field(foreign_key="edu_sched_review_request.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "真实审批申请"})
    action_key: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": "程序定义动作标识；approved/returned/withdrawn/replaced"})
    actor_user_id: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "实际动作人；引用sys_user；敏感：内部"})
    effective_on: date | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "实际撤回或替换截止日；含当日生效"})
    previous_valid_to_snapshot: date | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "快照：动作前旧生效截止；空为持续"})
    reason: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={"comment": "实际意见；内部自由文本，不进入AI"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建动作人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改动作人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduScheduleOccurrenceChange(SQLModel, table=True):
    __tablename__ = "edu_sched_occurrence_change"
    __table_args__ = (
        UniqueConstraint("request_id", "entry_id", "source_date"),
        ForeignKeyConstraint(["request_id", "org_id"], ["edu_sched_review_request.id", "edu_sched_review_request.org_id"], name="fk_edu_sched_occurrence_change_request_org", ondelete="RESTRICT"),
        {"comment": "批准课次变更明细：一行为申请的一侧真实冻结课次，互换两侧同事务保存。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    request_id: UUID = Field(nullable=False, sa_column_kwargs={"comment": "真实审批申请"})
    entry_id: UUID = Field(foreign_key="edu_sched_entry.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "冻结内原课表条目"})
    source_date: date = Field(nullable=False, sa_column_kwargs={"comment": "原执行日期，不是教学模板日"})
    change_kind_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "字典 edu_sched_occurrence_change_kind"})
    target_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "调课/额外补课目标执行日期"})
    target_room_id: UUID | None = Field(default=None, foreign_key="edu_room.id", ondelete="RESTRICT", nullable=True, sa_column_kwargs={"comment": "目标真实场地；空保留原场地"})
    replaced_teacher_id: UUID | None = Field(default=None, foreign_key="edu_teacher.id", ondelete="RESTRICT", nullable=True, sa_column_kwargs={"comment": "被替换教师；引用edu_teacher；敏感：内部"})
    target_teacher_id: UUID | None = Field(default=None, foreign_key="edu_teacher.id", ondelete="RESTRICT", nullable=True, sa_column_kwargs={"comment": "代课教师；引用edu_teacher；敏感：内部"})
    teacher_role_code: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={"comment": "字典 edu_teacher_role；代课明确替换职责"})
    reason: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={"comment": "申请原因；内部自由文本，不进入AI"})
    legacy_change_id: UUID | None = Field(default=None, foreign_key="edu_sched_change.id", ondelete="RESTRICT", nullable=True, sa_column_kwargs={"comment": "可选原调代课申请引用；不凭其status伪造批准"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建动作人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改动作人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduScheduleChangeSlot(SQLModel, table=True):
    __tablename__ = "edu_sched_change_slot"
    __table_args__ = (
        UniqueConstraint("change_id", "sort_no"),
        UniqueConstraint("change_id", "slot_id"),
        {"comment": "变更目标节次：一行为变更明细选择的一个冻结作息节次，按连续顺序保存。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    change_id: UUID = Field(foreign_key="edu_sched_occurrence_change.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "所属真实变更明细"})
    slot_id: UUID = Field(foreign_key="edu_time_slot.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "真实节次；其时间读取该申请冻结作息"})
    sort_no: int = Field(nullable=False, sa_column_kwargs={"comment": "本次连排内顺序；从1开始"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建动作人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改动作人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduScheduleNoticeJob(SQLModel, table=True):
    __tablename__ = "edu_sched_notice_job"
    __table_args__ = (
        UniqueConstraint("org_id", "event_key"),
        CheckConstraint("attempt_count >= 0", name="nonnegative_attempts"),
        {"comment": "课表通知待发：一行为已提交审批或变更的幂等站内通知任务，失败可重试。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    request_id: UUID = Field(foreign_key="edu_sched_review_request.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "通知对应审批申请"})
    event_key: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": "稳定事件键；不含姓名或业务正文"})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "字典 edu_sched_notice_status"})
    attempt_count: int = Field(nullable=False, sa_column_kwargs={"comment": "实际尝试次数；次"})
    notification_id: UUID | None = Field(default=None, foreign_key="ntf_notification.id", ondelete="RESTRICT", nullable=True, sa_column_kwargs={"comment": "已创建公共通知；保留真实已读确认"})
    last_error_key: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={"comment": "可操作的失败原因标识，不含密钥或原始SQL"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建动作人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改动作人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()




class EduScheduleRelease(SQLModel, table=True):
    __tablename__ = "edu_sched_release"
    __table_args__ = (
        UniqueConstraint("org_id", "request_key"),
        UniqueConstraint("plan_id"),
        Index('idx_edu_sched_release_org_id_term_id_status_code','org_id','term_id','status_code','valid_from'),
        CheckConstraint("valid_to IS NULL OR valid_to > valid_from", name="valid_period"),
        {"comment": "整版课表发布：一行为一个学期课表版本的首次发布或统一替换审批；初次发布不伪造审批流程。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    request_key: UUID = Field(nullable=False, sa_column_kwargs={"comment": "本次整版发布幂等键"})
    plan_id: UUID = Field(foreign_key="edu_sched_plan.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "本次发布课表方案"})
    term_id: UUID = Field(foreign_key="edu_term.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "所属学期；首次发布判定按组织及学期"})
    snapshot_id: UUID = Field(foreign_key="edu_sched_plan_snapshot.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "完整定稿内容"})
    calendar_revision_id: UUID = Field(foreign_key="edu_sched_calendar_revision.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "本次使用的完整学期安排"})
    decision_kind_key: str = Field(max_length=32, nullable=False, sa_column_kwargs={"comment": "程序标识initial或replacement；首次发布或替换审批"})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "字典 edu_sched_review_status；批准后的显示状态由生效区间计算"})
    valid_from: date = Field(nullable=False, sa_column_kwargs={"comment": "启用日期；含当天；不回溯历史"})
    valid_to: date | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "结束日期；不含当天；版本切换时截止"})
    submitted_by: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "发布提交人；敏感：内部"})
    decided_by: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", nullable=True, sa_column_kwargs={"comment": "首次发布人或实际审核人；敏感：内部"})
    wf_instance_id: UUID | None = Field(default=None, foreign_key="wf_instance.id", ondelete="RESTRICT", nullable=True, sa_column_kwargs={"comment": "替换版本的真实公共审批实例；初次发布为空"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduScheduleReleaseItem(SQLModel, table=True):
    __tablename__ = "edu_sched_release_item"
    __table_args__ = (
        UniqueConstraint("release_id", "applicability_id"),
        UniqueConstraint("request_id"),
        Index('idx_edu_sched_release_item_applicability_id','applicability_id'),
        {"comment": "整版发布范围：一行为整版发布覆盖的一个真实班级范围及内部执行依据，不分别发起审批。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    release_id: UUID = Field(foreign_key="edu_sched_release.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "所属整版发布"})
    request_id: UUID = Field(foreign_key="edu_sched_review_request.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "班级执行依据；审批证据由所属整版发布统一提供"})
    applicability_id: UUID = Field(foreign_key="edu_sched_applicability.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "本次覆盖班级及专业范围"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduScheduleTermCalendar(SQLModel, table=True):
    __tablename__ = "edu_sched_term_calendar"
    __table_args__ = (
        UniqueConstraint("org_id", "term_id"),
        CheckConstraint("revision_no > 0", name="positive_revision"),
        {"comment": "学期安排配置：一行为本组织一个学期的学校时区和校历配置版本；发布时另存不可变快照。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    term_id: UUID = Field(foreign_key="edu_term.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "配置所属学期"})
    school_timezone: str = Field(default="Asia/Shanghai", max_length=64, nullable=False, sa_column_kwargs={"comment": "学校IANA时区；本教育项目初始配置为中国标准时间，可显式调整"})
    revision_no: int = Field(default=1, nullable=False, sa_column_kwargs={"comment": "配置版本；乐观并发校验使用"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduScheduleTermCalendarDay(SQLModel, table=True):
    __tablename__ = "edu_sched_term_calendar_day"
    __table_args__ = (
        UniqueConstraint("term_calendar_id", "occurrence_date"),
        {"comment": "学期安排例外：一行为学期配置中的一个停课或调休日；发布快照不随此配置修改。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    term_calendar_id: UUID = Field(foreign_key="edu_sched_term_calendar.id", ondelete="RESTRICT", nullable=False, sa_column_kwargs={"comment": "所属学期配置"})
    occurrence_date: date = Field(nullable=False, sa_column_kwargs={"comment": "需要调整的实际执行日期"})
    action_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={"comment": "字典 edu_sched_calendar_action"})
    teaching_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={"comment": "调休使用的教学模板日；停课为空"})
    reason: str = Field(max_length=2000, nullable=False, sa_column_kwargs={"comment": "调整原因；内部自由文本，不进入AI"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user；敏感：内部", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
