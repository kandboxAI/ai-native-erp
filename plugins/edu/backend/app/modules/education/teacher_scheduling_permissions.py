"""本人排课设置权限契约。"""
MANAGE = "education:teacher-scheduling:manage"
ENTITIES = {"teacherScheduleProfile", "teacherUnavailable"}


def own_action(entity, action):
    return entity in ENTITIES and (action in {"create", "update"} or
                                   entity == "teacherUnavailable" and action == "delete")
