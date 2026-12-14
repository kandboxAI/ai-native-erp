"""招生老师 CRUD。

跨模块读取契约：仅针对当前权限范围内的招生身份，读取其人员姓名和主要
手机号和是否关联账号；登记已有账号时只查询目标组织的有效用户。
"""
from sqlalchemy import and_, or_
from sqlmodel import select

from app.auth.models import AuthMembership, AuthUser
from app.auth.scope_filters import ensure_org_access, org_column_scope_condition, resolve_effective_data_scope, resolve_write_org_id
from app.auth.user_org_access import user_can_access_org_condition
from app.core.exceptions import AppException
from app.framework.crud.repository import CONCURRENCY_TOKEN_FIELD, SqlModelCrudRepository
from app.framework.db.ids import uuid7
from app.framework.db.models import utc_now
from app.framework.harness_context import is_model_request
from app.modules.department.models import SysDepartment
from app.modules.masterdata.models import MdParty, MdPerson, MdPersonContact
from app.modules.masterdata.repository import repository as people
from app.modules.masterdata.service import create_person, update_person_contact
from app.modules.organization.models import SysOrg
from app.modules.role.models import SysRole
from app.modules.user_profile.models import SysUser
from app.modules.user_profile.provisioning import assign_roles, ensure_tenant_user
from app.modules.education.organization_rules import is_school_or_campus, organization_tree
from app.modules.user_profile.person_login_service import generate_initial_password

from .catalog import MANAGE_TEACHERS
from .models import AdmTeacher
from .schemas import TeacherItem

ADMISSIONS_TEACHER_ROLE = "admissions_teacher"


def own_teacher_condition(user):
    return select(MdPerson.party_id).where(
        MdPerson.party_id == AdmTeacher.party_id, MdPerson.user_id == user.user_id,
        MdPerson.deleted_at.is_(None),
    ).correlate(AdmTeacher).exists()


def manages_teacher_accounts(user):
    return (MANAGE_TEACHERS in user.permissions
            and resolve_effective_data_scope(user, MANAGE_TEACHERS) in {"all", "organization"})


def require_account_manager(user):
    if not manages_teacher_accounts(user) or is_model_request():
        raise AppException("需要招生老师档案及账号管理权限", 403)


async def require_admissions_role(session):
    role = (await session.exec(select(SysRole.id).where(SysRole.role_no == ADMISSIONS_TEACHER_ROLE,
        SysRole.deleted_at.is_(None), SysRole.is_active.is_(True)))).first()
    if role is None:
        raise AppException("请先在角色管理中配置并启用招生老师角色", 409)


def existing_account_query(user, org_id):
    return (select(MdPerson, SysDepartment.department_name)
        .join(MdParty, MdParty.id == MdPerson.party_id)
        .join(SysUser, SysUser.id == MdPerson.user_id)
        .join(AuthUser, AuthUser.id == SysUser.auth_user_id)
        .join(AuthMembership, (AuthMembership.auth_user_id == AuthUser.id) & (AuthMembership.tenant_id == user.tenant_id))
        .outerjoin(SysDepartment, (SysDepartment.id == SysUser.department_id) & SysDepartment.deleted_at.is_(None))
        .where(MdPerson.deleted_at.is_(None), MdParty.deleted_at.is_(None), SysUser.deleted_at.is_(None),
               SysUser.is_active.is_(True), AuthUser.is_active.is_(True), AuthMembership.is_active.is_(True),
               or_(SysUser.org_id == org_id, user_can_access_org_condition(org_id))))


async def require_existing_account(session, user, org_id, party_id):
    match = (await session.exec(existing_account_query(user, org_id).where(MdPerson.party_id == party_id)
        .with_for_update(of=MdPerson))).one_or_none()
    if match is None:
        raise AppException("该人员在所选组织没有可用的登录账号", 404)
    person, _ = match
    duplicate = (await session.exec(select(AdmTeacher.id).where(
        AdmTeacher.org_id == org_id, AdmTeacher.party_id == person.party_id,
        AdmTeacher.deleted_at.is_(None),
    ))).first()
    if duplicate is not None:
        raise AppException("该人员在本组织已有招生档案，请使用原档案", 409)
    await require_admissions_role(session)
    await assign_roles(session, person.user_id, [ADMISSIONS_TEACHER_ROLE], created_by=user.user_id)
    return person


async def open_mobile_account(session, person, mobile, org_id, user):
    await require_admissions_role(session)
    await ensure_tenant_user(session, tenant_id=user.tenant_id, org_id=org_id, display_name=person.full_name,
        mobile=mobile, password=generate_initial_password(), role_nos=[ADMISSIONS_TEACHER_ROLE], person=person,
        created_by=user.user_id, auth_actor_id=user.auth_user_id, is_password_change_required=True,
        require_new_account=True)


