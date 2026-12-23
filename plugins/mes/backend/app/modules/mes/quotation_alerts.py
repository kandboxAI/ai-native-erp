"""询价流转后的浏览器弹窗提醒；按权限自动通知，不写入站内通知。"""
import json
import logging
from urllib.parse import urlencode

from app.auth.data_scope import ORG_ACCESS_ALL, normalize_org_access_mode
from app.auth.repository import repository as authorization
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.db.tenant import get_tenant_schema, require_tenant_schema
from app.framework.deployment import blocked_plugin_module_codes
from app.integrations.redis_client import get_redis
from app.modules.user_profile.public import same_department_ids
from app.modules.user_profile.repository import repository as accounts
from .quotation_repository import repository as repo

logger = logging.getLogger(__name__)
ALERT_TTL_SECONDS = 7 * 24 * 3600
ALERT_LIMIT = 50
LIST = "mes:quotation:list"
SCENES = {
    "quoted": ("报价复审通过", "已全部通过复审，可以导出报价单发送给客户了"),
    "engineering": ("待工程报价", "已提交，待工程报价"),
    "review": ("待报价初审", "已提交初审"),
    "final_review": ("待报价复审", "已提交复审"),
    "sales_adjustment": ("报价初审通过，待业务补充", "初审已通过，请补充报价并提交复审"),
    "sales_return": ("询价已退回", "已退回业务补充"),
    "engineering_return": ("报价已退回", "已退回工程修改"),
    "review_return": ("复审已退回", "已退回初审"),
}
SCENE_MODES = {
    "quoted": "view",
    "engineering": "engineering",
    "review": "review",
    "final_review": "final_review",
    "sales_adjustment": "sales_adjustment",
    "sales_return": "sales",
    "engineering_return": "engineering",
    "review_return": "review",
}


def alert_key(user_id):
    return f"mes:quotation:alert:{require_tenant_schema()}:{user_id}"


def alert_scene(identifier, scene=""):
    if scene in SCENE_MODES:
        return scene
    suffix = str(identifier or "").rsplit(":", 1)[-1]
    return suffix if suffix in SCENE_MODES else ""


def alert_path(quote_id, scene):
    mode = SCENE_MODES.get(scene, "view")
    return "/mes/quotations?" + urlencode({"quote_id": str(quote_id), "mode": mode})


def alert_snapshot(quote, user, scene):
    owner_id = quote.submitted_by if scene == "sales_adjustment" else quote.owner_user_id or quote.created_by
    if scene == "quoted":
        owner_id = quote.submitted_by or owner_id
    return dict(
        returned_to_sales=scene == "sales_adjustment" and bool(getattr(quote, "return_reason", "")),
        scene=scene, quote_id=quote.id, quote_no=quote.quote_no, revision=quote.revision,
        version_no=quote.version_no, org_id=quote.org_id, submitted_by=getattr(quote, "submitted_by", None), engineer_user_id=quote.engineer_user_id,
        owner_user_id=owner_id, actor_id=user.user_id,
    )


async def candidate_user(session, actor, account):
    grants = await authorization.get_grants(session, account.id, blocked_plugin_module_codes(actor.enabled_plugin_keys))
    grants = await authorization.extend_grants(session, account, grants, actor.enabled_plugin_keys)
    memberships = await authorization.get_user_orgs(session, account.id)
    # 与登录时的主组织及数据范围保持一致。
    mode = normalize_org_access_mode(account.org_access_mode_code)
    primary = next((row for row in memberships if row.is_primary), memberships[0] if memberships else None)
    org_ids = [] if mode == ORG_ACCESS_ALL else [row.org_id for row in memberships]
    return AuthenticatedUser(
        auth_user_id=account.auth_user_id, tenant_id=actor.tenant_id, tenant_no=actor.tenant_no,
        tenant_schema=actor.tenant_schema, user_id=account.id, org_id=primary.org_id if primary else account.org_id, org_ids=org_ids,
        org_access_mode_code=mode, data_scope_code=grants.data_scope_code, department_id=account.department_id,
        permissions=grants.permissions, permission_scopes=grants.permission_scopes,
        enabled_plugin_keys=list(actor.enabled_plugin_keys),
    )


async def visible_to(session, quote_id, candidate, permission):
    if LIST not in candidate.permissions or permission not in candidate.permissions:
        return False
    try:
        await repo.get(session, quote_id, candidate, permission)
        return True
    except AppException:
        return False


async def permitted_users(session, actor, quote_id, permission):
    users = []
    rows = await accounts.business_assignees(session, tenant_id=actor.tenant_id, limit=500)
    for account, _department in rows:
        candidate = await candidate_user(session, actor, account)
        if await visible_to(session, quote_id, candidate, permission):
            users.append(candidate)
    return users


