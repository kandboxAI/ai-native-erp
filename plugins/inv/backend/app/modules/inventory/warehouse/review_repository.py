"""前置审批配置与最小账号引用；不读取认证信息或库存明细。"""
from sqlalchemy import and_, false, inspect, or_
from sqlmodel import select

from app.auth.scope_filters import org_column_scope_condition, resolve_effective_data_scope, table_scope_condition
from app.framework.db.models import utc_now
from app.framework.db.tenant import require_tenant_schema
from app.modules.department.models import SysDepartment
from app.modules.organization.models import SysOrg
from app.modules.role.models import SysRole
from app.modules.user_profile.models import SysUser
from app.modules.user_role.models import SysUserRole
from app.modules.workflow.runtime.assignee_resolver import permission_holder_condition
from app.auth.user_org_access import user_can_access_org_condition
from .access_repository import AUTHORIZE, repository as access_repository
from .review_models import InvWarehouseReviewRule

REVIEW_PERMISSION = "inventory_requisition:review"


def reviewer_scope_condition(model, user):
    """指定人是前置审批的关联范围；不授予该仓库的管理或最终审批关系。"""
    if REVIEW_PERMISSION not in user.permissions:
        return false()
    scope = org_column_scope_condition(model.org_id, user, REVIEW_PERMISSION)
    conditions = [model.reviewer_user_id == user.user_id]
    if scope is not None:
        conditions.append(scope)
    if resolve_effective_data_scope(user, REVIEW_PERMISSION) != "related":
        scope = table_scope_condition(model, user, REVIEW_PERMISSION)
        if scope is not None:
            conditions.append(scope)
    return and_(*conditions)


class WarehouseReviewRepository:
    async def missing_schema_parts(self, session):
        """仅检查当前租户的审批新结构；不以查询缺列异常作为正常控制流程。"""
        from ..models import InvWarehouse
        from app.modules.inventory_requisition.models import InvMaterialRequisition

        def inspect_schema(sync):
            connection = sync.connection()
            schema = require_tenant_schema() if connection.dialect.name == "postgresql" else None
            inspector = inspect(connection)
            required = {
                InvWarehouse.__tablename__: {"is_requisition_review_required"},
                InvWarehouseReviewRule.__tablename__: set(InvWarehouseReviewRule.__table__.columns.keys()),
                InvMaterialRequisition.__tablename__: {
                    "review_type_key", "review_label_snapshot", "reviewer_user_id", "reviewer_name_snapshot",
                    "reviewed_by", "reviewed_by_name_snapshot", "reviewed_at", "review_note",
                },
            }
            missing = []
            for table, expected in required.items():
                if not inspector.has_table(table, schema=schema):
                    missing.append(table)
                    continue
                actual = {column["name"] for column in inspector.get_columns(table, schema=schema)}
                missing.extend(f"{table}.{name}" for name in sorted(expected - actual))
            return missing

        return await session.run_sync(inspect_schema)

    async def managed(self, session, warehouse_id, user, *, lock=False):
        return await access_repository.managed(session, warehouse_id, user, lock=lock)

    async def rules(self, session, warehouse_id):
        return list((await session.exec(select(InvWarehouseReviewRule).where(
            InvWarehouseReviewRule.warehouse_id == warehouse_id,
            InvWarehouseReviewRule.valid_from <= utc_now(), InvWarehouseReviewRule.valid_to.is_(None),
        ))).all())

    async def reviewer_role_accounts(self, session, user, org_ids, role_nos):
        """按实际角色分配查询范围内的账号，部门仅用于展示。"""
        scope = org_column_scope_condition(SysUser.org_id, user, AUTHORIZE)
        query = (
            select(SysUser.id, SysUser.display_name, SysDepartment.department_name, SysRole.role_no)
            .join(SysUserRole, SysUserRole.user_id == SysUser.id)
            .join(SysRole, SysRole.id == SysUserRole.role_id)
            .join(SysOrg, SysOrg.id == SysUser.org_id)
            .outerjoin(SysDepartment, and_(SysDepartment.id == SysUser.department_id,
                SysDepartment.deleted_at.is_(None), SysDepartment.is_active.is_(True)))
            .where(SysUser.org_id.in_(org_ids), SysUser.is_active.is_(True), SysUser.deleted_at.is_(None),
                SysOrg.deleted_at.is_(None), SysOrg.is_active.is_(True),
                SysRole.role_no.in_(role_nos), SysRole.is_active.is_(True), SysRole.deleted_at.is_(None))
            .order_by(SysUser.display_name, SysUser.id)
        )
        if scope is not None:
            query = query.where(scope)
        return (await session.exec(query)).all()

    async def reviewer_options(self, session, warehouse, user, *, user_ids=None):
        # 配置人只能从自身授权范围内选择账号；审批人还须可访问仓库组织并持有真实权限。
        scope = org_column_scope_condition(SysUser.org_id, user, AUTHORIZE)
        conditions = [SysUser.is_active.is_(True), SysUser.deleted_at.is_(None),
            permission_holder_condition(REVIEW_PERMISSION),
            # 与登录上下文保持一致：主组织本身即可访问，不要求重复登记额外组织授权。
            or_(SysUser.org_id == warehouse.org_id, user_can_access_org_condition(warehouse.org_id))]
        if scope is not None:
            conditions.append(scope)
        if user_ids is not None:
            conditions.append(SysUser.id.in_(user_ids))
        rows = (await session.exec(select(SysUser.id, SysUser.display_name, SysDepartment.department_name)
            .join(SysDepartment, SysDepartment.id == SysUser.department_id)
            .where(*conditions, SysDepartment.deleted_at.is_(None), SysDepartment.is_active.is_(True))
            .order_by(SysDepartment.department_name, SysUser.display_name, SysUser.id))).all()
        return [{"id": row.id, "display_name": row.display_name or str(row.id), "department_name": row.department_name} for row in rows]

    async def reviewer(self, session, user_id):
        return (await session.exec(select(SysUser).where(SysUser.id == user_id,
            SysUser.is_active.is_(True), SysUser.deleted_at.is_(None)))).first()

    async def replace(self, session, warehouse, rules, wanted, actor):
        now = utc_now()
        retained = set()
        for row in rules:
            if wanted.get(row.applicant_type_key) == row.reviewer_user_id:
                retained.add(row.applicant_type_key)
            else:
                row.valid_to = now
                row.updated_at = now
                row.updated_by = actor.user_id
                session.add(row)
        # 先结束旧关系，再插入同一分类的新关系，避免当前关系部分唯一索引冲突。
        await session.flush()
        for key, user_id in wanted.items():
            if key not in retained:
                session.add(InvWarehouseReviewRule(org_id=warehouse.org_id, warehouse_id=warehouse.id,
                    applicant_type_key=key, reviewer_user_id=user_id, valid_from=now,
                    created_by=actor.user_id, updated_by=actor.user_id))
        warehouse.updated_at = now
        warehouse.updated_by = actor.user_id
        session.add(warehouse)
        await session.flush()


repository = WarehouseReviewRepository()
