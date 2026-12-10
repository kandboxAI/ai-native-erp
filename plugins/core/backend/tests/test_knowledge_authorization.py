"""离线验证继承、撤权和范围交集；不访问真实业务库或知识引擎。"""

import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import ANY, AsyncMock
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy import Column, JSON, MetaData, Table, create_engine, insert, update
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Session

from app.core.exceptions import AppException
from app.modules.knowledge import collaboration_repository, contribution, repository as repo, service
from app.modules.knowledge.collaboration_models import KbBaseChatMessageLog, KbBaseChatSession
from app.modules.knowledge.models import (
    AiKnowledgeConnection, AiKnowledgeCredentialBinding, KbDocument,
    KbDocumentVersion, KbKnowledgeBase, KbReadGrant, KbBaseGrant, KbPositionBinding,
)
from app.modules.knowledge.schemas import BaseGrantWrite, DocumentInheritanceWrite, GrantBatch, GrantWrite
from app.modules.role.models import SysRole
from app.modules.user_role.models import SysUserRole
from app.modules.user_profile.models import SysUser, SysUserPosition
from app.modules.department.models import SysDepartment
from app.modules.position.models import SysPosition
from test_knowledge_access import account, engine


def test_batch_operation_grants_reject_invalid_subject_before_saving(monkeypatch):
    from app.framework.db import session as db_session

    user = account(service.AUTHORIZATION)
    base = SimpleNamespace(id=uuid4(), org_id=user.org_id)
    session = SimpleNamespace(commit=AsyncMock())

    @asynccontextmanager
    async def context():
        yield session

    save = AsyncMock()
    monkeypatch.setattr(db_session, "get_session_context", context)
    monkeypatch.setattr(service, "get", AsyncMock(return_value=base))
    monkeypatch.setattr(repo, "grant_subject_exists", AsyncMock(side_effect=[True, False]))
    monkeypatch.setattr(repo, "base_grant", AsyncMock(return_value=None))
    monkeypatch.setattr(repo, "save", save)

    grants = [
        BaseGrantWrite(operation_key="contribute", user_id=uuid4()),
        BaseGrantWrite(operation_key="contribute", department_id=uuid4()),
    ]
    with pytest.raises(AppException) as error:
        asyncio.run(contribution.base_governance(base.id, user, grants=grants))
    assert error.value.status_code == 404
    save.assert_not_awaited()
    session.commit.assert_not_awaited()


def test_creator_grant_cannot_be_revoked(monkeypatch):
    from app.framework.db import session as db_session

    user = account(service.AUTHORIZATION)
    base = SimpleNamespace(id=uuid4(), created_by=uuid4())
    creator = SimpleNamespace(id=uuid4(), operation_key="manage", user_id=base.created_by)

    @asynccontextmanager
    async def context():
        yield SimpleNamespace()

    monkeypatch.setattr(db_session, "get_session_context", context)
    monkeypatch.setattr(service, "get", AsyncMock(return_value=base))
    monkeypatch.setattr(repo, "base_grants", AsyncMock(return_value=[creator]))
    revoke = AsyncMock()
    monkeypatch.setattr(repo, "revoke", revoke)
    with pytest.raises(AppException, match="知识库创建人的管理许可由系统保留"):
        asyncio.run(contribution.base_governance(base.id, user, revoke_id=creator.id))
    revoke.assert_not_awaited()


