"""制造档案的数据访问，所有查询均限定租户上下文及业务组织范围。"""
from datetime import UTC, timedelta

from sqlalchemy import select, func, or_, any_, bindparam, Uuid
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import aliased
from app.auth.data_scope import DATA_SCOPE_RELATED, DATA_SCOPE_SELF
from app.auth.scope_filters import alive_condition, org_column_scope_condition, resolve_effective_data_scope, scoped_conditions
from app.framework.db.models import utc_now
from .archive_models import MesCustomer, MesCustomerContact, MesCustomerAssignment, MesProcess, MesProcessDependency, MesEquipment, MesEquipmentProcess


CUSTOMER_LIST_PERMISSION = "mes:archive:customer:list"
CUSTOMER_CONTACT_PERMISSION = "mes:archive:customer:contact"
CUSTOMER_ASSIGN_PERMISSION = "mes:archive:customer:assign"


def customer_scope_conditions(user, permission):
    """客户档案查询范围同时约束编辑和业务选用。"""
    permissions = [permission]
    if permission != CUSTOMER_LIST_PERMISSION and CUSTOMER_LIST_PERMISSION in user.permissions:
        permissions.append(CUSTOMER_LIST_PERMISSION)
    conditions = [alive_condition(MesCustomer)]
    for key in permissions:
        scope = resolve_effective_data_scope(user, key)
        if scope == DATA_SCOPE_SELF:
            assignment = MesCustomerAssignment
            conditions.append(select(assignment.id).where(
                assignment.customer_id == MesCustomer.id, assignment.org_id == MesCustomer.org_id,
                assignment.sales_user_id == user.user_id, assignment.valid_to.is_(None),
            ).exists())
        else:
            conditions.extend(scoped_conditions(MesCustomer, user, key, data_scope=scope, include_deleted=True))
        if scope in {DATA_SCOPE_SELF, DATA_SCOPE_RELATED}:
            org_condition = org_column_scope_condition(MesCustomer.org_id, user, key)
            if org_condition is not None:
                conditions.append(org_condition)
    return conditions


def customer_document_conditions(model, user, *, customer_no=None):
    """客户档案为本人范围时，单据还须属于当前分配给该账号的客户。"""
    if (CUSTOMER_LIST_PERMISSION not in user.permissions
            or resolve_effective_data_scope(user, CUSTOMER_LIST_PERMISSION) != DATA_SCOPE_SELF):
        return []
    if customer_no is None:
        match = MesCustomer.id == model.customer_id
    else:
        # 历史出货只保存编号快照。编号曾被其他档案使用时，不能据此确定归属。
        other = aliased(MesCustomer)
        ambiguous = select(other.id).where(other.org_id == MesCustomer.org_id,
            other.customer_no == MesCustomer.customer_no, other.id != MesCustomer.id).exists()
        match = (MesCustomer.customer_no == customer_no) & ~ambiguous
    return [select(MesCustomer.id).where(MesCustomer.org_id == model.org_id, match,
        *customer_scope_conditions(user, CUSTOMER_LIST_PERMISSION)).exists()]


def equipment_process_condition(equipment, process_id):
    return or_(equipment.process_id == process_id, select(MesEquipmentProcess.id).where(
        MesEquipmentProcess.equipment_id == equipment.id, MesEquipmentProcess.org_id == equipment.org_id,
        MesEquipmentProcess.process_id == process_id, MesEquipmentProcess.deleted_at.is_(None)).exists())


def generic_equipment_condition(equipment):
    return equipment.process_id.is_(None) & ~select(MesEquipmentProcess.id).where(
        MesEquipmentProcess.equipment_id == equipment.id, MesEquipmentProcess.org_id == equipment.org_id,
        MesEquipmentProcess.deleted_at.is_(None)).exists()


