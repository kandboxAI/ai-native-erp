"""教育业务字段的校验提示标签。"""
FIELD_LABELS = {'log_type': '日志类型', 'photos': '现场照片', 'parent_summary': '家长摘要', 'parent_visible': '家长可见', 'expected_version': '记录版本', 'item_key': '督察项目', 'bucket': '督察账本', 'score': '分值', 'building': '楼栋', 'floor': '楼层', 'room_no': '房间号', 'room_id': '宿舍', 'bed_count': '床位数', 'bed_id': '床位', 'gender': '性别', 'student_ids': '学生名单', 'weekend_friday': '留宿周末', 'occupants': '查寝名单', 'version': '记录版本', 'date': '日期', 'session': '时段', 'action': '收发操作', 'token': '二维码', 'class_id': '班级', 'checked_at': '考勤时间', 'session_date': '考勤日期', 'session_type_code': '场次类型', 'attendance_status_code': '考勤状态', 'records': '考勤名单', 'remark': '备注', 'expected_updated_at': '记录版本', 'change_type_code': '变动类型', 'effective_date': '生效日期', 'reason': '事由', 'guardian_name': '监护人', 'guardian_mobile': '监护人电话', 'transfer_school': '拟转入学校', 'insurance_year': '保险年度', 'insurance_remark': '保险备注', 'student_id': '学生', 'org_id': '学校', 'student_no': '学号', 'full_name': '姓名', 'date_of_leaving': '离校日期', 'leaving_type': '离校类型', 'reason_for_leaving': '离校原因', 'destination': '去向', 'leaving_certificate_number': '毕业证号', 'title': '名称', 'category': '类别', 'level': '等级', 'issuer': '发证机关', 'issue_date': '获证日期', 'expiry_date': '有效期至', 'certificate_no': '证书编号', 'assessment_date': '评定日期', 'assessor': '评定人', 'type': '类型', 'company': '单位', 'position': '岗位', 'start_date': '开始日期', 'end_date': '结束日期', 'status': '状态', 'employment_id': '关联去向', 'exit_id': '离校申请', 'follow_date': '回访日期', 'method': '回访方式', 'content': '回访内容', 'visitor': '回访人', 'exam_date': '体检日期', 'conclusion': '体检结论', 'relation_code': '监护关系', 'guardian_id': '监护人', 'student_party_id': '学生', 'department': '办理科室', 'note': '意见'}

FIELD_LABELS.update({
    "holiday_name": "假期名称或通知标题",
    "title_template": "标题模板",
    "class_ids": "接收班级",
    "notice_kind_key": "通知类型",
    "send_mode_key": "发送方式",
    "notify_at": "发送时间",
    "send_time": "发送时间",
    "send_weekday": "发送星期",
    "send_month_day": "每月发送日",
    "schedule_start_date": "计划生效日期",
    "schedule_end_date": "计划结束日期",
    "holiday_start_date": "放假开始日期",
    "holiday_end_date": "放假结束日期",
    "safety_content": "通知正文",
    "student_target_ids": "指定学生",
    "guardian_student_target_ids": "指定家长",
})
