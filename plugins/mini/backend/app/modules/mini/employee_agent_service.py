"""智能体报销。上传回执只缓存本人文件 ID，准备和确认复用员工自助事务。"""
import base64
import binascii
import json
from uuid import UUID

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.integrations.redis_client import get_redis
from app.modules.file.service import service as files

from . import employee_self_repository as repo
from . import employee_self_service as expense, software_claim_service as software
from .employee_self_schemas import PrepareBody, SoftwareClaimPrepareBody

TYPES = {"pdf": "application/pdf", "jpg": "image/jpeg", "jpeg": "image/jpeg",
         "png": "image/png", "webp": "image/webp"}
MAX_BYTES = 20 * 1024 * 1024


def receipt_key(user, number):
    return f"mini:expense-upload:{user.tenant_id}:{user.user_id}:{number}"


async def upload(user, body):
    async with get_session_context() as session:
        await expense.identity(session, user)
    suffix = body.file_name.rpartition(".")[2].lower()
    if TYPES.get(suffix) != body.content_type:
        raise AppException("凭证仅支持 PDF、JPG、PNG 和 WebP", status_code=422)
    try:
        data = base64.b64decode(body.content_base64, validate=True)
    except (ValueError, binascii.Error):
        raise AppException("无法读取凭证，请重新选择原件", status_code=422) from None
    if not data or len(data) > MAX_BYTES or (suffix == "pdf" and not data.startswith(b"%PDF-")):
        raise AppException("请核对凭证格式及大小，每份最多 20 MiB", status_code=422)
    scene = software.SCENE if body.kind == "software" else expense.SCENE
    item = await files.upload_bytes(scene_code=scene, user=user, file_name=body.file_name,
                                    content_type=body.content_type, content=data)
    if not await get_redis().set(receipt_key(user, body.request_no), item["id"], ex=3600, nx=True):
        raise AppException("上传编号重复，请检查上传回执", status_code=409)
    return {"uploaded": True}


async def receipt(user, request_no):
    value = await get_redis().get(receipt_key(user, request_no))
    if not value:
        raise AppException("本人凭证上传回执不存在或已过期", status_code=404)
    return {"id": str(UUID(value)), "revision": 1, "count": 1}


def result(data, kind):
    # 仅返回业务状态和页面定位信息，不向模型返回姓名、原件信息、链接或自由文本。
    if not data.get("request_id"):
        return {key: data[key] for key in ("status", "missing_fields", "question", "message") if key in data}
    key = "software_claim_id" if kind == "software" else "request_id"
    safe = {k: data[k] for k in ("request_id", "status", "reimbursement_id", "approved") if k in data}
    if data["status"] in {"ready", "awaiting_confirmation", "approved"} and not data.get("reimbursement_id"):
        safe.update(path="/mini/confirm", query={key: data["request_id"]})
    return safe


async def prepare(user, body, kind):
    if len(set(body.file_ids)) != len(body.file_ids):
        raise AppException("不能重复选择同一份凭证", status_code=422)
    is_software = kind == "software"
    async with get_session_context() as session:
        await expense.identity(session, user)
        items = await files.pending_items(session, body.file_ids, user=user, include_integrity=True,
                                          scene_code=software.SCENE if is_software else expense.SCENE)
    descriptions = [{key: item[key] for key in ("file_name", "file_size", "content_type", "content_md5")}
                    for item in items]
    model = SoftwareClaimPrepareBody if is_software else PrepareBody
    request = model(**body.model_dump(exclude={"file_ids"}), files=descriptions)
    if is_software:
        data = await software.prepare(user, request, pending_ids=body.file_ids)
    else:
        data = await expense.prepare(user, request, source="agent", pending_ids=body.file_ids)
    output = result(data, kind)
    if not output.get("request_id"):
        # 未生成申请时没有业务行。仅短暂保留服务端生成的补充问题，不缓存票据或申请内容。
        await get_redis().set(question_key(user, kind, body.request_key), json.dumps(output), ex=3600)
    return output


def question_key(user, kind, request_key):
    return f"mini:expense-question:{user.tenant_id}:{user.user_id}:{kind}:{request_key}"


async def prepared(user, kind, request_key):
    lookup = repo.software_claim_by_key if kind == "software" else repo.request_by_key
    async with get_session_context() as session:
        person = await expense.identity(session, user)
        row = await lookup(session, user.user_id, request_key)
        if row and row.employee_id == person.id:
            data = {"request_id": str(row.id), "status": row.status_code}
            if kind == "expense" and row.reimbursement_id:
                data["reimbursement_id"] = str(row.reimbursement_id)
            if row.status_code in {"ready", "preparing"} and row.expires_at <= utc_now():
                data["status"] = "expired"
            return result(data, kind)
    value = await get_redis().get(question_key(user, kind, request_key))
    if value:
        return json.loads(value)
    raise AppException("没有找到本人申请，请核对请求编号和上传结果", status_code=404)


async def status(user, kind, request_id):
    module = software if kind == "software" else expense
    return result(await module.detail(user, request_id), kind)
