"""WeKnora 0.8.3 适配：固定目标、精确文档范围、受控编辑及显式重排。"""

import asyncio
import hashlib
import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit
from uuid import UUID

import httpx

from pydantic import SecretStr
from app.core.exceptions import AppException

_POOLED_CLIENTS: dict[int, httpx.AsyncClient] = {}
_POOL_LIMITS = httpx.Limits(max_connections=32, max_keepalive_connections=16, keepalive_expiry=60.0)


def _get_pooled_client() -> httpx.AsyncClient:
    """按当前事件循环复用连接池，避免每次请求 WeKnora 重复 TCP/TLS 握手；凭据仅按次传入请求头。"""
    loop_id = id(asyncio.get_running_loop())
    client = _POOLED_CLIENTS.get(loop_id)
    if client is None or client.is_closed:
        for stale_id in [key for key, item in _POOLED_CLIENTS.items() if item.is_closed]:
            _POOLED_CLIENTS.pop(stale_id, None)
        client = httpx.AsyncClient(follow_redirects=False, trust_env=False, limits=_POOL_LIMITS)
        _POOLED_CLIENTS[loop_id] = client
    return client

SEARCH_BATCH_SIZE = 100
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
# 与 WeKnora v0.8.3 手工正文上限保持一致，按字符而非 UTF-8 字节计数。
MAX_MANUAL_CONTENT_CHARS = 200_000
PERSONAL_BASE_MARKER = "erp-personal-account:"
DEFAULT_QUESTION_GENERATION_COUNT = 3


@dataclass(frozen=True)
class BoundCredential:
    """只由服务端解析租户内绑定后构造；适配器不读取全局租户配置。"""

    binding_id: UUID
    api_key: SecretStr
    origin: str
    weknora_tenant_no: str | None


def normalized_url(value: str) -> str:
    try:
        parts = urlsplit(value.strip().rstrip("/"))
        parts.port  # 同时校验端口格式和范围，避免畸形地址成为服务端错误。
    except ValueError:
        raise AppException("引擎地址格式无效") from None
    if (parts.scheme != "https" or not parts.hostname or parts.username or parts.password
            or parts.query or parts.fragment or parts.path not in ("", "/api/v1")):
        raise AppException("引擎地址必须是 HTTPS 来源或 /api/v1 地址，不能包含凭据或其他路径")
    return urlunsplit((parts.scheme, parts.netloc.lower(), "/api/v1", "", ""))


def rows(body):
    data = body.get("data")
    if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
        raise AppException("知识引擎返回格式不兼容", status_code=502)
    return data


def is_personal_base(record):
    return str(record.get("description") or "").startswith(PERSONAL_BASE_MARKER)


