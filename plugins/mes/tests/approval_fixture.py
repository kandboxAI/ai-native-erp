"""供业务测试使用的最小部门与账号表。"""
from uuid import uuid4
from sqlalchemy import Boolean, Column, DateTime, Table, Uuid


def approval_department(metadata):
    department = Table("sys_department", metadata, Column("id", Uuid, primary_key=True),
                       Column("is_active", Boolean, default=True), Column("deleted_at", DateTime))
    identifier = uuid4()
    account = metadata.tables["sys_user"]
    account.append_column(Column("department_id", Uuid, default=identifier))
    account.append_column(Column("is_active", Boolean, default=True))
    account.append_column(Column("deleted_at", DateTime))
    return department.insert().values(id=identifier)
