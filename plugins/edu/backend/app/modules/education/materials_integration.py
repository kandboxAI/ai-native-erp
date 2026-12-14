"""历史教材领用的教务去向，在统一申领详情中只读展示。"""
from app.modules.inventory_requisition.detail_extension import register_detail_extension
from . import materials_repository as repository


async def detail_fields(session, request, user):
    # inv 在调用前按原申请人或管理权限校验整张申请；此处只读取该申请的一对一教务扩展。
    issue = await repository.issue_for_request(session, request.id)
    if issue is None:
        return []
    return [{"label": label, "value": str(value)} for label, value in (
        ("领用班级", issue.class_name_snapshot), ("对应课程", issue.course_name_snapshot),
        ("发放人数", issue.student_count), ("接收人", issue.receiver_name),
    ) if value is not None and value != ""]


register_detail_extension("edu", detail_fields)
