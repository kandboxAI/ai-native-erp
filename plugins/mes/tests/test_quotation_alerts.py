"""询价弹窗按权限筛选接收人；不连接业务库或 Redis。"""
import asyncio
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
