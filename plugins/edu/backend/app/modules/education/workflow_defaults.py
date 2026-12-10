"""教育插件的内置审批模板；按教育模块开通。"""
from app.modules.workflow.design_models import (
    FlowDesignV3, AssigneeConfig, ApprovalNode, ExclusiveGatewayNode, ParallelGatewayNode,
    ConditionBranchV3, ConditionExpression,
)
STUDENT_LEAVE_APPROVE_PERMISSION = "leave:approve"

CLASS_HEAD_TEACHER_RELATION = "class_head_teacher"
GUARDIAN_CONSENT_NODE = "outing_guardian_consent"
GUARDIAN_CONSENT_RELATION = "student_leave_guardian_or_head_teacher"
OUTING_HEAD_APPROVAL_NODE = "outing_head"

def default_student_leave_design() -> FlowDesignV3:
    affairs = AssigneeConfig(type="permission", value=STUDENT_LEAVE_APPROVE_PERMISSION)
    head = AssigneeConfig(type="business_owner", value=CLASS_HEAD_TEACHER_RELATION)
    guardian = AssigneeConfig(type="business_owner", value=GUARDIAN_CONSENT_RELATION)
    return FlowDesignV3(
        process_name="学生请假审批",
        process_id="student_leave_process",
        nodes=[
            ExclusiveGatewayNode(
                id="gateway_leave_scope", name="请假范围", default_branch_id="branch_off_campus",
                branches=[
                    ConditionBranchV3(
                        id="branch_on_campus", name="校内请假",
                        condition=ConditionExpression(field="leave_scope_code", operator="eq", value="on_campus"),
                        nodes=[ApprovalNode(id="campus_head", name="班主任审批", assignee=head)],
                    ),
                    ConditionBranchV3(
                        id="branch_off_campus", name="外出请假",
                        nodes=[
                            ExclusiveGatewayNode(
                                id="gateway_outing_applicant", name="外出申请人", default_branch_id="branch_needs_guardian",
                                branches=[
                                    ConditionBranchV3(
                                        id="branch_parent_started", name="家长已发起",
                                        condition=ConditionExpression(field="applicant_type_code", operator="eq", value="parent"),
                                        nodes=[ApprovalNode(id="parent_started_head", name="班主任审批", assignee=head)],
                                    ),
                                    ConditionBranchV3(
                                        id="branch_needs_guardian", name="需家长同意",
                                        nodes=[
                                            ApprovalNode(id=GUARDIAN_CONSENT_NODE, name="家长同意确认", assignee=guardian),
                                            ApprovalNode(id=OUTING_HEAD_APPROVAL_NODE, name="班主任审批", assignee=head),
                                        ],
                                    ),
                                ],
                            ),
                            ApprovalNode(id="outing_affairs", name="学生科审批", assignee=affairs),
                        ],
                    ),
                ],
            ),
        ],
    )


def default_student_leave_extension_design() -> FlowDesignV3:
    return FlowDesignV3(process_name="学生续假审批", process_id="student_leave_extension_process", nodes=[
        ApprovalNode(id="extension_head_teacher", name="班主任审批",
                     assignee=AssigneeConfig(type="business_owner", value=CLASS_HEAD_TEACHER_RELATION)),
    ])


def default_registration_change_design() -> FlowDesignV3:
    reviewers = (
        ("head", "班主任", CLASS_HEAD_TEACHER_RELATION),
        ("affairs", "学生科", "student_affairs"),
        ("education", "教务科", "academic_office"),
        ("finance", "财务科", "finance"),
    )
    return FlowDesignV3(
        process_name="学籍变更审批",
        process_id="registration_change_process",
        nodes=[
            ParallelGatewayNode(id="status_review", name="四方并行审批", branches=[
                ConditionBranchV3(id=f"status_branch_{key}", name=label, nodes=[
                    ApprovalNode(id=f"status_{key}", name=f"{label}审批",
                                 assignee=AssigneeConfig(type="business_owner", value=owner)),
                ]) for key, label, owner in reviewers
            ]),
            ApprovalNode(id="status_principal", name="校长审批",
                         assignee=AssigneeConfig(type="business_owner", value="principal")),
        ],
    )

