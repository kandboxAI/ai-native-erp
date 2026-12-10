"""批量入学：班级匹配、按班派床与编排校验（内存 SQLite，不连业务库）。"""
from __future__ import annotations

import asyncio
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.schema import CreateTable
from sqlmodel import Session, select

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.db.registry import import_all_models
from app.modules.education.dormitory_models import EduDormAssignment, EduDormBed, EduDormRoom, EduDormRoomClass
from app.modules.education.dormitory_repository import allocate_bed_for_class
from app.modules.education.enrollment_support import enrollment_class_options
from app.modules.education.models import EduClass, EduClassMajor, EduClassMember, EduMajor, EduRegistration, EduStudent
from app.modules.masterdata.models import MdPerson, MdParty, MdPersonContact
from app.modules.organization.models import SysOrg


@compiles(JSONB, "sqlite")
def _sqlite_json(column, compiler, **kw):
    return "JSON"


class AsyncAdapter:
    def __init__(self, session):
        self.sync = session

    def add(self, row):
        self.sync.add(row)

    def get_bind(self):
        return self.sync.get_bind()

    def add_all(self, rows):
        self.sync.add_all(rows)

    async def exec(self, statement):
        return self.sync.exec(statement)

    async def execute(self, statement):
        return self.sync.execute(statement)

    async def get(self, model, key):
        return self.sync.get(model, key)

    async def flush(self):
        self.sync.flush()

    async def commit(self):
        self.sync.commit()

    async def delete(self, row):
        self.sync.delete(row)


@pytest.fixture
def db():
    from app.modules.admission.models import AdmApplication, AdmOffer

    import_all_models()
    engine = create_engine("sqlite://")
    tables = [
        SysOrg.__table__,
        MdParty.__table__,
        MdPerson.__table__,
        MdPersonContact.__table__,
        EduMajor.__table__,
        EduClass.__table__,
        EduClassMajor.__table__,
        EduClassMember.__table__,
        EduStudent.__table__,
        EduRegistration.__table__,
        AdmApplication.__table__,
        AdmOffer.__table__,
        EduDormRoom.__table__,
        EduDormBed.__table__,
        EduDormRoomClass.__table__,
        EduDormAssignment.__table__,
    ]
    with engine.begin() as connection:
        for table in tables:
            ddl = str(CreateTable(table).compile(dialect=engine.dialect)).replace("'{}'::jsonb", "'{}'")
            connection.exec_driver_sql(ddl)
    with Session(engine) as session:
        org = SysOrg(org_no="school", org_name="测试学校", org_type_code="school", is_active=True)
        session.add(org)
        session.commit()
        yield AsyncAdapter(session), org
    engine.dispose()


def _major(session, org_id, name="机电"):
    major = EduMajor(org_id=org_id, major_no=f"M{uuid4().hex[:6]}", major_name=name, is_active=True)
    session.add(major)
    session.sync.flush()
    return major


def _class(session, org_id, cohort, name="一班"):
    klass = EduClass(
        org_id=org_id,
        class_no=f"C{uuid4().hex[:6]}",
        class_name=name,
        cohort=cohort,
        class_type_code="admin",
        is_active=True,
    )
    session.add(klass)
    session.sync.flush()
    return klass


def test_enrollment_class_options_include_multiple_classes_and_live_headcount(db):
    session, org = db
    major = _major(session, org.id)

    async def run():
        with pytest.raises(AppException) as empty:
            await enrollment_class_options(
                session, org_id=org.id, major_id=major.id, cohort=2026
            )
        assert "未找到" in empty.value.message

        a = _class(session, org.id, 2026, "机电一班")
        b = _class(session, org.id, 2026, "机电二班")
        session.add(EduClassMajor(org_id=org.id, class_id=a.id, major_id=major.id, is_primary=True))
        session.add(EduClassMajor(org_id=org.id, class_id=b.id, major_id=major.id, is_primary=True))
        student = EduStudent(org_id=org.id, party_id=uuid4(), student_no="20260001", status_code="enrolled")
        session.add(student)
        session.add(EduClassMember(
            org_id=org.id, class_id=a.id, student_id=student.id,
            member_role_code="student", valid_from=date.today(),
        ))
        await session.flush()
        options = await enrollment_class_options(
            session, org_id=org.id, major_id=major.id, cohort=2026
        )
        assert {klass.id: count for klass, count in options} == {a.id: 1, b.id: 0}

    asyncio.run(run())


def test_boarding_uses_next_class_when_smaller_class_has_no_bed(monkeypatch):
    from collections import Counter
    from app.modules.admission import enrollment_repository as repo

    first, second = SimpleNamespace(id=uuid4()), SimpleNamespace(id=uuid4())
    bed, room = SimpleNamespace(id=uuid4()), SimpleNamespace(id=uuid4())
    allocate = AsyncMock(side_effect=[AppException("没有空床", 409), (bed, room)])
    monkeypatch.setattr(repo, "enrollment_bed", allocate)
    result = asyncio.run(repo._choose_class(
        None, [(first, 12), (second, 13)], Counter(), set(),
        SimpleNamespace(org_id=uuid4(), residence_type_code="boarding"),
        SimpleNamespace(gender_code="female"), lock=False,
    ))
    assert result == (second, bed, room)
    assert [call.kwargs["class_id"] for call in allocate.await_args_list] == [first.id, second.id]


