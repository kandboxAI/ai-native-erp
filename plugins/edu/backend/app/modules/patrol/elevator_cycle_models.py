"""电梯周排查、月调度及隐患闭环。单据作废留存，事件只追加。"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, Numeric, Text, UniqueConstraint, text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field, bool_field, created_at_field, flex_form_field, id_field, org_field, updated_at_field,
)


class PatrolElevatorCycle(SQLModel, table=True):
    __tablename__ = "fac_patrol_elevator_cycle"
    __table_args__ = (
        Index("uk_fac_patrol_elevator_cycle_period", "elevator_id", "inspection_type_code", "period_start",
              unique=True, postgresql_where=text("status_code <> 'voided'")),
        Index("idx_fac_patrol_elevator_cycle_org_id_inspection_date", "org_id", "inspection_date"),
        CheckConstraint("period_end >= period_start", name="period_order"),
        CheckConstraint("version_no >= 1", name="version_positive"),
        {"comment": "一行是一台电梯一个自然周或自然月的检查单据，作废后可重新填报"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    elevator_id: UUID = Field(foreign_key="fac_patrol_elevator.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "检查电梯档案"})
    inspection_type_code: str = Field(max_length=16, sa_column_kwargs={"comment": "检查类型；字典 patrol_elevator_inspection_type"})
    inspection_date: date = Field(sa_column_kwargs={"comment": "实际检查日期；决定导出所属月份"})
    period_start: date = Field(sa_column_kwargs={"comment": "周期开始日期；周一或自然月首日"})
    period_end: date = Field(sa_column_kwargs={"comment": "周期结束日期；包含周日或月末"})
    status_code: str = Field(default="recorded", max_length=16, sa_column_kwargs={"comment": "巡查记录状态；字典 patrol_elevator_cycle_status；保存即有效"})
    version_no: int = Field(default=1, sa_column_kwargs={"comment": "乐观锁版本，每次修改及流转加一"})
    elevator_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "首次提交时电梯名称快照"})
    equipment_no_snapshot: str = Field(max_length=64, sa_column_kwargs={"comment": "首次提交时设备编号快照"})
    ledger_no_snapshot: str = Field(max_length=64, sa_column_kwargs={"comment": "首次提交时台账编号快照"})
    org_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "首次提交时单位名称快照"})
    manager_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "首次提交时负责人姓名快照；个人信息"})
    inspector_user_id: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "实际提交检查的租户账号"})
    inspector_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "检查人姓名快照；个人信息"})
    reviewer_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "历史线上复核账号；新巡查记录留空，导出后人工核验"})
    reviewer_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "历史复核人姓名快照；个人信息；新记录留空"})
    submitted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "服务端实际保存巡查记录的时间；历史为提交时间"})
    reviewed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "历史线上审核通过时间；新记录留空"})
    backfill_reason: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": "历史日期补录原因；自由文本"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class PatrolElevatorCycleItem(SQLModel, table=True):
    __tablename__ = "fac_patrol_elevator_cycle_item"
    __table_args__ = (UniqueConstraint("cycle_id", "item_key"), {"comment": "一行是周或月巡查记录的一个固定检查项；历史未完成记录保留"})
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    cycle_id: UUID = Field(foreign_key="fac_patrol_elevator_cycle.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "所属周或月检查单据"})
    item_key: str = Field(max_length=48, sa_column_kwargs={"comment": "检查项稳定程序标识"})
    category_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "检查分类快照"})
    item_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "检查项目名称快照"})
    content_snapshot: str = Field(sa_type=Text, sa_column_kwargs={"comment": "检查内容快照"})
    result_code: str | None = Field(default=None, max_length=16, sa_column_kwargs={"comment": "检查结果；字典 patrol_elevator_cycle_result；仅历史未完成记录允许空"})
    issue_description: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "问题描述；自由文本"})
    action_taken: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "处理措施；自由文本"})
    remark: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": "检查项备注；自由文本"})
    is_hazard: bool = bool_field("是否随巡查登记本项隐患；兼容历史未完成记录中的登记意向")
    hazard_risk_level_code: str | None = Field(default=None, max_length=16, sa_column_kwargs={"comment": "本次现场登记的隐患风险等级；字典 patrol_elevator_risk_level；未登记隐患时为空"})
    hazard_assignee_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "历史线上整改责任账号；引用租户用户；当前线下填写，新记录留空"})
    hazard_assignee_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "历史线上责任人姓名快照；个人信息；当前新记录留空"})
    hazard_deadline: date | None = Field(default=None, sa_column_kwargs={"comment": "历史线上整改期限；当前线下填写，新记录留空"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class PatrolElevatorCycleEvent(SQLModel, table=True):
    __tablename__ = "fac_patrol_elevator_cycle_event"
    __table_args__ = ({"comment": "一行是周月巡查的一次登记或作废事件；兼容历史操作；只追加，照片按事件绑定文件模块"},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    cycle_id: UUID = Field(foreign_key="fac_patrol_elevator_cycle.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "检查单据"})
    status_code: str = Field(max_length=16, sa_column_kwargs={"comment": "流转后的状态；字典 patrol_elevator_cycle_status"})
    note: str = Field(max_length=2000, sa_column_kwargs={"comment": "审核、退回或作废说明；提交事件包含服务端复核的现场距离；自由文本"})
    location_id: UUID | None = Field(default=None, foreign_key="md_location.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "提交事件实际校验的统一位置，审核事件为空"})
    location_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "提交时巡查位置名称快照"})
    latitude: Decimal | None = Field(default=None, sa_type=Numeric(10, 7), sa_column_kwargs={"comment": "提交时定位纬度；GCJ-02；位置个人信息"})
    longitude: Decimal | None = Field(default=None, sa_type=Numeric(10, 7), sa_column_kwargs={"comment": "提交时定位经度；GCJ-02；位置个人信息"})
    point_latitude_snapshot: Decimal | None = Field(default=None, sa_type=Numeric(10, 7), sa_column_kwargs={"comment": "提交时统一位置纬度快照；GCJ-02"})
    point_longitude_snapshot: Decimal | None = Field(default=None, sa_type=Numeric(10, 7), sa_column_kwargs={"comment": "提交时统一位置经度快照；GCJ-02"})
    distance_m: Decimal | None = Field(default=None, sa_type=Numeric(12, 2), sa_column_kwargs={"comment": "服务端复核的距离；单位米"})
    radius_m_snapshot: int | None = Field(default=None, sa_column_kwargs={"comment": "提交时允许打卡半径快照；单位米"})
    actor_user_id: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "事件操作人账号"})
    actor_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "操作人姓名快照；个人信息"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class PatrolElevatorHazard(SQLModel, table=True):
    __tablename__ = "fac_patrol_elevator_hazard"
    __table_args__ = (Index("idx_fac_patrol_elevator_hazard_org_id_deadline", "org_id", "deadline"),
                      Index("idx_fac_patrol_elevator_hazard_org_id_discovered_on", "org_id", "discovered_on"),
                      CheckConstraint("deadline >= discovered_on", name="deadline_order"),
                      CheckConstraint("version_no >= 1", name="version_positive"),
                      {"comment": "一行是一台电梯的一项已发现隐患；当前仅登记和导出，整改及复查在线下填写；历史数据保留"})
    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    elevator_id: UUID = Field(foreign_key="fac_patrol_elevator.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "隐患所属电梯"})
    elevator_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "隐患登记时电梯名称快照"})
    discovered_on: date = Field(sa_column_kwargs={"comment": "来源检查的实际发现日期"})
    description: str = Field(sa_type=Text, sa_column_kwargs={"comment": "隐患问题描述；自由文本"})
    risk_level_code: str = Field(max_length=16, sa_column_kwargs={"comment": "风险等级；字典 patrol_elevator_risk_level"})
    discoverer_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "来源巡查的发现人账号；保存时取巡查快照，历史记录可空"})
    discoverer_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "登记隐患时来源巡查发现人姓名快照；个人信息；历史未记录时可空"})
    measures: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "历史线上计划整改措施；自由文本；当前线下填写，新记录留空"})
    assignee_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "历史线上整改责任账号；当前线下登记，新记录留空"})
    assignee_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": "历史指派时责任人姓名快照；个人信息；当前新记录留空"})
    deadline: date | None = Field(default=None, sa_column_kwargs={"comment": "历史线上整改期限；本地业务日期；当前线下填写，新记录留空"})
    status_code: str = Field(default="recorded", max_length=24, sa_column_kwargs={"comment": "隐患登记状态；字典 patrol_elevator_hazard_status；新记录 recorded，历史整改状态保留但不用于闭环判断"})
    version_no: int = Field(default=1, sa_column_kwargs={"comment": "并发控制版本号，每次变更加一"})
    repair_order_id: UUID | None = Field(default=None, foreign_key="tkt_repair_order.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "关联维修工单；经维修模块公开契约验证，工单完成不自动闭环"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("登记人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class PatrolElevatorHazardSource(SQLModel, table=True):
    __tablename__ = "fac_patrol_elevator_hazard_source"
    __table_args__ = (
        UniqueConstraint("daily_item_id"), UniqueConstraint("cycle_item_id"),
        CheckConstraint("(daily_item_id IS NOT NULL) <> (cycle_item_id IS NOT NULL)", name="one_source"),
        {"comment": "一行将一项隐患关联到一个日周月检查项；同一隐患可以被重复检查发现，不重复登记"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    hazard_id: UUID = Field(foreign_key="fac_patrol_elevator_hazard.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "关联隐患"})
    daily_item_id: UUID | None = Field(default=None, foreign_key="fac_patrol_elevator_item.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "日管控异常检查项，与周月检查项二选一"})
    cycle_item_id: UUID | None = Field(default=None, foreign_key="fac_patrol_elevator_cycle_item.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "周月检查异常项，与日检查项二选一"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("关联人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人；来源关联只追加", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class PatrolElevatorHazardEvent(SQLModel, table=True):
    __tablename__ = "fac_patrol_elevator_hazard_event"
    __table_args__ = ({"comment": "一行是隐患登记、关联来源、维修关联、整改或复查事件；只追加，按事件绑定照片"},)
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    hazard_id: UUID = Field(foreign_key="fac_patrol_elevator_hazard.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "所属隐患"})
    event_key: str = Field(max_length=24, sa_column_kwargs={"comment": "程序事件标识 created/linked/repair/rectifying/rectified/passed/failed"})
    status_code: str = Field(max_length=24, sa_column_kwargs={"comment": "事件后的状态；字典 patrol_elevator_hazard_status"})
    note: str = Field(max_length=2000, sa_column_kwargs={"comment": "整改进展、结果或复查结论；自由文本"})
    repair_order_id: UUID | None = Field(default=None, foreign_key="tkt_repair_order.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "该事件发生时关联的维修工单，保留更换关联的历史"})
    repair_order_no_snapshot: str | None = Field(default=None, max_length=64, sa_column_kwargs={"comment": "关联维修事件的工单编号快照"})
    actor_user_id: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "事件操作人账号"})
    actor_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "操作人姓名快照；个人信息"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
