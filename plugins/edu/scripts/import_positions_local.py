"""本地数据库入口：沿用导入计划，直接调用所属模块 Service。"""
from contextlib import nullcontext
from uuid import UUID


class LocalErp:
    def __init__(self, runner, user, *, with_knowledge=False):
        self.runner = runner
        self.user = user
        self.with_knowledge = with_knowledge

    def request(self, method, path, **kwargs):
        from app.core.exceptions import AppException
        from fastapi import HTTPException
        from fastapi.encoders import jsonable_encoder
        from sqlalchemy.exc import SQLAlchemyError

        try:
            return jsonable_encoder(self.runner.run(self.dispatch(method, path, **kwargs)))
        except AppException as error:
            raise ValueError(error.message) from None
        except HTTPException as error:
            raise ValueError(str(error.detail)) from None
        except SQLAlchemyError:
            # 数据库异常可能含连接参数或业务值，只输出排查入口。
            raise ValueError("数据库操作失败，请核对 backend/.env、租户及数据库升级状态") from None

    async def dispatch(self, method, path, *, json=None, params=None):
        from app.framework.db.tenant import use_tenant_schema

        with use_tenant_schema(self.user.tenant_schema):
            return await self.call_service(method, path, json=json, params=params)

    async def call_service(self, method, path, *, json=None, params=None):
        from app.modules.organization.service import service as organizations
        from app.modules.organization.schemas import OrganizationListQuery
        from app.modules.department.service import service as departments
        from app.modules.department.schemas import DepartmentCreate, DepartmentListQuery
        from app.modules.position.service import position_service
        from app.modules.position.schemas import PositionCreate, PositionQuery

        user = self.user
        if (method, path) == ("GET", "/api/auth/me"):
            return user.model_dump(mode="json")
        if (method, path) == ("GET", "/api/role/list"):
            from app.modules.role.service import service
            from app.modules.role.schemas import RoleListQuery
            self.require("role:list")
            return await service.list(RoleListQuery(**(params or {})))
        if path.startswith("/api/user_profile/"):
            from app.modules.user_profile.service import service
            from app.modules.user_profile.schemas import UserListQuery, UserUpdate
            if (method, path) == ("GET", "/api/user_profile/list"):
                self.require("user_profile:list")
                return await service.list(UserListQuery(**(params or {})), user)
            if method == "GET" and path.startswith("/api/user_profile/detail/"):
                self.require("user_profile:detail")
                return await service.detail(path.rsplit("/", 1)[1], user)
            if method == "PUT" and path.startswith("/api/user_profile/update/"):
                self.require("user_profile:update")
                return await service.update(path.rsplit("/", 1)[1], UserUpdate(**json), user)
        crud = {
            "/api/organization/list": (organizations, OrganizationListQuery, "organization:list"),
            "/api/department/list": (departments, DepartmentListQuery, "department:list"),
            "/api/position/list": (position_service, PositionQuery, "position:list"),
        }
        if method == "GET" and path in crud:
            service, schema, permission = crud[path]
            self.require(permission)
            return await service.list(schema(**(params or {})), user)
        creates = {
            "/api/department/create": (departments, DepartmentCreate, "department:create"),
            "/api/position/create": (position_service, PositionCreate, "position:create"),
        }
        if method == "POST" and path in creates:
            service, schema, permission = creates[path]
            self.require(permission)
            context = nullcontext()
            if path == "/api/position/create" and self.with_knowledge and "knowledge" in user.enabled_plugin_keys:
                from app.modules.knowledge.position_lifecycle import defer_creation
                context = defer_creation()
            with context:
                return await service.create(schema(**json).model_dump(exclude_none=True), user)
        if path.startswith("/api/knowledge/"):
            if "knowledge" not in user.enabled_plugin_keys:
                raise ValueError("当前租户尚未启用 knowledge 能力")
            from app.modules.knowledge import service, positions
            from app.modules.knowledge.schemas import KnowledgeBaseCreate, KnowledgeBaseWrite, PositionBindingWrite

            self.require(service.AUTHORIZATION)
            if (method, path) == ("GET", "/api/knowledge/connections"):
                return await service.connections(user)
            if (method, path) == ("GET", "/api/knowledge/bases"):
                return await service.bases(user)
            if (method, path) == ("POST", "/api/knowledge/bases"):
                return await service.write_base(KnowledgeBaseWrite(**json), user)
            if (method, path) == ("POST", "/api/knowledge/bases/create"):
                return await service.create_engine_base(KnowledgeBaseCreate(**json), user)
            parts = path.strip("/").split("/")
            identifier = UUID(parts[3])
            if parts[2] == "position-bindings":
                if method == "GET":
                    return await positions.configuration(identifier, user)
                if method == "PUT":
                    return await positions.configure(identifier, PositionBindingWrite(**json), user)
            if method == "GET" and parts[2] == "connections":
                if parts[4] == "models":
                    return await service.base_models(identifier, user)
                if parts[4] == "catalog":
                    return await service.base_catalog(identifier, user)
            if method == "GET" and parts[2] == "bases" and parts[4] == "edit":
                return await service.base_editor(identifier, user)
        if path.startswith("/api/hr/"):
            from app.db.pagination import PageParams
            from app.modules.hr import management_service as service
            from app.modules.hr.management_schemas import AssignmentCreate

            if method == "GET" and path in {"/api/hr/setup", "/api/hr/employees"}:
                self.require("hr_employee:list")
                return await service.setup(user) if path.endswith("setup") else await service.employees(user, PageParams(**(params or {})))
            if method == "GET" and path.endswith("/assignments"):
                self.require("hr_position_assignment:list")
                return await service.employee_assignments(user, UUID(path.split("/")[-2]))
            if (method, path) == ("POST", "/api/hr/assignments"):
                self.require("hr_position_assignment:create")
                return await service.assign(user, AssignmentCreate(**json))
        raise ValueError(f"本地导入不支持的操作：{method} {path}")

    def require(self, permission):
        if permission not in self.user.permissions:
            raise ValueError(f"维护账号缺少权限：{permission}，未执行该操作")


