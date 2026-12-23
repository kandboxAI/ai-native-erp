"""询价弹窗按权限筛选接收人；不连接业务库或 Redis。"""
import asyncio
from unittest.mock import AsyncMock

import pytest
from types import SimpleNamespace as NS
from uuid import uuid4

from app.modules.mes import quotation_alerts as alerts


def run(value):
    return asyncio.run(value)


def actor():
    return NS(user_id=uuid4(), tenant_id=uuid4(), tenant_no="default", tenant_schema="t_default",
              enabled_plugin_keys=["mes"])


def candidate(user_id, permissions):
    return NS(user_id=user_id, permissions=permissions)


def alert(**values):
    payload = dict(scene="review", quote_id=uuid4(), org_id=uuid4(), engineer_user_id=uuid4(),
                   owner_user_id=uuid4(), actor_id=uuid4())
    payload.update(values)
    return payload


def test_review_recipients_require_same_department_and_skip_engineer_without_self_approve(monkeypatch):
    engineer_id, reviewer_id, outsider_id = uuid4(), uuid4(), uuid4()
    users = [
        candidate(engineer_id, ["mes:quotation:list", "mes:quotation:approve"]),
        candidate(reviewer_id, ["mes:quotation:list", "mes:quotation:approve"]),
        candidate(outsider_id, ["mes:quotation:list", "mes:quotation:approve"]),
    ]

    async def permitted(*_args, **_kwargs):
        return users

    async def same_department(_session, subject_id, ids):
        return {item for item in ids if item in {engineer_id, reviewer_id} and subject_id == engineer_id}

    monkeypatch.setattr(alerts, "permitted_users", permitted)
    monkeypatch.setattr(alerts, "same_department_ids", same_department)
    result = run(alerts.review_recipient_ids(None, actor(), alert(engineer_user_id=engineer_id, actor_id=engineer_id)))
    assert result == {reviewer_id}


def test_final_review_recipients_exclude_engineer_and_first_reviewer(monkeypatch):
    engineer_id, reviewer_id, final_id = uuid4(), uuid4(), uuid4()

    async def permitted(*_args, **_kwargs):
        return [
            candidate(engineer_id, ["mes:quotation:list", "mes:quotation:final_approve"]),
            candidate(reviewer_id, ["mes:quotation:list", "mes:quotation:final_approve"]),
            candidate(final_id, ["mes:quotation:list", "mes:quotation:final_approve"]),
        ]

    async def first_reviewers(*_args, **_kwargs):
        return {reviewer_id}

    monkeypatch.setattr(alerts, "permitted_users", permitted)
    monkeypatch.setattr(alerts.repo, "first_reviewer_ids", first_reviewers)
    result = run(alerts.recipient_ids(None, actor(), alert(
        scene="final_review", engineer_user_id=engineer_id, actor_id=reviewer_id)))
    assert result == {final_id}


def test_engineering_recipients_skip_the_operator(monkeypatch):
    engineer_id, sales_id = uuid4(), uuid4()

    async def permitted(*_args, **_kwargs):
        return [
            candidate(engineer_id, ["mes:quotation:list", "mes:quotation:price"]),
            candidate(sales_id, ["mes:quotation:list", "mes:quotation:price"]),
        ]

    monkeypatch.setattr(alerts, "permitted_users", permitted)
    result = run(alerts.recipient_ids(None, actor(), alert(scene="engineering", actor_id=sales_id)))
    assert result == {engineer_id}


def test_sales_return_notifies_the_quote_owner(monkeypatch):
    owner_id, engineer_id = uuid4(), uuid4()

    async def assignees(_session, **kwargs):
        assert kwargs["user_id"] == owner_id
        return [(NS(id=owner_id), None)]

    async def candidate_user(_session, _actor, account):
        return candidate(account.id, ["mes:quotation:list", "mes:quotation:manage"])

    async def visible(*_args, **_kwargs):
        return True

    monkeypatch.setattr(alerts.accounts, "business_assignees", assignees)
    monkeypatch.setattr(alerts, "candidate_user", candidate_user)
    monkeypatch.setattr(alerts, "visible_to", visible)
    result = run(alerts.recipient_ids(None, actor(), alert(
        scene="sales_return", owner_user_id=owner_id, actor_id=engineer_id)))
    assert result == {owner_id}


