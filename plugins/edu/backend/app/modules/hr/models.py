"""人力资源（L2）表模型：hr_employee、hr_position_assignment、hr_employee_bank_account。

设计见 docs/foundation-platform/hr-employee-design.md §4.2。员工是一个人在一个组织的一段雇佣关系；
任职是员工与部门、岗位、职务之间的关系（带有效期，区分主岗和兼岗）。
"""

from datetime import date, datetime
from typing import Any
from uuid import UUID

from sqlalchemy import Index, Text, text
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

LEFT_STATUSES = ("resigned", "retired")


class HrEmployee(SQLModel, table=True):
    """员工：一行为一个人在一个组织的一段雇佣关系。"""

    __tablename__ = "hr_employee"
    __table_args__ = (
        Index("uk_hr_employee_org_id_employee_no", "org_id", "employee_no", unique=True, postgresql_where=text("deleted_at is null")),
        Index(
            "uk_hr_employee_party_id_org_id_current", "party_id", "org_id", unique=True,
            postgresql_where=text("deleted_at is null and employment_status_code not in ('resigned', 'retired')"),
        ),
        {'comment': '员工：一行为一个人在一个组织的一段雇佣关系。离职后再入职新开一条；同一组织内同时只有一条未离职的记录。部门、岗位通过任职表达。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    party_id: UUID = Field(foreign_key="md_person.party_id", index=True, nullable=False, sa_column_kwargs={'comment': '人员'})
    employee_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '工号'})
    employee_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '员工类型；字典 hr_employee_type'})
    employment_status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '在职状态；字典 hr_employment_status'})
    hire_date: date = Field(nullable=False, sa_column_kwargs={'comment': '入职日期'})
    regular_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '转正日期'})
    leave_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '离职日期'})
    leave_reason_code: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '离职原因；字典 hr_leave_reason'})
    highest_education_code: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '最高学历；字典 hr_education_level'})
    title_series_code: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '职称系列（聘任）；字典 hr_title_series'})
    title_level_code: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '职称等级（聘任）；字典 hr_title_level'})
    title_appointed_on: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '职称聘任日期'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field()


class HrPositionAssignment(SQLModel, table=True):
    """任职：一行为一个员工在一段时间内担任的一个部门岗位或职务。"""

    __tablename__ = "hr_position_assignment"
    __table_args__ = (
        Index(
            "uk_hr_position_assignment_employee_id_primary_current", "employee_id", unique=True,
            postgresql_where=text("is_primary and valid_to is null"),
        ),
        {'comment': '任职：一行为一个员工在一段时间内担任的一个部门岗位或职务。主岗有效期不重叠；任职只结束不删除。L1 通过汇报线提供器使用。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    employee_id: UUID = Field(foreign_key="hr_employee.id", index=True, nullable=False, sa_column_kwargs={'comment': '员工'})
    department_id: UUID = Field(foreign_key="sys_department.id", index=True, nullable=False, sa_column_kwargs={'comment': '所属部门；有岗位时必须等于岗位的部门'})
    position_id: UUID | None = Field(default=None, foreign_key="sys_position.id", index=True, nullable=True, sa_column_kwargs={'comment': '岗位'})
    manager_employee_id: UUID | None = Field(default=None, foreign_key="hr_employee.id", index=True, nullable=True, sa_column_kwargs={'comment': '直属上级；为空时按岗位汇报线推导'})
    is_primary: bool = bool_field('是否主岗；兼岗为否', default=True)
    valid_from: date = Field(nullable=False, sa_column_kwargs={'comment': '生效日期'})
    valid_to: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '失效日期；左闭右开，为空表示至今有效'})
    change_reason_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '变动原因；字典 hr_assignment_change_reason'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field()


class HrEmployeeBankAccount(SQLModel, table=True):
    """员工银行账户：一行为一名员工的一个收款账户。"""

    __tablename__ = "hr_employee_bank_account"
    __table_args__ = (
        {'comment': '员工银行账户：一行为一名员工的一个收款账户。机密信息，单独授权，加密存储。工资账户是雇佣关系的属性。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    employee_id: UUID = Field(foreign_key="hr_employee.id", index=True, nullable=False, sa_column_kwargs={'comment': '员工'})
    account_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '户名；敏感：机密'})
    account_no_encrypted: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={'comment': '账号（密文）；敏感：机密'})
    account_no_masked: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '账号（脱敏）；敏感：机密'})
    bank_name: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '开户行；敏感：机密'})
    is_primary: bool = bool_field('是否主要账户', default=False)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field()


__all__ = ["HrEmployee", "HrEmployeeBankAccount", "HrPositionAssignment", "LEFT_STATUSES"]