def source_snapshot(record) -> str:
    """记录来源元数据，供目录同步和 ERP 编辑发布冲突检测；不作为读取信任依据。"""
    fields = {key: record.get(key) for key in ("id", "updated_at", "file_hash", "enable_status", "parse_status")}
    return hashlib.sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def base_snapshot(record) -> str:
    fields = {key: record.get(key) for key in ("id", "updated_at", "name", "description",
        "embedding_model_id", "summary_model_id", "chunking_config", "vlm_config", "asr_config",
        "storage_provider_config", "storage_backend_id", "extract_config", "question_generation_config")}
    return hashlib.sha256(json.dumps(fields, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def vision_model_matches(record, model_no):
    config = record.get("vlm_config") or {}
    return config.get("enabled") is True and config.get("model_id") == model_no


def supports_vision(model):
    return model.get("type") == "VLLM" or (
        model.get("type") == "KnowledgeQA" and model.get("supports_vision") is True)


def model_option(record):
    option = {"external_no": record["id"], "name": str(record.get("name") or record["id"])[:128], "type": record["type"]}
    parameters = record.get("parameters")
    if isinstance(parameters, dict) and parameters.get("supports_vision") is True:
        option["supports_vision"] = True
    if isinstance(label := record.get("display_name"), str) and label.strip():
        option["display_name"] = label.strip()[:255]
    return option


def base_model_config(current, embedding, summary):
    """配置接口会覆盖其他设置，必须带回原值；不转发旧配置中的凭据。"""
    def camel_keys(values):
        result = {}
        for key, value in (values or {}).items():
            first, *rest = key.split("_")
            result[first + "".join(part.title() for part in rest)] = value
        return result

    vlm = current.get("vlm_config") or {}
    asr = current.get("asr_config") or {}
    provider = (current.get("storage_provider_config") or {}).get("provider")
    if not provider or provider == "__pending_env__":
        provider = (current.get("storage_config") or {}).get("provider") or "local"
    return {"llmModelId": summary, "embeddingModelId": embedding,
            "documentSplitting": camel_keys(current.get("chunking_config")),
            "multimodal": {"enabled": bool(vlm.get("enabled"))},
            "vlm_config": {key: vlm[key] for key in ("enabled", "model_id", "description_language", "custom_instructions") if key in vlm},
            "asr_config": {key: asr[key] for key in ("enabled", "model_id", "language") if key in asr},
            "storageProvider": provider,
            "storageBackendId": current.get("storage_backend_id") or "",
            "nodeExtract": camel_keys(current.get("extract_config")),
            "questionGeneration": camel_keys(current.get("question_generation_config"))}


class WeKnoraClient:
    def __init__(self, connection, credential: BoundCredential, *, transport=None):
        self.connection = connection
        self.base_url = normalized_url(connection.base_url)
        self.transport = transport
        origin = self.base_url.removesuffix("/api/v1")
        if (credential.binding_id != connection.credential_binding_id
                or normalized_url(credential.origin).removesuffix("/api/v1") != origin
                or credential.weknora_tenant_no != connection.weknora_tenant_no):
            raise AppException("连接与当前租户的凭据绑定、来源或外部空间不一致", status_code=503)
        self.headers = {"X-API-Key": credential.api_key.get_secret_value()}
        if connection.weknora_tenant_no:
            self.headers["X-Tenant-ID"] = connection.weknora_tenant_no

    async def request(self, path, *, payload=None, params=None, method=None, files=None, allow_missing=False,
                      allow_legacy_vision_type=False):
        method = method or ("POST" if payload is not None or files is not None else "GET")
        timeout = 60 if files else 20

        async def execute(client: httpx.AsyncClient):
            async with client.stream(
                method, self.base_url + path, headers=self.headers, json=payload, files=files, params=params, timeout=timeout,
            ) as response:
                if response.status_code == 404 and allow_missing:
                    return None, False
                if response.status_code == 404 and method == "GET" and re.fullmatch(r"/knowledge/[a-zA-Z0-9_-]{1,128}", path):
                    raise AppException("引擎文档已不存在，请从已归档版本恢复或删除 ERP 登记", status_code=404)
                if response.status_code == 409 and method == "POST" and path.endswith("/knowledge/file"):
                    raise AppException("知识库中已存在内容完全相同的文件，无需重复上传", status_code=409)
                legacy_vision_error = allow_legacy_vision_type and response.status_code == 400
                if response.status_code not in (200, 201) and not legacy_vision_error:
                    raise AppException("知识引擎调用失败，请管理员检查连接与模型配置", status_code=502)
                raw = bytearray()
                async for piece in response.aiter_bytes():
                    raw.extend(piece)
                    if len(raw) > MAX_RESPONSE_BYTES:
                        raise AppException("知识引擎响应过大，请缩小查询范围", status_code=502)
            return json.loads(raw), legacy_vision_error

        try:
            if self.transport is None:
                body, legacy_vision_error = await execute(_get_pooled_client())
            else:
                async with httpx.AsyncClient(timeout=timeout, follow_redirects=False, trust_env=False, transport=self.transport) as client:
                    body, legacy_vision_error = await execute(client)
        except (httpx.HTTPError, ValueError):
            # 不透传第三方错误正文、URL 或请求头，避免凭据及原始业务内容泄漏。
            raise AppException("知识引擎暂不可用或响应无效，请稍后重试", status_code=502) from None
        if body is None:
            return None
        if legacy_vision_error:
            error = body.get("error") if isinstance(body, dict) else None
            if isinstance(error, dict) and error.get("message") == "vlm_config.model_id: model type is KnowledgeQA, want VLLM":
                return None
            raise AppException("知识引擎调用失败，请管理员检查连接与模型配置", status_code=502)
        if not isinstance(body, dict) or body.get("success") is False:
            raise AppException("知识引擎未完成请求", status_code=502)
        return body

    async def delete_document(self, document_no, base_no):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", document_no):
            raise AppException("外部文档编号无效")
        path = f"/knowledge/{document_no}"
        body = await self.request(path, allow_missing=True)
        if body is None:
            return
        record = body.get("data")
        if not isinstance(record, dict) or record.get("id") != document_no or record.get("knowledge_base_id") != base_no:
            raise AppException("引擎文档不属于当前知识库，不能删除", status_code=409)
        # 引擎接受删除任务即视为成功，不等待后台清理完成。
        await self.request(path, method="DELETE", allow_missing=True)

    async def delete_base(self, base_no):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", base_no):
            raise AppException("外部知识库编号无效")
        await self.request(f"/knowledge-bases/{base_no}", method="DELETE", allow_missing=True)

    async def inspect(self):
        info = await self.request("/system/info")
        bases = rows(await self.request("/knowledge-bases"))
        return {
            "version": str(info.get("data", {}).get("version", "unknown"))[:32],
            "knowledge_bases": [{"external_no": str(row["id"]), "name": str(row.get("name", ""))[:128]}
                                for row in bases if not is_personal_base(row)][:200],
            **await self.model_options(),
        }

    async def model_options(self):
        models = rows(await self.request("/models"))
        vision_options = [model_option(row) for row in models
                          if isinstance(row.get("id"), str) and row.get("type") in {"VLLM", "KnowledgeQA"}]
        return {
            "rerank_models": [{"external_no": str(row["id"]), "name": str(row.get("name", ""))[:128]} for row in models if row.get("type") == "Rerank"][:200],
            "vision_models": [option for option in vision_options if supports_vision(option)][:200],
            "embedding_models": [model_option(row) for row in models
                                 if isinstance(row.get("id"), str) and row.get("type") == "Embedding"][:200],
            "summary_models": [model_option(row) for row in models
                               if isinstance(row.get("id"), str) and row.get("type") == "KnowledgeQA"][:200],
        }

    async def documents(self, base_no):
        result = []
        seen = set()
        page = 1
        while True:
            body = await self.request(f"/knowledge-bases/{base_no}/knowledge", params={"page": page, "page_size": 50})
            batch = rows(body)
            ids = [row.get("id") for row in batch]
            if len(set(ids)) != len(ids) or seen.intersection(ids):
                raise AppException("知识引擎分页返回重复文档，请重新同步", status_code=502)
            seen.update(ids)
            result.extend(batch)
            total = body.get("total")
            if (isinstance(total, int) and len(result) >= total) or len(batch) < 50:
                return result
            page += 1

    async def models(self):
        records = rows(await self.request("/models"))
        return [model_option(row)
                for row in records if isinstance(row.get("id"), str) and row.get("type") in {"Embedding", "KnowledgeQA", "VLLM"}][:200]

    async def base(self, base_no):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", base_no):
            raise AppException("外部知识库编号无效")
        record = (await self.request(f"/knowledge-bases/{base_no}")).get("data")
        if not isinstance(record, dict) or record.get("id") != base_no:
            raise AppException("知识引擎知识库来源无效", status_code=502)
        return record

    async def create_base(self, payload):
        models = {row["external_no"]: row for row in await self.models()}
        if models.get(payload.embedding_model_no, {}).get("type") != "Embedding" or (
                payload.summary_model_no is not None and models.get(payload.summary_model_no, {}).get("type") != "KnowledgeQA"):
            raise AppException("请选择当前连接已配置的向量或摘要模型", status_code=422)
        body = {"name": payload.knowledge_base_name, "description": payload.description, "type": "document",
                "embedding_model_id": payload.embedding_model_no,
                "chunking_config": {"chunk_size": payload.chunk_size, "chunk_overlap": payload.chunk_overlap,
                                    "separators": ["\n\n", "\n", "。", " "]}}
        if payload.summary_model_no:
            body["summary_model_id"] = payload.summary_model_no
        qg_enabled = getattr(payload, "is_question_generation_enabled", True)
        qg_count = getattr(payload, "question_generation_count", DEFAULT_QUESTION_GENERATION_COUNT)
        if qg_enabled and payload.summary_model_no:
            body["question_generation_config"] = {"enabled": True, "question_count": qg_count}
        elif qg_enabled is False:
            body["question_generation_config"] = {"enabled": False}
        if payload.vision_model_no:
            if not supports_vision(models.get(payload.vision_model_no, {})):
                raise AppException("请选择当前连接已配置的视觉模型", status_code=422)
            body["vlm_config"] = {"enabled": True, "model_id": payload.vision_model_no}
        try:
            result = (await self.request("/knowledge-bases", payload=body)).get("data")
        except AppException:
            raise AppException("知识库创建结果未确认，请先刷新引擎目录检查后登记，勿直接重复创建", status_code=502) from None
        base_no = result.get("id") if isinstance(result, dict) else None
        if not isinstance(base_no, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", base_no):
            raise AppException("知识库创建结果未确认，请检查引擎目录后登记，勿重复创建", status_code=502)
        record = await self.base(base_no)
        if record.get("name") != payload.knowledge_base_name:
            raise AppException("知识库创建结果未确认，请检查引擎目录后登记", status_code=502)
        if payload.vision_model_no and not vision_model_matches(record, payload.vision_model_no):
            raise AppException("知识库已创建，但视觉模型未确认，请检查引擎目录后登记", status_code=502)
        return record

    async def edit_base(self, base_no, payload):
        current = await self.base(base_no)
        if base_snapshot(current) != payload.source_hash_snapshot:
            raise AppException("知识库已变化，请重新打开编辑后提交", status_code=409)
        description = current.get("description", "") if payload.description is None else payload.description
        embedding = payload.embedding_model_no or current.get("embedding_model_id")
        summary = payload.summary_model_no or current.get("summary_model_id")
        changed = ((payload.embedding_model_no is not None and embedding != current.get("embedding_model_id"))
                   or (payload.summary_model_no is not None and summary != current.get("summary_model_id")))
        current_vlm = current.get("vlm_config") or {}
        vision_enabled = payload.is_vision_enabled
        if vision_enabled is None and payload.vision_model_no:
            vision_enabled = True
        vision_no = payload.vision_model_no or current_vlm.get("model_id")
        vision_changed = vision_enabled is not None and (
            vision_enabled != (current_vlm.get("enabled") is True)
            or (vision_enabled and vision_no != current_vlm.get("model_id")))
        if changed or (vision_changed and vision_enabled):
            models = {row["external_no"]: row for row in await self.models()}
            if vision_changed and vision_enabled and not supports_vision(models.get(vision_no, {})):
                raise AppException("请选择当前连接已配置的视觉模型", status_code=422)
        if changed:
            if models.get(embedding, {}).get("type") != "Embedding" or models.get(summary, {}).get("type") != "KnowledgeQA":
                raise AppException("请选择当前连接已配置的向量和摘要模型", status_code=422)
            if (current.get("embedding_model_id") and embedding != current["embedding_model_id"]
                    and await self.base_has_documents(base_no)):
                raise AppException("知识库已有文档，不能更换向量模型；可以修改摘要模型或补齐尚未配置的模型", status_code=409)
            await self.request(f"/initialization/config/{base_no}", method="PUT",
                               payload=base_model_config(current, embedding, summary))
        body = {"name": payload.knowledge_base_name, "description": description}
        vision_chat_model = False
        if vision_changed:
            # WeKnora 整体替换视觉配置，保留已有的提示词与语言，不回传旧凭据。
            body["vlm_config"] = {key: current_vlm[key] for key in ("description_language", "custom_instructions") if key in current_vlm}
            body["vlm_config"]["enabled"] = vision_enabled
            if vision_enabled:
                body["vlm_config"]["model_id"] = vision_no
                vision_chat_model = models[vision_no]["type"] == "KnowledgeQA"
        path = f"/knowledge-bases/{base_no}"
        result = await self.request(path, method="PUT", payload=body, allow_legacy_vision_type=vision_chat_model)
        if result is None:
            # v0.8.3 的原生编辑器允许视觉对话模型，但通用库更新接口仍会拒绝该类型。
            if not summary:
                raise AppException("当前 WeKnora 版本需要库已配置摘要模型才能保存此视觉模型", status_code=422)
            config = base_model_config(current, embedding, summary)
            config["multimodal"] = {"enabled": True}
            config["vlm_config"] = body.pop("vlm_config")
            await self.request(f"/initialization/config/{base_no}", method="PUT", payload=config)
            if body != {"name": current.get("name"), "description": current.get("description", "")}:
                await self.request(path, method="PUT", payload=body)
        updated = await self.base(base_no)
        if updated.get("name") != payload.knowledge_base_name or updated.get("description", "") != description:
            raise AppException("知识库更新结果未确认，请刷新后检查", status_code=502)
        if changed and (updated.get("embedding_model_id") != embedding or updated.get("summary_model_id") != summary):
            raise AppException("知识库模型更新结果未确认，请刷新后检查", status_code=502)
        if vision_changed:
            confirmed = vision_model_matches(updated, vision_no) if vision_enabled else not (updated.get("vlm_config") or {}).get("enabled")
            if not confirmed:
                raise AppException("知识库多模态配置更新结果未确认，请刷新后检查", status_code=502)
        return updated

    async def base_has_documents(self, base_no):
        result = await self.request(f"/knowledge-bases/{base_no}/knowledge", params={"page": 1, "page_size": 1})
        return bool(rows(result)) or (isinstance(result.get("total"), int) and result["total"] > 0)

    async def sync_question_generation(
        self,
        base_no,
        *,
        enabled: bool,
        question_count: int = DEFAULT_QUESTION_GENERATION_COUNT,
        default_summary: str | None = None,
    ):
        """按连接默认配置幂等补齐已有知识库的 WeKnora 问题生成设置，不修改原有向量模型。"""
        current = await self.base(base_no)
        cur_qg = current.get("question_generation_config") or {}
        cur_enabled = cur_qg.get("enabled") is True
        cur_count = cur_qg.get("question_count")
        if cur_enabled == enabled and (not enabled or cur_count == question_count):
            return {"updated": False, "record": current}
        embedding = current.get("embedding_model_id") or ""
        summary = current.get("summary_model_id") or default_summary or ""
        if enabled and (not embedding or not summary):
            return {"updated": False, "skipped_reason": "知识库缺少向量或摘要模型", "record": current}
        if not embedding or not summary:
            return {"updated": False, "skipped_reason": "知识库缺少向量或摘要模型", "record": current}
        config = base_model_config(current, embedding, summary)
        next_qg = dict(config.get("questionGeneration") or {})
        next_qg["enabled"] = enabled
        if enabled:
            next_qg["questionCount"] = question_count
        config["questionGeneration"] = next_qg
        await self.request(f"/initialization/config/{base_no}", method="PUT", payload=config)
        updated = await self.base(base_no)
        return {"updated": True, "record": updated}

    async def document(self, document_no):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", document_no):
            raise AppException("外部文档编号无效")
        data = (await self.request(f"/knowledge/{document_no}")).get("data")
        if not isinstance(data, dict):
            raise AppException("知识引擎文档详情无效", status_code=502)
        return data

    async def verify_file_digest(self, document_no, expected_size, expected_hash):
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", document_no):
            raise AppException("外部文档编号无效")
        digest = hashlib.sha256()
        size = 0
        try:
            async with httpx.AsyncClient(timeout=60, follow_redirects=False, trust_env=False, transport=self.transport) as client:
                async with client.stream("GET", f"{self.base_url}/knowledge/{document_no}/download", headers=self.headers) as response:
                    if response.status_code != 200:
                        raise AppException("无法下载引擎原件进行发布核对，请检查引擎访问权限", status_code=502)
                    async for chunk in response.aiter_bytes(chunk_size=64 * 1024):
                        size += len(chunk)
                        if size > expected_size:
                            break
                        digest.update(chunk)
        except httpx.HTTPError:
            raise AppException("无法读取引擎原件，请稍后重新核对", status_code=502) from None
        if size != expected_size or digest.hexdigest() != expected_hash:
            raise AppException("引擎原件与审核原件不一致，不能关联该副本", status_code=409)

    async def document_metadata(self, document_bases: dict[str, str]):
        by_base = defaultdict(list)
        for document_no, base_no in document_bases.items():
            by_base[base_no].append(document_no)
        records = []
        # 指定知识库，让 WeKnora 按该库解析所属空间和权限；小批读取避免正文超过响应限额。
        for base_no, document_nos in by_base.items():
            for offset in range(0, len(document_nos), 20):
                selected = document_nos[offset:offset + 20]
                batch = rows(await self.request("/knowledge/batch", params={"ids": selected, "kb_id": base_no}))
                if any(row.get("id") not in selected for row in batch):
                    raise AppException("知识引擎返回了非请求文档的元数据", status_code=502)
                records.extend(batch)
        return {row["id"]: row for row in records}

    async def move_documents_to_folder(self, base_no, document_nos, folder_path):
        await self.request("/knowledge/folder", payload={
            "kb_id": base_no, "knowledge_ids": document_nos, "folder_path": folder_path,
        })

    async def create_document(self, base_no, *, payload=None, file=None, content=None, folder_path="", metadata=None):
        # 目标知识库只使用 ERP 登记；不接受任意上传地址或客户端指定的外部空间。
        await self.base(base_no)
        try:
            if file is None:
                result = await self.request(f"/knowledge-bases/{base_no}/knowledge/manual", payload={
                    "title": payload.document_name, "content": payload.content, "status": "publish",
                })
            else:
                result = await self.request(f"/knowledge-bases/{base_no}/knowledge/file", files={
                    "file": (file.original_file_name, content, file.content_type),
                    **({"fileName": (None, f"{folder_path}/{file.original_file_name}")} if folder_path else {}),
                    **({"metadata": (None, json.dumps(metadata))} if metadata else {}),
                })
        except AppException as error:
            if error.status_code == 409:
                raise
            raise AppException("文档导入未确认，可能已存在或上游未完成；请先同步目录核对后再试", status_code=502) from None
        data = result.get("data")
        document_no = data.get("id") if isinstance(data, dict) else None
        if not isinstance(document_no, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", document_no):
            raise AppException("文档创建结果未确认，请同步目录检查", status_code=502)
        record = await self.document(document_no)
        kind = "manual" if file is None else "file"
        if record.get("id") != document_no or record.get("knowledge_base_id") != base_no or record.get("type") != kind:
            raise AppException("文档创建来源校验失败，请同步目录检查", status_code=502)
        if file is None and (record.get("title") != payload.document_name or self.manual_content(record) != payload.content):
            raise AppException("新建 Markdown 内容未确认，请同步目录检查", status_code=502)
        if file is not None and record.get("file_name") != file.original_file_name:
            raise AppException("新建文件来源名称未确认，请同步目录检查", status_code=502)
        return record

    async def editable_document(self, document_no, base_no, snapshot):
        record = await self.document(document_no)
        if (record.get("id") != document_no or record.get("knowledge_base_id") != base_no
                or source_snapshot(record) != snapshot):
            raise AppException("文档来源已变化，请先同步目录后重新编辑", status_code=409)
        if record.get("parse_status") in {"pending", "processing", "running", "finalizing"}:
            raise AppException("文档正在解析，请完成后同步目录再编辑", status_code=409)
        return record

    @staticmethod
    def manual_content(record):
        if record.get("type") != "manual":
            raise AppException("上传文件和外部来源不支持在线修改标题或正文，请更新原件", status_code=422)
        metadata = record.get("metadata")
        content = metadata.get("content") if isinstance(metadata, dict) else None
        if not isinstance(content, str) or len(content) > MAX_MANUAL_CONTENT_CHARS:
            raise AppException(f"手工文档正文无效或超过 {MAX_MANUAL_CONTENT_CHARS:,} 个字符，请在知识引擎中编辑", status_code=422)
        return content

    async def edit_document(self, document_no, base_no, snapshot, title, content):
        record = await self.editable_document(document_no, base_no, snapshot)
        original = self.manual_content(record)
        payload = {"title": title, "content": original if content is None else content, "status": "publish"}
        path = f"/knowledge/manual/{document_no}"
        await self.request(path, method="PUT", payload=payload)
        updated = await self.document(document_no)
        if (updated.get("id") != document_no or updated.get("knowledge_base_id") != base_no
                or updated.get("title") != title
                or (content is not None and self.manual_content(updated) != content)):
            raise AppException("引擎更新结果未确认，请同步目录并检查原文", status_code=502)
        return updated

    async def verify_sources(self, expected):
        if not expected:
            return
        # 大量文档按小批核验，避免 GET URL 过长或完整正文超出响应限额。
        by_id = await self.document_metadata({document_no: base_no for document_no, (base_no, _) in expected.items()})
        # 同一引擎文档 ID 的外部修订继续可信；快照仅用于 ERP 编辑发布的冲突检测。
        for document_no, (base_no, _snapshot) in expected.items():
            record = by_id.get(document_no)
            if record is None:
                raise AppException("引擎文档已不存在，无法恢复访问；请在版本与审核中恢复已归档正文，或删除 ERP 登记", status_code=409)
            if (record.get("knowledge_base_id") != base_no
                    or record.get("parse_status") != "completed" or record.get("enable_status") != "enabled"):
                raise AppException("文档不存在、知识库归属不符或尚不可用，请检查引擎状态", status_code=409)

    async def search(self, question, allowed_documents: dict[str, str], limit):
        if not allowed_documents:
            return [], {"applied": False, "outcome": "empty_authorized_scope"}
        rerank = {"enabled": False}
        if self.connection.weknora_rerank_model_no:
            rerank = {"enabled": True, "model_id": self.connection.weknora_rerank_model_no, "top_k": limit}
        # 文档与知识库参数取并集：这里只发送文档编号，绝不补 knowledge_base_ids。
        body = await self.request("/knowledge-search", payload={"query": question, "knowledge_ids": list(allowed_documents), "match_count": limit, "rerank": rerank}, params={"resource_urls": "handle"})
        hits = rows(body)
        for hit in hits:
            document_no = hit.get("knowledge_id")
            if document_no not in allowed_documents or hit.get("knowledge_base_id") != allowed_documents[document_no]:
                raise AppException("知识引擎返回超出授权范围的来源，结果已阻断", status_code=502)
        metadata = body.get("meta")
        meta = metadata.get("rerank") if isinstance(metadata, dict) else None
        meta = meta if isinstance(meta, dict) else {}
        # 诊断只发布结构化状态，不透传上游报错、地址或任意自由文本。
        outcome = meta.get("outcome")
        diagnostic = {
            "applied": meta.get("applied") is True,
            "outcome": outcome if isinstance(outcome, str) and outcome in {
                "ok", "threshold_degraded", "fallback_top1", "all_below_threshold",
                "model_error", "model_unavailable", "no_model", "disabled", "no_candidates",
            } else "unknown",
        }
        if meta.get("model_id") == self.connection.weknora_rerank_model_no and self.connection.weknora_rerank_model_no:
            diagnostic["model_id"] = self.connection.weknora_rerank_model_no
        if isinstance(meta.get("model_source"), str) and meta["model_source"] in {"request", "tenant", "auto"}:
            diagnostic["model_source"] = meta["model_source"]
        for key in ("threshold", "effective_threshold", "top_score"):
            value = meta.get(key)
            if type(value) in (int, float) and math.isfinite(value):
                diagnostic[key] = value
        for key in ("candidate_count", "result_count"):
            value = meta.get(key)
            if type(value) is int and 0 <= value <= 100000:
                diagnostic[key] = value
        return hits[:limit], diagnostic

    async def read_chunk(self, document_no, base_no, snapshot, chunk_no):
        """核验来源后精确读取引用块，禁止返回其他文档或知识库的内容。"""
        await self.verify_sources({document_no: (base_no, snapshot)})
        body = await self.request(f"/chunks/by-id/{chunk_no}")
        chunk = body.get("data")
        if (not isinstance(chunk, dict) or chunk.get("id") != chunk_no
                or chunk.get("knowledge_id") != document_no or chunk.get("knowledge_base_id") != base_no):
            raise AppException("知识引擎引用来源校验失败，结果已阻断", status_code=502)
        return chunk

    async def read(self, document_no, base_no, snapshot, page, page_size):
        metadata = await self.document(document_no)
        if (metadata.get("id") != document_no or metadata.get("knowledge_base_id") != base_no
                or metadata.get("parse_status") != "completed" or metadata.get("enable_status") != "enabled"):
            raise AppException("文档不存在、知识库归属不符或尚不可用，请检查引擎状态", status_code=409)
        body = await self.request(f"/chunks/{document_no}", params={"page": page, "page_size": page_size})
        chunks = rows(body)
        if any(chunk.get("knowledge_id") != document_no or chunk.get("knowledge_base_id") != base_no for chunk in chunks):
            raise AppException("知识引擎正文来源校验失败，结果已阻断", status_code=502)
        total = body.get("total", len(chunks))
        if type(total) is not int or total < 0 or len(chunks) > page_size:
            raise AppException("知识引擎正文分页格式无效", status_code=502)
        return chunks, total
