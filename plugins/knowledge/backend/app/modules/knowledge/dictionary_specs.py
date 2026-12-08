"""知识版本状态由本模块拥有，审批业务类型复用公共工作流字典。"""

DICTIONARIES = [
    {"dict_code": "kb_document_version_status", "dict_name": "知识文档版本状态", "scope": "global", "items": [
        ("generated", "业务生成归档"), ("draft", "草稿"), ("review", "审核中"), ("approved", "审核通过"),
        ("rejected", "审核驳回"), ("published", "已发布"), ("superseded", "已被取代"),
    ]},
    {"dict_code": "kb_document_publish_status", "dict_name": "知识文档发布任务状态", "scope": "global", "items": [
        ("idle", "未申请"), ("queued", "等待发布"), ("creating", "提交引擎中"),
        ("indexing", "等待解析"), ("complete", "发布完成"), ("failed", "发布失败"), ("uncertain", "结果待核对"),
    ]},
]
DICT_ITEMS = {"wf_business_type": [("kb_document_version", "知识文档版本审核")]}
