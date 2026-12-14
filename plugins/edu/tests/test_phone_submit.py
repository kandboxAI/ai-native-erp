"""学生手机上交：独立授权、本人记录与扫码身份边界；不连接数据库。"""
import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy.dialects import postgresql

from app.auth.dependencies import get_current_user
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException, register_exception_handlers
from app.framework.datetime_local import local_now
from app.modules.education import phone_repository, phone_service as service_module
from app.modules.education.phone_api import router
from app.modules.education.phone_schemas import PhoneMineQuery, PhoneScan, PhoneWindows


def actor(permissions=("phone:submit",)):
    org = uuid4()
    return AuthenticatedUser(
        auth_user_id=uuid4(), user_id=uuid4(), party_id=uuid4(),
        tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test",
        org_id=org, org_ids=[org], permissions=list(permissions),
        permission_scopes={key: "self" for key in permissions},
        enabled_plugin_keys=["edu", "inv"],
    )


def test_student_api_permission_is_independent_from_teacher_permissions(monkeypatch):
    user = actor()
    app = FastAPI()
    app.include_router(router)
    register_exception_handlers(app)
    app.dependency_overrides[get_current_user] = lambda: user

    async def mine(params, current):
        assert current.user_id == user.user_id
        return {"items": [], "total": 0, "page": params.page, "page_size": params.page_size}

    monkeypatch.setattr(service_module.phone_service, "mine", mine)

    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            assert (await client.get("/phone/mine")).status_code == 200
            assert (await client.get("/phone/batches")).status_code == 403
            assert (await client.get("/phone/options")).status_code == 403
            assert (await client.post("/phone/scan", json={"token": f"HQPHONE:{uuid4()}:return:{'x' * 32}"})).status_code == 422
            user.permissions = []
            assert (await client.get("/phone/mine")).status_code == 403
            assert (await client.post("/phone/scan", json={"token": "invalid"})).status_code == 403

    asyncio.run(check())


def test_missing_reason_api_uses_phone_detail_permission_and_limits_reason(monkeypatch):
    user = actor(("phone:detail",))
    batch_id, student_id = uuid4(), uuid4()
    app = FastAPI()
    app.include_router(router)
    register_exception_handlers(app)
    app.dependency_overrides[get_current_user] = lambda: user
    saved = []

    async def update_reason(current_batch_id, current_student_id, reason, current_user):
        saved.append((current_batch_id, current_student_id, reason, current_user.user_id))
        return {"remark": reason}

    monkeypatch.setattr(service_module.phone_service, "update_missing_reason", update_reason)

    async def check():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            response = await client.put(
                f"/phone/batches/{batch_id}/records/{student_id}/reason",
                json={"reason": " 忘带手机 "},
            )
            assert response.status_code == 200
            assert saved == [(batch_id, student_id, "忘带手机", user.user_id)]
            assert (await client.put(
                f"/phone/batches/{batch_id}/records/{student_id}/reason",
                json={"reason": "超" * 21},
            )).status_code == 422
            user.permissions = []
            assert (await client.put(
                f"/phone/batches/{batch_id}/records/{student_id}/reason",
                json={"reason": "忘带手机"},
            )).status_code == 403

    asyncio.run(check())


def test_mine_filters_person_organization_and_deleted_student_and_excludes_batch_secrets():
    user = actor()
    statements = []
    record = SimpleNamespace(id=uuid4(), collected_at=local_now(), returned_at=None)
    batch = SimpleNamespace(id=uuid4(), batch_no="PHONE-TEST", class_name="测试班", batch_date=local_now().date(), session_code="morning")

    class Session:
        async def exec(self, statement):
            statements.append(statement)
            return SimpleNamespace(one=lambda: 1, all=lambda: [(record, batch)])

    result = asyncio.run(phone_repository.my_records(Session(), PhoneMineQuery(page=2, page_size=10), user))
    assert result["total"] == 1 and result["page"] == 2
    assert set(result["items"][0]) == {"id", "batch_id", "batch_no", "class_name", "date", "session", "collected_at", "returned_at"}
    for statement in statements:
        compiled = statement.compile(dialect=postgresql.dialect())
        sql = str(compiled)
        assert "edu_student.party_id =" in sql
        assert user.party_id in compiled.params.values()
        assert user.org_id in compiled.params.values()
        assert "edu_student.deleted_at IS NULL" in sql
        assert "edu_stu_phone_record.collected_at IS NOT NULL" in sql
        assert "edu_stu_phone_record.org_id = edu_student.org_id" in sql
        assert "edu_stu_phone_batch.org_id = edu_student.org_id" in sql
        assert "edu_student_guardian" not in sql


