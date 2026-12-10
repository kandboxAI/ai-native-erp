"""履职待办的每日汇总告知；消息中保留，具体处理仍进入业务待办。"""

SCENES = [{
    "scene_key": "edu_safe.duty_review.reminder",
    "scene_name": "一天八到履职核对提醒",
    "module_code": "student_affairs",
    "inbox_category": "message",
    "severity_code": "normal",
    "description": "每日将本人尚待核实的履职记录汇总为一条站内提醒，不按每项待办重复发送。",
    "templates": {"in_app": {"title_template": "{title}", "content_template": "{content}"}},
    "routes": [{"target_type_code": "actor", "actor_key": "homeroom_teacher"}],
}]