def test_review_return_falls_back_when_first_reviewers_cannot_approve(monkeypatch):
    engineer_id, reviewer_id, final_id = uuid4(), uuid4(), uuid4()

    async def permitted(*_args, **_kwargs):
        return [candidate(reviewer_id, ["mes:quotation:list", "mes:quotation:approve"])]

    async def first_reviewers(*_args, **_kwargs):
        return {uuid4()}

    async def review_recipients(*_args, **_kwargs):
        return {reviewer_id}

    monkeypatch.setattr(alerts, "permitted_users", permitted)
    monkeypatch.setattr(alerts.repo, "first_reviewer_ids", first_reviewers)
    monkeypatch.setattr(alerts, "review_recipient_ids", review_recipients)
    result = run(alerts.recipient_ids(None, actor(), alert(
        scene="review_return", engineer_user_id=engineer_id, actor_id=final_id)))
    assert result == {reviewer_id}


def test_alert_path_opens_the_matching_work_page():
    quote_id = uuid4()
    assert alerts.alert_path(quote_id, "engineering") == f"/mes/quotations?quote_id={quote_id}&mode=engineering"
    assert alerts.alert_path(quote_id, "review") == f"/mes/quotations?quote_id={quote_id}&mode=review"
    assert alerts.alert_path(quote_id, "final_review") == f"/mes/quotations?quote_id={quote_id}&mode=final_review"
    assert alerts.alert_path(quote_id, "sales_return") == f"/mes/quotations?quote_id={quote_id}&mode=sales"
    assert alerts.alert_path(quote_id, "engineering_return") == f"/mes/quotations?quote_id={quote_id}&mode=engineering"
    assert alerts.alert_path(quote_id, "review_return") == f"/mes/quotations?quote_id={quote_id}&mode=review"
    assert alerts.alert_scene(f"{quote_id}:3:review_return") == "review_return"


def test_alert_read_failure_is_not_an_empty_inbox(monkeypatch):
    monkeypatch.setattr(alerts, "get_redis", lambda: NS(lrange=AsyncMock(side_effect=ConnectionError())))
    monkeypatch.setattr(alerts, "require_tenant_schema", lambda: "t_default")
    with pytest.raises(alerts.AppException) as error:
        run(alerts.list_alerts(actor()))
    assert error.value.status_code == 503


def test_engineering_recipient_uses_login_primary_org(monkeypatch):
    primary = uuid4()
    account = NS(id=uuid4(), auth_user_id=uuid4(), org_id=uuid4(), department_id=None,
                 org_access_mode_code="primary_only")
    grants = NS(permissions=[alerts.LIST, "mes:quotation:price"], permission_scopes={}, data_scope_code="personal")
    monkeypatch.setattr(alerts.authorization, "get_grants", AsyncMock(return_value=grants))
    monkeypatch.setattr(alerts.authorization, "extend_grants", AsyncMock(return_value=grants))
    monkeypatch.setattr(alerts.authorization, "get_user_orgs", AsyncMock(return_value=[
        NS(org_id=account.org_id, is_primary=False), NS(org_id=primary, is_primary=True)]))
    user = run(alerts.candidate_user(None, actor(), account))
    assert user.org_id == primary
    assert user.data_scope_code == grants.data_scope_code