def test_inherited_and_direct_access_respect_revocation_publication_and_org():
    """实际执行查询，覆盖整库权限从继承到撤销的完整变化。"""
    user = account(service.READ)
    database = create_engine("sqlite://")
    metadata = MetaData()
    models = (AiKnowledgeCredentialBinding, AiKnowledgeConnection, KbKnowledgeBase, KbDocument, KbReadGrant, KbBaseGrant, KbDocumentVersion, SysRole, SysUserRole, SysUser, SysDepartment, KbPositionBinding, SysPosition, SysUserPosition, KbBaseChatSession, KbBaseChatMessageLog)
    # SQLite 只作权限查询执行器；不把这里的简化建表当成 PostgreSQL 迁移验证。
    for model in models:
        Table(model.__tablename__, metadata, *(Column(column.name, JSON() if isinstance(column.type, JSONB) else column.type) for column in model.__table__.columns))
    metadata.create_all(database)
    binding_id, connection_id, base_id, other_base_id, role_id = [uuid4() for _ in range(5)]
    documents = [uuid4() for _ in range(5)]
    inherited, private, other_base, unpublished, foreign_org = documents
    with Session(database) as session:
        def put(model, **values):
            session.execute(insert(model.__table__).values(**values))

        put(AiKnowledgeCredentialBinding, id=binding_id, org_id=user.org_id, is_active=True)
        put(AiKnowledgeConnection, id=connection_id, credential_binding_id=binding_id, org_id=user.org_id, is_active=True)
        for item, name in ((base_id, "已授权库"), (other_base_id, "未授权库")):
            put(KbKnowledgeBase, id=item, knowledge_base_name=name, connection_id=connection_id, org_id=user.org_id, is_active=True)
            put(KbBaseChatSession, id=uuid4(), knowledge_base_id=item, title=name, command_no=uuid4(),
                created_by=uuid4(), org_id=user.org_id)
        # 先做整库授权，再插入新文档，验证新增文件无需复制或重做授权。
        put(SysRole, id=role_id, role_name="读取角色", is_active=True)
        put(SysUser, id=user.user_id, display_name="读取用户", is_active=True)
        put(SysUserRole, id=uuid4(), user_id=user.user_id, role_id=role_id)
        grant_id = uuid4()
        put(KbReadGrant, id=grant_id, knowledge_base_id=base_id, role_id=role_id, org_id=user.org_id, is_active=True)
        for item in documents:
            org_id = uuid4() if item == foreign_org else user.org_id
            put(KbDocument, id=item, knowledge_base_id=other_base_id if item == other_base else base_id,
                org_id=org_id, is_active=True, is_model_safe=True, weknora_knowledge_no=str(item),
                **({"is_base_permissions_inherited": False} if item == private else {}))
            if item != unpublished:
                put(KbDocumentVersion, id=uuid4(), document_id=item, org_id=org_id, status_code="published", weknora_knowledge_no=str(item))

        def readable():
            statement = repo.readable_statement(user).with_only_columns(KbDocument.id, maintain_column_froms=True)
            expected = set(session.execute(statement).scalars().all())
            listing = repo.management_document_statement(user).with_only_columns(KbDocument.id)
            assert set(session.execute(listing).scalars().all()) == expected
            mixed = user.model_copy(update={"permissions": [service.READ, service.CONTRIBUTE],
                "permission_scopes": {service.READ: "organization", service.CONTRIBUTE: "organization"}})
            # 有贡献功能权限但没有本库贡献许可时，仍保留单独授权的只读资料。
            mixed_listing = repo.management_document_statement(mixed).with_only_columns(KbDocument.id)
            assert set(session.execute(mixed_listing).scalars().all()) == expected
            # 可选库也使用同一文档授权边界，未发布、他库和越组织记录均不能带出库。
            bases = session.exec(repo.library_base_statement(user)).all()
            assert {base.id for base in bases} == ({base_id} if expected else set())
            return expected

        def audience(item):
            return session.execute(repo.read_audience_statement([item])).all()

        assert readable() == {inherited}
        async def exec_query(statement):
            return session.exec(statement)

        chats = asyncio.run(collaboration_repository.chats(SimpleNamespace(exec=exec_query), user, None, None))
        assert [(row.knowledge_base_id, name) for row, name in chats] == [(base_id, "已授权库")]
        chat = chats[0][0]
        for seq, name, author_id in (
            (1, "成员甲", chat.created_by), (2, "AI 助手", uuid4()),
            (3, "成员乙", user.user_id), (4, "成员甲", chat.created_by),
        ):
            put(KbBaseChatMessageLog, id=uuid4(), org_id=user.org_id, session_id=chat.id,
                command_no=uuid4(), event_no=seq, content="消息正文", author_snapshot=name, created_by=author_id)
        participants = asyncio.run(collaboration_repository.participant_ids(SimpleNamespace(exec=exec_query), chat.id))
        assert participants == [chat.created_by, user.user_id]
        assert audience(inherited)[0][-1] == "读取角色" and not audience(private)
        assert not audience(other_base) and not audience(foreign_org)
        put(KbReadGrant, id=uuid4(), document_id=private, user_id=user.user_id, org_id=user.org_id, is_active=True)
        assert readable() == {inherited, private}
        assert audience(private)[0][-1] == "读取用户"
        # 整库许可撤销后仅直接授权存活；停用角色与关闭继承也立即生效。
        session.execute(update(KbReadGrant).where(KbReadGrant.id == grant_id).values(is_active=False))
        assert readable() == {private}
        session.execute(update(KbReadGrant).where(KbReadGrant.id == grant_id).values(is_active=True))
        session.execute(update(SysRole).values(is_active=False))
        assert readable() == {private}
        assert not audience(inherited) and audience(private)
        session.execute(update(SysRole).values(is_active=True))
        session.execute(update(KbDocument).where(KbDocument.id == inherited).values(is_base_permissions_inherited=False))
        assert readable() == {private}
        assert not audience(inherited)
        # 当前部门成员许可不依赖角色；调离部门及部门停用立即撤回命中。
        department_id = uuid4()
        put(SysDepartment, id=department_id, org_id=user.org_id, department_name="运营部", is_active=True)
        put(KbReadGrant, id=uuid4(), document_id=inherited, department_id=department_id, org_id=user.org_id, is_active=True)
        session.execute(update(SysUser).where(SysUser.id == user.user_id).values(department_id=department_id))
        assert readable() == {inherited, private}
        session.execute(update(SysUser).where(SysUser.id == user.user_id).values(department_id=None))
        assert readable() == {private}
        session.execute(update(KbReadGrant).where((KbReadGrant.document_id == private) | (KbReadGrant.id == grant_id)).values(is_active=False))
        session.execute(update(KbDocument).where(KbDocument.id.in_([private, other_base, foreign_org])).values(created_by=user.user_id))
        session.execute(update(KbDocumentVersion).where(KbDocumentVersion.document_id == other_base).values(
            version_no=1, is_engine_baseline=True))
        assert not session.exec(repo.readable_statement(user)).all()
        assert {row[0].id for row in session.exec(repo.readable_statement(user, include_creator=True)).all()} == {private}
        assert {row[0].id for row in session.exec(repo.management_document_statement(user)).all()} == {private}
        session.execute(update(KbDocument).where(KbDocument.id == private).values(is_model_safe=False))
        session.execute(update(KbDocumentVersion).where(KbDocumentVersion.document_id == private).values(
            source_kind_key="file", is_business_generated=True))
        assert {row[0].id for row in session.exec(repo.readable_statement(user, include_creator=True)).all()} == {private}
        assert not session.exec(repo.readable_statement(user)).all()
        # 非上传者继承整库许可后可人工查看已发布的业务附件，检索和模型仍受限制。
        session.execute(update(KbDocument).where(KbDocument.id == private).values(
            created_by=uuid4(), is_base_permissions_inherited=True))
        session.execute(update(KbReadGrant).where(KbReadGrant.id == grant_id).values(is_active=True))
        preview = repo.readable_statement(user, [private], include_creator=True, human_preview=True)
        assert {row[0].id for row in session.exec(preview).all()} == {private}
        assert not session.exec(repo.readable_statement(user, [private], include_creator=True)).all()
        assert not session.exec(repo.readable_statement(user, [private], human_preview=True)).all()
        assert not session.exec(repo.readable_statement(user, [other_base, foreign_org], include_creator=True, human_preview=True)).all()
        session.execute(update(KbReadGrant).where(KbReadGrant.id == grant_id).values(is_active=False))
        assert not session.exec(preview).all()
        session.execute(update(AiKnowledgeConnection).values(is_active=False))
        assert not session.exec(repo.readable_statement(user, include_creator=True)).all()
    database.dispose()


