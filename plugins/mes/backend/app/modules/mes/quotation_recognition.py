"""销售询价专用队列。只读已授权原件，处理结果不能写入询价明细或独立加工询价。"""
import asyncio
from datetime import timedelta
import hashlib
import logging
from pathlib import Path
from tempfile import TemporaryDirectory

from app.auth.scope_filters import ensure_org_access
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.db.tenant import require_tenant_schema, use_tenant_schema
from app.framework.tenant_plugins import is_plugin_enabled_for_schema
from app.modules.file.service import service as files
from .cnc import worker
from .cnc.cancellation import AnalysisCancelled
from .cnc.config import paddle_available, quick_providers, settings
from .cnc.native_cad import extension, input_kind
from .cnc.observability import event, job_trace
from .cnc.quick import local_facts
from .cnc.repository import LIST, MANAGE, ANALYZE
from .drawing_formats import analysis_kind, quotation_role, validate_content
from .quotation_repository import repository as repo
from .quotation_drawing_review import drawing_hash
from .quotation_service import assign_file_roles, editable_line, recognition_hash, require


async def authorized_source(session, job, user):
    business = job.is_automatic or job.is_drawing_review
    permission = "mes:quotation:manage" if business else "mes:quotation:price"
    if "mes" not in user.enabled_plugin_keys or user.user_id != job.created_by:
        raise AnalysisCancelled()
    require(user, "mes:quotation:list")
    require(user, permission)
    if not business:
        for key in (LIST, MANAGE, ANALYZE):
            require(user, key)
            ensure_org_access(user, job.org_id, key)
    line = await repo.recognition_line(session, job)
    if not line or not editable_line(line):
        raise AnalysisCancelled()
    quote = await repo.get(session, line.quotation_id, user, permission)
    if (quote.org_id != job.org_id or quote.status_code in {"voided", "quoted"} or
            (quote.status_code == "draft" and not job.is_drawing_review) or
            (job.is_automatic and quote.submitted_by != user.user_id)):
        raise AnalysisCancelled()
    sources = [f for f in await repo.files(session, line.id) if f.org_id == job.org_id and f.role_key != "extra"]
    digest = drawing_hash if job.is_drawing_review else recognition_hash
    if not sources or job.source_hash != digest(line, sources):
        raise AnalysisCancelled()
    return sources


async def originals(job, user, output):
    records = []
    async with get_session_context() as session:
        sources = await authorized_source(session, job, user)
        if any(f.role_key is None for f in sources):
            entries = [(f.model_copy(), (await files.download_url(f.attachment_id, user))["name"]) for f in sources]
            assign_file_roles(entries)
            sources = [f for f, _ in entries if f.role_key != "extra"]
        for source in sources:
            original, content = await files.read_content(session, source.attachment_id, user=user)
            name = original.original_file_name
            validate_content(name, content)
            kind = analysis_kind(name)
            suffix = extension(name) if kind == "source" and input_kind(kind, name) != kind else kind
            path = output / f"{source.id}.{suffix}"
            await asyncio.to_thread(path.write_bytes, content)
            records.append(dict(id=str(source.id), name=name, kind=kind, path=str(path), size=len(content),
                                sha256=hashlib.sha256(content).hexdigest()))
    return records


async def parse_sources(job, records, output, config):
    # 分开解析，避免损坏的二维图纸遮蔽三维结果，模型原件不进入云服务输入。
    result = {"documents": [], "warnings": []}
    drawings = []
    for role in ("model", "drawing"):
        group = [row for row in records if quotation_role(row["name"]) == role]
        if not group:
            continue
        try:
            parsed = await worker.parse_inputs(job, {"output": str(output), "files": group}, output, config)
        except AnalysisCancelled:
            raise
        except Exception as error:
            if len(records) == len(group):
                raise
            logging.getLogger(__name__).warning("询价部分原件解析失败 %s %s", job.id, type(error).__name__)
            result.setdefault("source_warnings", []).append(
                "三维模型解析失败，请核对尺寸和重量" if role == "model" else "二维图纸解析失败，请核对原图")
            continue
        if role == "drawing":
            drawings = group
            result["documents"] = parsed["documents"]
        for key in ("geometry", "cad_material"):
            if parsed.get(key):
                result[key] = parsed[key]
    return result, drawings


