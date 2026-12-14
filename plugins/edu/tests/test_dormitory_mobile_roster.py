"""执行名单查询验证多班关系不会展开入住人数；不连接业务数据库。"""
import asyncio
import sqlite3
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy.dialects import sqlite
from sqlalchemy.dialects.sqlite.base import SQLiteCompiler
from sqlmodel import select

from app.framework.datetime_local import local_now
from app.modules.education import dormitory_mobile_repository as repo
from app.modules.education.dormitory_models import EduDormCheckLine


@pytest.fixture
def roster(monkeypatch):
    db = sqlite3.connect(":memory:")
    models = (repo.Room, repo.Bed, repo.Assignment, repo.EduStudent, repo.MdPerson,
              repo.EduClass, repo.EduClassMember)
    for model in models:
        columns = ', '.join(f'"{c.name}"' for c in model.__table__.columns)
        db.execute(f'CREATE TABLE "{model.__tablename__}" ({columns})')

    def insert(model, **values):
        values = {k: v.hex if hasattr(v, 'hex') else v for k, v in values.items()}
        columns = ', '.join(f'"{k}"' for k in values)
        placeholders = ', '.join('?' for _ in values)
        db.execute(f'INSERT INTO "{model.__tablename__}" ({columns}) VALUES ({placeholders})', list(values.values()))

    org, room, bed, assignment, student, person, older, newer = [uuid4() for _ in range(8)]
    insert(repo.Room, id=room, org_id=org, is_active=1, building='公寓', room_no='305')
    insert(repo.Bed, id=bed, org_id=org, room_id=room, bed_no='01')
    insert(repo.Assignment, id=assignment, org_id=org, bed_id=bed, student_id=student,
           check_in_at='2026-01-01 00:00:00')
    insert(repo.EduStudent, id=student, org_id=org, party_id=person)
    insert(repo.MdPerson, party_id=person, full_name='测试学生')
    for klass, start in ((older, '2026-01-01'), (newer, '2026-02-01')):
        insert(repo.EduClass, id=klass, org_id=org)
        insert(repo.EduClassMember, id=uuid4(), org_id=org, student_id=student,
               class_id=klass, valid_from=start)

    monkeypatch.setattr(repo, 'scoped_conditions', lambda model, user, permission: [model.org_id == org])
    monkeypatch.setattr(repo, 'teacher_classes', lambda user: select(repo.EduClass).where(repo.EduClass.id == older))

    class RosterSQLiteCompiler(SQLiteCompiler):
        def visit_custom_op_binary(self, binary, operator, **kwargs):
            if operator.opstring != "@>":
                return super().visit_custom_op_binary(binary, operator, **kwargs)
            # PostgreSQL JSONB array containment equivalent for the single date in this test.
            key = self.render_literal_value(binary.right.value[0], sqlite.TEXT())
            return f"EXISTS (SELECT 1 FROM json_each({self.process(binary.left, **kwargs)}) WHERE value = {key})"

    dialect = sqlite.dialect()
    dialect.statement_compiler = RosterSQLiteCompiler

    class Session:
        async def exec(self, statement):
            # 执行真实的 JOIN、相关子查询、过滤和排序；仅缩小返回列，不加载完整 ORM 对象。
            statement = statement.with_only_columns(repo.Room.id, repo.Bed.id, repo.Assignment.id,
                                                    repo.EduStudent.id, repo.EduClass.id)
            sql = str(statement.compile(dialect=dialect, compile_kwargs={'literal_binds': True}))
            rows = db.execute(sql).fetchall()
            return SimpleNamespace(all=lambda: rows)

    yield SimpleNamespace(session=Session(), db=db, student=student, older=older, newer=newer, room=room)
    db.close()


def query(roster, permission='dormitory:list', **filters):
    return asyncio.run(repo.roster_rows(roster.session, SimpleNamespace(), date(2026, 10, 27), permission, **filters))


def test_multiple_active_classes_return_one_occupant_with_latest_class(roster):
    rows = query(roster)
    assert len(rows) == 1
    assert rows[0][3:] == (roster.student.hex, roster.newer.hex)


