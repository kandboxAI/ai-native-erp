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
    return and_(or_(*clauses), restrict_project(user, KbDocument.knowledge_base_id, KbDocument.org_id, "BASE_READERS"))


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


# 已启用独占授权的业务库在所属插件停用时也不能回退到普通授权。
EXCLUSIVE_OWNERS = ("mini.project", "mini.finance")


def project_access(user, base_id, org_id, operation):
    """业务独占库只接受所属业务授权。"""
    from sqlalchemy.orm import aliased
    from sqlmodel import select
    from .models import KbKnowledgeBase
    base = aliased(KbKnowledgeBase)
    checks = providers(operation)
    allowed = or_(False, *(and_(base.owner_key == key, checks[key](user, base.owner_entity_id, base.org_id))
                           for key in EXCLUSIVE_OWNERS if key in checks))
    return select(base.id).where(
        base.id == base_id, base.org_id == org_id,
        base.deleted_at.is_(None), base.is_active.is_(True), allowed,
    ).correlate_except(base).exists()


def restrict_project(user, base_id, org_id, operation, ordinary=True):
    from sqlalchemy.orm import aliased
    from sqlmodel import select
    from .models import KbKnowledgeBase
    base = aliased(KbKnowledgeBase)
    project = select(base.id).where(base.id == base_id, base.owner_key.in_(EXCLUSIVE_OWNERS)).correlate_except(base).exists()
    return or_(and_(~project, ordinary), project_access(user, base_id, org_id, operation))