def test_missing_person_cannot_query_other_students():
    user = actor()
    user.party_id = None
    assert asyncio.run(phone_repository.my_records(None, PhoneMineQuery(), user))["items"] == []


def test_fixed_code_is_tenant_bound_and_passes_only_class_and_login_identity(monkeypatch):
    user = actor()
    class_id = uuid4()
    monkeypatch.setattr(service_module, "get_settings", lambda: SimpleNamespace(jwt_secret="unit-test-secret"))
    token = service_module.class_token(class_id, user.tenant_id)
    assert token == service_module.class_token(class_id, user.tenant_id)
    assert token != service_module.class_token(class_id, uuid4())

    class Session:
        committed = False

        async def commit(self):
            self.committed = True

    session = Session()

    @asynccontextmanager
    async def context():
        yield session

    async def scan_class(current_session, current_class, actor_user, now):
        assert current_session is session and current_class == class_id
        assert actor_user is user and now.tzinfo is not None
        return {"duplicated": True}

    monkeypatch.setattr(service_module, "get_session_context", context)
    monkeypatch.setattr(phone_repository, "scan_class", scan_class)
    assert asyncio.run(service_module.phone_service.scan(PhoneScan(token=token), user))["duplicated"]
    assert session.committed
    with pytest.raises(AppException):
        asyncio.run(service_module.phone_service.scan(PhoneScan(token=token[:-1] + ("0" if token[-1] != "0" else "1")), user))


def test_windows_are_half_open_and_report_next_start():
    now = local_now().replace(second=0, microsecond=0)
    windows = PhoneWindows()
    for hour, minute, key in [(7, 30, "morning"), (13, 59, "noon"), (18, 30, "evening")]:
        assert phone_repository.active_window(windows, now.replace(hour=hour, minute=minute))[0] == key
    with pytest.raises(AppException, match="今天 13:30"):
        phone_repository.active_window(windows, now.replace(hour=8, minute=0))
    with pytest.raises(AppException, match="明天 07:30"):
        phone_repository.active_window(windows, now.replace(hour=19, minute=0))
    with pytest.raises(ValueError, match="相隔至少 30 分钟"):
        PhoneWindows(morning="07:30", noon="07:59", evening="18:30")


def test_phone_batch_expected_roster_only_counts_active_enrolled_students():
    from datetime import date

    klass = SimpleNamespace(id=uuid4(), org_id=uuid4())
    statement = phone_repository.class_roster(klass, date(2026, 12, 1))
    compiled = statement.compile(dialect=postgresql.dialect())

    assert "edu_student.is_active IS true" in str(compiled)
    assert "edu_student.status_code =" in str(compiled)
    assert "enrolled" in compiled.params.values()


def test_update_missing_reason_saves_only_for_uncollected_students(monkeypatch):
    user = actor(("phone:detail",))
    batch_id, student_id = uuid4(), uuid4()
    record = SimpleNamespace(
        batch_id=batch_id, student_id=student_id, student_name="测试学生", student_no="S01",
        collected_at=None, returned_at=None, collect_source=None, return_source=None,
        collected_by=None, returned_by=None, remark=None, updated_at=None, updated_by=None,
    )
    requirements = []

    async def require_batch(session, current_batch_id, current_user, permission, lock=False):
        requirements.append((current_batch_id, current_user, permission, lock))
        return SimpleNamespace(id=batch_id)

    monkeypatch.setattr(phone_repository, "require_batch", require_batch)

    class Session:
        added = []

        async def exec(self, statement):
            return SimpleNamespace(first=lambda: record)

        def add(self, item):
            self.added.append(item)

        async def flush(self):
            pass

    session = Session()
    result = asyncio.run(phone_repository.update_missing_reason(
        session, batch_id, student_id, "忘带手机", user,
    ))
    assert result["remark"] == "忘带手机"
    assert record.updated_by == user.user_id
    assert session.added == [record]
    assert requirements == [(batch_id, user, "phone:detail", True)]

    record.collected_at = local_now()
    with pytest.raises(AppException, match="已上交"):
        asyncio.run(phone_repository.update_missing_reason(
            session, batch_id, student_id, "修改原因", user,
        ))


