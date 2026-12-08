"""学生请假演示数据（可重复执行）：按学号查找教务演示数据中的学生，找不到则跳过。

演示装载直接写入以管理员为申请人的班主任代填示例并启动审批流程，不代表管理员具有业务代请假资格（需已开通内置“学生请假审批”流程）。
"""

from __future__ import annotations

from datetime import timedelta


from app.auth.service import build_authenticated_user
from app.framework.datetime_local import local_now
from app.modules.user_profile.models import SysUser
from app.modules.workflow.runtime.service import workflow_runtime_service

from .integration import BUSINESS_TYPE, workflow_variables
from .models import EduLeaveRequest
from .repository import repository
from .service import leave_days_of

DEMO_ORDER = 45

DEMO_LEAVES = (
    {"request_no": "LV-DEMO-0001", "student_no": "STU20250001", "leave_type_code": "sick_leave", "reason": "感冒发热，居家休息", "offset_days": 0},
    {"request_no": "LV-DEMO-0002", "student_no": "STU20250002", "leave_type_code": "personal_leave", "reason": "办理证件", "offset_days": 1},
    {"request_no": "LV-DEMO-0003", "student_no": "STU20250003", "leave_type_code": "personal_leave", "reason": "家中有事", "offset_days": 2},
)


async def _admin_user(session, ctx):
    admin = await session.get(SysUser, ctx.admin_user_id)
    return await build_authenticated_user(
        {"sub": str(admin.auth_user_id), "tenant_id": str(ctx.tenant.id), "email": None}
    )


async def seed_demo(session, ctx) -> None:
    current_user = None
    for spec in DEMO_LEAVES:
        if await repository.get_by_request_no(session, spec["request_no"]) is not None:
            continue
        student = await repository.get_student_by_no(session, spec["student_no"])
        if student is None:
            print(f"  skip {spec['request_no']}: student {spec['student_no']} not found")
            continue
        klass = await repository.current_class(session, student.id)
        if klass is None:
            print(f"  skip {spec['request_no']}: student {spec['student_no']} has no class")
            continue
        current_user = current_user or await _admin_user(session, ctx)
        start = local_now().replace(hour=8, minute=30, second=0, microsecond=0) + timedelta(days=spec["offset_days"])
        end = start.replace(hour=17, minute=30)
        row = await repository.add(
            session,
            EduLeaveRequest(
                org_id=student.org_id,
                request_no=spec["request_no"],
                student_id=student.id,
                class_id=klass.id,
                class_name_snapshot=klass.class_name,
                leave_type_code=spec["leave_type_code"],
                from_at=start,
                to_at=end,
                leave_days=leave_days_of(start, end),
                reason=spec["reason"],
                applicant_type_code="homeroom",
                applicant_user_id=ctx.admin_user_id,
                status_code="draft",
                created_by=ctx.admin_user_id,
                updated_by=ctx.admin_user_id,
            ),
        )
        try:
            async with session.begin_nested():
                await workflow_runtime_service.start(
                    business_type_code=BUSINESS_TYPE,
                    business_id=row.id,
                    org_id=row.org_id,
                    variables=await workflow_variables(session, row.id),
                    current_user=current_user,
                    session=session,
                    start_comment="演示请假",
                )
        except Exception as exc:  # noqa: BLE001 未配置流程或审批人时只保留草稿
            print(f"  {spec['request_no']}: workflow not started ({exc})")
        print(f"  seeded student leave {spec['request_no']}")
