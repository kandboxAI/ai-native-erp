"""只为经过知识授权 Service 的结果开放正文，沿用 Harness 的登录态与调用入口。"""

from pydantic import ValidationError

from app.modules.knowledge.schemas import (
    BaseOptionsOutput, BaseOptionsRequest, ContentOutput, CreatedDocumentOutput, ReadRequest,
    ReferenceOptionsOutput, ReferenceOptionsRequest, SearchOutput, SearchRequest, VersionStatusOutput, VersionStatusRequest,
)

KNOWLEDGE_CONTRACTS = {
    "/api/knowledge/search": SearchRequest.model_json_schema(),
    "/api/knowledge/read": ReadRequest.model_json_schema(),
    "/api/knowledge/version-status": VersionStatusRequest.model_json_schema(),
    "/api/knowledge/base-options": BaseOptionsRequest.model_json_schema(),
    "/api/knowledge/readable-base-options": BaseOptionsRequest.model_json_schema(),
    "/api/knowledge/readable-reference-options": ReferenceOptionsRequest.model_json_schema(),
}


def project_base_options(_body, response):
    try:
        return BaseOptionsOutput.model_validate(response).model_dump(mode="json")
    except ValidationError:
        return None


def project_reference_options(_body, response):
    try:
        return ReferenceOptionsOutput.model_validate(response).model_dump(mode="json")
    except ValidationError:
        return None


def project_created_document(response):
    """新建成功只返回后续查版本必需的稳定 ID，不返回标题、正文或凭据。"""
    if not isinstance(response, dict):
        return None
    try:
        return CreatedDocumentOutput.model_validate({
            "document_id": response.get("id"), "version_id": response.get("latest_version_id"),
            "status_code": response.get("version_status_code"),
        }).model_dump(mode="json")
    except ValidationError:
        return None


def project_search(_body, response):
    try:
        return SearchOutput.model_validate(response).model_dump(mode="json", exclude_none=True)
    except ValidationError:
        return None


def project_content(_body, response):
    try:
        return ContentOutput.model_validate(response).model_dump(mode="json", exclude_none=True)
    except ValidationError:
        return None


def project_version_status(_body, response):
    try:
        result = VersionStatusOutput.model_validate(response).model_dump(mode="json")
        if result["knowledge_base_id"] is None:
            result.pop("knowledge_base_id")
        return result
    except ValidationError:
        return None
