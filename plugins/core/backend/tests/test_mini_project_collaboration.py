"""以独立内存库执行项目授权条件，不连接租户数据库。"""
from asyncio import run
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from sqlalchemy import Column, JSON, MetaData, Table, create_engine, insert, select
from sqlalchemy.dialects import postgresql
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Session

from app.auth.repository import AuthRepository, UserGrants
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.modules.knowledge import auth_grants, contribution, governance, repository as kb_repo, service as kb_service
from app.modules.knowledge.business_scope import document_condition, restrict_project
from app.modules.knowledge.catalog import PERSONAL_PERMISSION
from app.modules.knowledge.collaboration_repository import visible_bases
from app.modules.department.models import SysDepartment
from app.modules.knowledge.models import (
    AiKnowledgeConnection,
    AiKnowledgeCredentialBinding,
    KbBaseGrant,
    KbDocument,
    KbDocumentVersion,
    KbKnowledgeBase as Base,
    KbPositionBinding,
    KbReadGrant,
)
from app.modules.mini import knowledge_bindings, project_collaboration as collaboration
from app.modules.mini.models import ProjectMember, SampleProject, SampleEmployee, ProjectEmployee
from app.modules.mini.employee_self_models import EmployeeUser
from app.modules.permission.models import SysPermission
from app.modules.position.models import SysPosition
from app.modules.role.models import SysRole
from app.modules.user_profile.models import SysUser, SysUserPosition
from app.modules.user_role.models import SysUserRole


@pytest.mark.parametrize("role,status,removed,expected", [
    ("owner", "active", False, (True, True, True)),
    ("member", "active", False, (True, True, False)),
    ("reader", "active", False, (True, False, False)),
    ("owner", "closed", False, (True, False, False)),
    ("owner", "active", True, (False, False, False)),
])
def test_project_roles_override_ordinary_grants(role, status, removed, expected):
    org, project, account = uuid4(), uuid4(), uuid4()
    user = AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test",
        user_id=account, org_id=org, org_ids=[org], enabled_plugin_keys=["mini", "knowledge"],
        permission_scopes={"knowledge:read": "organization", "knowledge:contribute": "organization"},
        permissions=["knowledge:read", "knowledge:contribute"])
    with create_engine("sqlite://").begin() as db:
        db.exec_driver_sql("create table mini_project (id, org_id, status_code, deleted_at)")
        db.exec_driver_sql("create table mini_project_member (id, org_id, project_id, user_id, role_key, deleted_at, created_at)")
        db.exec_driver_sql("create table mini_project_employee (id, org_id, project_id, employee_id, knowledge_role_key, deleted_at, created_at)")
        db.exec_driver_sql("create table mini_employee_user (org_id, employee_id, user_id, valid_to, valid_from, deleted_at)")
        db.exec_driver_sql("create table mini_employee (id, org_id, employment_status_code, deleted_at)")
        db.exec_driver_sql("create table sys_user (id, org_id, is_active, deleted_at)")
        db.exec_driver_sql("create table kb_knowledge_base (id, org_id, owner_key, owner_entity_id, is_active, deleted_at)")
        db.exec_driver_sql("insert into sys_user values (?, ?, 1, null)", (account.hex, org.hex))
        db.exec_driver_sql("insert into mini_project values (?, ?, ?, null)", (project.hex, org.hex, status))
        db.exec_driver_sql("insert into mini_project_member values (1, ?, ?, ?, ?, ?, null)",
                           (org.hex, project.hex, account.hex, role, 1 if removed else None))
        db.exec_driver_sql("insert into kb_knowledge_base values (1, ?, 'mini.project', ?, 1, null)", (org.hex, project.hex))
        operations = ("BASE_READERS", "BASE_MEMBERS", "BASE_MANAGERS")
        result = db.execute(select(*(restrict_project(user, Base.id, Base.org_id, op) for op in operations)).select_from(Base)).one()
        assert tuple(result) == expected
    assert "mini_project_member" in str(visible_bases(user, writing=True).compile(dialect=postgresql.dialect()))