def default_student_exit_asset_check_design() -> FlowDesignV3:
    """学生离校资产核查：由学生当前班级的班主任审批是否允许进入退房复查。"""
    return FlowDesignV3(
        process_name="学生离校资产核查审批",
        process_id="student_exit_asset_check_process",
        nodes=[
            ApprovalNode(
                id="user_task_head_teacher",
                name="班主任审批",
                assignee=AssigneeConfig(
                    type="business_owner", value=CLASS_HEAD_TEACHER_RELATION
                ),
            )
        ],
    )

def default_schedule_review_design() -> FlowDesignV3:
    return FlowDesignV3(process_name="课表版本与课次变更审批", process_id="education_schedule_review_process",
        nodes=[ApprovalNode(id="schedule_review", name="教务审核", assignee=AssigneeConfig(
            type="permission", value="education:schedule:approve"))])


def default_schedule_release_design() -> FlowDesignV3:
    return FlowDesignV3(process_name="课表发布审批",process_id="education_schedule_release_process",
        nodes=[ApprovalNode(id="release_review",name="审核课表",assignee=AssigneeConfig(
            type="permission",value="education:schedule:approve"))])


def default_student_league_design() -> FlowDesignV3:
    return FlowDesignV3(process_name="入团申请审批", process_id="student_league_process", nodes=[
        ApprovalNode(id="league_head_teacher", name="班主任审批",
                     assignee=AssigneeConfig(type="business_owner", value=CLASS_HEAD_TEACHER_RELATION)),
        ApprovalNode(id="league_committee", name="团委审批",
                     assignee=AssigneeConfig(type="business_owner", value="league_committee")),
    ])


DEFAULT_DESIGNS = {
    "student_league": default_student_league_design,
    "education_calendar_adjustment": lambda: FlowDesignV3(process_name="学期停课与调休审批",process_id="education_calendar_adjustment_process",
        nodes=[ApprovalNode(id="calendar_review",name="审核学校日期安排",assignee=AssigneeConfig(type="permission",value="education:schedule:approve"))]),
    "education_schedule_release": default_schedule_release_design,
    "education_schedule_review": default_schedule_review_design,
    "student_exit": lambda: FlowDesignV3(process_name="学生离校审批", process_id="student_exit_process", nodes=[
        ApprovalNode(id="exit_manager", name="负责人审批", assignee=AssigneeConfig(type="initiator_leader")),
    ]),
    "student_leave": default_student_leave_design,
    "student_leave_extension": default_student_leave_extension_design,
    "registration_change": default_registration_change_design,
    "student_exit_asset_check": default_student_exit_asset_check_design,
}

BUILTIN_DEFINITIONS = [
    {"definition_no": "student_league", "definition_name": "入团申请审批",
     "business_type_code": "student_league", "description": "班主任、团委依次审批学生本人提交的入团申请"},
    {"definition_no": "student_leave_extension", "definition_name": "学生续假审批",
     "business_type_code": "student_leave_extension", "description": "关联已批准且未销假的原请假单，仅由班主任一级审批，批准后延长有效结束时间"},
    {"definition_no":"education_calendar_adjustment","definition_name":"学期停课与调休审批",
     "business_type_code":"education_calendar_adjustment","description":"独立审批学校日期安排，保留原因与原安排，禁止自审和改写历史日期"},
    {"definition_no": "education_schedule_release", "definition_name": "课表发布审批",
     "business_type_code": "education_schedule_release", "description": "整版替换当前学期课表；申请人与审核人分离"},
    {"definition_no": "education_schedule_review", "definition_name": "课表版本与课次变更审批",
     "business_type_code": "education_schedule_review", "description": "批准真实冻结及校历；独立授权且禁止自审"},
    {
        "definition_no": "student_exit_asset_check",
        "definition_name": "学生离校资产核查审批",
        "business_type_code": "student_exit_asset_check",
        "description": "班主任审批通过后进入后勤个人物品与宿舍资产复查",
    },
    {"definition_no": "registration_change", "definition_name": "学籍变更审批", "business_type_code": "registration_change", "description": "班主任、学生科、教务科、财务科并行审批，全部通过后交校长审批；退学、转学获批后进入离校联办"},
    {
        "definition_no": "student_leave",
        "definition_name": "学生请假审批",
        "business_type_code": "student_leave",
        "description": "校内请假由班主任审批；外出请假先确认家长同意，再由班主任、学生科审批，家长本人发起时从班主任开始",
    },
]