@pytest.mark.parametrize("values", [
    {}, {"document_id": uuid4(), "knowledge_base_id": uuid4()},
])
def test_grant_requires_exactly_one_target(values):
    with pytest.raises(ValidationError):
        GrantWrite(user_id=uuid4(), **values)


def test_batch_is_bounded_and_deduplicated():
    document_id, user_id = uuid4(), uuid4()
    payload = GrantBatch(document_ids=[document_id, document_id], user_ids=[user_id, user_id])
    assert payload.document_ids == [document_id] and payload.user_ids == [user_id]
    assert GrantBatch(knowledge_base_id=uuid4(), role_ids=[uuid4()]).document_ids == []
    for values in ({"document_ids": [document_id]}, {"document_ids": [document_id], "knowledge_base_id": uuid4(), "user_ids": [user_id]},
                   {"document_ids": [uuid4() for _ in range(200)], "user_ids": [uuid4() for _ in range(11)]}):
        with pytest.raises(ValidationError):
            GrantBatch(**values)


@pytest.mark.parametrize("operation", ["grant", "revoke", "inheritance"])
def test_out_of_scope_document_aborts_entire_batch_before_writing(monkeypatch, operation):
    user = account(service.AUTHORIZATION)
    @asynccontextmanager
    async def sessions():
        yield SimpleNamespace(commit=lambda: pytest.fail("不能提交越权批次"))
    async def ready(_session): pass
    async def records(*_): return []
    monkeypatch.setattr(service, "get_session_context", sessions)
    monkeypatch.setattr(repo, "require_access_schema", ready)
    monkeypatch.setattr(repo, "managed_documents_by_ids", records)
    monkeypatch.setattr(repo, "save", lambda *_: pytest.fail("不能部分写入"))
    if operation == "inheritance":
        run = service.set_document_inheritance(DocumentInheritanceWrite(document_ids=[uuid4()], is_base_permissions_inherited=True), user)
    else:
        run = service.batch_grants(GrantBatch(document_ids=[uuid4()], user_ids=[uuid4()], action=operation), user)
    with pytest.raises(AppException) as error:
        asyncio.run(run)
    assert error.value.status_code == 404