def test_empty_daily_batch_includes_active_enrollment_count(monkeypatch):
    from types import SimpleNamespace

    klass = SimpleNamespace(id=uuid4(), org_id=uuid4(), class_name="测试班")

    async def get_windows(*args):
        return PhoneWindows()

    async def school_id(*args):
        return klass.org_id

    async def teacher_name(*args):
        return "测试班主任"

    monkeypatch.setattr(phone_repository, "get_windows", get_windows)
    monkeypatch.setattr(phone_repository, "school_id", school_id)
    monkeypatch.setattr(phone_repository, "teacher_name", teacher_name)

    class Session:
        calls = 0

        async def exec(self, statement):
            self.calls += 1
            if self.calls == 1:
                return SimpleNamespace(all=lambda: [])
            return SimpleNamespace(one=lambda: 23)

    now = local_now().replace(hour=12, minute=0, second=0, microsecond=0)
    params = SimpleNamespace(session=None, status=None, page=1, page_size=20, date=now.date())
    result = asyncio.run(phone_repository.daily_batches(
        Session(), phone_repository.select(phone_repository.EduPhoneBatch), params, klass, now,
    ))

    assert len(result["items"]) == 3
    assert all(item["is_empty"] for item in result["items"])
    assert all(item["expected_count"] == 23 for item in result["items"])
    assert all(item["pending_count"] == 23 for item in result["items"])
    assert all(item["collected_count"] == 0 for item in result["items"])


def test_scan_reuses_same_window_and_accepts_next_window_without_return(monkeypatch):
    user = actor()
    klass = SimpleNamespace(id=uuid4(), org_id=user.org_id, class_name="测试班")
    student = SimpleNamespace(id=uuid4(), student_no="S01")
    person = SimpleNamespace(full_name="测试学生")
    now = local_now().replace(hour=7, minute=35, second=0, microsecond=0)
    from app.modules.education.phone_models import EduPhoneBatch, EduPhoneRecord

    class Session:
        def __init__(self, answers):
            self.answers = iter(answers)
            self.saved = []

        async def exec(self, statement):
            value = next(self.answers)
            return SimpleNamespace(first=lambda: value, all=lambda: value)

        def add(self, row):
            self.saved.append(row)

        async def flush(self):
            pass

    async def windows(*args):
        return PhoneWindows()

    async def school(*args):
        return user.org_id

    async def teacher(*args):
        return "测试教师"

    monkeypatch.setattr(phone_repository, "get_windows", windows)
    monkeypatch.setattr(phone_repository, "school_id", school)
    monkeypatch.setattr(phone_repository, "teacher_name", teacher)
    first = Session([klass, (student, person), None, [], None])
    assert not asyncio.run(phone_repository.scan_class(first, klass.id, user, now))["duplicated"]
    batch = next(row for row in first.saved if isinstance(row, EduPhoneBatch))
    record = next(row for row in first.saved if isinstance(row, EduPhoneRecord))
    assert batch.session_code == "morning" and record.returned_at is None

    repeated = Session([klass, (student, person), batch, record])
    assert asyncio.run(phone_repository.scan_class(repeated, klass.id, user, now))["duplicated"]
    assert repeated.saved == []

    noon = Session([klass, (student, person), None, [], None])
    assert not asyncio.run(phone_repository.scan_class(noon, klass.id, user, now.replace(hour=13)))["duplicated"]
    assert next(row for row in noon.saved if isinstance(row, EduPhoneBatch)).session_code == "noon"


def test_student_menu_and_default_grants_do_not_require_teacher_query_access():
    from app.modules.education.mobile_catalog import MINIAPP_MENUS
    from app.modules.education.tenant_setup_mobile import DEFAULTS
    from app.modules.education.demo_seed_system import ROLE_SPECS
    menu = next(item for item in MINIAPP_MENUS if item.menu_key == "edu_phone_submit")
    assert menu.path == "/pages/phone-submit/index" and menu.permission_key == "phone:submit"
    assert DEFAULTS["phone:submit"] == {"student"}
    student = next(role for role in ROLE_SPECS if role.role_no == "student")
    permission = lambda key: SimpleNamespace(permission_key=key, module_code="student_affairs")
    assert any(grant.match(permission("phone:submit")) for grant in student.grants)
    assert not any(grant.match(permission("phone:list")) or grant.match(permission("phone:detail")) for grant in student.grants)

    homeroom = next(role for role in ROLE_SPECS if role.role_no == "homeroom_teacher")
    assert any(grant.match(permission("phone:detail")) for grant in homeroom.grants)
    assert not any(grant.match(permission("phone:detail")) for grant in student.grants)
