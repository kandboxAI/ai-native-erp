"""仓库前置审批配置的历史关系。"""
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import CheckConstraint, DateTime, Index, text
from sqlalchemy.schema import conv
from sqlmodel import Field, SQLModel

from app.framework.db.models import audit_user_field, created_at_field, flex_form_field, id_field, org_field, updated_at_field


class InvWarehouseReviewRule(SQLModel, table=True):
    __tablename__ = "inv_warehouse_review_rule"
    __table_args__ = (
        Index("uk_inv_warehouse_review_rule_warehouse_id_applicant_type_key", "warehouse_id", "applicant_type_key",
              unique=True, postgresql_where=text("valid_to is null")),
        CheckConstraint("valid_to IS NULL OR valid_to >= valid_from", name=conv("ck_inv_warehouse_review_rule_period")),
        {"comment": "仓库前置审批规则：一行为某仓库一种申领人分类指定审批人的有效期间；停用或换人保留历史。"},
    )
    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    warehouse_id: UUID = Field(foreign_key="inv_warehouse.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "适用仓库；所属组织与 org_id 一致"})
    applicant_type_key: str = Field(max_length=64, sa_column_kwargs={"comment": "行业插件登记的稳定申领人分类标识；不按角色名称推断"})
    reviewer_user_id: UUID = Field(foreign_key="sys_user.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "指定前置审批的租户用户；仍须具备前置审批权限和组织范围；敏感级别：个人"})
    valid_from: datetime = Field(sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "配置生效时间；带时区，左闭右开"})
    valid_to: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), sa_column_kwargs={"comment": "配置结束时间；为空表示持续有效"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("创建人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("修改人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()
