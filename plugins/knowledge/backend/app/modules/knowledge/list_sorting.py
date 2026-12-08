"""本模块拥有的列表展示排序声明，保留原有查询权限与数据范围。"""
from app.framework.db.list_sorting import DISPLAY_FIELDS, ListSortPolicy

LIST_FIELDS = DISPLAY_FIELDS | frozenset(
    """
    base_url connection_name document_name external_no file_name file_size is_active
    is_engine_baseline is_inherited knowledge_base_name latest_version_no name read_access
    user_id version_no weknora_rerank_model_no
    """.split()
)

LIST_SORT_POLICIES = (
    ListSortPolicy('GET', '/api/knowledge/document-page', fields=LIST_FIELDS),
)
