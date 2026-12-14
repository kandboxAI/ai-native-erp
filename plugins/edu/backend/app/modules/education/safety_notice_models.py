"""放假安排及下发快照；阅读、渠道投递仍由通知中心拥有。"""
from datetime import date, datetime, time
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Text, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    id_field, org_field, bool_field, created_at_field, updated_at_field,
    audit_user_field, deleted_at_field, flex_form_field,
)


class EduSafetyNoticeTemplate(SQLModel, table=True):
    __tablename__ = "edu_safe_notice_template"
    __table_args__ = (UniqueConstraint("org_id", "template_key", name="uk_edu_safe_notice_template_org_id_template_key"),
        {"comment": "家校通知模板：一行为一个学校或校区的完整通知模板。"})
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    template_key: str = Field(max_length=64, sa_column_kwargs={"comment": "模板稳定程序标识"})
    template_name: str = Field(max_length=128, sa_column_kwargs={"comment": "模板名称"})
    title_template: str = Field(default="", max_length=256, sa_column_kwargs={"server_default": "", "comment": "通知标题模板；支持受控占位符"})
    standard_content: str = Field(sa_type=Text, sa_column_kwargs={"comment": "完整通知正文模板；不传模型；敏感：内部自由文本"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduHoliday(SQLModel, table=True):
    __tablename__ = "edu_sched_holiday"
    __table_args__ = (
        Index("idx_edu_sched_holiday_org_id_notify_at", "org_id", "notify_at"),
        CheckConstraint("version_no > 0", name="positive_version"),
        CheckConstraint("holiday_end_date >= holiday_start_date AND return_date > holiday_end_date", name="date_interval"),
        CheckConstraint("send_weekday >= 0 AND send_weekday <= 6", name="weekday"),
        CheckConstraint("send_month_day >= 1 AND send_month_day <= 31", name="send_month_day_range"),
        CheckConstraint("holiday_start_offset >= 0 AND holiday_start_offset <= holiday_end_offset AND holiday_end_offset < return_offset AND return_offset <= 14", name="offset_interval"),
        CheckConstraint("schedule_end_date >= schedule_start_date", name="schedule_interval"),
        CheckConstraint("can_receive_student OR can_receive_guardian", name="audience"),
        {"comment": "家校通知及发送计划：一行为一份普通或放假通知。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    holiday_name: str = Field(max_length=128, sa_column_kwargs={"comment": "假期名称或普通通知标题；不传模型"})
    title_template: str = Field(default="", max_length=256, sa_column_kwargs={"server_default": "", "comment": "本次通知标题模板；敏感：内部自由文本"})
    school_duty_phone: str = Field(default="", max_length=64, sa_column_kwargs={"server_default": "", "comment": "本次通知学校值班电话；敏感：内部联系方式；不传模型"})
    publisher_name: str = Field(default="", max_length=128, sa_column_kwargs={"server_default": "", "comment": "本次通知落款单位名称；不传模型"})
    notice_kind_key: str = Field(default="holiday", max_length=16, sa_column_kwargs={"server_default": "holiday", "comment": "通知类型程序标识：holiday放假、general普通"})
    send_mode_key: str = Field(default="immediate", max_length=16, sa_column_kwargs={"server_default": "immediate", "comment": "发送方式程序标识：immediate立即、once定时、daily每天、weekly每周、monthly每月"})
    holiday_start_date: date | None = Field(default=None, sa_column_kwargs={"comment": "放假开始日期；纯日期"})
    holiday_end_date: date | None = Field(default=None, sa_column_kwargs={"comment": "放假结束日期；含当天"})
    return_date: date | None = Field(default=None, sa_column_kwargs={"comment": "返校日期；纯日期"})
    schedule_start_date: date | None = Field(default=None, sa_column_kwargs={"comment": "周期发送计划生效日期；含当天"})
    schedule_end_date: date | None = Field(default=None, sa_column_kwargs={"comment": "周期发送计划结束日期；含当天；空表示长期有效，直至暂停或删除"})
    send_weekday: int | None = Field(default=None, sa_column_kwargs={"comment": "每周发送星期；0周一至6周日"})
    send_month_day: int | None = Field(default=None, sa_column_kwargs={"comment": "每月发送日；1至31，不足指定日的月份按月末发送"})
    send_time: time | None = Field(default=None, sa_column_kwargs={"comment": "周期发送当地时间；配合学校时区"})
    holiday_start_offset: int = Field(default=0, sa_column_kwargs={"server_default": "0", "comment": "周期放假开始距发送日天数；0至6"})
    holiday_end_offset: int = Field(default=2, sa_column_kwargs={"server_default": "2", "comment": "周期放假结束距发送日天数；0至13"})
    return_offset: int = Field(default=3, sa_column_kwargs={"server_default": "3", "comment": "周期返校距发送日天数；1至14"})
    can_receive_student: bool = bool_field("是否向学生本人发送", default=True)
    can_receive_guardian: bool = bool_field("是否向家长发送", default=True)
    is_home_checkin_required: bool = bool_field("是否随放假通知向收件学生及家长发到家打卡待办")
    school_timezone: str = Field(max_length=64, sa_column_kwargs={"comment": "校方明确的IANA学校时区"})
    notify_at: datetime = Field(sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "计划下次发送时间；带时区"})
    version_no: int = Field(default=1, sa_column_kwargs={"comment": "通知版本或周期批次号；修订与周期推进递增"})
    is_active: bool = bool_field("是否认可此安排并启用自动下发")
    safety_content: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "本次通知完整正文或含受控占位符的周期正文；敏感：内部自由文本"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduHolidayClass(SQLModel, table=True):
    __tablename__ = "edu_sched_holiday_class"
    __table_args__ = (UniqueConstraint("holiday_id", "class_id"),
        {"comment": "放假适用班级：一行为一次放假安排明确包含的一个班级。"})
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    holiday_id: UUID = Field(foreign_key="edu_sched_holiday.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "放假安排；引用edu_sched_holiday"})
    class_id: UUID = Field(foreign_key="edu_class.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "适用班级；引用edu_class"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduSafetyNoticeTarget(SQLModel, table=True):
    __tablename__ = "edu_safe_notice_target"
    __table_args__ = (
        UniqueConstraint("holiday_id", "student_id", name="uk_edu_safe_notice_target_holiday_id_student_id"),
        {"comment": "家校通知指定名单：一行为一份通知指定的一名学生及其家长接收选项。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    holiday_id: UUID = Field(foreign_key="edu_sched_holiday.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "家校通知；引用edu_sched_holiday"})
    student_id: UUID = Field(foreign_key="edu_student.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "指定学生；引用edu_student"})
    can_receive_student: bool = bool_field("是否指定学生本人")
    can_receive_guardian: bool = bool_field("是否指定该学生的有效家长")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduSafetyNoticeBatch(SQLModel, table=True):
    __tablename__ = "edu_safe_notice_batch"
    __table_args__ = (UniqueConstraint("holiday_id", "version_no", "class_id"),
        {"comment": "放假通知下发批次：一行为一次放假安排的一个版本向一个班级的下发；成功后不覆盖快照。"})
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    holiday_id: UUID = Field(foreign_key="edu_sched_holiday.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "放假安排；引用edu_sched_holiday"})
    version_no: int = Field(sa_column_kwargs={"comment": "下发时安排版本号快照"})
    class_id: UUID = Field(foreign_key="edu_class.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "接收班级；引用edu_class"})
    notification_id: UUID | None = Field(default=None, foreign_key="ntf_notification.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "通知中心实际通知；空表示尚未成功登记"})
    class_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "下发时班级名称快照"})
    error_note: str | None = Field(default=None, max_length=512, sa_column_kwargs={"comment": "需校方处理的中文异常摘要；不含供应商报文"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user；自动任务为空", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user；自动任务为空", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduSafetyNoticeAudience(SQLModel, table=True):
    __tablename__ = "edu_safe_notice_audience"
    __table_args__ = (Index("idx_edu_safe_notice_audience_batch_id", "batch_id"),
        {"comment": "放假通知收件关系快照：一行为一个学生本人或其一位监护人的应收关系；保留无账号记录。"})
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    batch_id: UUID = Field(foreign_key="edu_safe_notice_batch.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "下发批次；引用edu_safe_notice_batch"})
    student_id: UUID = Field(foreign_key="edu_student.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "对应学生；引用edu_student"})
    guardian_id: UUID | None = Field(default=None, foreign_key="edu_guardian.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "对应家长；引用edu_guardian；本人记录或未绑定家长时为空"})
    is_guardian: bool = bool_field("是否为家长应收关系；未绑定家长也保留一行")
    user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "下发时可用接收账号；引用sys_user；无可用账号时为空"})
    student_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "下发时学生姓名快照；敏感：个人"})
    recipient_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "下发时接收人姓名快照；敏感：个人"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；引用sys_user；自动任务为空", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user；自动任务为空", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduSafetyHomeCheckin(SQLModel, table=True):
    __tablename__ = "edu_safe_home_checkin"
    __table_args__ = (
        UniqueConstraint("batch_id", "student_id", name="uk_edu_safe_home_checkin_batch_id_student_id"),
        Index("idx_edu_safe_home_checkin_student_user_id", "student_user_id"),
        {"comment": "学生到家打卡：一行为当期放假通知班级批次中一名学生的应打卡记录。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    batch_id: UUID = Field(foreign_key="edu_safe_notice_batch.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "放假通知班级批次；引用edu_safe_notice_batch"})
    student_id: UUID = Field(foreign_key="edu_student.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "应打卡学生；引用edu_student"})
    student_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "分配待办的学生本人账号；引用sys_user；空表示无可用账号"})
    has_guardian_account: bool = bool_field("是否已向至少一位家长的可用账号分配打卡待办")
    student_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "通知下发时学生姓名快照；敏感：个人"})
    checked_in_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "学生本人或家长首次确认到家的时间；空表示未打卡"})
    checked_in_by: UUID | None = audit_user_field("首次确认到家的学生或家长账号；引用sys_user", ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人；自动发送时为空；引用sys_user", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；引用sys_user", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