async def local_user(args, choose):
    from app.auth.tenants import list_tenants
    from app.auth.service import build_authenticated_user
    from app.core.config import get_settings
    from app.framework.db.session import get_session_context
    from app.framework.db.tenant import use_tenant_schema
    from app.modules.hr.import_repository import import_actors
    from sqlalchemy.engine import make_url

    settings = get_settings()
    database = make_url(settings.database_url)
    args.api_url = f"数据库 {database.host}:{database.port or 5432}/{database.database}"
    print(f"目标：{args.api_url}（读取 backend/.env）")
    tenants = await list_tenants()
    if args.schema:
        tenants = [tenant for tenant in tenants if tenant.schema_name == args.schema]
    if args.tenant_no:
        tenants = [tenant for tenant in tenants if tenant.tenant_no == args.tenant_no]
    if not args.interactive and not args.schema and not args.tenant_no:
        tenants = [tenant for tenant in tenants if tenant.tenant_no == settings.default_tenant_no]
    rows = [{"tenant": tenant, "label": f"{tenant.tenant_name}（{tenant.tenant_no} / {tenant.schema_name}）"} for tenant in tenants]
    if not rows or (not args.interactive and len(rows) != 1):
        raise ValueError("目标租户不存在、已停用或不唯一，请指定 --schema 或 --tenant-no")
    tenant = choose(rows, "租户", "label")["tenant"]
    with use_tenant_schema(tenant.schema_name):
        async with get_session_context() as session:
            actors = await import_actors(session)
    if args.user_id:
        actors = [actor for actor in actors if str(actor.id) == args.user_id]
    if not actors:
        raise ValueError("租户没有匹配的启用内置管理员，无法记录导入动作人")
    if not args.interactive and len(actors) != 1:
        raise ValueError("存在多个维护账号，请用 --user-id 指定租户用户 ID")
    actor = choose([{"actor": actor, "label": f"{actor.display_name}（{actor.id}）"} for actor in actors], "审计账号", "label")["actor"]
    # 不生成令牌或写入登录会话；从真实成员关系和授权构造本地维护身份。
    return await build_authenticated_user({"sub": str(actor.auth_user_id), "tenant_id": str(tenant.id)})


def run_local(args, script):
    import asyncio
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "core" / "backend"))
    from app.framework.db.session import startup_sqlmodel_database, shutdown_sqlmodel_database
    from app.core.exceptions import AppException
    from fastapi import HTTPException
    from sqlalchemy.exc import SQLAlchemyError
    from app.core.config import get_settings

    with asyncio.Runner() as runner:
        try:
            runner.run(startup_sqlmodel_database())
            user = runner.run(local_user(args, script.choose))
            args.tenant_no = user.tenant_no
            api = LocalErp(runner, user, with_knowledge=args.with_knowledge)
            # 沿用完整分页、预检、去重和执行计划；此处不发送 ERP HTTP 请求。
            api.pages = lambda path, **filters: script.ErpApi.pages(api, path, **filters)
            mapping = script.interactive_mapping(args, api, script.load_bundle(args.file), model_defaults=get_settings()) if args.interactive else None
            script.run(args, api, mapping)
        except AppException as error:
            raise ValueError(error.message) from None
        except HTTPException as error:
            raise ValueError(str(error.detail)) from None
        except SQLAlchemyError:
            raise ValueError("数据库操作失败，请核对 backend/.env、租户及数据库升级状态") from None
        finally:
            runner.run(shutdown_sqlmodel_database())