def test_project_membership_is_disabled_when_mini_plugin_not_enabled():
    org, account = uuid4(), uuid4()
    user = AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test",
        user_id=account, org_id=org, org_ids=[org], enabled_plugin_keys=["knowledge"],
        permission_scopes={"knowledge:read": "organization"}, permissions=["knowledge:read"])
    sql = str(restrict_project(user, Base.id, Base.org_id, "BASE_READERS").compile(dialect=postgresql.dialect()))
    assert "mini_project_member" not in sql


class _AsyncSessionAdapter:
    def __init__(self, session: Session):
        self._session = session

    async def flush(self):
        self._session.flush()

    async def exec(self, statement):
        return self._session.exec(statement)

    async def execute(self, statement):
        return self._session.execute(statement)


def _create_collaboration_tables(engine):
    metadata = MetaData()
    models = (
        SysUser,
        SysRole,
        SysUserRole,
        SysDepartment,
        SysPosition,
        SysUserPosition,
        SysPermission,
        AiKnowledgeCredentialBinding,
        AiKnowledgeConnection,
        Base,
        KbPositionBinding,
        KbDocument,
        KbDocumentVersion,
        KbReadGrant,
        KbBaseGrant,
        SampleProject,
        ProjectMember, SampleEmployee, ProjectEmployee, EmployeeUser,
    )
    for model in models:
        Table(
            model.__tablename__,
            metadata,
            *(
                Column(column.name, JSON() if isinstance(column.type, JSONB) else column.type)
                for column in model.__table__.columns
            ),
        )
    metadata.create_all(engine)


def _put(session, model, **values):
    session.execute(insert(model.__table__).values(**values))


@pytest.mark.parametrize("role,status,removed,enabled_plugins,expected_keys", [
    ("owner", "active", False, ("mini", "knowledge"), {PERSONAL_PERMISSION, "knowledge:read", "knowledge:contribute"}),
    ("member", "active", False, ("mini", "knowledge"), {PERSONAL_PERMISSION, "knowledge:read", "knowledge:contribute"}),
    ("reader", "active", False, ("mini", "knowledge"), {PERSONAL_PERMISSION, "knowledge:read"}),
    ("owner", "closed", False, ("mini", "knowledge"), {PERSONAL_PERMISSION, "knowledge:read"}),
    ("member", "closed", False, ("mini", "knowledge"), {PERSONAL_PERMISSION, "knowledge:read"}),
    ("owner", "active", True, ("mini", "knowledge"), {PERSONAL_PERMISSION}),
    ("owner", "active", False, ("knowledge",), {PERSONAL_PERMISSION}),
])
def test_extend_grants_supplies_project_knowledge_permissions(
    monkeypatch, role, status, removed, enabled_plugins, expected_keys,
):
    from app.framework.db.models import utc_now

    engine = create_engine("sqlite://")
    _create_collaboration_tables(engine)
    org, user_id, project_id, conn_id, base_id, binding_id = (uuid4() for _ in range(6))

    with Session(engine) as session:
        for key in (PERSONAL_PERMISSION, "knowledge:read", "knowledge:contribute"):
            _put(session, SysPermission, id=uuid4(), permission_key=key, permission_name=key, module_code="knowledge", is_active=True)
        _put(session, SysUser, id=user_id, org_id=org, display_name="项目成员", is_active=True)
        _put(session, AiKnowledgeCredentialBinding, id=binding_id, org_id=org, credential_name="cred", origin="https://example.invalid", is_active=True)
        _put(session, AiKnowledgeConnection, id=conn_id, org_id=org, connection_name="conn", base_url="https://example.invalid", credential_binding_id=binding_id, is_active=True)
        _put(session, Base, id=base_id, org_id=org, connection_id=conn_id, weknora_base_no="kb-1", knowledge_base_name="项目库", owner_key="mini.project", owner_entity_id=project_id, is_active=True)
        _put(session, SampleProject, id=project_id, org_id=org, project_name="项目A", status_code=status)
        _put(
            session, ProjectMember,
            id=uuid4(), org_id=org, project_id=project_id, user_id=user_id, role_key=role,
            deleted_at=utc_now() if removed else None,
        )
        session.commit()

        monkeypatch.setattr(auth_grants, "has_account_binding", AsyncMock(return_value=False))
        monkeypatch.setattr(
            "app.framework.catalog.iter_module_attr",
            lambda attr, only=None: [auth_grants] if attr == "auth_grants" else [knowledge_bindings],
        )
        monkeypatch.setattr(
            "app.framework.plugin.loaded_plugin_manifests",
            lambda: [SimpleNamespace(key="knowledge", module_names=("knowledge",))],
        )
        account = SimpleNamespace(id=user_id, org_id=org)
        grants = run(AuthRepository().extend_grants(
            _AsyncSessionAdapter(session), account, UserGrants(), set(enabled_plugins),
        ))
        assert set(grants.permissions) == expected_keys
        if "knowledge:read" in expected_keys:
            assert grants.permission_scopes["knowledge:read"] == "organization"
        if "knowledge:contribute" in expected_keys:
            assert grants.permission_scopes["knowledge:contribute"] == "organization"
    engine.dispose()


