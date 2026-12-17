"""同名账号分属不同部门，旧候选快照不能绕过部门限制。"""
import asyncio
from uuid import uuid4

import pytest
from sqlalchemy import Column, MetaData, Table, Uuid, create_engine

from app.modules.mes import process_change_service, report_service
from app.modules.workflow.models import WfInstance, WfTask, WfTaskCandidate
from app.modules.workflow.runtime.repository import runtime_repository
from approval_fixture import approval_department


@pytest.mark.parametrize("code", [process_change_service.BUSINESS_TYPE, report_service.BUSINESS_TYPE, "unrestricted"])
def test_pending_candidates_track_current_department(code):
    engine = create_engine("sqlite://")
    meta = MetaData()
    accounts = Table("sys_user", meta, Column("id", Uuid, primary_key=True))
    approval_department(meta)
    departments = meta.tables["sys_department"]
    for model in (WfTask, WfTaskCandidate, WfInstance):
        Table(model.__tablename__, meta, *(Column(c.name, c.type) for c in model.__table__.columns
            if c.name in {"id", "started_by", "business_type_code", "instance_id", "task_id", "user_id", "created_at", "status_code"}))
    meta.create_all(engine)
    first, second, starter, reviewer, instance, task = [uuid4() for _ in range(6)]
    with engine.begin() as conn:
        class Adapter:
            async def exec(self, stmt):
                return conn.execute(stmt)

        def candidates():
            return asyncio.run(runtime_repository.candidates(Adapter(), task))

        conn.execute(departments.insert(), [{"id": first}, {"id": second}])
        conn.execute(accounts.insert(), [{"id": uid, "department_id": first} for uid in (starter, reviewer)])
        conn.execute(meta.tables[WfInstance.__tablename__].insert().values(id=instance, started_by=starter, business_type_code=code))
        conn.execute(meta.tables[WfTask.__tablename__].insert().values(id=task, instance_id=instance, status_code="pending"))
        conn.execute(meta.tables[WfTaskCandidate.__tablename__].insert().values(task_id=task, user_id=reviewer))
        assert candidates() == [reviewer]
        for department in (second, None):
            conn.execute(accounts.update().where(accounts.c.id == reviewer).values(department_id=department))
            assert candidates() == ([reviewer] if code == "unrestricted" else [])
    engine.dispose()
