"""巡查地点、巡查记录与现场照片。"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Index, Numeric, Text, UniqueConstraint, text
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    bool_field,
    created_at_field,
    deleted_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
)


class PatrolPoint(SQLModel, table=True):
    __tablename__ = "fac_patrol_point"
    location_id: UUID | None = Field(default=None, foreign_key="md_location.id", ondelete="RESTRICT", index=True,
        sa_column_kwargs={"comment": "统一物理位置；引用 md_location.id；历史点位待人工关联"})
    __table_args__ = (
        Index(
            "uk_fac_patrol_point_org_area_name",
            "org_id",
            "patrol_area_key",
            "point_name",
            unique=True,
            postgresql_where=text("deleted_at is null"),
        ),
        {"comment": "巡查固定地点，按业务归属隔离"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    patrol_area_key: str = Field(default="logistics", max_length=24, sa_column_kwargs={"server_default": text("'logistics'"), "comment": "巡查业务归属标识，logistics 后勤、student 学生科"})
    point_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '巡查地点名称'})
    location_description: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": '巡查地点位置说明'})
    latitude: Decimal = Field(sa_type=Numeric(10, 7), nullable=False, sa_column_kwargs={"comment": '纬度，单位：度；按客户端定位坐标系；敏感：定位信息'})
    longitude: Decimal = Field(sa_type=Numeric(10, 7), nullable=False, sa_column_kwargs={"comment": '经度，单位：度；按客户端定位坐标系；敏感：定位信息'})
    radius_m: int = Field(default=200, nullable=False, sa_column_kwargs={"comment": '允许打卡半径，单位：米'})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={"comment": '显示顺序，数值越小越靠前'})
    is_active: bool = bool_field("是否启用", default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人")
    flex_form: dict[str, Any] = flex_form_field()


class PatrolRecord(SQLModel, table=True):
    __tablename__ = "fac_patrol_record"
    location_id: UUID | None = Field(default=None, foreign_key="md_location.id", ondelete="RESTRICT", index=True,
        sa_column_kwargs={"comment": "打卡时巡查点关联的物理位置；历史记录可为空"})
    point_latitude_snapshot: Decimal | None = Field(default=None, sa_type=Numeric(10, 7), sa_column_kwargs={"comment": "打卡时目标位置纬度快照，单位：度；坐标系 GCJ-02；敏感级别：内部定位信息"})
    point_longitude_snapshot: Decimal | None = Field(default=None, sa_type=Numeric(10, 7), sa_column_kwargs={"comment": "打卡时目标位置经度快照，单位：度；坐标系 GCJ-02；敏感级别：内部定位信息"})
    radius_m_snapshot: int | None = Field(default=None, sa_column_kwargs={"comment": "打卡时允许半径快照，单位：米"})
    __table_args__ = (
        Index("idx_fac_patrol_record_org_checked_at", "org_id", "checked_at"),
        Index("idx_fac_patrol_record_inspector_checked_at", "inspector_user_id", "checked_at"),
        {"comment": "后勤人员现场巡查打卡记录"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    point_id: UUID = Field(foreign_key="fac_patrol_point.id", index=True, nullable=False, sa_column_kwargs={"comment": '巡查地点；引用 fac_patrol_point.id'})
    point_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '打卡时巡查地点名称快照'})
    inspector_user_id: UUID = Field(foreign_key="sys_user.id", index=True, nullable=False, sa_column_kwargs={"comment": '巡查用户；引用 sys_user.id'})
    inspector_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={"comment": '打卡时巡查人姓名快照；敏感：个人信息'})
    department_id: UUID | None = Field(default=None, foreign_key="sys_department.id", index=True, sa_column_kwargs={"comment": '部门；引用 sys_department.id'})
    department_name_snapshot: str | None = Field(default=None, max_length=128, sa_column_kwargs={"comment": '打卡时部门名称快照'})
    latitude: Decimal = Field(sa_type=Numeric(10, 7), nullable=False, sa_column_kwargs={"comment": '纬度，单位：度；按客户端定位坐标系；敏感：定位信息'})
    longitude: Decimal = Field(sa_type=Numeric(10, 7), nullable=False, sa_column_kwargs={"comment": '经度，单位：度；按客户端定位坐标系；敏感：定位信息'})
    location_accuracy_m: Decimal | None = Field(default=None, sa_type=Numeric(10, 2), sa_column_kwargs={"comment": '定位精度，单位：米'})
    distance_m: Decimal = Field(sa_type=Numeric(10, 2), nullable=False, sa_column_kwargs={"comment": '距巡查地点距离，单位：米'})
    range_status_code: str = Field(max_length=16, nullable=False, sa_column_kwargs={"comment": '定位范围状态；字典 patrol_range_status'})
    result_code: str = Field(max_length=16, nullable=False, sa_column_kwargs={"comment": '巡查结果；字典 patrol_result'})
    remark: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": '备注；自由文本，默认不向 AI 发布'})
    outside_reason: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": '范围外打卡原因；自由文本，默认不向 AI 发布'})
    device_info: str | None = Field(default=None, max_length=500, sa_column_kwargs={"comment": '定位设备信息；敏感：个人信息'})
    checked_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={"comment": '巡查打卡时间'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人")
    flex_form: dict[str, Any] = flex_form_field()


class PatrolElevator(SQLModel, table=True):
    __tablename__ = "fac_patrol_elevator"
    __table_args__ = (
        Index("uk_fac_patrol_elevator_org_id_equipment_no", "org_id", "equipment_no",
              unique=True, postgresql_where=text("deleted_at IS NULL")),
        Index("uk_fac_patrol_elevator_org_id_ledger_no", "org_id", "ledger_no",
              unique=True, postgresql_where=text("deleted_at IS NULL")),
        {"comment": "一行是一台纳入后勤巡查的电梯档案"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False, ondelete="RESTRICT")
    location_id: UUID = Field(foreign_key="md_location.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "电梯打卡的统一物理位置"})
    elevator_name: str = Field(max_length=128, sa_column_kwargs={"comment": "电梯名称"})
    equipment_no: str = Field(max_length=64, sa_column_kwargs={"comment": "电梯设备编号"})
    ledger_no: str = Field(max_length=64, sa_column_kwargs={"comment": "电梯安全检查台账编号"})
    manager_user_id: UUID | None = Field(
        default=None, foreign_key="sys_user.id", ondelete="SET NULL", index=True,
        sa_column_kwargs={"comment": "电梯负责人账号；历史仅登记姓名时为空"},
    )
    manager_name: str = Field(max_length=128, sa_column_kwargs={"comment": "选择负责人时的姓名，兼容历史手填；个人信息"})
    is_active: bool = bool_field("是否启用巡查", default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="SET NULL")
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field("删除人", ondelete="SET NULL")
    flex_form: dict[str, Any] = flex_form_field()


class PatrolElevatorDaily(SQLModel, table=True):
    __tablename__ = "fac_patrol_elevator_daily"
    __table_args__ = (
        UniqueConstraint("record_id"),
        Index("uk_fac_patrol_elevator_daily_elevator_id_inspection_date",
              "elevator_id", "inspection_date", unique=True, postgresql_where=text("voided_at IS NULL")),
        {"comment": "一行是一份电梯日管控记录，关联一次巡查打卡"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    record_id: UUID = Field(foreign_key="fac_patrol_record.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "对应的巡查打卡记录"})
    elevator_id: UUID = Field(foreign_key="fac_patrol_elevator.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "巡查电梯档案"})
    inspection_date: date = Field(sa_column_kwargs={"comment": "实际检查日期；本地业务日期"})
    elevator_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "归档时电梯名称快照"})
    equipment_no_snapshot: str = Field(max_length=64, sa_column_kwargs={"comment": "归档时设备编号快照"})
    ledger_no_snapshot: str = Field(max_length=64, sa_column_kwargs={"comment": "归档时台账编号快照"})
    org_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "归档时单位名称快照"})
    manager_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "归档时负责人姓名快照；个人信息"})
    handling_result: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "异常情况处理结果；自由文本"})
    backfill_reason: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": "补录原因；自由文本"})
    voided_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "正式记录作废时间；为空表示有效"})
    voided_by: UUID | None = audit_user_field("作废人", ondelete="RESTRICT")
    void_reason: str | None = Field(default=None, max_length=1000, sa_column_kwargs={"comment": "作废原因；自由文本"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="SET NULL")
    flex_form: dict[str, Any] = flex_form_field()


class PatrolElevatorItem(SQLModel, table=True):
    __tablename__ = "fac_patrol_elevator_item"
    __table_args__ = (
        UniqueConstraint("daily_id", "item_key"),
        {"comment": "一行是一次电梯日管控中的一个检查项及其结果"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    daily_id: UUID = Field(foreign_key="fac_patrol_elevator_daily.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "所属电梯日管控记录"})
    item_key: str = Field(max_length=48, sa_column_kwargs={"comment": "日管控检查项稳定标识"})
    item_name_snapshot: str = Field(max_length=128, sa_column_kwargs={"comment": "归档时检查项名称快照"})
    result_code: str = Field(max_length=24, sa_column_kwargs={"comment": "检查项结果；字典 patrol_elevator_result"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="SET NULL")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="SET NULL")
    flex_form: dict[str, Any] = flex_form_field()


from .elevator_cycle_models import (  # noqa: E402,F401 统一模型收集入口
    PatrolElevatorCycle, PatrolElevatorCycleItem, PatrolElevatorCycleEvent,
    PatrolElevatorHazard, PatrolElevatorHazardSource, PatrolElevatorHazardEvent,
)

__all__ = ["PatrolElevator", "PatrolElevatorDaily", "PatrolElevatorItem", "PatrolPoint", "PatrolRecord",
           "PatrolElevatorCycle", "PatrolElevatorCycleItem", "PatrolElevatorCycleEvent",
           "PatrolElevatorHazard", "PatrolElevatorHazardSource", "PatrolElevatorHazardEvent"]
