"""知识库共享协作会话导出（ZIP / Markdown / 元信息 / 权限）测试。"""

import asyncio
import io
import json
import zipfile
from base64 import b64decode
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.core.exceptions import AppException
from app.modules.knowledge import collaboration_export, collaboration_repository, collaboration_service
from app.modules.knowledge.collaboration_schemas import CollaborationExport, CollaborationRun, CollaborationTitle


def test_collaboration_export_zip_markdown_and_metadata(monkeypatch):
    org_id = uuid4()
    base_id = uuid4()
    session_id = uuid4()
    creator_id = uuid4()
    peer_id = uuid4()
    user = SimpleNamespace(user_id=creator_id, org_id=org_id, display_name="成员甲", avatar_url=None)
    chat = SimpleNamespace(
        id=session_id,
        knowledge_base_id=base_id,
        title='流程优化: 工单统计/汇总?',
        created_by=creator_id,
        created_at=datetime(2026, 12, 3, 7, 26, 0, tzinfo=timezone.utc),
    )
    base = SimpleNamespace(id=base_id, knowledge_base_name="运营共享库")
    messages = [
        SimpleNamespace(
            id=uuid4(),
            event_no=1,
            author_snapshot="成员甲",
            content="查一下工单处理进度",
            created_at=datetime(2026, 12, 3, 7, 26, 0, tzinfo=timezone.utc),
        ),
        SimpleNamespace(
            id=uuid4(),
            event_no=2,
            author_snapshot="AI 助手",
            content="共查到 4 条请假记录。",
            created_at=datetime(2026, 12, 3, 8, 0, 0, tzinfo=timezone.utc),
        ),
        SimpleNamespace(
            id=uuid4(),
            event_no=3,
            author_snapshot="成员乙",
            content="按部门汇总一下",
            created_at=datetime(2026, 12, 3, 8, 5, 0, tzinfo=timezone.utc),
        ),
    ]

    @asynccontextmanager
    async def fake_session_context():
        yield SimpleNamespace()

    async def fake_chat(_db, _user, target_id, *, lock=False):
        return chat if target_id == session_id else None

    async def fake_base(_db, _user, target_id, *, lock=False):
        return base if target_id == base_id else None

    async def fake_export_messages(_db, _chat_id):
        return messages

    async def fake_participants(_db, _chat, _user):
        return [
            {"id": str(creator_id), "name": "成员甲", "avatar_url": None},
            {"id": str(peer_id), "name": "成员乙", "avatar_url": None},
        ]

    monkeypatch.setattr(collaboration_export, "get_session_context", fake_session_context)
    monkeypatch.setattr(collaboration_repository, "chat", fake_chat)
    monkeypatch.setattr(collaboration_repository, "base", fake_base)
    monkeypatch.setattr(collaboration_repository, "export_messages", fake_export_messages)
    monkeypatch.setattr(collaboration_export, "chat_participants", fake_participants)
    monkeypatch.setattr(
        collaboration_export, "local_now",
        lambda: datetime(2026, 12, 3, 16, 20, 0, tzinfo=collaboration_export.to_local_datetime(chat.created_at).tzinfo),
    )

    head_result = asyncio.run(collaboration_export.export(
        user, CollaborationExport(session_id=session_id, format="zip", include_content=False),
    ))
    assert head_result == {"filename": "流程优化_ 工单统计_汇总_-20261203.zip"}

    md_result = asyncio.run(collaboration_export.export(
        user, CollaborationExport(session_id=session_id, format="markdown"),
    ))
    assert md_result["filename"] == "流程优化_ 工单统计_汇总_-20261203.md"
    assert "# 流程优化: 工单统计/汇总?" in md_result["markdown"]
    assert "- 所属知识库：运营共享库" in md_result["markdown"]
    assert "- 参与者：成员甲、成员乙" in md_result["markdown"]
    assert "- 导出时间：2026-12-03 16:20:00" in md_result["markdown"]
    assert "**成员甲** · 2026-12-03 15:26:00" in md_result["markdown"]
    assert "**AI 助手** · 2026-12-03 16:00:00" in md_result["markdown"]

    zip_result = asyncio.run(collaboration_export.export(
        user, CollaborationExport(session_id=session_id),
    ))
    assert zip_result["filename"] == "流程优化_ 工单统计_汇总_-20261203.zip"
    with zipfile.ZipFile(io.BytesIO(b64decode(zip_result["archive"])), "r") as archive:
        assert set(archive.namelist()) == {"session.v4.jsonl", "messages.json", "共享记录.md"}
        assert archive.read("共享记录.md").decode("utf-8") == md_result["markdown"]
        structured = json.loads(archive.read("messages.json").decode("utf-8"))
        assert structured["knowledge_base_name"] == "运营共享库"
        assert structured["participants"] == ["成员甲", "成员乙"]
        assert structured["scope"] == "published_messages_only"
        assert [row["author"] for row in structured["messages"]] == ["成员甲", "AI 助手", "成员乙"]
        assert [row["role"] for row in structured["messages"]] == ["user", "assistant", "user"]

    with pytest.raises(AppException) as exc_info:
        asyncio.run(collaboration_export.export(user, CollaborationExport(session_id=uuid4())))
    assert exc_info.value.status_code == 404