@pytest.mark.parametrize("same_user,returned", [(False, False), (True, False), (False, True)])
def test_sales_handoff_inbox(monkeypatch, same_user, returned):
    from contextlib import asynccontextmanager
    from app.framework.db.tenant import use_tenant_schema

    reviewer = actor()
    submitter = reviewer.user_id if same_user else uuid4()
    quote = NS(id=uuid4(), org_id=uuid4(), quote_no="TEST", revision=1, version_no=4,
               engineer_user_id=uuid4(), owner_user_id=uuid4(), submitted_by=submitter,
               return_reason="补充" if returned else "")
    recipient = candidate(submitter, [alerts.LIST, "mes:quotation:manage"])

    @asynccontextmanager
    async def session():
        yield None

    redis = AsyncMock()
    accounts = AsyncMock(return_value=[(NS(id=submitter), None)])
    monkeypatch.setattr(alerts, "get_session_context", session)
    monkeypatch.setattr(alerts, "get_redis", lambda: redis)
    monkeypatch.setattr(alerts.accounts, "business_assignees", accounts)
    monkeypatch.setattr(alerts, "candidate_user", AsyncMock(return_value=recipient))
    monkeypatch.setattr(alerts.repo, "get", AsyncMock(return_value=quote))
    with use_tenant_schema(reviewer.tenant_schema):
        run(alerts.publish_quote_alert(reviewer, alerts.alert_snapshot(quote, reviewer, "sales_adjustment")))
        assert accounts.await_args.kwargs["user_id"] == submitter
        key, raw = redis.lpush.await_args.args
        assert key == alerts.alert_key(submitter)
        redis.lrange.return_value = [raw]
        item, = run(alerts.list_alerts(recipient))
        assert ("复审退回" if returned else "初审通过") in item["title"]
        assert item["path"] == f"/mes/quotations?quote_id={quote.id}&mode=sales_adjustment"
        recipient.permissions = [alerts.LIST]
        assert not run(alerts.recipient_ids(None, reviewer, alerts.alert_snapshot(quote, reviewer, "sales_adjustment")))


@pytest.mark.parametrize("can_export", [True, False])
def test_completed_quote_only_notifies_visible_submitter(monkeypatch, can_export):
    from contextlib import asynccontextmanager
    from app.framework.db.tenant import use_tenant_schema

    reviewer = actor()
    sales = candidate(uuid4(), [alerts.LIST] + (["mes:quotation:export"] if can_export else []))
    quote = NS(id=uuid4(), org_id=uuid4(), quote_no="TEST", revision=2, version_no=8,
               engineer_user_id=uuid4(), owner_user_id=uuid4(), submitted_by=sales.user_id)

    @asynccontextmanager
    async def session():
        yield None

    redis = AsyncMock()
    accounts = AsyncMock(return_value=[(NS(id=sales.user_id), None)])
    monkeypatch.setattr(alerts, "get_session_context", session)
    monkeypatch.setattr(alerts, "get_redis", lambda: redis)
    monkeypatch.setattr(alerts.accounts, "business_assignees", accounts)
    monkeypatch.setattr(alerts, "candidate_user", AsyncMock(return_value=sales))
    monkeypatch.setattr(alerts.repo, "get", AsyncMock(return_value=quote))
    with use_tenant_schema(reviewer.tenant_schema):
        snapshot = alerts.alert_snapshot(quote, reviewer, "quoted")
        run(alerts.publish_quote_alert(reviewer, snapshot))
        assert accounts.await_args.kwargs["user_id"] == sales.user_id
        key, raw = redis.lpush.await_args.args
        assert key == alerts.alert_key(sales.user_id)
        redis.lrange.return_value = [raw]
        item, = run(alerts.list_alerts(sales))
        assert item["title"] == "报价复审通过"
        assert ("可以导出报价单发送给客户" if can_export else "联系有导出权限") in item["body"]
        assert item["path"] == f"/mes/quotations?quote_id={quote.id}&mode=view"
        sales.permissions = []
        run(alerts.publish_quote_alert(reviewer, snapshot))
        redis.lpush.assert_awaited_once()