def test_base_multi_subject_grants_commit_once_and_skip_duplicates(monkeypatch):
    user = account(service.AUTHORIZATION)
    base = SimpleNamespace(id=uuid4(), org_id=user.org_id)
    writes, commits = [], []
    @asynccontextmanager
    async def sessions():
        async def commit(): commits.append(True)
        yield SimpleNamespace(commit=commit)
    async def ready(_): pass
    async def target(*_args, **_kwargs): return None, base
    async def valid(*_): return True
    async def find(_session, payload):
        return next((row for row in writes if row.user_id == payload.user_id and row.role_id == payload.role_id), None)
    async def save(_session, model, values, _user, row=None):
        row = model(**values)
        writes.append(row)
        return row
    monkeypatch.setattr(service, "get_session_context", sessions)
    monkeypatch.setattr(repo, "require_access_schema", ready)
    monkeypatch.setattr(service, "grant_target", target)
    monkeypatch.setattr(repo, "grant_subject_exists", valid)
    monkeypatch.setattr(repo, "find_grant", find)
    monkeypatch.setattr(repo, "save", save)
    payload = GrantBatch(knowledge_base_id=base.id, user_ids=[uuid4()], role_ids=[uuid4()])
    assert asyncio.run(service.batch_grants(payload, user))["changed_count"] == 2
    assert asyncio.run(service.batch_grants(payload, user))["changed_count"] == 0
    assert commits == [True, True] and all(row.document_id is None and row.knowledge_base_id == base.id for row in writes)


def test_large_directory_paginates_past_200_and_metadata_stays_bounded():
    directory_pages, batches = [], []
    records = [{"id": f"doc-{index}", "knowledge_base_id": "base-a", "parse_status": "completed", "enable_status": "enabled"} for index in range(251)]
    def upstream(request):
        if request.url.path.endswith("/knowledge/batch"):
            ids = request.url.params.get_list("ids")
            batches.append(ids)
            return httpx.Response(200, json={"data": [row for row in records if row["id"] in ids]})
        page = int(request.url.params["page"])
        directory_pages.append(page)
        return httpx.Response(200, json={"data": records[(page - 1) * 50:page * 50], "total": len(records)})
    from app.integrations.knowledge.weknora import source_snapshot
    adapter = engine(upstream)
    assert len(asyncio.run(adapter.documents("base-a"))) == 251
    assert directory_pages == [1, 2, 3, 4, 5, 6]
    expected = {row["id"]: ("base-a", source_snapshot(row)) for row in records[:45]}
    asyncio.run(adapter.verify_sources(expected))
    assert [len(batch) for batch in batches] == [20, 20, 5]