def test_project_documents_read_grants_and_audiences_follow_project_members_only(monkeypatch):
    engine = create_engine("sqlite://")
    _create_collaboration_tables(engine)
    org = uuid4()
    owner_id, member_id, reader_id, outsider_id = (uuid4() for _ in range(4))
    project_id, binding_id, conn_id, base_id, doc_id = (uuid4() for _ in range(5))

    with Session(engine) as session:
        _put(session, SysUser, id=owner_id, org_id=org, display_name="张负责", is_active=True)
        _put(session, SysUser, id=member_id, org_id=org, display_name="李成员", is_active=True)
        _put(session, SysUser, id=reader_id, org_id=org, display_name="王只读", is_active=True)
        _put(session, SysUser, id=outsider_id, org_id=org, display_name="原授权人", is_active=True)
        _put(session, AiKnowledgeCredentialBinding, id=binding_id, org_id=org, credential_name="cred", origin="https://example.invalid", is_active=True)
        _put(session, AiKnowledgeConnection, id=conn_id, org_id=org, connection_name="conn", base_url="https://example.invalid", credential_binding_id=binding_id, is_active=True)
        _put(
            session, Base,
            id=base_id, org_id=org, connection_id=conn_id, weknora_base_no="kb-proj",
            knowledge_base_name="项目库", owner_key="mini.project", owner_entity_id=project_id,
            is_active=True, created_by=outsider_id,
        )
        _put(session, SampleProject, id=project_id, org_id=org, project_name="项目B", status_code="active")
        _put(session, ProjectMember, id=uuid4(), org_id=org, project_id=project_id, user_id=owner_id, role_key="owner")
        _put(session, ProjectMember, id=uuid4(), org_id=org, project_id=project_id, user_id=member_id, role_key="member")
        _put(session, ProjectMember, id=uuid4(), org_id=org, project_id=project_id, user_id=reader_id, role_key="reader")
        # 模拟存量已有库被绑定到项目：文档关闭继承，且原库存在非成员的显式授权和原创建人。
        _put(
            session, KbDocument,
            id=doc_id, org_id=org, knowledge_base_id=base_id, weknora_knowledge_no="doc-1",
            document_name="存量方案.pdf", source_hash_snapshot="a" * 64,
            is_active=True, is_model_safe=True, is_base_permissions_inherited=False,
            created_by=outsider_id,
        )
        _put(
            session, KbDocumentVersion,
            id=uuid4(), org_id=org, document_id=doc_id, version_no=1, source_kind_key="file",
            document_name="存量方案.pdf", content_hash_snapshot="b" * 64,
            base_source_hash_snapshot="", status_code="published", publish_status_code="complete",
            weknora_knowledge_no="doc-1", created_by=outsider_id,
        )
        _put(session, KbReadGrant, id=uuid4(), org_id=org, document_id=doc_id, user_id=outsider_id, is_active=True)
        _put(session, KbBaseGrant, id=uuid4(), org_id=org, knowledge_base_id=base_id, operation_key="manage", user_id=outsider_id, is_active=True)
        session.commit()

        def make_user(uid):
            return AuthenticatedUser(
                auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test",
                user_id=uid, org_id=org, org_ids=[org], enabled_plugin_keys=["mini", "knowledge"],
                permission_scopes={"knowledge:read": "organization"}, permissions=["knowledge:read"],
            )

        def can_read(uid):
            u = make_user(uid)
            stmt = select(KbDocument.id).where(
                KbDocument.id == doc_id, document_condition(u), kb_repo.read_grant_condition(u, include_creator=True),
            )
            return session.exec(stmt).first() is not None

        assert can_read(owner_id) is True
        assert can_read(member_id) is True
        assert can_read(reader_id) is True
        assert can_read(outsider_id) is False

        adapter = _AsyncSessionAdapter(session)
        audience = run(kb_repo.read_audience_rows(adapter, [doc_id]))
        audience_user_ids = {row[1] for row in audience}
        assert audience_user_ids == {owner_id, member_id, reader_id}
        assert outsider_id not in audience_user_ids
        assert run(kb_repo.creator_audience_rows(adapter, [doc_id])) == []
    engine.dispose()


