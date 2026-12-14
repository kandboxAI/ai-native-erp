"""菜品口味调研通知场景。"""

SCENES = [
    {
        "scene_key": "canteen_survey.published",
        "scene_name": "菜品口味调研发布",
        "module_code": "edu_canteen",
        "severity_code": "important",
        "description": "菜品口味调研发布后通知调研学校或校区覆盖范围内的有效在校学生，接收人由业务服务校验并限定",
        "templates": {
            "in_app": {
                "title_template": "{title}",
                "content_template": "{content}",
            }
        },
        "routes": [
            {
                "target_type_code": "actor",
                "actor_key": "students",
                "org_scope_code": "none",
            }
        ],
    }
]


__all__ = ["SCENES"]