def test_more_than_100_authorized_documents_are_retained(monkeypatch):
    user = account(service.READ)
    records = [object() for _ in range(201)]
    @asynccontextmanager
    async def sessions(): yield object()
    async def readable(*_, **__): return records
    monkeypatch.setattr(service, "get_session_context", sessions)
    monkeypatch.setattr(repo, "readable_documents", readable)
    assert asyncio.run(service.authorized_rows(user)) == records


def test_contribution_grant_does_not_expose_other_documents_by_direct_id():
    from app.modules.knowledge.models import KbBaseGrant

    user = account(service.READ, service.CONTRIBUTE)
    database = create_engine("sqlite://")
    metadata = MetaData()
    for model in (KbDocument, KbDocumentVersion, KbKnowledgeBase, AiKnowledgeConnection, KbBaseGrant, KbReadGrant, SysUser, SysRole, SysUserRole, SysDepartment, KbPositionBinding, SysPosition, SysUserPosition):
        Table(model.__tablename__, metadata, *(Column(column.name,
            JSON() if isinstance(column.type, JSONB) else column.type) for column in model.__table__.columns))
    metadata.create_all(database)
    base_id, connection_id, readable_id, private_id, own_id, published_own_id, foreign_id = [uuid4() for _ in range(7)]
    with Session(database) as session:
        session.execute(insert(AiKnowledgeConnection).values(id=connection_id, org_id=user.org_id))
        session.execute(insert(KbKnowledgeBase).values(id=base_id, connection_id=connection_id, org_id=user.org_id))
        session.execute(insert(KbBaseGrant).values(id=uuid4(), org_id=user.org_id, knowledge_base_id=base_id,
            operation_key="contribute", user_id=user.user_id, is_active=True))
        for item_id in (readable_id, private_id, own_id, published_own_id, foreign_id):
            session.execute(insert(KbDocument).values(id=item_id, org_id=uuid4() if item_id == foreign_id else user.org_id,
                knowledge_base_id=base_id, document_name="范围检查", source_hash_snapshot="",
                weknora_knowledge_no=None if item_id == own_id else str(item_id),
                created_by=uuid4() if item_id in {readable_id, private_id} else user.user_id))
        for item_id in (readable_id, foreign_id):
            session.execute(insert(KbReadGrant).values(id=uuid4(), org_id=user.org_id,
                document_id=item_id, user_id=user.user_id, is_active=True))

        class Adapter:
            async def exec(self, statement):
                return session.exec(statement)

        def visible(item_id):
            return asyncio.run(repo.get_row(Adapter(), KbDocument, item_id, user, service.CONTRIBUTE)) is not None

        assert visible(readable_id) and visible(own_id) and visible(published_own_id)
        assert not visible(private_id) and not visible(foreign_id)
        ids = {readable_id, private_id, own_id, published_own_id, foreign_id}
        allowed = {own_id, published_own_id}
        assert asyncio.run(repo.document_ids_in_deletion_scope(Adapter(), user, ids)) == allowed
        for item_id in ids:
            row = asyncio.run(repo.owned_document_for_deletion(Adapter(), user, item_id))
            assert (row is not None) == (item_id in allowed)


def test_creator_keeps_management_without_a_grant_row_and_within_scope():
    user = account(service.AUTHORIZATION)
    database = create_engine("sqlite://")
    metadata = MetaData()
    for model in (KbKnowledgeBase, KbBaseGrant, SysUser, SysRole, SysUserRole, SysDepartment):
        Table(model.__tablename__, metadata, *(Column(column.name,
            JSON() if isinstance(column.type, JSONB) else column.type) for column in model.__table__.columns))
    metadata.create_all(database)
    own_id, other_id, outside_id = [uuid4() for _ in range(3)]
    with Session(database) as session:
        session.execute(insert(KbKnowledgeBase), [
            {"id": own_id, "org_id": user.org_id, "created_by": user.user_id},
            {"id": other_id, "org_id": user.org_id, "created_by": uuid4()},
            {"id": outside_id, "org_id": uuid4(), "created_by": user.user_id},
        ])

        class Adapter:
            async def exec(self, statement):
                return session.exec(statement)

        assert asyncio.run(repo.manageable_base_ids(Adapter(), user)) == {own_id}


