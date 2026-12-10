"""周月教学检查快照、逐项证据及独立整改闭环；不写质量评分。"""
from datetime import date, datetime
from uuid import UUID
from sqlalchemy import CheckConstraint, DateTime, Index, Text, UniqueConstraint
from sqlmodel import SQLModel, Field
from app.framework.db.models import id_field, org_field, audit_user_field, created_at_field, updated_at_field, flex_form_field

class EduTeachingCheckBatch(SQLModel, table=True):
    __tablename__ = "edu_eval_check_batch"
    __table_args__ = (Index("idx_edu_eval_check_batch_org_created_at", "org_id", "created_at"), CheckConstraint("date_to >= date_from AND cutoff_date >= date_from AND cutoff_date <= date_to", name="date_range"), {"comment": "检查批次；一行是一次周月汇总的不可变快照，重复检查追加批次。"},)
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("最后修改人", ondelete="RESTRICT")
    flex_form: dict = flex_form_field()
    period_code: str = Field(max_length=16, sa_column_kwargs={"comment": "周期；字典 edu_eval_check_period"})
    date_from: date = Field(sa_column_kwargs={"comment": "周期开始日期"})
    date_to: date = Field(sa_column_kwargs={"comment": "周期结束日期"})
    cutoff_date: date = Field(sa_column_kwargs={"comment": "本次实际检查截止日期；最多截至昨日，后续新检查不覆盖本快照"})
    rule_version: str = Field(max_length=32, sa_column_kwargs={"comment": "统计规则版本；程序定义的说明版本，不是字典"})

class EduTeachingCheckSource(SQLModel, table=True):
    __tablename__ = "edu_eval_check_source"
    __table_args__ = (UniqueConstraint("batch_id", "source_key", name="uk_edu_eval_check_source_batch_source"), CheckConstraint("expected_count >= 0 AND completed_count >= 0 AND completed_count <= expected_count", name="counts"), {"comment": "一行代表一个检查批次的一类来源；失败和不适用均不计入分母。"},)
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("最后修改人", ondelete="RESTRICT")
    flex_form: dict = flex_form_field()
    batch_id: UUID = Field(foreign_key="edu_eval_check_batch.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属检查批次"})
    source_key: str = Field(max_length=32, sa_column_kwargs={"comment": "程序定义的七类证据来源稳定标识"})
    status_code: str = Field(max_length=20, sa_column_kwargs={"comment": "来源状态；字典 edu_eval_check_source_status"})
    expected_count: int = Field(default=0, sa_column_kwargs={"comment": "应完成数量；失败或不适用为零但不计分母"})
    completed_count: int = Field(default=0, sa_column_kwargs={"comment": "有来源证据的实完成数量"})
    reason: str = Field(sa_type=Text, sa_column_kwargs={"comment": "取数口径、不适用或失败原因；无个人自由文本数据"})

class EduTeachingCheckItem(SQLModel, table=True):
    __tablename__ = "edu_eval_check_item"
    __table_args__ = (UniqueConstraint("source_id", "business_key", name="uk_edu_eval_check_item_source_business"), {"comment": "一行代表一次检查的一项应完成事项；业务定位与当时结论留存。"},)
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("最后修改人", ondelete="RESTRICT")
    flex_form: dict = flex_form_field()
    source_id: UUID = Field(foreign_key="edu_eval_check_source.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属检查来源结果"})
    business_key: str = Field(max_length=220, sa_column_kwargs={"comment": "本来源拥有者生成的定位键；含日期及真实实体ID；多态原对象关联见领域契约"})
    title_snapshot: str = Field(max_length=300, sa_column_kwargs={"comment": "检查时事项摘要快照；敏感：内部"})
    is_completed: bool = Field(sa_column_kwargs={"comment": "检查时是否已有完成证据"})
    reason: str = Field(max_length=500, sa_column_kwargs={"comment": "检查结论及缺项原因；不认定实际教学完成"})
    source_path: str = Field(max_length=160, sa_column_kwargs={"comment": "站内业务页路径；只由服务端生成"})

class EduTeachingRectification(SQLModel, table=True):
    __tablename__ = "edu_eval_check_rectification"
    __table_args__ = (UniqueConstraint("org_id", "source_key", "business_key", name="uk_edu_eval_check_rectification_source_business"), Index("idx_edu_eval_check_rectification_org_status", "org_id", "status_code"), Index("idx_edu_eval_check_rectification_org_owner", "org_id", "owner_user_id"), Index("idx_edu_eval_check_rectification_org_reviewer", "org_id", "reviewer_user_id"), CheckConstraint("version_no > 0", name="positive_version"), CheckConstraint("owner_user_id <> reviewer_user_id", name="independent_reviewer"), {"comment": "一行是一个缺项的整改任务；跨周月重复检查只派一次，可重开。"},)
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("最后修改人", ondelete="RESTRICT")
    flex_form: dict = flex_form_field()
    item_id: UUID = Field(foreign_key="edu_eval_check_item.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "派单时原始缺项快照，永不改指最新检查"})
    source_key: str = Field(max_length=32, sa_column_kwargs={"comment": "来源稳定程序标识"})
    business_key: str = Field(max_length=220, sa_column_kwargs={"comment": "原业务定位键；多态原对象关联见检查条目契约"})
    title_snapshot: str = Field(max_length=300, sa_column_kwargs={"comment": "派单时缺项摘要；敏感：内部"})
    owner_user_id: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "整改责任人租户用户"})
    reviewer_user_id: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "指定独立复核人；处理时仍验证实时权限与范围"})
    due_date: date = Field(sa_column_kwargs={"comment": "本轮整改截止日期"})
    status_code: str = Field(max_length=20, sa_column_kwargs={"comment": "整改状态；字典 edu_eval_check_rectification_status"})
    version_no: int = Field(default=1, sa_column_kwargs={"comment": "乐观并发版本号"})

class EduTeachingRectificationEvent(SQLModel, table=True):
    __tablename__ = "edu_eval_check_rectification_event"
    __table_args__ = (UniqueConstraint("task_id", "version_no", name="uk_edu_eval_check_rectification_event_version"), {"comment": "整改只追加事件；一行是一次派单、提交、关闭、退回或重开，附件绑定此事件。"})
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("处理人", ondelete="RESTRICT")
    task_id: UUID = Field(foreign_key="edu_eval_check_rectification.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属整改任务"})
    version_no: int = Field(sa_column_kwargs={"comment": "动作完成后的任务版本号"})
    action_code: str = Field(max_length=20, sa_column_kwargs={"comment": "动作；字典 edu_eval_check_rectification_action"})
    note: str = Field(sa_type=Text, sa_column_kwargs={"comment": "整改要求、证据说明或复核意见；敏感：内部"})
    due_date_snapshot: date = Field(sa_column_kwargs={"comment": "动作时本轮截止日期快照"})
