"""岗位上下文与可读知识库目录只读取 ERP 冻结的正式数据，不调用模型或绕过知识权限。"""
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.modules.ai_assistant.context_schemas import ContextContribution, PositionKnowledge, ReadableKnowledgeBase
from . import repository as repo, position_repository as positions, service as access
from .models import KbKnowledgeBase


class PositionKnowledgeProvider:
    async def current_context(self, user):
        result = ContextContribution()
        if access.READ not in user.permissions:
            return result
        async with get_session_context() as session:
            await repo.require_access_schema(session)
            try:
                summaries, total_bases = await repo.readable_base_summaries(session, user)
            except AppException:
                summaries, total_bases = [], 0
            result.readable_knowledge_base_total = total_bases
            for row in summaries:
                result.readable_knowledge_bases.append(ReadableKnowledgeBase(
                    knowledge_base_id=row["knowledge_base_id"],
                    knowledge_base_name=access.protected_text(row["knowledge_base_name"], 128),
                    description=access.protected_text(row["description"], 300),
                    sample_documents=[access.protected_text(name, 80) for name in row["sample_documents"]],
                ))
            rows = await positions.current_bindings(session, user)
            if not rows:
                return result
            ids = [row.overview_document_id for row, _, _ in rows if row.overview_document_id]
            # 与检索共用可读查询；关闭继承、停用、未发布、越界文档均不能成为默认说明。
            readable = {document.id: document for document, _, _ in await repo.readable_documents(session, user, ids)} if ids else {}
            published = await repo.published_contents(session, list(readable))
            for binding, position, base in rows:
                item = PositionKnowledge(position_id=position.id, position_name=access.protected_text(position.position_name, 128),
                    knowledge_base_id=base.id, knowledge_base_name=access.protected_text(base.knowledge_base_name, 128))
                version = published.get(binding.overview_document_id)
                document = readable.get(binding.overview_document_id)
                if (document and not document.has_external_changes and document.is_managed_markdown
                        and version and version.source_kind_key == "manual" and version.content):
                    item.overview_document_id = document.id
                    item.version_no = version.version_no
                    item.summary = access.protected_text(version.content, 2000)
                    if len(version.content) > 2000:
                        item.summary += "\n（岗位说明较长，以上为节选；具体任务请检索完整文档。）"
                if access.CONTRIBUTE in user.permissions:
                    item.can_contribute = (await session.exec(select(KbKnowledgeBase.id).where(
                        KbKnowledgeBase.id == base.id, *scoped_conditions(KbKnowledgeBase, user, access.CONTRIBUTE),
                        repo.base_operation_condition(user, base.id, base.org_id, "contribute")))).first() is not None
                result.position_knowledge.append(item)
        return result


PROVIDER = PositionKnowledgeProvider()
