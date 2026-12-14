"""招生原始Excel字段契约：列表、核算表单、导出共享名称与顺序。

毕业学校按用户要求移至招生来源；年份由收费学年区分。
"""

_FIELDS = (
    ('row_no', 'NO', 'number', False),
    ('student_name', '姓名', 'text', False),
    ('gender_code', '性别', 'gender', False),
    ('class_name', '班级', 'text', False),
    ('major_name', '报读专业', 'text', False),
    ('student_status_code', '是否在校', 'student_status', False),
    ('billing_cycle_code', '按期/按年', 'cycle', True),
    ('tuition_standard_amount', '学费标准', 'amount', True),
    ('tuition_due_amount', '应收学费', 'amount', False),
    ('tuition_paid_amount', '已收学费金额', 'amount', True),
    ('voucher_amount', '奖券金额', 'amount', True),
    ('policy_waiver_amount', '学校政策减免金额', 'amount', True),
    ('teacher_offset_amount', '招生老师抵扣费用', 'amount', True),
    ('waiver_total_amount', '减免合计', 'amount', False),
    ('uniform_paid_amount', '已收校服款', 'amount', True),
    ('tuition_arrears_amount', '需补交学费', 'amount', False),
    ('homeroom_fee_amount', '班主任补贴', 'amount', True),
    ('recruitment_base_amount', '招生老师费用', 'amount', True),
    ('recruitment_paid_amount', '支付招生老师费用', 'amount', False),
    ('teacher_fee_deduction_amount', '招生老师再抵扣费用', 'amount', True),
    ('recruitment_fee_amount', '总费用', 'amount', False),
    ('recruitment_deduction_amount', '学校政策招生老师需减去费用', 'amount', True),
    ('actual_total_fee_amount', '需支付实际总费用', 'amount', False),
    ('remark', '备注', 'remark', True),
)

FIELDS = tuple(dict(key=key, label=label, kind=kind, editable=editable)
    for key, label, kind, editable in _FIELDS)
