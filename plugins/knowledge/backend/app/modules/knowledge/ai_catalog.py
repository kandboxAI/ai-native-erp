"""知识检索按库与文档授权解析精确文档范围；不发布管理原文或授权配置。"""

from app.framework.ai_catalog import AiProvider

PROVIDER = AiProvider(
    domain="knowledge",
    resources=(),
    read_routes=(("POST", "/api/knowledge/search"), ("POST", "/api/knowledge/read"), ("POST", "/api/knowledge/version-status"), ("POST", "/api/knowledge/base-options"), ("POST", "/api/knowledge/readable-base-options"), ("POST", "/api/knowledge/readable-reference-options"),
                 ("POST", "/api/knowledge/position-memory/read")),
    write_routes=(
        ("POST", "/api/knowledge/position-memory/update"),
        ("PUT", "/api/knowledge/documents/{item_id}/edit"),
        ("POST", "/api/knowledge/bases/{item_id}/documents/manual"),
        ("POST", "/api/knowledge/bases/{item_id}/documents/upload"),
        ("POST", "/api/knowledge/versions/{item_id}/submit"),
    ),
)
