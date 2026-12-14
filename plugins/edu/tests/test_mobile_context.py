"""Self/guardian context contract; no real database or tenant provisioning."""
import asyncio
from types import SimpleNamespace
from uuid import uuid4

from sqlalchemy.dialects import postgresql
from app.framework.db.registry import import_all_models
from app.modules.education.mobile_context_repository import self_context

import_all_models()


def test_user_without_person_never_queries_education_tables():
    assert asyncio.run(self_context(None, SimpleNamespace(party_id=None))) == {
        'students': [], 'teacher': None, 'homeroom_classes': []}


def test_context_uses_current_person_and_effective_guardianship_and_homeroom():
    party = uuid4()
    statements = []
    teacher = SimpleNamespace(id=uuid4(), teacher_no='T001')
    class Session:
        async def exec(self, statement):
            statements.append(statement)
            if len(statements) == 1:
                return SimpleNamespace(all=lambda: [])
            if len(statements) == 2:
                return SimpleNamespace(scalar_one_or_none=lambda: teacher)
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: []))
    result = asyncio.run(self_context(Session(), SimpleNamespace(party_id=party)))
    assert result == {'students': [], 'teacher': {'teacher_id': str(teacher.id), 'teacher_no': 'T001'}, 'homeroom_classes': []}
    compiled = [s.compile(dialect=postgresql.dialect()) for s in statements]
    student_sql = str(compiled[0])
    assert 'edu_student_guardian' in student_sql
    assert 'valid_from <=' in student_sql and 'valid_to >' in student_sql
    assert 'edu_guardian.deleted_at IS NULL' in student_sql
    assert party in compiled[0].params.values()
    assert 'edu_teacher.is_active IS true' in str(compiled[1])
    assert 'edu_class_head_teacher.valid_from <=' in str(compiled[2])
    assert all('LIMIT' in str(s) for s in compiled)
