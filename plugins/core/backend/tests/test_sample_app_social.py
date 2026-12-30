"""社保与公积金独立基数及有效期。"""
from contextlib import asynccontextmanager
from datetime import date
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from uuid import uuid4
import pytest
from app.modules.user_profile.models import SysUser
from sqlalchemy.schema import CreateTable
from sqlalchemy.dialects import postgresql
from app.core.exceptions import AppException
from app.modules.mini import social_service as s, social_repository as r, repository as common, service
from app.modules.mini.social_models import SocialBasis, PayrollAllocation

D=Decimal

def run(coro):
    try: coro.send(None)
    except StopIteration as done: return done.value
    finally: coro.close()
    raise AssertionError("不得执行真实I/O")

@pytest.fixture
def env(monkeypatch):
    org, employee = uuid4(), uuid4()
    session=NS(commit=AsyncMock())
    @asynccontextmanager
    async def context(): yield session
    monkeypatch.setattr(s,"get_session_context",context)
    monkeypatch.setattr(service,"get_session_context",context)
    monkeypatch.setattr(r,"lock_org",AsyncMock())
    monkeypatch.setattr(r,"bases",AsyncMock(return_value=[]))
    async def add(_session,row): return row
    monkeypatch.setattr(r,"add",AsyncMock(side_effect=add))
    return NS(org=org,employee=employee,session=session)

def test_separate_social_and_housing_bases_do_not_depend_on_salary():
    plan={f"{k}_rate":D("10") for k in s.KINDS}
    result=s.estimate(D("5000"),D("3000"),plan)
    assert result["pension_employee_amount"]==500
    assert result["housing_employee_amount"]==300

@pytest.mark.parametrize("value",["-1","NaN","Infinity","0.001", "10000000000000000"])
def test_invalid_amount(value):
    with pytest.raises(AppException): s.amount(value)

def test_basis_changes_close_previous_period(env,monkeypatch):
    old=SocialBasis(org_id=env.org,employee_id=env.employee,social_plan_id=uuid4(),social_base=D("5000"),housing_base=D("3000"),valid_from=date(2026,1,1))
    r.bases.return_value=[old]
    monkeypatch.setattr(common,"get_employee",AsyncMock(return_value=NS(personnel_type_code="internal")))
    monkeypatch.setattr(common,"get_social_plan",AsyncMock(return_value=NS()))
    run(s.save_social_basis(env.org,None,dict(employee_id=env.employee,social_plan_id=old.social_plan_id,social_base=5500,housing_base=3200,valid_from="2027-01")))
    assert old.valid_to==date(2027,1,1) and old.social_base==5000
    assert any(isinstance(c.args[1],SocialBasis) and c.args[1].social_base==5500 for c in r.add.await_args_list)

def test_models_have_comments_tenant_local_fks_and_decimal_amounts():
    for model in [SocialBasis,PayrollAllocation]:
        table=model.__table__
        assert table.schema is None and table.comment
        for column in table.c:
            assert column.comment, column.name
            if column.name.endswith("_amount") or "base" in column.name:
                assert str(column.type)=="NUMERIC(18, 2)"
        for fk in table.foreign_key_constraints:
            assert fk.ondelete in {"RESTRICT","SET NULL"}
            assert fk.name.startswith("fk_")
        assert "CREATE TABLE" in str(CreateTable(table).compile(dialect=postgresql.dialect()))


def test_salary_raise_preserves_independent_basis(env,monkeypatch):
    from app.modules.mini.models import SampleSalary
    old=SampleSalary(org_id=env.org,employee_id=env.employee,social_plan_id=uuid4(),social_base=D("5000"),base_amount=D("10000"),performance_amount=D("0"),valid_from=date(2026,1,1))
    monkeypatch.setattr(common,"get_employee",AsyncMock(return_value=NS(id=env.employee,personnel_type_code="internal")))
    monkeypatch.setattr(common,"latest_salary",AsyncMock(return_value=old))
    monkeypatch.setattr(common,"save_salary",AsyncMock(return_value=old))
    run(service.add_salary(env.org,None,dict(employee_id=env.employee,base_amount=15000,performance_amount=0,social_base=15000,valid_from="2026-11-01")))
    stored=common.save_salary.await_args.args[2]
    assert stored["base_amount"]==15000 and stored["social_base"]==5000
    r.add.assert_not_called()
