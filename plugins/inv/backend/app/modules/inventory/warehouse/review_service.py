"""仓库指定人员前置审批；只改变显式启用仓库的新申请。"""
import logging

from app.core.exceptions import AppException
from app.auth.scope_filters import ensure_org_access, resolve_effective_data_scope
from app.framework.db.session import get_session_context
from app.modules.todo.lifecycle_service import recipient_contexts
from .access_repository import AUTHORIZE
from .review_repository import REVIEW_PERMISSION, repository
from .review_registry import active_providers, review_types

logger = logging.getLogger(__name__)


async def valid_reviewer(session, user_id, request):
    from app.modules.inventory_requisition.repository import repository as requests
    candidate = (await recipient_contexts(session, {user_id})).get(user_id)
    if candidate is None or not await requests.is_visible(session, request, candidate, REVIEW_PERMISSION):
        raise AppException("指定前置审批人已失效或缺少审批权限、数据范围，请联系管理员调整审批配置或转交待办", 409)
    return candidate


class WarehouseReviewService:
    @staticmethod
    def require(user):
        if AUTHORIZE not in user.permissions:
            raise AppException("无权配置仓库审批人员", 403)

    async def ensure_schema_in_session(self, session):
        missing = await repository.missing_schema_parts(session)
        if missing:
            logger.warning("warehouse review schema upgrade required: %s", ", ".join(missing))
            raise AppException("当前租户的仓库审批功能尚未完成数据库升级，请联系管理员生成、审核并执行迁移后重新加载", 503)

    async def reviewer_options_in_session(self, session, warehouse, user, *, user_ids=None):
        """调用方须先校验配置权限及仓库范围；过滤登录资格、实际授权和组织范围。"""
        if user_ids is not None and not user_ids:
            return []
        options = await repository.reviewer_options(session, warehouse, user, user_ids=user_ids)
        contexts = await recipient_contexts(session, {row["id"] for row in options}) if options else {}
        result = []
        for option in options:
            candidate = contexts.get(option["id"])
            if candidate is None or REVIEW_PERMISSION not in candidate.permissions:
                continue
            try:
                ensure_org_access(candidate, warehouse.org_id, REVIEW_PERMISSION)
            except AppException:
                continue
            result.append(option)
        return result

    async def _config_options(self, session, warehouse, user):
        accounts_by_type = {}
        unrestricted_types = []
        for provider in active_providers(user):
            roles = {kind.reviewer_role_no for kind in provider.types if kind.reviewer_role_no}
            if roles:
                org_ids = await provider.reviewer_org_ids(session, warehouse.org_id) if provider.reviewer_org_ids else {warehouse.org_id}
                accounts = await repository.reviewer_role_accounts(session, user, org_ids, roles)
            else:
                accounts = []
            for kind in provider.types:
                if kind.reviewer_role_no:
                    accounts_by_type[kind.key] = [
                        {"id": row.id, "display_name": row.display_name or str(row.id), "department_name": row.department_name}
                        for row in accounts if row.role_no == kind.reviewer_role_no
                    ]
                else:
                    unrestricted_types.append(kind.key)
        role_account_ids = {row["id"] for accounts in accounts_by_type.values() for row in accounts}
        eligible = await self.reviewer_options_in_session(
            session, warehouse, user, user_ids=None if unrestricted_types else role_account_ids,
        )
        eligible_ids = {row["id"] for row in eligible}
        for key in unrestricted_types:
            accounts_by_type[key] = eligible
        return {
            key: [{**row, "is_selectable": row["id"] in eligible_ids} for row in accounts]
            for key, accounts in accounts_by_type.items()
        }

    async def _detail(self, session, warehouse, user):
        rules = await repository.rules(session, warehouse.id)
        options = await self._config_options(session, warehouse, user)
        return {"warehouse_id": str(warehouse.id), "warehouse_name": warehouse.warehouse_name,
            "expected_updated_at": warehouse.updated_at.isoformat(),
            "is_requisition_review_required": warehouse.is_requisition_review_required,
            "types": [{"key": key, "label": kind.label,
                       "users": [{**row, "id": str(row["id"])} for row in options[key]]}
                      for key, kind in review_types(user).items()],
            "assignments": [{"applicant_type_key": row.applicant_type_key, "reviewer_user_id": str(row.reviewer_user_id)} for row in rules]}

    async def detail(self, warehouse_id, user):
        self.require(user)
        async with get_session_context() as session:
            await self.ensure_schema_in_session(session)
            warehouse = await repository.managed(session, warehouse_id, user)
            if warehouse is None:
                raise AppException("仓库不存在或无权配置审批", 404)
            return await self._detail(session, warehouse, user)

    async def save(self, warehouse_id, payload, user):
        self.require(user)
        async with get_session_context() as session:
            await self.ensure_schema_in_session(session)
            warehouse = await repository.managed(session, warehouse_id, user, lock=True)
            if warehouse is None:
                raise AppException("仓库不存在或无权配置审批", 404)
            if not warehouse.is_active or warehouse.updated_at != payload.expected_updated_at:
                raise AppException("仓库已停用或配置已变化，请重新加载后核对", 409)
            wanted = {row.applicant_type_key: row.reviewer_user_id for row in payload.assignments}
            if payload.is_requisition_review_required:
                kinds = review_types(user)
                if not kinds or set(wanted) != set(kinds):
                    raise AppException("请为每种申领人分类指定前置审批人员", 422)
                options = await self._config_options(session, warehouse, user)
                for key, reviewer_id in wanted.items():
                    if not any(row["id"] == reviewer_id and row["is_selectable"] for row in options[key]):
                        raise AppException(f"{kinds[key].label}请选择对应角色下具备审批权限和组织访问范围的有效账号", 422)
            else:
                wanted = {}
            rules = await repository.rules(session, warehouse.id)
            changed = (warehouse.is_requisition_review_required != payload.is_requisition_review_required
                or wanted != {row.applicant_type_key: row.reviewer_user_id for row in rules})
            if changed:
                warehouse.is_requisition_review_required = payload.is_requisition_review_required
                await repository.replace(session, warehouse, rules, wanted, user)
            await session.commit()
            return await self._detail(session, warehouse, user)

    async def assignment_for_applicant(self, session, warehouse, applicant):
        """提交与流程预览共用同一身份、配置、账号及范围判断；不持久化数据。"""
        if not warehouse.is_requisition_review_required:
            return None
        kinds = review_types(applicant)
        if not kinds:
            raise AppException("仓库前置审批对应插件未启用，请联系管理员", 409)
        matches = []
        for provider in active_providers(applicant):
            key = await provider.classify(session, applicant)
            if key is not None:
                matches.append(key)
        if len(matches) > 1:
            raise AppException("申领人匹配多个前置审批规则，请联系管理员核对", 409)
        if not matches:
            return None
        rules = {rule.applicant_type_key: rule for rule in await repository.rules(session, warehouse.id)}
        if set(rules) != set(kinds):
            raise AppException("仓库前置审批配置不完整，请联系管理员", 409)
        key = matches[0]
        if key not in kinds or key not in rules:
            raise AppException("未找到申领人对应的前置审批配置", 409)
        reviewer_id = rules[key].reviewer_user_id
        reviewer = (await recipient_contexts(session, {reviewer_id})).get(reviewer_id)
        if reviewer is None or REVIEW_PERMISSION not in reviewer.permissions:
            raise AppException("指定前置审批人已失效或缺少审批权限，请联系管理员", 409)
        ensure_org_access(reviewer, warehouse.org_id, REVIEW_PERMISSION)
        scope = resolve_effective_data_scope(reviewer, REVIEW_PERMISSION)
        if ((scope == "self" and reviewer.user_id != applicant.user_id)
                or (scope == "department" and reviewer.department_id != applicant.department_id)):
            raise AppException("指定前置审批人的数据范围不包含本申请，请联系管理员", 409)
        account = await repository.reviewer(session, reviewer.user_id)
        if account is None:
            raise AppException("指定前置审批人已失效，请联系管理员", 409)
        return {"review_type_key": key, "review_label_snapshot": kinds[key].label,
                "reviewer_user_id": reviewer_id, "reviewer_name_snapshot": account.display_name or str(reviewer_id),
                "status_code": "pending_review"}

    async def assign(self, session, warehouse, request, applicant):
        assignment = await self.assignment_for_applicant(session, warehouse, applicant)
        if assignment:
            for name, value in assignment.items():
                setattr(request, name, value)


service = WarehouseReviewService()
