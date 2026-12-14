"""财务演示持久化；所有读取限定当前租户、组织范围及未删除数据。"""
from decimal import Decimal
from datetime import date
from sqlalchemy import func, or_, extract
from sqlmodel import select, delete

from app.auth.scope_filters import alive_condition, scoped_conditions
from app.auth.scope_filters import org_column_scope_condition
from app.core.exceptions import AppException
from .models import MODELS, CHILD_MODELS
from .specs import SPECS

READ = 'finance_demo:list'


def dashboard_conditions(entity, key, year):
    """经营看板下钻的固定查询契约，调用方不能选择任意字段或绕过范围。"""
    valid = {'expense': {'expenseClaim', 'purchaseInvoice'}, 'budget': {'budget'}, 'asset': {'asset'}}
    if key not in valid or entity not in valid[key] or (key != 'asset' and year is None):
        raise AppException('看板指标与明细类型或年度不匹配', 422)
    model = MODELS[entity]
    if key == 'asset':
        return [model.status_code.in_(['submitted','partially_depreciated','fully_depreciated','in_maintenance','capitalized'])]
    if key == 'budget':
        return [model.fiscal_year == year, model.status_code == 'submitted']
    period = [model.posting_date >= date(year, 1, 1), model.posting_date < date(year + 1, 1, 1)]
    if entity == 'expenseClaim':
        return [*period, model.status_code == 'paid']
    return [*period, model.currency_code == 'CNY', model.is_return.is_(False),
        model.status_code.not_in(['draft','cancelled','return','debit_note_issued']),
        model.grand_total > model.outstanding_amount]


def conditions(model, user, permission=READ):
    return scoped_conditions(model, user, permission)