def test_allocate_bed_uses_class_bound_room_and_gender(db):
    session, org = db

    async def run():
        klass = _class(session, org.id, 2026)
        room = EduDormRoom(
            org_id=org.id, building="A", floor="3", room_no="301", gender="男", is_active=True
        )
        other = EduDormRoom(
            org_id=org.id, building="A", floor="3", room_no="302", gender="女", is_active=True
        )
        session.add_all([room, other])
        await session.flush()
        male_bed = EduDormBed(org_id=org.id, room_id=room.id, bed_no="01", is_active=True)
        female_bed = EduDormBed(org_id=org.id, room_id=other.id, bed_no="01", is_active=True)
        session.add_all([male_bed, female_bed])
        session.add(EduDormRoomClass(org_id=org.id, room_id=room.id, class_id=klass.id))
        await session.flush()

        with pytest.raises(AppException) as no_gender:
            await allocate_bed_for_class(session, class_id=klass.id, gender_code=None, org_id=org.id)
        assert "性别" in no_gender.value.message

        with pytest.raises(AppException) as wrong:
            await allocate_bed_for_class(session, class_id=klass.id, gender_code="female", org_id=org.id)
        assert "空床" in wrong.value.message

        bed_id = await allocate_bed_for_class(
            session, class_id=klass.id, gender_code="male", org_id=org.id
        )
        assert bed_id == male_bed.id

    asyncio.run(run())


def test_allocate_bed_allows_school_room_for_campus_class(db):
    """宿舍挂学校、班级在校区时，同校系仍应分到空床。"""
    session, school = db

    async def run():
        campus = SysOrg(
            org_no="east",
            org_name="东校区",
            org_type_code="campus",
            parent_id=school.id,
            is_active=True,
        )
        session.add(campus)
        await session.flush()
        klass = _class(session, campus.id, 2026)
        room = EduDormRoom(
            org_id=school.id, building="男生公寓", floor="5", room_no="102", gender="男", is_active=True
        )
        session.add(room)
        await session.flush()
        bed = EduDormBed(org_id=school.id, room_id=room.id, bed_no="01", is_active=True)
        session.add(bed)
        session.add(EduDormRoomClass(org_id=school.id, room_id=room.id, class_id=klass.id))
        await session.flush()

        bed_id = await allocate_bed_for_class(
            session, class_id=klass.id, gender_code="male", org_id=campus.id
        )
        assert bed_id == bed.id

    asyncio.run(run())


def test_confirm_creates_class_membership_with_admission_permission(db, monkeypatch):
    from app.framework.db.models import utc_now
    from app.modules.admission import enrollment_repository as repo
    from app.modules.admission.enrollment_schemas import BatchEnrollmentBody, BatchEnrollmentConfirm
    from app.modules.admission.models import AdmApplication
    from app.modules.education import enrollment_support

    session, org = db
    user = AuthenticatedUser(
        auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="unit", tenant_schema="t_unit",
        user_id=uuid4(), org_id=org.id, org_ids=[org.id], permissions=[repo.PERMISSION],
        permission_scopes={repo.PERMISSION: "organization"},
    )
    major = _major(session, org.id)
    klass = _class(session, org.id, 2026)
    other_class = _class(session, org.id, 2026)
    other_party = MdParty(party_type_code="person", display_name="另一名学生")
    party = MdParty(party_type_code="person", display_name="测试学生")
    session.add_all([
        EduClassMajor(org_id=org.id, class_id=klass.id, major_id=major.id),
        EduClassMajor(org_id=org.id, class_id=other_class.id, major_id=major.id),
        other_party, MdPerson(party_id=other_party.id, full_name="另一名学生"),
        party, MdPerson(party_id=party.id, full_name="测试学生"),
    ])
    application = AdmApplication(
        org_id=org.id, application_no="TEST-01", campaign_id=uuid4(),
        party_id=party.id, cohort=2026, major_id=major.id, applied_at=utc_now(),
        status_code="submitted", is_payment_confirmed=True, residence_type_code="day",
    )
    session.add(application)
    second = AdmApplication(
        org_id=org.id, application_no="TEST-02", campaign_id=application.campaign_id,
        party_id=other_party.id, cohort=2026, major_id=major.id, applied_at=utc_now(),
        status_code="submitted", is_payment_confirmed=True, residence_type_code="day",
    )
    session.add(second)
    session.sync.flush()
    provision = AsyncMock()
    monkeypatch.setattr(enrollment_support, "provision_student_account", provision)
    from app.modules.admission import ledger_payment_service
    monkeypatch.setattr(ledger_payment_service, "attach_enrollment", AsyncMock())
    async def paid_ledgers(session, applications, **kwargs):
        return {row.id: {"confirmed": True, "problem": None} for row in applications}
    monkeypatch.setattr(repo, "payment_statuses", paid_ledgers)

    async def run():
        body = BatchEnrollmentBody(application_ids=[application.id, second.id], enrollment_date=date.today())
        preview = await repo.preview_enrollment(session, body, user)
        assert preview["preview_key"]
        assert (await session.exec(select(EduClassMember))).first() is None
        result = await repo.batch_enroll(
            session, BatchEnrollmentConfirm(**body.model_dump(), preview_key=preview["preview_key"]), user,
        )
        memberships = (await session.exec(select(EduClassMember))).all()
        assert {str(row.student_id) for row in memberships} == {item["student_id"] for item in result["items"]}
        assert {row.class_id for row in memberships} == {klass.id, other_class.id}
        assert all(row.created_by == user.user_id for row in memberships)
        assert provision.await_count == 2

    asyncio.run(run())