def test_collaboration_role_and_redis_run_status(monkeypatch):
    tenant_id = uuid4()
    session_id = uuid4()
    alice = SimpleNamespace(
        user_id=uuid4(), auth_user_id=uuid4(), tenant_id=tenant_id, org_id=uuid4(),
        display_name="AI 助手", avatar_url=None,
    )
    bob = SimpleNamespace(
        user_id=uuid4(), auth_user_id=uuid4(), tenant_id=tenant_id, org_id=alice.org_id,
        display_name="成员乙", avatar_url=None,
    )
    chat = SimpleNamespace(id=session_id, flex_form={"message_roles": {"1": "user", "2": "assistant"}})
    # 即使成员昵称恰好叫“AI 助手”，也以显式存储的角色为准。
    assert collaboration_service.message_role(SimpleNamespace(event_no=1, author_snapshot="AI 助手"), chat) == "user"
    assert collaboration_service.message_role(SimpleNamespace(event_no=2, author_snapshot="任意名称"), chat) == "assistant"
    # 历史老数据无 message_roles 时保持兼容回退。
    assert collaboration_service.message_role(SimpleNamespace(event_no=9, author_snapshot="AI 助手"), None) == "assistant"

    store = {}

    class FakeRedis:
        async def setex(self, key, ttl, value):
            store[key] = (ttl, value)

        async def get(self, key):
            item = store.get(key)
            return item[1] if item else None

        async def delete(self, key):
            store.pop(key, None)

    @asynccontextmanager
    async def fake_session_context():
        yield SimpleNamespace()

    async def fake_chat(_db, _user, target_id, *, lock=False):
        return chat if target_id == session_id else None

    monkeypatch.setattr(collaboration_service, "get_session_context", fake_session_context)
    monkeypatch.setattr(collaboration_repository, "chat", fake_chat)
    monkeypatch.setattr(collaboration_service, "get_redis", lambda: FakeRedis())

    started = asyncio.run(collaboration_service.run_status(
        alice, CollaborationRun(session_id=session_id, action="start"),
    ))
    assert started["active"]["name"] == "AI 助手"
    assert started["active"]["is_self"] is True

    peer_view = asyncio.run(collaboration_service.run_status(
        bob, CollaborationRun(session_id=session_id, action="status"),
    ))
    assert peer_view["active"]["name"] == "AI 助手"
    assert peer_view["active"]["is_self"] is False

    # 非运行者调用 stop 不会误删别人的运行状态。
    after_peer_stop = asyncio.run(collaboration_service.run_status(
        bob, CollaborationRun(session_id=session_id, action="stop"),
    ))
    assert after_peer_stop["active"]["is_self"] is False

    # 运行者本人 stop 才会清除。
    stopped = asyncio.run(collaboration_service.run_status(
        alice, CollaborationRun(session_id=session_id, action="stop"),
    ))
    assert stopped == {"active": None}