def test_explicit_class_and_teacher_scope_are_applied_before_class_selection(roster):
    assert query(roster, class_id=roster.older)[0][-1] == roster.older.hex
    assert query(roster, permission=None)[0][-1] == roster.older.hex
    assert query(roster, permission=None, class_id=roster.newer) == []
    assert query(roster, class_id=uuid4()) == []


@pytest.mark.parametrize('end', ['2026-10-27', '2026-10-26'])
def test_expired_class_relationship_is_not_selected(roster, end):
    roster.db.execute('UPDATE edu_class_member SET valid_to = ? WHERE class_id = ?', (end, roster.newer.hex))
    assert query(roster)[0][-1] == roster.older.hex


def test_room_and_organization_filters_are_preserved(roster):
    assert query(roster, room_id=uuid4()) == []
    roster.db.execute('UPDATE edu_student SET org_id = ?', (uuid4().hex,))
    assert query(roster) == []


def test_weekend_roster_keeps_only_students_with_stay(roster):
    """周五至周日查寝名单只保留有留宿登记的学生。"""
    from app.modules.education.dormitory_models import EduDormStay as Stay

    columns = ', '.join(f'"{c.name}"' for c in Stay.__table__.columns)
    roster.db.execute(f'CREATE TABLE "{Stay.__tablename__}" ({columns})')
    org_id, assignment_id = roster.db.execute(
        'SELECT org_id, id FROM edu_dorm_assignment').fetchone()
    # 2026-10-30 周五：无留宿时名单为空。
    assert asyncio.run(repo.roster_rows(
        roster.session, SimpleNamespace(), date(2026, 10, 30), 'dormitory:list')) == []
    roster.db.execute(
        'INSERT INTO edu_dorm_stay (id, org_id, student_id, assignment_id, weekend_friday) VALUES (?, ?, ?, ?, ?)',
        (uuid4().hex, org_id, roster.student.hex, assignment_id, '2026-10-30'))
    rows = asyncio.run(repo.roster_rows(
        roster.session, SimpleNamespace(), date(2026, 10, 30), 'dormitory:list'))
    assert len(rows) == 1 and rows[0][3] == roster.student.hex
    assert len(asyncio.run(repo.roster_rows(
        roster.session, SimpleNamespace(), date(2026, 10, 31), 'dormitory:list'))) == 1
    roster.db.execute('UPDATE edu_dorm_stay SET cancelled_at = ?', ('2026-10-30 12:00:00',))
    assert asyncio.run(repo.roster_rows(
        roster.session, SimpleNamespace(), date(2026, 10, 30), 'dormitory:list')) == []


def test_unique_roster_can_be_submitted(monkeypatch):
    room = SimpleNamespace(id=uuid4(), org_id=uuid4())
    student = SimpleNamespace(id=uuid4(), student_no='TEST01')
    bed = SimpleNamespace(bed_no='01')
    assignment = SimpleNamespace(id=uuid4())
    klass = SimpleNamespace(class_name='测试班')
    user = SimpleNamespace(user_id=uuid4())
    body = SimpleNamespace(check_id=None, version=None, photo_id=uuid4(), remark='',
                           occupants=[SimpleNamespace(student_id=student.id, status='在寝', can_use_in_portrait=False)])
    monkeypatch.setattr(repo, 'checks', AsyncMock(return_value=({}, {})))
    monkeypatch.setattr(repo.file_service, 'bind', AsyncMock())
    from app.modules.education import student_portrait_scope_service
    monkeypatch.setattr(student_portrait_scope_service, 'invalidate_sources', AsyncMock())
    added = []

    class Session:
        async def get(self, model, key):
            return SimpleNamespace(is_active=True, deleted_at=None, display_name='查寝老师')

        async def exec(self, statement):
            return SimpleNamespace(first=lambda: None)

        def add(self, row):
            added.append(row)

        async def flush(self):
            pass

    asyncio.run(repo.save(Session(), user, body, [(room, bed, assignment, student, '测试学生', klass)], local_now()))
    lines = [row for row in added if isinstance(row, EduDormCheckLine)]
    assert len(lines) == 1 and lines[0].student_id == student.id
