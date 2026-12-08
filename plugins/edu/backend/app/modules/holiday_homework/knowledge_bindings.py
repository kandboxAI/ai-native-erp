"""假期作业归档随布置班级的数据范围授权。"""
from sqlalchemy import false, or_
from sqlmodel import select
from app.modules.education.models import EduClass

from .models import HolidayBatchClass
from .repository import class_query

OWNER_KEY = "holiday_homework.assignment_class"


def assignment_class_scope(user, entity_id, org_id, *, for_write=False):
    if "edu" not in user.enabled_plugin_keys:
        return false()
    actions = ("create", "update") if for_write else ("teacher", "list")
    conditions = [
        HolidayBatchClass.class_id.in_(class_query(user, action).with_only_columns(EduClass.id))
        for action in actions
        if action == "teacher" or f"holiday_homework:{action}" in user.permissions
    ]
    return select(HolidayBatchClass.id).where(
        HolidayBatchClass.id == entity_id,
        HolidayBatchClass.org_id == org_id,
        or_(false(), *conditions),
    ).correlate_except(HolidayBatchClass).exists()


BINDINGS = {OWNER_KEY: assignment_class_scope}
