"""Notification scenes registered by the owning module."""
SCENES = [{'scene_key': 'repair_order.submitted', 'scene_name': '新设备报修', 'module_code': 'ticket', 'severity_code': 'important', 'description': '教职工提交设备报修后通知后勤处理人员', 'templates': {'in_app': {'title_template': '{title}', 'content_template': '{content}'}}, 'routes': [{'target_type_code': 'permission', 'permission_key': 'repair_order:handle', 'org_scope_code': 'event_organization'}]}, {'scene_key': 'repair_order.updated', 'scene_name': '维修工单进度', 'module_code': 'ticket', 'severity_code': 'normal', 'description': '维修受理、进度、外派、提交验收或驳回时通知上报人', 'templates': {'in_app': {'title_template': '{title}', 'content_template': '{content}'}}, 'routes': [{'target_type_code': 'actor', 'actor_key': 'reporter', 'org_scope_code': 'event_organization'}]}, {'scene_key': 'repair_order.result', 'scene_name': '维修验收结果', 'module_code': 'ticket', 'severity_code': 'normal', 'description': '上报人验收通过或退回后通知后勤处理人员', 'templates': {'in_app': {'title_template': '{title}', 'content_template': '{content}'}}, 'routes': [{'target_type_code': 'permission', 'permission_key': 'repair_order:handle', 'org_scope_code': 'event_organization'}]}]

# 待接单和待验收属于办理事项；结果及普通进度继续进入消息。
SCENES[0]["inbox_category"] = "todo"
SCENES.append({
    "scene_key": "repair_order.acceptance_requested", "scene_name": "设备报修待验收",
    "module_code": "ticket", "severity_code": "important", "inbox_category": "todo",
    "description": "维修完成后提醒原上报人核对并验收；待办创建不依赖通知开关",
    "templates": {"in_app": {"title_template": "{title}", "content_template": "{content}"}},
    "routes": [{"target_type_code": "actor", "actor_key": "reporter", "org_scope_code": "event_organization"}],
})