async def has_academic_year_reference(session, year_id):
    """EDU删除前的引用契约：仅返回存在性，包含软删历史，不暴露招生内容。"""
    from .models import AdmCampaign
    return (await session.exec(select(AdmCampaign.id).where(
        AdmCampaign.academic_year_id == year_id,
    ).limit(1))).first() is not None


class TeacherRepository(SqlModelCrudRepository):
    def __init__(self):
        super().__init__(
            table_model=AdmTeacher, item_model=TeacherItem,
            writable_columns=["org_id", "teacher_no", "employment_type_code", "responsible_area", "is_active"],
            searchable_columns=["teacher_no"],
            filterable_columns=["org_id", "employment_type_code", "is_active"],
            scope_resource="admission_teacher", organization_write_kind="any",
        )

    def _alive_row_condition(self):
        return (AdmTeacher.deleted_at.is_(None)
                & select(MdPerson.party_id).join(MdParty, MdParty.id == MdPerson.party_id)
                .where(MdPerson.party_id == AdmTeacher.party_id, MdPerson.deleted_at.is_(None), MdParty.deleted_at.is_(None))
                .correlate(AdmTeacher).exists())

    def _scope_condition(self, current_user, action=None):
        permission = self._permission_code(action)
        if manages_teacher_accounts(current_user):
            conditions = [super()._scope_condition(current_user, action),
                          org_column_scope_condition(AdmTeacher.org_id, current_user, MANAGE_TEACHERS)]
        else:
            conditions = [own_teacher_condition(current_user),
                          org_column_scope_condition(AdmTeacher.org_id, current_user, permission)]
        conditions = [condition for condition in conditions if condition is not None]
        return and_(*conditions) if conditions else None

    def _search_expressions(self, params):
        expressions = super()._search_expressions(params)
        if params.keyword:
            key = f"%{params.keyword}%"
            expressions.extend([
                select(MdPerson.party_id).where(MdPerson.party_id == AdmTeacher.party_id, MdPerson.full_name.ilike(key)).exists(),
                select(MdPersonContact.id).where(MdPersonContact.party_id == AdmTeacher.party_id,
                    MdPersonContact.contact_type_code == "mobile", MdPersonContact.deleted_at.is_(None),
                    MdPersonContact.contact_value.ilike(key)).exists(),
            ])
        return expressions

    def _filter_conditions(self, params):
        conditions = super()._filter_conditions(params)
        if params.full_name:
            conditions.append(select(MdPerson.party_id).where(
                MdPerson.party_id == AdmTeacher.party_id, MdPerson.full_name.ilike(f"%{params.full_name}%")
            ).exists())
        return conditions

    async def enrich(self, session, rows):
        ids = [row["party_id"] for row in rows]
        if not ids:
            return rows
        persons = {party_id: (name, user_id) for party_id, name, user_id in (await session.exec(
            select(MdPerson.party_id, MdPerson.full_name, MdPerson.user_id).where(
            MdPerson.party_id.in_(ids), MdPerson.deleted_at.is_(None)
        ))).all()}
        mobiles = await people.map_primary_contacts(session, ids, "mobile")
        for row in rows:
            row["full_name"], user_id = persons.get(row["party_id"], ("", None))
            row["has_account"] = user_id is not None
            row["mobile"] = mobiles.get(row["party_id"])
        return rows

    async def item(self, session, entity):
        rows = await self.enrich(session, [entity.model_dump()])
        return TeacherItem.model_validate(rows[0])

    async def list(self, session, params, current_user):
        result = await super().list(session, params, current_user)
        # 通用仓储输出 JSON UUID；关联查询需恢复 UUID 类型。
        from uuid import UUID
        for row in result["items"]:
            row["party_id"] = UUID(row["party_id"])
        result["items"] = [TeacherItem.model_validate(row).model_dump(mode="json")
                          for row in await self.enrich(session, result["items"])]
        return result

    async def detail(self, session, item_id, current_user):
        entity = (await session.exec(self._scoped_detail_statement(item_id, current_user))).one_or_none()
        return await self.item(session, entity) if entity else None

    async def write_org(self, session, org_id, current_user, action):
        require_account_manager(current_user)
        if resolve_effective_data_scope(current_user, self._permission_code(action)) == "related":
            raise AppException("招生老师暂不支持关联关系范围，请配置本组织或本人范围", 403)
        org_id = resolve_write_org_id(current_user, org_id, self._permission_code(action))
        ensure_org_access(current_user, org_id, MANAGE_TEACHERS)
        org = await session.get(SysOrg, org_id)
        if not org or org.deleted_at is not None or not org.is_active or not is_school_or_campus(org):
            raise AppException("请选择学校或校区")
        return org_id

    async def options(self, session, current_user):
        from app.auth.scope_filters import org_column_scope_condition
        statement = select(SysOrg).where(SysOrg.deleted_at.is_(None), SysOrg.is_active.is_(True),
                                         SysOrg.org_type_code.in_(["organization", "school", "campus"]))
        condition = org_column_scope_condition(SysOrg.id, current_user, "admission_teacher:list")
        if condition is not None:
            statement = statement.where(condition)
        rows = (await session.exec(statement)).all()
        return {"organization": await organization_tree(session, rows)}

    async def create(self, session, payload, current_user):
        org_id = await self.write_org(session, payload.get("org_id"), current_user, "create")
        if existing_party_id := payload.get("existing_party_id"):
            person = await require_existing_account(session, current_user, org_id, existing_party_id)
        else:
            if not payload.get("mobile"):
                raise AppException("请填写登录手机号")
            person = await create_person(session, full_name=payload["full_name"], mobile=payload["mobile"], actor_id=current_user.user_id)
            await open_mobile_account(session, person, payload["mobile"], org_id, current_user)
        data = self._filter_payload(payload)
        data.update(org_id=org_id, party_id=person.party_id,
                    teacher_no=payload.get("teacher_no") or f"ZS{uuid7().hex}")
        self._stamp_create(data, current_user)
        entity = AdmTeacher(**data)
        session.add(entity)
        await session.flush()
        result = await self.item(session, entity)
        await session.commit()
        return result

    async def update(self, session, item_id, payload, current_user):
        require_account_manager(current_user)
        entity = (await session.exec(self._scoped_detail_statement(item_id, current_user, for_update=True, action="update"))).one_or_none()
        if entity is None:
            return None
        self._assert_not_stale(entity, payload.pop(CONCURRENCY_TOKEN_FIELD, None))
        data = self._filter_payload(payload)
        data["org_id"] = await self.write_org(session, payload.get("org_id") or entity.org_id, current_user, "update")
        if not data.get("teacher_no"):
            data.pop("teacher_no", None)
        await update_person_contact(session, party_id=entity.party_id, changes=payload, actor_id=current_user.user_id)
        self._stamp_update(data, current_user)
        for key, value in data.items():
            setattr(entity, key, value)
        session.add(entity)
        await session.flush()
        result = await self.item(session, entity)
        await session.commit()
        return result

    async def delete(self, session, item_id, current_user):
        require_account_manager(current_user)
        return await super().delete(session, item_id, current_user)

    async def account_options(self, session, current_user, org_id, keyword):
        require_account_manager(current_user)
        ensure_org_access(current_user, org_id, MANAGE_TEACHERS)
        registered = select(AdmTeacher.id).where(AdmTeacher.org_id == org_id, AdmTeacher.party_id == MdPerson.party_id,
                                                  AdmTeacher.deleted_at.is_(None)).exists()
        statement = existing_account_query(current_user, org_id).where(~registered)
        if keyword := keyword.strip():
            statement = statement.where(MdPerson.full_name.icontains(keyword, autoescape=True))
        rows = (await session.exec(statement.order_by(MdPerson.full_name, MdPerson.party_id).limit(30))).all()
        return [{"value": str(person.party_id), "label": " · ".join(filter(None, (person.full_name, department)))}
                for person, department in rows]

    async def bind_account(self, session, item_id, body, current_user):
        require_account_manager(current_user)
        entity = (await session.exec(self._scoped_detail_statement(str(item_id), current_user,
            action="update", for_update=True))).one_or_none()
        if entity is None:
            raise AppException("招生老师不存在或无权访问", 404)
        person = (await session.exec(select(MdPerson).where(MdPerson.party_id == entity.party_id,
            MdPerson.deleted_at.is_(None)).with_for_update())).one()
        if person.user_id is not None:
            raise AppException("该招生档案已关联账号", 409)
        if body.existing_party_id:
            target = await require_existing_account(session, current_user, entity.org_id, body.existing_party_id)
            entity.party_id = target.party_id
        else:
            await open_mobile_account(session, person, body.mobile, entity.org_id, current_user)
            await update_person_contact(session, party_id=person.party_id, changes={"mobile": body.mobile}, actor_id=current_user.user_id)
        entity.updated_at, entity.updated_by = utc_now(), current_user.user_id
        session.add(entity)
        await session.flush()
        result = await self.item(session, entity)
        await session.commit()
        return result


repository = TeacherRepository()