class ArchiveRepository:
    async def searchable_contacts(self, session, query, user):
        """先按客户及联系资料权限过滤，再分批取密文，避免一次载入全部联系资料。"""
        if CUSTOMER_CONTACT_PERMISSION not in user.permissions:
            return
        contact = MesCustomerContact
        statement = select(contact).join(
            MesCustomer, (contact.customer_id == MesCustomer.id) & (contact.org_id == MesCustomer.org_id)
        ).where(*customer_scope_conditions(user, CUSTOMER_CONTACT_PERMISSION))
        if query.org_id:
            statement = statement.where(MesCustomer.org_id == query.org_id)
        if query.is_active is not None:
            statement = statement.where(MesCustomer.is_active == query.is_active)
        statement = statement.order_by(contact.id).limit(256)
        cursor = None
        while True:
            batch = statement if cursor is None else statement.where(contact.id > cursor)
            rows = (await session.execute(batch)).scalars().all()
            for row in rows:
                yield row
            if len(rows) < 256:
                break
            cursor = rows[-1].id

    async def shipment_customer(self, session, org_id, customer_no, user):
        # 复用过的编号不能唯一确定档案；先排除歧义，再按权限过滤当前归属和密文。
        if CUSTOMER_CONTACT_PERMISSION not in user.permissions:
            return None, None
        other = aliased(MesCustomer)
        reused = select(other.id).where(
            other.org_id == MesCustomer.org_id, other.customer_no == MesCustomer.customer_no,
            other.id != MesCustomer.id).exists()
        assignment = aliased(MesCustomerAssignment)
        contact = MesCustomerContact
        query = (select(contact, assignment.sales_user_id).select_from(MesCustomer)
            .outerjoin(contact, (contact.customer_id == MesCustomer.id) & (contact.org_id == MesCustomer.org_id))
            .outerjoin(assignment, (assignment.customer_id == MesCustomer.id)
                & (assignment.org_id == MesCustomer.org_id) & assignment.valid_to.is_(None))
            .where(MesCustomer.org_id == org_id, MesCustomer.customer_no == customer_no, ~reused,
                   *customer_scope_conditions(user, CUSTOMER_CONTACT_PERMISSION)))
        return (await session.execute(query)).one_or_none() or (None, None)

    async def customer_contacts(self, session, customer_ids, user):
        """仅返回有联系资料权限且在客户数据范围内的客户，区分未录入和无权限。"""
        if not customer_ids or CUSTOMER_CONTACT_PERMISSION not in user.permissions:
            return {}
        contact = MesCustomerContact
        statement = select(MesCustomer.id, contact).outerjoin(
            contact, (contact.customer_id == MesCustomer.id) & (contact.org_id == MesCustomer.org_id)
        ).where(MesCustomer.id.in_(customer_ids), *customer_scope_conditions(user, CUSTOMER_CONTACT_PERMISSION))
        return {identifier: row for identifier, row in (await session.execute(statement)).all()}

    async def customer_assignments(self, session, customer_ids):
        if not customer_ids:
            return {}
        model = MesCustomerAssignment
        statement = select(model).where(model.customer_id.in_(customer_ids), model.valid_to.is_(None))
        return {row.customer_id: row for row in (await session.execute(statement)).scalars()}

    async def set_customer_assignment(self, session, customer, current, sales_user_id, actor_id):
        # 调用方持有组织档案写锁；先结束旧归属，再写入同一时点生效的新归属。
        effective_at = utc_now()
        if current:
            started_at = current.valid_from
            if started_at.tzinfo is None:
                started_at = started_at.replace(tzinfo=UTC)
            effective_at = max(effective_at, started_at + timedelta(microseconds=1))
            current.valid_to = current.updated_at = effective_at
            current.updated_by = actor_id
            await session.flush()
        session.add(MesCustomerAssignment(org_id=customer.org_id, customer_id=customer.id,
            sales_user_id=sales_user_id, valid_from=effective_at, created_by=actor_id, updated_by=actor_id))

    async def has_active_equipment(self,session,process_id):
        return (await session.execute(select(MesEquipmentProcess.id).join(MesEquipment,MesEquipment.id==MesEquipmentProcess.equipment_id)
            .where(MesEquipmentProcess.process_id==process_id,MesEquipmentProcess.is_active.is_(True),MesEquipmentProcess.deleted_at.is_(None),
                MesEquipment.is_active.is_(True),MesEquipment.deleted_at.is_(None)))).first() is not None
    async def matching_processes(self, session, org_id, user, permission):
        """核价/生产动作选用契约；仅返回工艺匹配字段，不读取备注、定价和人员。"""
        from app.core.exceptions import AppException
        if permission not in {"mes:work_order:create", "mes:quotation:price", "mes:quote:analyze", "mes:quote:manage", "mes:quote:list", "mes:quote:rules"} or permission not in user.permissions:
            raise AppException("缺少工艺匹配权限", 403)
        fields = (MesProcess.id, MesProcess.process_no, MesProcess.process_name,
            MesProcess.processing_type_code, MesProcess.is_quality_required)
        return (await session.execute(select(*fields).where(MesProcess.org_id == org_id,
            MesProcess.is_active.is_(True), *scoped_conditions(MesProcess, user, permission))
            .order_by(MesProcess.process_no, MesProcess.id))).mappings().all()

    async def lock_organization(self, session, org_id):
        # 同组织的档案修改串行，防止前置关系并发成环或刚校验的引用被停用。
        await session.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(f"mes.archive:{org_id}", 0))))

    async def page(self, session, spec, query, user, permission, *, contact_matches=()):
        model, no, name = spec[:3]
        conditions = (customer_scope_conditions(user, permission) if model is MesCustomer
                      else scoped_conditions(model, user, permission))
        if query.org_id: conditions.append(model.org_id == query.org_id)
        if query.is_active is not None: conditions.append(model.is_active == query.is_active)
        if model is MesEquipment:
            if query.applicable_process_id:
                conditions.append(or_(equipment_process_condition(model, query.applicable_process_id), generic_equipment_condition(model)))
            if query.generic_equipment_only: conditions.append(generic_equipment_condition(model))
        if query.keyword:
            value = query.keyword.strip()
            if model is MesCustomer:
                matches = [model.customer_no.icontains(value, autoescape=True),
                           model.customer_name.icontains(value, autoescape=True)]
                if contact_matches:
                    # 大量匹配时用单个 UUID 数组，避免超过驱动的绑定参数上限。
                    if len(contact_matches) > 10000 and session.get_bind().dialect.name == "postgresql":
                        ids = bindparam("contact_ids", contact_matches, type_=ARRAY(Uuid()))
                        matches.append(model.id == any_(ids))
                    else:
                        matches.append(model.id.in_(contact_matches))
                conditions.append(or_(*matches))
            else:
                conditions.append(or_(getattr(model, no).ilike(f"%{value}%"), getattr(model, name).ilike(f"%{value}%")))
        total = (await session.execute(select(func.count()).select_from(model).where(*conditions))).scalar_one()
        rows = (await session.execute(select(model).where(*conditions).order_by(model.sort_no, getattr(model, no), model.id)
            .offset((query.page-1)*query.page_size).limit(query.page_size))).scalars().all()
        return rows, total

    async def get(self, session, model, identifier, *, user=None, permission=None):
        if model is MesCustomer and user is not None:
            conditions = customer_scope_conditions(user, permission)
        else:
            conditions = scoped_conditions(model, user, permission)
        conditions.append(model.id == identifier)
        return (await session.execute(select(model).where(*conditions))).scalars().first()

    async def number_exists(self, session, spec, org_id, number, exclude=None):
        model, no, *_ = spec
        conditions = [model.org_id == org_id, getattr(model, no) == number, model.deleted_at.is_(None)]
        if exclude: conditions.append(model.id != exclude)
        return (await session.execute(select(model.id).where(*conditions).limit(1))).first() is not None

    async def dependencies(self, session, org_id):
        return (await session.execute(select(MesProcessDependency).where(MesProcessDependency.org_id == org_id,
            MesProcessDependency.deleted_at.is_(None)))).scalars().all()

    async def replace_dependencies(self, session, org_id, process_id, ids, user_id):
        rows = [row for row in await self.dependencies(session, org_id) if row.process_id == process_id]
        kept = set()
        for row in rows:
            if row.previous_process_id in ids: kept.add(row.previous_process_id)
            else:
                row.deleted_at, row.deleted_by = utc_now(), user_id
                row.updated_at, row.updated_by = utc_now(), user_id
        for identifier in set(ids) - kept:
            session.add(MesProcessDependency(org_id=org_id, process_id=process_id, previous_process_id=identifier,
                created_by=user_id, updated_by=user_id))

    def add(self, session, row): session.add(row)

    async def equipment_process_ids(self, session, equipment):
        ids = (await session.execute(select(MesEquipmentProcess.process_id).where(
            MesEquipmentProcess.equipment_id == equipment.id, MesEquipmentProcess.org_id == equipment.org_id,
            MesEquipmentProcess.deleted_at.is_(None)))).scalars().all()
        return sorted(set(ids) | ({equipment.process_id} if equipment.process_id else set()), key=str)

    async def equipment_accepts(self, session, equipment, process_id):
        ids = await self.equipment_process_ids(session, equipment)
        return not ids or process_id in ids

    async def replace_equipment_processes(self, session, equipment, ids, user_id):
        rows = (await session.execute(select(MesEquipmentProcess).where(MesEquipmentProcess.equipment_id == equipment.id,
            MesEquipmentProcess.org_id == equipment.org_id, MesEquipmentProcess.deleted_at.is_(None)))).scalars().all()
        kept = set()
        for row in rows:
            if row.process_id in ids:
                kept.add(row.process_id)
            else:
                row.deleted_at, row.deleted_by = utc_now(), user_id
                row.updated_at, row.updated_by = utc_now(), user_id
        for identifier in set(ids) - kept:
            session.add(MesEquipmentProcess(org_id=equipment.org_id, equipment_id=equipment.id, process_id=identifier,
                created_by=user_id, updated_by=user_id))
        equipment.process_id = ids[0] if len(ids) == 1 else None


archive_repository = ArchiveRepository()
