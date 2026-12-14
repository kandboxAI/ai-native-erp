from datetime import timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.auth.dependencies import get_current_user
from app.auth.schemas import AuthenticatedUser
from app.framework.datetime_local import local_now
from app.modules.education.demo_seed_system import ROLE_SPECS
from app.modules.education.mobile_catalog import MINIAPP_MENUS
from app.modules.education.navigation_catalog import MENUS
from app.modules.patrol.api import router as patrol_router
from app.modules.patrol.models import PatrolPoint, PatrolRecord
from app.modules.patrol.service import service as logistics, student_service
from app.modules.safety_incident.api import hazard_router, router as incident_router
from app.modules.safety_incident.repository import query
from app.modules.safety_incident.schemas import HazardCreate, IncidentCreate
from app.modules.safety_incident.service import hazard_service


def actor(*permissions):
    org_id = uuid4()
    return AuthenticatedUser(
        auth_user_id=uuid4(), user_id=uuid4(), tenant_id=uuid4(), tenant_no="test",
        tenant_schema="t_test", org_id=org_id, org_ids=[org_id], permissions=list(permissions),
        permission_scopes={key: "organization" for key in permissions},
    )


def test_scope_and_permission_keep_each_business_separate():
    user = actor("patrol_point:list", "student_patrol_point:list", "safety_incident:list", "student_hazard:list")
    for handler, expected in ((logistics, "logistics"), (student_service, "student")):
        from sqlmodel import select
        for model in (PatrolPoint, PatrolRecord):
            statement = select(model).where(*handler.conditions(model, user, "patrol_point:list"))
            compiled = statement.compile(dialect=postgresql.dialect())
            assert "fac_patrol_point.patrol_area_key" in str(compiled)
            assert expected in compiled.params.values()
            assert user.org_id in compiled.params.values()
    for permission, expected in (("safety_incident:list", "incident"), ("student_hazard:list", "hazard")):
        compiled = query(user, permission).compile(dialect=postgresql.dialect())
        assert expected in compiled.params.values()
        assert user.org_id in compiled.params.values()
        assert ("edu_safe_incident.class_id IS NULL" in str(compiled)) == (expected == "hazard")


def test_separate_apis_reject_wrong_grants(monkeypatch):
    user = actor("patrol_record:create", "safety_incident:list")
    app = FastAPI()
    app.include_router(patrol_router)
    app.include_router(incident_router)
    app.include_router(hazard_router)
    app.dependency_overrides[get_current_user] = lambda: user

    async def points(current_user):
        assert current_user is user
        return {"list": []}

    async def options(method, current_user):
        assert method == "options" and current_user is user
        return {"classes": []}

    monkeypatch.setattr(logistics, "active_points", points)
    monkeypatch.setattr(student_service, "active_points", points)
    monkeypatch.setattr(hazard_service, "read", options)
    with TestClient(app) as client:
        assert client.get("/api/patrol/points/options").status_code == 200
        assert client.get("/api/student_patrol/points/options").status_code == 403
        assert client.get("/api/student_hazard/options").status_code == 403
        user.permissions = ["student_patrol_record:create", "student_hazard:list"]
        assert client.get("/api/patrol/points/options").status_code == 403
        assert client.get("/api/safety_incident/options").status_code == 403
        assert client.get("/api/student_patrol/points/options").status_code == 200
        assert client.get("/api/student_hazard/options").status_code == 200


def test_hazard_can_be_location_only_but_requires_class_for_students():
    payload = dict(happened_at=local_now() - timedelta(minutes=1), category="消防隐患",
                   title="安全出口堆放杂物", location="实训楼", description="通道受阻")
    assert HazardCreate(**payload).class_id is None
    with pytest.raises(ValidationError, match="关联学生时请选择班级"):
        HazardCreate(**payload, student_ids=[uuid4()])
    with pytest.raises(ValidationError):
        IncidentCreate(**payload)


def test_student_affairs_is_the_only_ordinary_demo_role_with_new_grants():
    keys = ("student_patrol_record:list", "student_hazard:list")
    for key in keys:
        permission = SimpleNamespace(permission_key=key, module_code="student_safety")
        assert [role.role_no for role in ROLE_SPECS if any(grant.match(permission) for grant in role.grants)] == ["student_affairs"]
    assert {"StuStudentPatrol", "StuHazardReports"} <= {menu.key for menu in MENUS if menu.is_visible}
    assert {"edu_student_patrol", "edu_student_hazard"} <= {menu.menu_key for menu in MINIAPP_MENUS}