def test_reader_list_hides_drafts_and_write_controls(monkeypatch):
    user = account(service.READ)
    document = KbDocument(id=uuid4(), org_id=user.org_id, knowledge_base_id=uuid4(),
        document_name="岗位职责", weknora_knowledge_no="doc", is_active=True, is_model_safe=True)
    base = KbKnowledgeBase(id=document.knowledge_base_id, org_id=user.org_id,
        connection_id=uuid4(), knowledge_base_name="岗位库", weknora_base_no="base")
    connection = SimpleNamespace(id=base.connection_id, is_active=True)
    published = KbDocumentVersion(id=uuid4(), document_id=document.id, org_id=user.org_id,
        version_no=1, status_code="published", source_kind_key="manual")
    draft = KbDocumentVersion(id=uuid4(), document_id=document.id, org_id=user.org_id,
        version_no=2, status_code="draft", source_kind_key="manual")
    @asynccontextmanager
    async def context():
        yield SimpleNamespace()
    monkeypatch.setattr(service, "get_session_context", context)
    monkeypatch.setattr(repo, "require_access_schema", AsyncMock())
    monkeypatch.setattr(repo, "management_documents", AsyncMock(return_value=[(document, base, connection)]))
    monkeypatch.setattr(repo, "version_summaries", AsyncMock(return_value=[draft, published]))
    monkeypatch.setattr(repo, "audit_user_names", AsyncMock(return_value={}))
    monkeypatch.setattr(service, "read_access_summaries", AsyncMock(return_value={}))
    monkeypatch.setattr(service, "document_deletion_status", AsyncMock(return_value={"can_delete": False}))
    monkeypatch.setattr(service, "client", AsyncMock(return_value=SimpleNamespace(document_metadata=AsyncMock(return_value={
        "doc": {"knowledge_base_id": "base", "parse_status": "completed", "enable_status": "enabled"}}))))
    rows = asyncio.run(service.documents(user))
    assert rows[0]["latest_version_no"] == 1
    assert rows[0]["can_edit"] is False and rows[0]["can_contribute"] is False
    assert rows[0]["read_access"] is None
    service.read_access_summaries.assert_awaited_once_with(ANY, [])


