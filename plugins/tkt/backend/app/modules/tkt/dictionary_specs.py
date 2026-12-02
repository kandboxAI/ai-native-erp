DICTIONARIES = [
    {
        "dict_code": "tkt_ticket_status",
        "dict_name": "工单状态",
        "scope": "tenant",
        "items": [
            ("draft", "草稿"), ("open", "待受理"), ("assigned", "已分派"),
            ("in_progress", "处理中"), ("pending_review", "待验收"),
            ("completed", "已完成"), ("closed", "已关闭"),
            ("rejected", "已退回"), ("cancelled", "已取消"),
        ],
    },
    {
        "dict_code": "tkt_ticket_priority",
        "dict_name": "工单优先级",
        "scope": "tenant",
        "items": [("urgent", "紧急"), ("high", "高"), ("normal", "普通"), ("low", "低")],
    },
    {
        "dict_code": "tkt_ticket_role",
        "dict_name": "工单分配角色",
        "scope": "tenant",
        "items": [("owner", "负责人"), ("collaborator", "协作人"), ("reviewer", "验收人")],
    },
    {
        "dict_code": "tkt_ticket_event_type",
        "dict_name": "工单事件类型",
        "scope": "tenant",
        "items": [
            ("created", "创建"), ("assigned", "分派"), ("accepted", "受理"),
            ("progressed", "进度更新"), ("submitted", "提交验收"),
            ("reviewed", "验收"), ("reopened", "重新打开"),
            ("cancelled", "取消"), ("closed", "关闭"), ("auto_verified", "自动验收"),
        ],
    },
    {
        "dict_code": "tkt_automation_policy",
        "dict_name": "工单自动检查策略",
        "scope": "tenant",
        "items": [("advisory", "仅建议"), ("auto_complete", "允许自动完成"), ("human_required", "必须人工确认")],
    },
]

DICT_ITEMS = {"sys_module": [("ticket", "通用工单")]}