async def extract(job, schema, output, config):
    user = await worker.load_actor(job, schema)
    records = await originals(job, user, output)
    result, drawings = await parse_sources(job, records, output, config)
    documents = result.get("documents", [])
    allowed = documents and job.is_cloud_allowed and (
        not (job.is_automatic or job.is_drawing_review) or config.quotation_auto_recognition == "cloud")
    if "_paddle_base" in job.quick_data:
        if not allowed or not paddle_available(config):
            raise AnalysisCancelled()
        providers = ("paddle",)
        event("quick.supplement", provider="paddle", trigger="manual")
    else:
        providers = quick_providers(config) if allowed else ()
    cloud = bool(providers)
    if documents and not cloud:
        result["ai"] = {"facts": local_facts(documents)}
    if cloud:
        # 排队/本地解析期间可能已撤回或换图，外发前再次验证。
        user = await worker.load_actor(job, schema)
        async with get_session_context() as session:
            await authorized_source(session, job, user)
    await worker.extract_documents(job, result, output, drawings, use_ocr=False, use_ai=cloud, quick=True,
                                   providers=providers)
    data = result["quick_data"]
    if data and result.get("source_warnings"):
        data.setdefault("warnings", []).extend(result["source_warnings"])
    if documents and not cloud:
        note = "未授权自动云识别" if not job.is_cloud_allowed else "云识别未启用或配置不完整"
        if not data:
            return {}, note + "，本地未提取到参数，可人工填写", False
        data.setdefault("warnings", []).append(note + "，请核对二维图纸")
    if not data and result.get("ai", {}).get("status") == "completed":
        return {}, "已识别，未提取到可用参数，请人工核对或补充识别", True
    return data, "请复核识别建议" if data else "未取得参数，可重试或直接填写", bool(data)


async def execute(job, schema, config):
    if (job.is_automatic or job.is_drawing_review) and config.quotation_auto_recognition == "off":
        raise AnalysisCancelled()
    with TemporaryDirectory(prefix="recognition-", dir=config.storage) as directory:
        data, stage, completed = await extract(job, schema, Path(directory), config)
    user = await worker.load_actor(job, schema)
    async with get_session_context() as session:
        await authorized_source(session, job, user)
        current = await repo.recognition_job(session, job.id, lock=True)
        if current and current.status_code == "running":
            if "_paddle_base" in current.quick_data:
                data, stage = supplement_result(current.quick_data["_paddle_base"], data)
            current.quick_data = data
            current.stage, current.updated_at = stage, utc_now()
            current.status_code = "completed" if data or completed else "failed"
            await session.commit()


def supplement_result(base, extra):
    merged = dict(base)
    warnings = list(base.get("warnings", []))
    added, conflicts = [], []
    for key, value in extra.items():
        if key == "warnings":
            warnings.extend(value)
        elif key not in base:
            merged[key] = value
            added.append(key)
        elif base[key] != value:
            conflicts.append(key)
    if conflicts:
        warnings.append("PaddleOCR 与原识别结果存在差异，已保留原值，请核对图纸")
    if merged and not added:
        warnings.append("PaddleOCR 未补充新参数，请核对原图")
    if merged and warnings:
        merged["warnings"] = list(dict.fromkeys(warnings))
    event("quick.supplement_finished", added=added, conflicts=conflicts)
    return merged, "PaddleOCR 已补充识别，请复核" if added else "PaddleOCR 未补充新参数，请人工核对"


async def run_recognition():
    schema = require_tenant_schema()
    if not await is_plugin_enabled_for_schema(schema, "mes"):
        return
    config = settings()
    # 短任务连续领取，避免 100 张图逐项空等轮询间隔。定期交还调度器切换租户。
    deadline = asyncio.get_running_loop().time() + 5
    while await run_one(schema, config):
        if asyncio.get_running_loop().time() >= deadline:
            break


async def run_one(schema, config):
    timeout = 4 * config.analysis_timeout_seconds + config.paddleocr_poll_timeout + 2 * config.ai_total_timeout + 180
    async with get_session_context() as session:
        job = await repo.claim_recognition(session)
        if job:
            job.status_code, job.stage, job.updated_at = "running", "核对图纸与权限", utc_now()
            job.lease_expires_at = utc_now() + timedelta(seconds=timeout + 60)
        await session.commit()
    if not job:
        return False
    with use_tenant_schema(schema), job_trace(str(job.id)):
        try:
            async with asyncio.timeout(timeout):
                await execute(job, schema, config)
        except AnalysisCancelled:
            await worker.mark(job, "原件或询价状态已变更", "cancelled")
        except Exception as error:
            logging.getLogger(__name__).warning("询价识别任务失败 %s %s", job.id, type(error).__name__)
            await worker.mark(job, "识别中断，可重试或直接填写", "failed")
    return True