def test_reader_can_open_library_endpoints_but_cannot_create_documents(monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.auth.dependencies import get_current_user
    from app.modules.knowledge.api import router
    user = account(service.READ)
    app = FastAPI()
    from app.core.exceptions import AppException, app_exception_handler
    app.add_exception_handler(AppException, app_exception_handler)
    app.include_router(router)
    app.dependency_overrides[get_current_user] = lambda: user
    monkeypatch.setattr(service, "bases", AsyncMock(return_value=[]))
    monkeypatch.setattr(service, "document_page", AsyncMock(return_value={"items": [], "total": 0}))
    create = AsyncMock()
    monkeypatch.setattr(service, "create_document", create)
    with TestClient(app) as client:
        assert client.get("/api/knowledge/bases").status_code == 200
        assert client.get("/api/knowledge/document-page").status_code == 200
        response = client.post(f"/api/knowledge/bases/{uuid4()}/documents/manual", json={
            "document_name": "职责", "content": "正文"})
        assert response.status_code == 403
    create.assert_not_awaited()


@pytest.mark.parametrize("case, status", [("allowed", None), ("no_grant", 404),
    ("no_published", 409), ("external", 409), ("source_mismatch", 409), ("model", 403)])
def test_human_reads_full_published_markdown_without_engine_chunks(monkeypatch, case, status):
    user = account(service.READ)
    document = SimpleNamespace(id=uuid4(), org_id=user.org_id, weknora_knowledge_no="published-doc",
        has_external_changes=case == "external")
    content = "# 运营专员职责\n\n完整原文，不是摘要。\n" * 600
    version = SimpleNamespace(org_id=user.org_id, document_name="运营专员职责.md", version_no=1,
        source_kind_key="manual", content=content,
        weknora_knowledge_no="other" if case == "source_mismatch" else "published-doc")
    @asynccontextmanager
    async def context():
        yield SimpleNamespace()
    monkeypatch.setattr(service, "get_session_context", context)
    monkeypatch.setattr(service, "is_model_request", lambda: case == "model")
    monkeypatch.setattr(repo, "require_access_schema", AsyncMock())
    monkeypatch.setattr(repo, "readable_documents", AsyncMock(return_value=[] if case == "no_grant" else [(document, None, None)]))
    monkeypatch.setattr(repo, "published_contents", AsyncMock(return_value={} if case == "no_published" else {document.id: version}))
    engine = AsyncMock()
    monkeypatch.setattr(service, "client", engine)
    if status:
        with pytest.raises(AppException) as error:
            asyncio.run(service.read_published_markdown(document.id, user))
        assert error.value.status_code == status
    else:
        result = asyncio.run(service.read_published_markdown(document.id, user))
        assert result["content"] == content and len(result["content"]) > 2000
        assert result["version_no"] == 1 and "chunks" not in result
    engine.assert_not_awaited()


def test_base_management_grant_and_creator_imply_read_and_contribute_without_connection_bypass():
    """显式库管理许可与建库人默认具备继承文档的读取和库编辑能力；技术连接管理不隐含读取。"""
    manager = account(service.READ, service.CONTRIBUTE)
    creator = account(service.READ, service.CONTRIBUTE, org_id=manager.org_id)
    connection_admin = account(service.READ, service.CONNECTION, org_id=manager.org_id)
    database = create_engine("sqlite://")
    metadata = MetaData()
    models = (
        AiKnowledgeCredentialBinding, AiKnowledgeConnection, KbKnowledgeBase, KbDocument,
        KbReadGrant, KbBaseGrant, KbDocumentVersion, SysRole, SysUserRole, SysUser,
        SysDepartment, KbPositionBinding, SysPosition, SysUserPosition,
    )
    for model in models:
        Table(model.__tablename__, metadata, *(Column(
            column.name, JSON() if isinstance(column.type, JSONB) else column.type,
        ) for column in model.__table__.columns))
    metadata.create_all(database)
    binding_id, connection_id, base_id, other_base_id = [uuid4() for _ in range(4)]
    inherited_doc, private_doc, other_doc = [uuid4() for _ in range(3)]
    manage_grant_id = uuid4()

    with Session(database) as session:
        def put(model, **values):
            session.execute(insert(model.__table__).values(**values))

        put(AiKnowledgeCredentialBinding, id=binding_id, org_id=manager.org_id, is_active=True)
        put(AiKnowledgeConnection, id=connection_id, credential_binding_id=binding_id, org_id=manager.org_id, is_active=True)
        put(SysUser, id=manager.user_id, display_name="库管理员", is_active=True)
        put(SysUser, id=creator.user_id, display_name="建库人", is_active=True)
        put(SysUser, id=connection_admin.user_id, display_name="连接管理员", is_active=True)
        put(KbKnowledgeBase, id=base_id, knowledge_base_name="业务库", connection_id=connection_id,
            org_id=manager.org_id, is_active=True, created_by=creator.user_id)
        put(KbKnowledgeBase, id=other_base_id, knowledge_base_name="他库", connection_id=connection_id,
            org_id=manager.org_id, is_active=True, created_by=uuid4())
        put(KbBaseGrant, id=manage_grant_id, org_id=manager.org_id, knowledge_base_id=base_id,
            operation_key="manage", user_id=manager.user_id, is_active=True)
        for doc_id, doc_base, inherit in (
            (inherited_doc, base_id, True),
            (private_doc, base_id, False),
            (other_doc, other_base_id, True),
        ):
            put(KbDocument, id=doc_id, knowledge_base_id=doc_base, org_id=manager.org_id,
                is_active=True, is_model_safe=True, weknora_knowledge_no=str(doc_id),
                is_base_permissions_inherited=inherit, created_by=uuid4())
            put(KbDocumentVersion, id=uuid4(), document_id=doc_id, org_id=manager.org_id,
                status_code="published", weknora_knowledge_no=str(doc_id))

        class Adapter:
            async def exec(self, statement):
                return session.exec(statement)

        def readable_ids(target_user):
            stmt = repo.readable_statement(target_user).with_only_columns(KbDocument.id, maintain_column_froms=True)
            return set(session.execute(stmt).scalars().all())

        # 库管理员与建库人均自动可读继承文档、可编辑该库；关闭继承的敏感文档仍受隔离。
        assert readable_ids(manager) == {inherited_doc}
        assert readable_ids(creator) == {inherited_doc}
        assert asyncio.run(repo.human_can_read(Adapter(), inherited_doc, manager)) is True
        assert asyncio.run(repo.human_can_read(Adapter(), private_doc, manager)) is False
        assert asyncio.run(repo.contributable_base_ids(Adapter(), manager)) == {base_id}
        assert asyncio.run(repo.contributable_base_ids(Adapter(), creator)) == {base_id}

        # 技术连接管理员仅具备全局连接管理权限，未获库管理/读取许可时不能读取他人库正文。
        assert readable_ids(connection_admin) == set()
        assert asyncio.run(repo.human_can_read(Adapter(), inherited_doc, connection_admin)) is False

        # 读取受众摘要包含库管理员和建库人，且与显式读取授权去重。
        put(KbReadGrant, id=uuid4(), org_id=manager.org_id, knowledge_base_id=base_id,
            user_id=manager.user_id, is_active=True)
        audience_rows = asyncio.run(repo.read_audience_rows(Adapter(), [inherited_doc, private_doc]))
        inherited_names = [row[-1] for row in audience_rows if row[0] == inherited_doc]
        assert inherited_names.count("库管理员") == 1
        assert inherited_names.count("建库人") == 1
        assert not [row for row in audience_rows if row[0] == private_doc]

        # 撤销显式读取与管理许可后，立即收回读取与编辑资格。
        session.execute(update(KbReadGrant).where(KbReadGrant.knowledge_base_id == base_id).values(is_active=False))
        session.execute(update(KbBaseGrant).where(KbBaseGrant.id == manage_grant_id).values(is_active=False))
        assert readable_ids(manager) == set()
        assert asyncio.run(repo.contributable_base_ids(Adapter(), manager)) == set()

        # 引擎连接软删除后，知识库目录列表、归属库查询和岗位绑定均不再把孤儿库当作有效绑定。
        from app.framework.db.models import utc_now
        from app.modules.knowledge import position_repository as pos_repo

        owner_entity = uuid4()
        position_id = uuid4()
        binding_row_id = uuid4()
        session.execute(update(KbKnowledgeBase).where(KbKnowledgeBase.id == base_id).values(
            owner_key="example.group", owner_entity_id=owner_entity,
        ))
        put(KbPositionBinding, id=binding_row_id, org_id=manager.org_id, position_id=position_id,
            knowledge_base_id=base_id, is_active=True)
        binding_row = session.get(KbPositionBinding, binding_row_id)
        assert {row.id for row in session.exec(repo.library_base_statement(creator)).all()} == {base_id}
        assert asyncio.run(repo.owner_base(Adapter(), "example.group", owner_entity)) is not None
        assert asyncio.run(pos_repo.binding_has_live_connection(Adapter(), binding_row)) is True

        session.execute(update(AiKnowledgeConnection).where(AiKnowledgeConnection.id == connection_id).values(deleted_at=utc_now()))
        assert session.exec(repo.library_base_statement(creator)).all() == []
        assert asyncio.run(repo.owner_base(Adapter(), "example.group", owner_entity)) is None
        assert asyncio.run(repo.owner_base(Adapter(), "example.group", owner_entity, include_orphaned=True)) is not None
        assert asyncio.run(pos_repo.binding_has_live_connection(Adapter(), binding_row)) is False
    database.dispose()