async def review_recipient_ids(session, actor, alert):
    recipients = []
    engineer_id = alert["engineer_user_id"]
    for candidate in await permitted_users(session, actor, alert["quote_id"], "mes:quotation:approve"):
        if engineer_id and candidate.user_id not in await same_department_ids(session, engineer_id, [candidate.user_id]):
            continue
        if candidate.user_id == engineer_id:
            if "mes:quotation:approve_self" not in candidate.permissions:
                continue
            if not await visible_to(session, alert["quote_id"], candidate, "mes:quotation:approve_self"):
                continue
        recipients.append(candidate.user_id)
    return set(recipients)


async def sales_recipient(session, actor, alert, permission):
    owner_id = alert["owner_user_id"]
    if not owner_id:
        return None
    rows = await accounts.business_assignees(session, tenant_id=actor.tenant_id, user_id=owner_id, limit=1)
    if not rows:
        return None
    candidate = await candidate_user(session, actor, rows[0][0])
    if await visible_to(session, alert["quote_id"], candidate, permission):
        return candidate
    return None


async def recipient_ids(session, actor, alert):
    scene = alert["scene"]
    actor_id = alert["actor_id"]
    if scene in {"engineering", "engineering_return"}:
        users = {row.user_id for row in await permitted_users(session, actor, alert["quote_id"], "mes:quotation:price")}
    elif scene == "review":
        users = await review_recipient_ids(session, actor, alert)
    elif scene == "final_review":
        reviewers = await repo.first_reviewer_ids(session, NSQuote(alert))
        users = set()
        for candidate in await permitted_users(session, actor, alert["quote_id"], "mes:quotation:final_approve"):
            if candidate.user_id in (alert["engineer_user_id"], alert.get("submitted_by")) or candidate.user_id in reviewers:
                continue
            users.add(candidate.user_id)
    elif scene in {"sales_return", "sales_adjustment"}:
        recipient = await sales_recipient(session, actor, alert, "mes:quotation:manage")
        users = {recipient.user_id} if recipient else set()
    elif scene == "review_return":
        reviewers = await repo.first_reviewer_ids(session, NSQuote(alert))
        users = set()
        for candidate in await permitted_users(session, actor, alert["quote_id"], "mes:quotation:approve"):
            if candidate.user_id in reviewers:
                users.add(candidate.user_id)
        if not users:
            users = await review_recipient_ids(session, actor, alert)
    else:
        users = set()
    # 初审通过后只有原业务提交人能补充，即使兼任初审也要收到下一步提醒。
    if scene != "sales_adjustment":
        users.discard(actor_id)
    return users


class NSQuote:
    def __init__(self, alert):
        self.id = alert["quote_id"]
        self.org_id = alert["org_id"]


async def publish_quote_alert(actor, alert):
    if get_tenant_schema() is None or not alert:
        return
    try:
        title, action = SCENES[alert["scene"]]
        async with get_session_context() as session:
            if alert["scene"] == "quoted":
                recipient = await sales_recipient(session, actor, alert, LIST)
                if not recipient:
                    return
                users = {recipient.user_id}
                if not await visible_to(session, alert["quote_id"], recipient, "mes:quotation:export"):
                    action = "已全部通过复审，请联系有导出权限的同事导出报价单"
            else:
                users = await recipient_ids(session, actor, alert)
        if not users:
            return
        if alert.get("returned_to_sales"):
            title, action = "复审退回，待业务补充", "复审已退回，请补充报价并重新提交复审"
        payload = json.dumps({
            "id": f"{alert['quote_id']}:{alert['version_no']}:{alert['scene']}",
            "title": title,
            "body": f"询价 {alert['quote_no']} 修订 R{alert['revision']} {action}",
            "scene": alert["scene"],
            "path": alert_path(alert["quote_id"], alert["scene"]),
        }, ensure_ascii=False)
        redis = get_redis()
        for user_id in users:
            key = alert_key(user_id)
            await redis.lpush(key, payload)
            await redis.ltrim(key, 0, ALERT_LIMIT - 1)
            await redis.expire(key, ALERT_TTL_SECONDS)
    except Exception:
        logger.exception("询价流转弹窗提醒写入失败")


async def list_alerts(user):
    try:
        rows = await get_redis().lrange(alert_key(user.user_id), 0, ALERT_LIMIT - 1)
    except Exception as exc:
        logger.exception("询价流转弹窗提醒读取失败")
        raise AppException("询价提醒服务暂时不可用", 503) from exc
    items, seen = [], set()
    for raw in rows:
        try:
            item = json.loads(raw)
        except ValueError:
            continue
        identifier = item.get("id")
        if not identifier or identifier in seen:
            continue
        seen.add(identifier)
        scene = alert_scene(identifier, item.get("scene") or "")
        quote_id = str(identifier).split(":", 1)[0]
        items.append({
            "id": identifier,
            "title": item.get("title") or "询价提醒",
            "body": item.get("body") or "",
            "path": alert_path(quote_id, scene) if scene and quote_id else (item.get("path") or ""),
        })
    return items
