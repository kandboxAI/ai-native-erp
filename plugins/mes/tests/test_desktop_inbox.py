"""离线验证两个业务场景共用通知中心，按接收人保存阅读和归档状态。"""
import asyncio
from contextlib import asynccontextmanager
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

from sqlalchemy import JSON, Column, MetaData, Table, Uuid, create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Session

from app.modules.mes.notification_scenes import DESKTOP_SCENES
from app.modules.notification_center import models
from app.modules.notification_center.schemas import MineListQuery
from app.modules.notification_center.tenant_setup import setup_tenant

center = import_module("app.modules.notification_center.service")


def test_desktop_persistence(monkeypatch):
    engine = create_engine("sqlite://")
    metadata = MetaData()
    tables = [value.__table__ for value in vars(models).values()
              if hasattr(value, "__table__") and value.__tablename__.startswith("ntf_")]
    names = {table.name for table in tables}
    for table in tables:
        for fk in table.foreign_keys:
            name = fk.target_fullname.split(".")[0]
            if name not in names and name not in metadata.tables:
                Table(name, metadata, Column("id", Uuid, primary_key=True))
        copy = table.to_metadata(metadata)
        for column in copy.columns:
            column.server_default = None
            if isinstance(column.type, JSONB):
                column.type = JSON()
    metadata.create_all(engine)

    class Adapter:
        def __init__(self, session):
            self.session = session
            self.add = session.add

        async def exec(self, stmt):
            return self.session.exec(stmt)

        async def commit(self):
            self.session.commit()

        async def flush(self):
            self.session.flush()

    @asynccontextmanager
    async def sessions():
        with Session(engine) as session:
            yield Adapter(session)

    monkeypatch.setattr(center, "get_session_context", sessions)
    first, second, org = uuid4(), uuid4(), uuid4()
    monkeypatch.setattr(center.repository, "active_user_ids", AsyncMock(return_value={first, second}))
    user = SimpleNamespace(user_id=first, permissions=["mes:quotation:list", "mes:sales_order:list"])
    other = SimpleNamespace(user_id=second, permissions=["mes:quotation:list"])
    service = center.service

    async def check():
        async with sessions() as session:
            await setup_tenant(session, None, scene_keys=set(DESKTOP_SCENES))
            await session.flush()
            for key in DESKTOP_SCENES:
                params = dict(scene_key=key, event_key=key, recipients=[first, second], org_id=org,
                              payload={"title": "审核", "content": "待处理"}, redirect_url="/test")
                assert (await center.notify(session, **params)).recipient_count == 2
                assert (await center.notify(session, **params)).skipped_reason == "duplicate_event"
            await session.commit()
        page = MineListQuery()
        data = await service.desktop(page, user)
        assert data["total"] == data["unread_count"] == 2
        assert data["items"][0]["path"] == "/test"
        identifier = UUID(data["items"][0]["id"])
        assert not await service.mark_read(identifier, other)
        assert await service.mark_read(identifier, user)
        assert (await service.desktop(MineListQuery(status_code="read"), user))["total"] == 1
        assert await service.update_desktop(user, archive=False) == 1
        assert (await service.desktop(page, user))["unread_count"] == 0
        assert await service.update_desktop(user, archive=True) == 2
        assert not await service.mark_read(identifier, user)
        assert (await service.desktop(page, user))["total"] == 0
        assert (await service.desktop(page, other))["unread_count"] == 1
        assert await service.update_desktop(other, archive=True) == 1
        assert await service.unread_count(other) == 1

    asyncio.run(check())