def test_batch_enroll_rejects_unpaid_and_already_enrolled(monkeypatch):
    from app.modules.admission import enrollment_repository as repo
    from app.modules.admission.enrollment_schemas import BatchEnrollmentBody, BatchEnrollmentConfirm
    from app.modules.admission.models import AdmApplication, AdmOffer

    user = AuthenticatedUser(
        auth_user_id=uuid4(),
        tenant_id=uuid4(),
        tenant_no="unit",
        tenant_schema="t_unit",
        user_id=uuid4(),
        org_id=uuid4(),
        org_ids=[],
        data_scope_code="all",
        permissions=["admission_enrollment:create"],
    )
    user.permission_scopes = {"admission_enrollment:create": "all"}
    org_id = user.org_id
    party_id = uuid4()
    app_id = uuid4()
    application = SimpleNamespace(
        id=app_id,
        org_id=org_id,
        party_id=party_id,
        term_id=None,
        status_code="submitted",
        is_payment_confirmed=False,
        guardian_name=None,
        guardian_mobile=None,
        cohort=2026,
        major_id=uuid4(),
        teacher_id=None,
        lead_id=None,
        residence_type_code="day",
        updated_by=None,
        updated_at=None,
    )
    offer_row = None

    class FakeResult:
        def __init__(self, value):
            self._value = value

        def first(self):
            return self._value

        def all(self):
            return [] if self._value is None else [self._value]

    class FakeSession:
        async def exec(self, statement):
            entity = getattr(getattr(statement, "column_descriptions", [{}])[0], "get", lambda *_: None)("entity")
            # SQLModel select 的实体在 column_descriptions
            try:
                entity = statement.column_descriptions[0]["entity"]
            except Exception:
                entity = None
            if entity is AdmApplication or (entity is None and "edu_adm_application" in str(statement).lower()):
                return FakeResult(application)
            if entity is AdmOffer or (entity is None and "edu_adm_offer" in str(statement).lower()):
                return FakeResult(offer_row)
            return FakeResult(None)

        async def get(self, model, key):
            if model is MdPerson:
                return SimpleNamespace(full_name="张三", gender_code="male", deleted_at=None)
            return None

        async def flush(self):
            return None

        def add(self, row):
            return None

    session = FakeSession()
    monkeypatch.setattr(repo, "scoped_conditions", lambda *a, **k: [])
    monkeypatch.setattr(repo, "lock_relationships", AsyncMock())

    body = BatchEnrollmentBody(application_ids=[app_id], enrollment_date=date(2026, 9, 1))
    confirm = BatchEnrollmentConfirm(**body.model_dump(), preview_key="0" * 64)

    async def payment_statuses(session, applications, **kwargs):
        return {row.id: {"confirmed": row.is_payment_confirmed, "problem": "尚未缴费"} for row in applications}
    monkeypatch.setattr(repo, "payment_statuses", payment_statuses)

    async def unpaid():
        preview = await repo.preview_enrollment(session, body, user)
        assert preview["preview_key"] is None and "缴费" in preview["items"][0]["problem"]
        with pytest.raises(AppException) as exc:
            await repo.batch_enroll(session, confirm, user)
        assert "缴费" in exc.value.message

    asyncio.run(unpaid())

    application.is_payment_confirmed = True
    nonlocal_box = {"offer": SimpleNamespace(application_id=app_id, student_id=uuid4())}

    async def enrolled():
        nonlocal offer_row
        offer_row = nonlocal_box["offer"]
        with pytest.raises(AppException) as exc:
            await repo.batch_enroll(session, confirm, user)
        assert "已办理报到" in exc.value.message

    asyncio.run(enrolled())

    async def changed_class():
        nonlocal offer_row
        offer_row = None
        klass = SimpleNamespace(id=uuid4(), class_name="一班")

        async def resolve(*args, **kwargs):
            return [(klass, 0)]

        monkeypatch.setattr(repo, "enrollment_class_options", resolve)
        preview = await repo.preview_enrollment(session, body, user)
        assert preview["items"][0]["class_name"] == "一班"
        assert preview["preview_key"]
        klass.id = uuid4()
        with pytest.raises(AppException, match="已变化，请重新预览"):
            await repo.batch_enroll(session, BatchEnrollmentConfirm(
                **body.model_dump(), preview_key=preview["preview_key"]
            ), user)

    asyncio.run(changed_class())