def test_manual_knowledge_grants_rejected_for_project_bound_base(monkeypatch):
    org, base_id = uuid4(), uuid4()
    user = SimpleNamespace(
        user_id=uuid4(), org_id=org, enabled_plugin_keys=["mini", "knowledge"],
        permissions=[kb_service.AUTHORIZATION],
    )
    project_base = SimpleNamespace(id=base_id, org_id=org, owner_key="mini.project", review_definition_id=None, created_by=user.user_id)

    @asynccontextmanager
    async def fake_session():
        yield Mock()

    monkeypatch.setattr(kb_service, "get_session_context", fake_session)
    monkeypatch.setattr(kb_service.repo, "require_access_schema", AsyncMock())
    monkeypatch.setattr(kb_service, "grant_target", AsyncMock(return_value=(None, project_base)))
    with pytest.raises(AppException, match="项目设置"):
        run(kb_service.write_grant(SimpleNamespace(knowledge_base_id=base_id, document_id=None, user_id=uuid4()), user))
    with pytest.raises(AppException, match="项目设置"):
        run(kb_service.batch_grants(SimpleNamespace(knowledge_base_id=base_id, document_ids=[], user_ids=[uuid4()], role_ids=[], department_ids=[], action="grant"), user))

    monkeypatch.setattr("app.framework.db.session.get_session_context", fake_session)
    monkeypatch.setattr(contribution.access, "get", AsyncMock(return_value=project_base))
    with pytest.raises(AppException, match="项目设置"):
        run(contribution.base_governance(base_id, user, grants=[SimpleNamespace(operation_key="contribute", user_id=uuid4())]))


def test_published_file_link_allows_text_and_markdown_attachments(monkeypatch):
    org, doc_id, version_id, file_id = uuid4(), uuid4(), uuid4(), uuid4()
    user = SimpleNamespace(user_id=uuid4(), org_id=org, enabled_plugin_keys=["mini", "knowledge"], permissions=[kb_service.READ])
    doc = SimpleNamespace(id=doc_id, org_id=org, has_external_changes=False, weknora_knowledge_no="wk-1")
    version = SimpleNamespace(id=version_id, org_id=org, weknora_knowledge_no="wk-1", source_kind_key="file", file_id=file_id, is_business_generated=False)
    attachment = SimpleNamespace(id=file_id, org_id=org, extension="md")

    @asynccontextmanager
    async def fake_session():
        yield Mock()

    monkeypatch.setattr(governance, "get_session_context", fake_session)
    monkeypatch.setattr(governance.repo, "readable_documents", AsyncMock(return_value=[(doc, None, None)]))
    monkeypatch.setattr(governance.repo, "published_contents", AsyncMock(return_value={doc_id: version}))
    monkeypatch.setattr(governance.access.file_service, "latest_for_business", AsyncMock(return_value=attachment))
    monkeypatch.setattr(governance, "file_item", lambda item: {"id": str(item.id), "url": "https://files.invalid/a.md", "file_name": "说明.md"})

    result = run(governance.published_file_link(doc_id, user))
    assert result["document_id"] == str(doc_id)
    assert result["file_name"] == "说明.md"


