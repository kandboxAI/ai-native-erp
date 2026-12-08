"""学生档案导出字段映射（不连业务库）。"""
from uuid import uuid4

from app.modules.education.student_archive_export import campus_status, commute_flag, remark_of


def test_campus_status_priority():
    assert campus_status(registration_status="enrolled", student_status="enrolled", on_leave=True) == "请假"
    assert campus_status(registration_status="enrolled", student_status="enrolled", on_leave=False) == "在校"
    assert campus_status(registration_status="suspended", student_status="suspended", on_leave=False) == "保留学籍"
    assert campus_status(registration_status="withdrawn", student_status="left", on_leave=False) == "流失"
    assert campus_status(registration_status="transferred_out", student_status="left", on_leave=False) == "流失"
    assert campus_status(registration_status="graduated", student_status="graduated", on_leave=False) == "已毕业"


def test_commute_flag_from_archive_residence():
    assert commute_flag("寄宿") == "否"
    assert commute_flag("走读") == "是"
    assert commute_flag(None) == ""


def test_remark_from_flex_or_empty():
    assert remark_of({"flex_form": {"remark": " 重点关注 "}}) == "重点关注"
    assert remark_of({"remark": "备注A"}) == "备注A"
    assert remark_of({"id": str(uuid4())}) == ""
