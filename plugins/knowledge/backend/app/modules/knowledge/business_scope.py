"""业务绑定文档的额外范围交集；无提供器时拒绝，不在知识底座写行业规则。"""
from sqlalchemy import and_, or_
from app.framework.catalog import iter_module_attr


def providers(attribute="BINDINGS"):
    result = {}
    for module in iter_module_attr("knowledge_bindings"):
        for key, provider in getattr(module, attribute, {}).items():
            if key in result:
                raise ValueError(f"Duplicate knowledge owner: {key}")
            result[key] = provider
    return result


async def deletion_unavailable_reason(session, user, document):
    if not document.owner_key:
        return ""
    check = providers("DELETION_CHECKS").get(document.owner_key)
    if check is None:
        return "业务生成文档请回业务页面管理"
    return await check(session, user, document.owner_entity_id, document.org_id)


def document_condition(user):
    from .models import KbDocument
    clauses = [and_(KbDocument.owner_key.is_(None), KbDocument.owner_entity_id.is_(None))]
    for key, provider in providers().items():
        clauses.append(and_(KbDocument.owner_key == key, provider(user, KbDocument.owner_entity_id, KbDocument.org_id)))
    return or_(*clauses)


def base_member_condition(user, base_id, org_id, *, include_readers=False):
    """业务提供器只补充读取、贡献资格，不授予库管理。"""
    from sqlmodel import select
    from sqlalchemy.orm import aliased
    from .models import KbKnowledgeBase
    base = aliased(KbKnowledgeBase)
    members = providers("BASE_MEMBERS")
    if include_readers:
        members.update(providers("BASE_READERS"))
    return select(base.id).where(
        base.id == base_id, base.org_id == org_id,
        base.is_active.is_(True), base.deleted_at.is_(None),
        or_(False, *(and_(base.owner_key == key,
            provider(user, base.owner_entity_id, base.org_id))
            for key, provider in members.items())),
    ).correlate_except(base).exists()