@pytest.mark.parametrize("status,expected_perms", [
    ("active", {
        "张负责": ["read", "contribute", "manage"],
        "张三": ["read", "contribute"],
        "王只读": ["read"],
    }),
    ("closed", {
        "张负责": ["read"],
        "张三": ["read"],
        "王只读": ["read"],
    }),
])
def test_base_business_members_reflects_project_role_permissions(monkeypatch, status, expected_perms):
    engine = create_engine("sqlite://")
    _create_collaboration_tables(engine)
    org, owner_id, member_id, reader_id = (uuid4() for _ in range(4))
    project_id, binding_id, conn_id, base_id = (uuid4() for _ in range(4))

    with Session(engine) as session:
        _put(session, SysUser, id=owner_id, org_id=org, display_name="张负责", is_active=True)
        _put(session, SysUser, id=member_id, org_id=org, display_name="张三", is_active=True)
        _put(session, SysUser, id=reader_id, org_id=org, display_name="王只读", is_active=True)
        _put(session, AiKnowledgeCredentialBinding, id=binding_id, org_id=org, credential_name="cred", origin="https://example.invalid", is_active=True)
        _put(session, AiKnowledgeConnection, id=conn_id, org_id=org, connection_name="conn", base_url="https://example.invalid", credential_binding_id=binding_id, is_active=True)
        _put(
            session, Base,
            id=base_id, org_id=org, connection_id=conn_id, weknora_base_no="kb-test",
            knowledge_base_name="test", owner_key="mini.project", owner_entity_id=project_id,
            is_active=True,
        )
        _put(session, SampleProject, id=project_id, org_id=org, project_name="测试项目", status_code=status)
        _put(session, ProjectMember, id=uuid4(), org_id=org, project_id=project_id, user_id=owner_id, role_key="owner")
        _put(session, ProjectMember, id=uuid4(), org_id=org, project_id=project_id, user_id=member_id, role_key="member")
        _put(session, ProjectMember, id=uuid4(), org_id=org, project_id=project_id, user_id=reader_id, role_key="reader")
        session.commit()

        actor = AuthenticatedUser(
            auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test",
            user_id=owner_id, org_id=org, org_ids=[org], enabled_plugin_keys=["mini", "knowledge"],
            permission_scopes={kb_service.AUTHORIZATION: "organization"},
            permissions=[kb_service.AUTHORIZATION],
        )

        @asynccontextmanager
        async def fake_session():
            yield _AsyncSessionAdapter(session)

        monkeypatch.setattr(kb_service, "get_session_context", fake_session)
        monkeypatch.setattr(kb_service.repo, "require_access_schema", AsyncMock())
        monkeypatch.setattr(kb_service, "get", AsyncMock(return_value=session.get(Base, base_id)))

        result = run(kb_service.base_business_members(base_id, actor))
        assert result["is_managed_by_owner"] is True
        assert result["owner_key"] == "mini.project"
        actual = {item["display_name"]: item["permissions"] for item in result["members"]}
        assert actual == expected_perms
    engine.dispose()


