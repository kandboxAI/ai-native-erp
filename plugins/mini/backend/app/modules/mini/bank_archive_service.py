"""银行原件使用通用文件服务。"""
import base64
import logging
from types import SimpleNamespace
from uuid import UUID

from starlette.concurrency import run_in_threadpool

from app.auth.scope_filters import resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from . import access_repository, bank_repository, scoped_service
from app.modules.file.service import register_file_scene, service as files
from app.modules.knowledge import governance, service as knowledge, repository as libraries
from .knowledge_bindings import FINANCE_OWNER
from .bank_parser import parse
from .models import SampleCashEntry

PERMISSION = "mini:bank:archive"


SCENE = "mini_bank_draft"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
register_file_scene(SCENE, kinds=set(), extra_content_types={XLSX: "xlsx"}, max_bytes=2 * 1024 * 1024)
logger = logging.getLogger(__name__)


async def create(db, user, draft, body, *, knowledge_version_id=None):
    raw = base64.b64decode(body.content_base64, validate=True)
    name = body.file_name or f"statement-{draft.id}.xlsx"
    uploaded = await files.upload_bytes(scene_code=SCENE, user=user, file_name=name, content_type=XLSX, content=raw)
    draft.file_id = UUID(uploaded["id"])
    draft.knowledge_version_id = knowledge_version_id
    await files.bind(db, [draft.file_id], user=user, **reference(draft))


def reference(row):
    return dict(org_id=row.org_id, scene_code=SCENE, business_type_code=SCENE, business_id=row.id)


async def release(db, draft):
    identity = draft.file_id
    draft.file_id = draft.knowledge_version_id = None
    await db.flush()
    return await files.remove_bound_reference(db, identity, **reference(draft))


async def cleanup(removed):
    if removed is not None:
        try:
            await files.delete_storage_object(removed)
        except Exception:
            logger.warning("请清理已解除绑定的银行附件 %s", removed.id)


async def unpack(db, row):
    file, raw = await files.read_bound_for_ingest(db, row.file_id, **reference(row))
    return file.original_file_name, raw


async def read(scope, entry_id, *, verify):
    if not verify and is_model_request():
        raise AppException("原件只允许在收支流水页面下载", 403)
    user = scope.user
    if (not {"mini:access", PERMISSION}.issubset(user.permissions)
            or resolve_effective_data_scope(user, PERMISSION) not in {"organization", "department", "all"}):
        raise AppException("无权访问银行原件", 403)
    org = await scoped_service.owner(scope, SampleCashEntry, entry_id)
    async with get_session_context() as db:
        if not await access_repository.organizations(db, user, org, PERMISSION):
            raise AppException("无权访问该组织的银行原件", 403)
        found = await bank_repository.archive_for_entry(db, org, entry_id)
        if not found:
            raise AppException("未找到银行原件", 404)
        archive, number, fingerprint = found
        name, raw = await unpack(db, archive)
    if not verify:
        return name, raw
    _, _, rows = await run_in_threadpool(parse, base64.b64encode(raw).decode(), org)
    row = next((r for r in rows if r["row_no"] == number), None)
    if not row or row["transaction_hash"] != fingerprint:
        raise AppException("原件行与导入交易不一致，请人工核对", 409)
    # 明确投影，禁止透传解析器结果及文件元数据。
    return dict(verified=True, row_no=number, occurred_on=row["occurred_at"].date(),
                direction_code="income" if row["amount"] > 0 else "expense",
                amount=str(abs(row["amount"])), balance=str(row["balance"]), hint=row["hint"])


async def require_finance(db, user, org):
    if (org != user.org_id or "knowledge" not in user.enabled_plugin_keys
            or not {"mini:access", PERMISSION, knowledge.AUTHORIZATION}.issubset(user.permissions)
            or resolve_effective_data_scope(user, PERMISSION) not in {"organization", "department", "all"}
            or not await access_repository.organizations(db, user, org, PERMISSION)):
        raise AppException("需要本组织的经营、银行原件和知识库授权管理权限", 403)


async def library(scope, *, create_base=False):
    user = scope.user
    org = await scoped_service.new_org(scope)
    async with get_session_context() as db:
        await require_finance(db, user, org)
        if create_base:
            if is_model_request() or not await bank_repository.lock_finance_org(db, org):
                raise AppException("请由管理员在所属组织创建财务知识库", 403)
            base = await knowledge.ensure_default_owner_base_in_session(
                db, FINANCE_OWNER, org, org, "财务知识库", user)
            identity = str(base.id)
            await db.commit()
            return {"base_id": identity}
        base = await libraries.owner_base(db, FINANCE_OWNER, org)
        if not base:
            return {"base_id": None, "items": []}
        if base.org_id != org or not base.is_active:
            raise AppException("财务知识库不可用", 409)
        if is_model_request():
            return {"base_id": str(base.id)}
        records = await libraries.management_documents(db, user, base.id, query=".xlsx")
        versions = await libraries.latest_versions_for_documents(db, [d.id for d, _, _ in records])
        return {"base_id": str(base.id), "items": [
            {"version_id": str(v.id), "name": v.document_name, "version": v.version_no}
            for d, _, _ in records if (v := versions.get(d.id)) and v.file_id
            and not v.is_business_generated and v.document_name.lower().endswith(".xlsx")]}


async def workbook(scope, org, version_id):
    async with get_session_context() as db:
        await require_finance(db, scope.user, org)
        return await governance.owner_workbook(db, scope.user, owner_key=FINANCE_OWNER, entity_id=org,
            org_id=org, version_id=version_id, max_bytes=2 * 1024 * 1024)


async def share(scope, entry_id):
    """人工明确选择后才向知识库提交独立副本，不让外部引擎影响银行入账。"""
    if is_model_request():
        raise AppException("请在银行明细中确认提交原件", 403)
    org = await scoped_service.owner(scope, SampleCashEntry, entry_id)
    async with get_session_context() as db:
        await require_finance(db, scope.user, org)
        found = await bank_repository.archive_for_entry(db, org, entry_id, lock=True)
        if not found:
            raise AppException("未找到已归档原件", 404)
        archive = found[0]
        if archive.knowledge_version_id:
            return {"version_id": str(archive.knowledge_version_id), "existing": True}
        base = await libraries.owner_base(db, FINANCE_OWNER, org)
        if not base:
            raise AppException("请先在银行对账中创建财务知识库", 409)
        name, raw = await unpack(db, archive)
        original = SimpleNamespace(org_id=org, original_file_name=name, content_type=XLSX)
        version = await governance.submit_owner_original(db, scope.user, owner_key=FINANCE_OWNER,
            entity_id=org, org_id=org, base_id=base.id, original=original, content=raw)
        archive.knowledge_version_id = version
        archive.updated_by = scope.user_id
        await bank_repository.save(db, archive)
        await db.commit()
        return {"version_id": str(version), "existing": False}