class FinanceDemoRepository:
    async def retire_purchase_demo(self, session, user, org_id):
        """仅软删固定采购种子及其明细，保留历史关联与其他编号。"""
        import re
        from app.framework.db.models import utc_now
        result = {}
        for entity, prefix in [('purchaseInvoice', 'PI'), ('purchaseReceipt', 'PR'),
                               ('purchaseOrder', 'PO'), ('materialRequest', 'MR')]:
            model = MODELS[entity]
            rows = (await session.exec(self.statement(entity, user, 'finance_demo:delete').where(
                model.org_id == org_id, model.document_no.startswith(f'DEMO-{prefix}-', autoescape=True),
            ).with_for_update())).all()
            selected = [r for r in rows if re.fullmatch(
                rf'DEMO-{prefix}-(?:\d{{4}}-01|\d{{6}}-01' + (r'|\d{4}-PENDING' if prefix == 'PO' else '') + ')', r.document_no)]
            now = utc_now()
            for row in selected:
                row.deleted_at = row.updated_at = now
                row.deleted_by = row.updated_by = user.user_id
                session.add(row)
            for child in SPECS[entity]['children']:
                children = await self.children(session, entity, child['prop'], [r.id for r in selected], [org_id])
                for row in children:
                    row.deleted_at = row.updated_at = now
                    row.deleted_by = row.updated_by = user.user_id
                    session.add(row)
            result[entity] = len(selected)
        await session.flush()
        return result

    async def retire_expense_demo(self, session, user, org_id):
        """仅软删既有种子固定编号的费用样本；不触及人工编号或其他组织。"""
        import re
        from app.framework.db.models import utc_now
        model = MODELS['expenseClaim']
        rows = (await session.exec(self.statement('expenseClaim', user, 'finance_demo:delete').where(
            model.org_id == org_id, model.document_no.startswith('DEMO-EXP-', autoescape=True),
        ).with_for_update())).all()
        count = 0
        for row in rows:
            if not re.fullmatch(r'DEMO-EXP-(?:\d{4}-(?:0[1-3]|PENDING)|\d{6}-0[1-3])', row.document_no):
                continue
            row.deleted_at = row.updated_at = utc_now()
            row.deleted_by = row.updated_by = user.user_id
            session.add(row)
            count += 1
        await session.flush()
        return count

    async def backfill_org(self, session, org_name, *, lock=False):
        """显式补数的目标组织；唯一名称核对，写入时锁定组织以串行化同组织补数。"""
        from app.modules.organization.models import SysOrg
        statement = select(SysOrg).where(SysOrg.org_name == org_name,
            SysOrg.is_active.is_(True), alive_condition(SysOrg))
        if lock:
            statement = statement.with_for_update()
        rows = (await session.exec(statement)).all()
        if len(rows) != 1:
            raise AppException('目标组织名称不存在或不唯一，请核对 --org-name',422)
        return rows[0]

    async def check_backfill_structure(self, session):
        """只核对本模块所需表和列，不生成或执行迁移。"""
        from sqlalchemy import inspect
        from app.framework.db.tenant import get_tenant_schema
        def check(sync):
            inspector = inspect(sync.connection())
            schema = get_tenant_schema() if sync.bind.dialect.name == 'postgresql' else None
            tables = set(inspector.get_table_names(schema=schema))
            missing = []
            for model in [*MODELS.values(), *CHILD_MODELS.values()]:
                name = model.__tablename__
                if name not in tables:
                    missing.append(name)
                    continue
                columns = {row['name'] for row in inspector.get_columns(name, schema=schema)}
                missing.extend(f'{name}.{column}' for column in set(model.__table__.c.keys())-columns)
            return missing
        missing = await session.run_sync(check)
        if missing:
            raise AppException('财务演示表尚未升级，停止补数：'+ '、'.join(sorted(missing)),409)

    async def seed_context(self, session, schema, org_name):
        """显式本地演示初始化契约：只定位有效租户、目标组织及内置管理员身份。"""
        from app.auth.models import AuthTenant
        from app.modules.organization.models import SysOrg
        from app.modules.user_profile.models import SysUser
        from app.modules.user_role.models import SysUserRole
        from app.modules.role.models import SysRole
        tenant = (await session.exec(select(AuthTenant).where(AuthTenant.schema_name == schema,
            AuthTenant.is_active.is_(True)))).one_or_none()
        orgs = (await session.exec(select(SysOrg).where(SysOrg.org_name == org_name,
            SysOrg.is_active.is_(True), alive_condition(SysOrg)))).all()
        if tenant is None:
            raise AppException('目标租户无效',422)
        if len(orgs) != 1:
            raise AppException('目标组织名称不匹配或不唯一',422)
        actor = (await session.exec(select(SysUser).join(SysUserRole,SysUserRole.user_id == SysUser.id)
            .join(SysRole,SysRole.id == SysUserRole.role_id).where(alive_condition(SysUser),SysUser.is_active.is_(True),
                alive_condition(SysRole),SysRole.is_active.is_(True),SysRole.is_builtin.is_(True),
                SysRole.data_scope_code == 'all').order_by(SysUser.created_at).limit(1))).first()
        if actor is None:
            raise AppException('缺少已初始化的有效管理员身份',422)
        return tenant, orgs[0].id, actor.auth_user_id

    async def bootstrap_auth_id(self, session, user_id):
        from app.modules.user_profile.models import SysUser
        return (await session.exec(select(SysUser.auth_user_id).where(SysUser.id == user_id,
            SysUser.is_active.is_(True), alive_condition(SysUser)))).one()

    async def org_is_active(self, session, org_id):
        from app.modules.organization.models import SysOrg
        return (await session.exec(select(SysOrg.id).where(SysOrg.id == org_id,
            SysOrg.is_active.is_(True), alive_condition(SysOrg)))).first() is not None

    async def organizations(self, session, user):
        """L1组织引用契约：仅返回财务演示权限范围内有效组织的ID及名称。"""
        from app.modules.organization.models import SysOrg
        condition = org_column_scope_condition(SysOrg.id, user, READ)
        stmt = select(SysOrg).where(alive_condition(SysOrg), SysOrg.is_active.is_(True))
        if condition is not None:
            stmt = stmt.where(condition)
        return (await session.exec(stmt.order_by(SysOrg.org_name))).all()

    def statement(self, entity, user, permission=READ):
        model = MODELS[entity]
        return select(model).where(*conditions(model, user, permission))

    async def list(self, session, entity, user, *, filters=None, keyword='', page=1, page_size=10, dashboard_metric_key=None, dashboard_year=None):
        model, spec = MODELS[entity], SPECS[entity]
        stmt = self.statement(entity, user)
        if dashboard_metric_key:
            stmt = stmt.where(*dashboard_conditions(entity, dashboard_metric_key, dashboard_year))
        for key, value in (filters or {}).items():
            stmt = stmt.where(getattr(model, key) == value)
        if keyword:
            columns = [getattr(model, f['name']) for f in spec['fields']
                       if f['type'] == 'str' and (f['search'] or f['name'] == 'document_no') and not f.get('virtual')]
            if columns:
                literal = keyword.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
                stmt = stmt.where(or_(*(c.ilike(f'%{literal}%', escape='\\') for c in columns)))
        total = (await session.exec(select(func.count()).select_from(stmt.subquery()))).one()
        rows = (await session.exec(stmt.order_by(model.created_at.desc(), model.id).offset((page-1)*page_size).limit(page_size))).all()
        return rows, total

    async def get(self, session, entity, identity, user, *, permission=READ, lock=False):
        stmt = self.statement(entity, user, permission).where(MODELS[entity].id == identity)
        return (await session.exec(stmt.with_for_update() if lock else stmt)).one_or_none()

    async def children(self, session, entity, prop, ids, org_ids):
        model = CHILD_MODELS[entity, prop]
        return (await session.exec(select(model).where(model.parent_id.in_(ids), model.org_id.in_(org_ids),
            alive_condition(model)).order_by(model.parent_id, model.line_no))).all() if ids else []

    async def replace_children(self, session, entity, parent, records, actor_id):
        for child in SPECS[entity]['children']:
            model = CHILD_MODELS[entity, child['prop']]
            await session.exec(delete(model).where(model.parent_id == parent.id, model.org_id == parent.org_id))
            for i, values in enumerate(records.get(child['prop'], []), 1):
                session.add(model(parent_id=parent.id, org_id=parent.org_id, line_no=i,
                    created_by=actor_id, updated_by=actor_id, **values))
        await session.flush()

    async def add(self, session, row):
        session.add(row)
        await session.flush()
        return row

    async def has_references(self, session, entity, row):
        for key, spec in SPECS.items():
            for group in [spec, *spec['children']]:
                model = MODELS[key] if group is spec else CHILD_MODELS[key, group['prop']]
                for field in group['fields']:
                    if field.get('ref') != entity:
                        continue
                    stmt = select(model.id).where(getattr(model, field['name']) == row.id,
                        model.org_id == row.org_id, alive_condition(model))
                    if group is not spec:
                        parent = MODELS[key]
                        stmt = stmt.join(parent, (parent.id == model.parent_id) & (parent.org_id == model.org_id)).where(alive_condition(parent))
                    if (await session.exec(stmt.limit(1))).first() is not None:
                        return True
        return False

    async def budget_actuals(self, session, user):
        result = {}
        for entity, date_col, amount, valid in [
            ('purchaseInvoice', 'posting_date', MODELS['purchaseInvoice'].grand_total-MODELS['purchaseInvoice'].outstanding_amount,
             (MODELS['purchaseInvoice'].status_code.notin_(['draft','cancelled','return','debit_note_issued'])) &
             (MODELS['purchaseInvoice'].currency_code == 'CNY') & (MODELS['purchaseInvoice'].is_return.is_(False))),
        ]:
            model = MODELS[entity]
            year = extract('year', getattr(model, date_col))
            rows = (await session.exec(select(model.cost_center_id, year, func.sum(amount)).where(
                *conditions(model, user), valid).group_by(model.cost_center_id, year))).all()
            for center, fiscal_year, total in rows:
                if center and fiscal_year:
                    key = (center, int(fiscal_year))
                    result[key] = result.get(key, Decimal('0')) + (total or Decimal('0'))
        return result

    async def dashboard_rows(self, session, user):
        datasets = {}
        for entity in ('costCenter','budget','journalEntry','expenseClaim','purchaseOrder',
                       'purchaseInvoice','asset','assetRepair','assetMovement'):
            rows = (await session.exec(self.statement(entity, user).limit(10001))).all()
            if len(rows) > 10000:
                raise AppException('演示台账数据量超出看板汇总上限，请缩小数据范围', 422)
            datasets[entity] = rows
        return datasets


repository = FinanceDemoRepository()