@pytest.mark.parametrize("existing", [True, False])
def test_enable_binds_one_library_and_adds_owner(monkeypatch, existing):
    org = uuid4()
    user = SimpleNamespace(org_id=org, user_id=uuid4(), permissions=["knowledge:authorization:manage"])
    project = SimpleNamespace(id=uuid4(), org_id=org, project_name="上线准备", status_code="active")
    db = Mock()
    create, bind = AsyncMock(), AsyncMock()
    monkeypatch.setattr(collaboration, "members", AsyncMock(return_value={}))
    monkeypatch.setattr(collaboration, "project_base", AsyncMock(return_value=None))
    monkeypatch.setattr(collaboration.service, "ensure_default_owner_base_in_session", create)
    monkeypatch.setattr(collaboration.service, "set_owner_base_in_session", bind)
    base_id = uuid4() if existing else None
    run(collaboration.enable(db, project, user, base_id))
    if existing:
        bind.assert_awaited_once_with(db, "mini.project", project.id, org, base_id, user, is_review_exempt=None)
        create.assert_not_awaited()
    else:
        create.assert_awaited_once_with(db, "mini.project", project.id, org, project.project_name, user, is_review_exempt=True, reuse_by_name=True)
        bind.assert_not_awaited()
    owner = db.add.call_args.args[0]
    assert (owner.role_key, owner.user_id, owner.project_id) == ("owner", user.user_id, project.id)
    db.commit.assert_not_called()
    monkeypatch.setattr(collaboration, "members", AsyncMock(return_value={user.user_id: owner}))
    replacement = uuid4()
    run(collaboration.enable(db, project, user, replacement, create=False, review=False))
    bind.assert_called_with(db, "mini.project", project.id, org, replacement, user, is_review_exempt=False)
    run(collaboration.enable(db, project, user, create=False))
    bind.assert_called_with(db, "mini.project", project.id, org, None, user, is_review_exempt=None)
    db.add.assert_called_once()
    owner.role_key = "member"
    with pytest.raises(AppException, match="仅项目知识管理员"):
        run(collaboration.enable(db, project, user, create=False))


def test_employee_team_controls_knowledge_through_handover_removal_and_rebinding():
    from app.framework.db.models import utc_now
    from app.modules.mini import project_team_service as team
    from app.modules.mini.project_team_repository import members
    engine = create_engine("sqlite://")
    _create_collaboration_tables(engine)
    org, project_id = uuid4(), uuid4()
    first, second = uuid4(), uuid4()
    account, other, replacement = uuid4(), uuid4(), uuid4()
    user = SimpleNamespace(user_id=account, org_id=org, enabled_plugin_keys=["mini", "knowledge"],
                           permissions=[kb_service.AUTHORIZATION])
    with Session(engine) as db:
        adapter = _AsyncSessionAdapter(db)
        _put(db, SampleProject, id=project_id, org_id=org, project_name="交接项目",
             manager_employee_id=first, status_code="active")
        _put(db, ProjectMember, id=uuid4(), project_id=project_id, org_id=org, user_id=account, role_key="owner")
        _put(db, SysUser, id=replacement, org_id=org, display_name="换绑账号", is_active=True)
        for employee, uid in [(first, account), (second, other)]:
            _put(db, SysUser, id=uid, org_id=org, display_name="项目用户", is_active=True)
            _put(db, SampleEmployee, id=employee, org_id=org, employment_status_code="active")
            _put(db, EmployeeUser, id=uuid4(), org_id=org, employee_id=employee, user_id=uid, valid_from=utc_now())
            _put(db, ProjectEmployee, id=uuid4(), org_id=org, project_id=project_id, employee_id=employee)
        project = db.get(SampleProject, project_id)
        def roles():
            return {uid: grant.role_key for uid, grant in run(members(adapter, project)).items()}
        assert roles() == {account: "owner"}
        run(team.sync(adapter, project, user, initializing=True))
        assert roles() == {account: "owner", other: "member"}
        before = run(team.snapshot(adapter, project))
        run(team.sync(adapter, project, user, team.Permissions(roles={second: "reader"}), before=before))
        assert roles()[other] == "reader"
        before = run(team.snapshot(adapter, project))
        project.manager_employee_id = second
        run(team.sync(adapter, project, user, before=before))
        assert roles() == {account: "member", other: "owner"}
        before = run(team.snapshot(adapter, project))
        with pytest.raises(AppException):
            run(team.sync(adapter, project, user, team.Permissions(roles={first: "owner"}), before=before))
        before[0][first].deleted_at = utc_now()
        run(team.sync(adapter, project, user, before=before))
        assert roles() == {other: "owner"}
        db.exec(select(EmployeeUser).where(EmployeeUser.employee_id == second)).scalar_one().valid_to = utc_now()
        db.flush()
        assert roles() == {}
        _put(db, EmployeeUser, id=uuid4(), org_id=org, employee_id=second, user_id=replacement, valid_from=utc_now())
        assert roles() == {replacement: "owner"}
    engine.dispose()