def test_list_chats_filters_non_empty_and_returns_base_id(monkeypatch):
    base_id = uuid4()
    chat_id = uuid4()
    user = SimpleNamespace(user_id=uuid4(), tenant_id=uuid4(), auth_user_id=uuid4())
    captured = {}

    @asynccontextmanager
    async def fake_session_context():
        yield SimpleNamespace()

    class FakeChat:
        id = chat_id
        knowledge_base_id = base_id
        title = "有效共享会话"

        def model_dump(self, **_kwargs):
            return {"id": str(self.id), "title": self.title}

    async def fake_chats(_db, _user, _base_id, _before, *, non_empty=False):
        captured["non_empty"] = non_empty
        return [(FakeChat(), "运营共享库")]

    async def fake_base_ids(_db, _user, *, non_empty=True):
        captured["base_non_empty"] = non_empty
        return {base_id}

    monkeypatch.setattr(collaboration_service, "get_session_context", fake_session_context)
    monkeypatch.setattr(collaboration_repository, "chats", fake_chats)
    monkeypatch.setattr(collaboration_repository, "base_ids_with_chats", fake_base_ids)

    page = asyncio.run(collaboration_service.list_chats(user, None, None))
    assert captured["non_empty"] is True
    assert page == {
        "items": [{"id": str(chat_id), "title": "有效共享会话", "knowledge_base_id": str(base_id), "knowledge_base_name": "运营共享库"}],
        "more": False,
    }
    active_ids = asyncio.run(collaboration_service.active_chat_base_ids(user))
    assert captured["base_non_empty"] is True
    assert active_ids == {str(base_id)}


def test_collaboration_title_source_precedence(monkeypatch):
    creator_id = uuid4()
    peer_id = uuid4()
    auth_creator = uuid4()
    auth_peer = uuid4()
    tenant_id = uuid4()
    chat_id = uuid4()
    creator = SimpleNamespace(user_id=creator_id, auth_user_id=auth_creator, tenant_id=tenant_id)
    peer = SimpleNamespace(user_id=peer_id, auth_user_id=auth_peer, tenant_id=tenant_id)

    class FakeChat:
        def __init__(self):
            self.id = chat_id
            self.title = "帮我生成word 写100字青岛介绍"
            self.created_by = creator_id
            self.updated_by = creator_id
            self.flex_form = {"title_source": "first_message"}

        def model_dump(self, **_kwargs):
            return {"id": str(self.id), "title": self.title}

    chat = FakeChat()
    commits = []

    class FakeDb:
        async def commit(self):
            commits.append(chat.title)

    @asynccontextmanager
    async def fake_session_context():
        yield FakeDb()

    async def fake_chat(_db, _user, _session_id, *, lock=False):
        return chat

    monkeypatch.setattr(collaboration_service, "get_session_context", fake_session_context)
    monkeypatch.setattr(collaboration_repository, "chat", fake_chat)

    # AI 生成标题（provider）覆盖首句截断（first_message）
    updated = asyncio.run(collaboration_service.update_title(
        creator,
        CollaborationTitle(
            session_id=chat_id,
            owner_auth_user_id=auth_creator,
            tenant_id=tenant_id,
            title="青岛100字介绍文档",
            source_kind="provider",
        ),
    ))
    assert updated["title"] == "青岛100字介绍文档"
    assert chat.flex_form["title_source"] == "provider"

    # 其他协作者的本地 AI 标题不覆盖已生成的 AI 标题
    unchanged = asyncio.run(collaboration_service.update_title(
        peer,
        CollaborationTitle(
            session_id=chat_id,
            owner_auth_user_id=auth_peer,
            tenant_id=tenant_id,
            title="协作者追问标题",
            source_kind="provider",
        ),
    ))
    assert unchanged["title"] == "青岛100字介绍文档"

    # fallback 不降级覆盖 AI 标题
    still_ai = asyncio.run(collaboration_service.update_title(
        creator,
        CollaborationTitle(
            session_id=chat_id,
            owner_auth_user_id=auth_creator,
            tenant_id=tenant_id,
            title="截断标题",
            source_kind="fallback",
        ),
    ))
    assert still_ai["title"] == "青岛100字介绍文档"

    # 人工重命名（user）优先级最高
    renamed = asyncio.run(collaboration_service.update_title(
        peer,
        CollaborationTitle(
            session_id=chat_id,
            owner_auth_user_id=auth_peer,
            tenant_id=tenant_id,
            title="青岛宣传稿讨论",
            source_kind="user",
        ),
    ))
    assert renamed["title"] == "青岛宣传稿讨论"
    assert chat.flex_form["title_source"] == "user"
    assert commits == ["青岛100字介绍文档", "青岛宣传稿讨论"]
