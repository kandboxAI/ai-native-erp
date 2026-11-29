# -*- coding: utf-8 -*-
"""目标数据库（重建后）的数据字典定义。

列 DSL：  字段|类型|中文名|标记|说明
  类型：uuid  ref:<表>  code:<字典>  no  key  name  title  text  str<n>  date  ts  money  qty  rate  int  bool  json  time  url  vector
  标记：R 必填  U 唯一（租户 schema 内；public 表为全局）  O 组织内唯一  P 个人信息  C 机密  S 快照
表：T(表名, 中文名, 领域, 分类, 粒度, 档案, 说明, 列, 选项...)
  coordinate 为 numeric(10,7)，经纬度单位为度。
  档案：auth / auth_log / master(含软删除) / txn / log / append
每个租户一个 schema（t_<租户编号>），业务表不含 tenant_id。
"""

import json
from pathlib import Path

_core_dict_path = Path(__file__).resolve().parents[4] / "backend/app/modules/dictionary/core_dicts.json"
_ethnicity_items = next(
    spec["items"] for spec in json.loads(_core_dict_path.read_text(encoding="utf-8"))
    if spec["dict_code"] == "md_ethnicity"
)

DOMAINS = [
    ("location", "物理位置", "跨业务共享的位置树与必填坐标；由 inv 内部位置模块维护，资产、仓库、巡查引用。"),
    ("auth", "登录认证与租户目录", "登录账号、认证记录与租户目录。只有这一组表位于 `public`；其余都在租户 schema 中，每个租户一个（`t_<租户编号>`，本地默认 `t_edu`）。一个登录账号可以进入多个租户。"),
    ("org", "组织", "本租户的组织树（集团 → 学校 → 校区）、部门、系统参数。几乎所有业务数据都通过 `org_id` 归属到某个学校或校区。"),
    ("rbac", "用户与权限", "租户内用户、角色、权限、菜单。代码只判断权限；角色是学校配置的权限组合。"),
    ("dict", "数据字典", "所有 `_code` 字段的取值都来自这里。每个租户 schema 一份；内置项由平台定义，学校可以在允许扩展的字典中增加自己的取值。"),
    ("person", "人员与主体", "一个人终身一条人员记录；学生、教师、监护人是这个人在不同场合的身份。证件与银行信息单独存放。"),
    ("calendar", "学年与教学资源", "学年、学期、节次、教室、专业、课程，是教学业务的基础维度。"),
    ("student", "学生与学籍", "学生在某所学校的在校身份、学籍与学籍异动。同一人在集团内不同学校各有一个在校身份。"),
    ("class", "班级", "班级、班级专业、班级成员（带有效期）、班主任任职（带有效期）。"),
    ("teacher", "教师", "教师身份、可教课程、排课配置、不可排时间。"),
    ("schedule", "开课与课表", "每学期每班开哪些课、谁来教、课表方案与条目、调代课。"),
    ("attendance", "考勤与请假", "点名场次、考勤结果、学生请假。"),
    ("score", "考试与成绩", "考试、成绩登记单、成绩、成绩等级规则、成绩修改历史。"),
    ("guardian", "监护与家校", "监护人、监护关系（关联人员，升学后不变）、家校绑定申请。"),
    ("evaluation", "评教与满意度", "听评课与学生满意度调查。"),
    ("admission", "招生", "招生计划、名额、线索、跟进、报名、录取。"),
    ("fee", "收费", "收费项目与标准、账单、减免、收款、退费。"),
    ("inventory", "物资与库存", "物料主数据、供应商、仓库、统一库存（余额 + 流水）、统一库存单据。"),
    ("asset", "资产与设备", "设备维修、报废处置及其过程留痕。"),
    ("workflow", "审批流程", "流程定义与版本、流程实例、审批任务、审批记录、抄送。"),
    ("notify", "通知与公告", "公告、通知场景与模板、站内通知、接收人、渠道绑定、投递日志。"),
    ("audit", "审计与集成", "操作日志、事件出站。"),
    ("ai", "AI 资源检索", "租户内审核资源的向量索引版本、定义与活动指针；只保存元数据向量，不保存业务记录或聊天。"),
]

DICTS = {
    # 系统
    "auth_tenant_plugin_provisioning_status": ("租户能力包开通状态", "global", "pending:待开通;installing:开通中;ready:已就绪;failed:开通失败"),
    "sys_org_type": ("组织类型", "global", "group:集团;school:学校;campus:校区"),
    "sys_data_scope": ("数据范围", "global", "all:全部;organization:本组织;department:本部门;self:本人;related:关联关系（如班主任与本班学生、家长与子女）"),
    "sys_org_access_mode": ("组织访问方式", "global", "primary_only:仅主组织;assigned:授权的组织;all:全部组织"),
    "sys_user_org_access_type": ("组织授权类型", "global", "primary:主组织;assigned:额外授权"),
    "sys_menu_type": ("菜单类型", "global", "directory:目录;menu:菜单;button:按钮"),
    "sys_open_target": ("打开方式", "global", "self:当前页;blank:新窗口;iframe:内嵌"),
    "sys_miniapp_portal": ("小程序门户", "global", "student:学生;parent:家长;teacher:教师;staff:科室;principal:校长"),
    "sys_module": ("系统模块", "global", "system:系统管理;education:教务;student_affairs:学生事务;admission:招生;fee:收费;inventory:物资;workflow:审批;notify:通知;knowledge:企业知识库"),
    "sys_setting_group": ("参数分组", "global", "security:安全;notify:通知;education:教务;fee:收费;inventory:物资;ai:智能体"),
    "sys_value_type": ("参数值类型", "global", "string:文本;number:数值;boolean:是否;json:结构化"),
    # 主数据
    "md_party_type": ("主体类型", "global", "person:自然人;organization:机构"),
    "md_gender": ("性别", "global", "male:男;female:女;unknown:未说明"),
    "md_ethnicity": ("民族", "global", ";".join(f"{code}:{name}" for code, name in _ethnicity_items)),
    "md_identity_type": ("证件类型", "global", "id_card:居民身份证;passport:护照;hk_macao_pass:港澳居民来往内地通行证;taiwan_pass:台湾居民来往大陆通行证;residence_permit:外国人永久居留身份证"),
    "md_contact_type": ("联系方式类型", "global", "mobile:手机;phone:固定电话;email:邮箱;wechat:微信;home_address:家庭住址;household_address:户籍地址"),
    "md_contact_purpose": ("联系方式用途", "global", "notify:接收通知;emergency:紧急联系;general:一般联系"),
    "md_organization_type": ("外部机构类型", "global", "school:学校;enterprise:企业;government:政府机关;supplier:供应商;other:其他"),
    "md_unit": ("计量单位", "global", "piece:件;box:箱;pack:包;set:套;ream:令;bottle:瓶;kg:千克;meter:米"),
    "md_currency": ("币种", "global", "CNY:人民币"),
    "md_settlement_method": ("结算方式", "tenant", "bank_transfer:银行转账;cash:现金;online:线上支付"),
    "md_settlement_cycle": ("结算周期", "tenant", "per_order:按单;monthly:月结;quarterly:季结"),
    # 人事（招生身份复用任职类型字典，不在招生域重复定义）
    "hr_employee_type": ("员工类型", "tenant", "regular:正式;contract:合同制;part_time:兼职;intern:实习;dispatched:劳务派遣;rehired:返聘"),
    # 学年与资源
    "edu_slot_type": ("节次类型", "tenant", "class:上课;self_study:自习;break:课间;activity:活动"),
    "edu_room_type": ("场地类型", "tenant", "classroom:普通教室;computer_lab:机房;training_room:实训室;playground:操场;hall:礼堂"),
    "edu_course_type": ("课程类型", "tenant", "professional:专业课;public:公共基础课;activity:活动课;self_study:自习"),
    "edu_study_mode": ("学习形式", "tenant", "full_time:全日制;part_time:非全日制;enterprise:校企合作"),
    # 学生与学籍
    "edu_student_status": ("学生在校状态", "global", "enrolled:在校;suspended:休学;left:已离校;graduated:已毕业"),
    "edu_registration_status": ("学籍状态", "global", "enrolled:在籍;suspended:休学;transferred_out:转出;withdrawn:退学;graduated:毕业"),
    "edu_registration_change_type": ("学籍异动类型", "global", "suspend:休学;resume:复学;transfer_class:转班;transfer_major:转专业;transfer_out:转出;transfer_in:转入;withdraw:退学;graduate:毕业"),
    "edu_grad_asset_check_status": ("离校资产核查状态", "global", "pending_homeroom:待班主任审批;homeroom_rejected:班主任退回;pending_inspection:待后勤或宿管复查;rectification_required:待整改;cleared:已核查通过;cancelled:已取消"),
    "edu_grad_asset_check_result": ("离校资产核查结果", "global", "passed:正常通过;passed_with_record:记录问题后通过;rectification_required:需要整改"),
    "edu_grad_asset_check_source": ("离校资产核查项目来源", "global", "template:核查模板;inventory_lend:库存借用;manual:人工补录;dorm_shared:宿舍共享资产"),
    "edu_grad_asset_check_item_category": ("离校资产核查项目类别", "tenant", "key:钥匙;access_card:门禁卡;textbook:教材;tool:工具;uniform:校服;inventory_item:库存借用物品;dorm_shared:宿舍共享资产;other:其他"),
    "edu_grad_asset_check_line_result": ("离校资产核查明细结果", "global", "pending:待核查;returned:已归还;normal:正常;damaged:损坏;missing:缺失;waived:记录后放行"),
    "edu_grad_asset_check_event": ("离校资产核查操作类型", "global", "created:创建;homeroom_approved:班主任通过;homeroom_rejected:班主任退回;inspected:现场复查;rectification_required:要求整改;cleared:核查通过;cancelled:取消"),
    # 班级
    "edu_class_type": ("班级类型", "tenant", "administrative:行政班;teaching:教学班"),
    "edu_class_member_role": ("班级成员角色", "tenant", "student:学生;monitor:班长;league_secretary:团支书;committee:班委"),
    # 教师与课表
    "edu_teacher_type": ("教师类型", "tenant", "full_time:专任;part_time:兼职;enterprise:企业导师;external:外聘"),
    "edu_teacher_title": ("教师职称", "tenant", "none:无;junior:初级;intermediate:中级;senior:高级;professor:正高级"),
    "edu_employment_status": ("任职状态", "tenant", "probation:试用;active:在职;resigned:离职"),
    "edu_education_level": ("学历", "global", "high_school:高中及以下;junior_college:大专;bachelor:本科;master:硕士;doctor:博士"),
    "edu_teacher_capability": ("课程能力", "tenant", "primary:主讲;qualified:可讲;substitute:可代课"),
    "edu_teacher_role": ("任课角色", "tenant", "lead:主讲;assistant:协助"),
    "edu_delivery_mode": ("授课方式", "tenant", "offline:线下;online:线上;online_joint:线上联班"),
    "edu_offering_target_scope": ("授课对象范围", "global", "whole_class:整班;major_group:专业方向组"),
    "edu_offering_status": ("开课计划状态", "global", "draft:草稿;ready:已确认;disabled:已停用"),
    "edu_schedule_plan_status": ("课表方案状态", "global", "draft:草稿;published:已发布;archived:已归档"),
    "edu_schedule_entry_source": ("课表条目来源", "global", "manual:手工;automatic:自动排课;adjustment:调整;import:导入"),
    "edu_week_pattern": ("周次规则", "global", "every:每周;odd:单周;even:双周"),
    "edu_scheduling_rule_type": ("排课规则类型", "global", "hard:硬约束;soft:软约束"),
    "edu_schedule_change_type": ("调代课类型", "global", "swap:调课;substitute:代课;self_study:改自习"),
    "edu_schedule_change_status": ("调代课状态", "global", "draft:草稿;pending_counterpart:待对方确认;pending_approval:待审批;approved:已通过;rejected:已驳回;withdrawn:已撤回"),
    # 考勤请假
    "edu_attendance_session_type": ("点名类型", "tenant", "class:课堂;morning_reading:早读;evening_study:晚自习;activity:活动;dormitory:宿舍"),
    "edu_attendance_status": ("考勤结果", "global", "present:出勤;late:迟到;early_leave:早退;absent:缺勤;on_leave:请假"),
    "edu_attendance_record_source": ("考勤登记来源", "global", "teacher:教师登记;homeroom:班主任登记;correction:考勤修正;legacy:历史登记;manual:人工登记"),
    "edu_attendance_review_status": ("考勤核实状态", "global", "open:待核实;processing:处理中;closed:已关闭"),
    "edu_attendance_review_issue": ("考勤核验异常类型", "global", "unexcused:无请假缺勤;late:迟到;early_leave:早退;conflict:登记冲突"),
    "edu_attendance_review_conclusion": ("考勤核验结论", "global", "verified:异常属实;corrected:登记错误已修正;leave:已审批请假;other:其他已处理;source_resolved:原异常已消除"),
    "edu_attendance_review_action": ("考勤核验处理动作", "global", "created:生成任务;assign:分派任务;followup:核实跟进;contact:记录家长联系;close:关闭任务;reopen:人工重开;reopened:依据变化重开;auto_closed:异常消除关闭;source_changed:依据变化"),
    "edu_leave_type": ("请假类型", "tenant", "sick_leave:病假;personal_leave:事假;public_leave:公假;other:其他"),
    "edu_leave_status": ("请假状态", "global", "draft:草稿;submitted:待审批;approved:已批准;rejected:已驳回;cancelled:已撤销;returned:已销假"),
    "edu_leave_applicant_type": ("请假申请人类型", "global", "student:学生本人;parent:家长;homeroom:班主任代填"),
    # 考试成绩
    "edu_exam_type": ("考试类型", "tenant", "midterm:期中;final:期末;monthly:月考;makeup:补考;quiz:随堂测验"),
    "edu_exam_scope": ("考试范围", "global", "school:全校;grade:年级;class:班级"),
    "edu_score_sheet_status": ("成绩单状态", "global", "draft:草稿;pending_review:待审核;published:已发布;returned:已退回;withdrawn:已撤回"),
    "edu_score_sheet_source": ("成绩来源", "global", "manual:手工录入;import:导入"),
    "edu_score_level": ("成绩等级", "tenant", "excellent:优秀;good:良好;pass:及格;fail:不及格"),
    # 监护
    "edu_guardian_relation": ("监护关系", "global", "father:父亲;mother:母亲;grandparent:祖父母或外祖父母;other_relative:其他亲属;other:其他"),
    "edu_binding_status": ("家校绑定状态", "global", "pending_review:待审核;effective:已生效;rejected:已驳回;unbound:已解绑;expired:已过期"),
    # 评教满意度
    "edu_evaluation_type": ("听评课类型", "tenant", "academic_supervision:教学督导;leadership:领导听课;peer:同行互评"),
    "edu_evaluation_task_status": ("听评课任务状态", "global", "draft:草稿;pending_evaluation:待评课;evaluating:评课中;pending_review:待审核;approved:已通过;returned:已退回;voided:已作废"),
    "edu_evaluation_assignment_status": ("评课记录状态", "global", "pending_evaluation:待评课;evaluating:评课中;pending_review:待审核;approved:已通过;returned:已退回;voided:已作废"),
    "edu_survey_status": ("调查状态", "global", "draft:草稿;published:进行中;closed:已结束;cancelled:已取消"),
    "edu_survey_identity_mode": ("提交方式", "global", "real_name:实名;anonymous:匿名"),
    "edu_satisfaction_rating": ("满意度", "global", "very_satisfied:非常满意;satisfied:满意;dissatisfied:不满意;very_dissatisfied:非常不满意"),
    "edu_lesson_plan_task_status": ("教案检查任务状态", "global", "draft:草稿;published:进行中;closed:已结束"),
    "edu_lesson_plan_requirement_status": ("应交教案状态", "global", "pending:待提交;submitted:已提交;rejected:未通过"),
    "edu_homework_task_status": ("作业收集任务状态", "global", "published:收集中;closed:已截止"),
    "edu_homework_recipient_status": ("学生作业任务状态", "global", "pending:未提交;submitted:已提交;reviewed:已批阅"),
    "edu_homework_score_level": ("作业评价等级", "tenant", "excellent:优秀;good:良好;pass:合格;revise:需订正"),
    "edu_homeroom_ledger_type": ("班主任考核账本类型", "global", "quant:班级量化;routine:常规工作"),
    "edu_homeroom_record_source": ("班主任考核登记来源", "global", "pc:管理端;mobile:小程序"),
    "edu_homeroom_category": ("班主任类别", "tenant", "unassigned:未设置;full_time_first:专职班主任（首班）;part_time:兼职班主任"),
    "edu_homeroom_performance_level": ("班主任绩效档次", "global", "A:A档;B:B档;C:C档"),
    # 招生
    "edu_adm_residence_type": ("招生意向住宿类型", "global", "boarding:寄宿;day:走读"),
    "edu_adm_category": ("招生类别", "global", "unified:统招生;independent:单招生"),
    "adm_campaign_status": ("招生计划状态", "global", "draft:草稿;active:进行中;closed:已结束"),
    "adm_channel": ("招生渠道", "tenant", "school_visit:进校宣讲;referral:老生推荐;online:网络咨询;open_day:开放日;agent:合作机构;walk_in:自行到访"),
    "adm_lead_status": ("线索状态", "global", "new:新线索;contacted:已联系;visited:已到校;applied:已报名;offered:已录取;enrolled:已报到;lost:流失"),
    "adm_follow_up_type": ("跟进方式", "tenant", "phone:电话;visit:到校参观;home_visit:家访;message:微信或短信"),
    "adm_application_status": ("报名状态", "global", "submitted:已报名;reviewing:审核中;approved:审核通过;rejected:未通过;cancelled:已取消"),
    "adm_offer_status": ("录取状态", "global", "offered:已录取;enrolled:已报到;declined:放弃"),
    # 收费
    "fee_item_type": ("收费项目类型", "tenant", "tuition:学费;accommodation:住宿费;textbook:教材费;agency:代收费;other:其他"),
    "fee_billing_cycle": ("计费周期", "tenant", "academic_year:学年;term:学期;month:月;once:一次性"),
    "fee_bill_status": ("账单状态", "global", "unpaid:未缴;partially_paid:部分缴纳;paid:已缴清;waived:已免除;refunded:已退费;voided:已作废"),
    "fee_waiver_type": ("减免类型", "tenant", "financial_aid:助学减免;scholarship:奖学抵扣;policy:政策免除;other:其他"),
    "fee_pay_method": ("缴费方式", "tenant", "wechat:微信;alipay:支付宝;bank_transfer:银行转账;cash:现金;pos:刷卡"),
    "fee_payment_status": ("收款状态", "global", "pending:待确认;succeeded:已到账;failed:失败;voided:已作废"),
    "fee_refund_status": ("退费状态", "global", "pending_approval:待审批;approved:已批准;refunded:已退款;rejected:已驳回"),
    "fee_approval_status": ("审批状态", "global", "pending_approval:待审批;approved:已批准;rejected:已驳回"),
    # 库存
    "inv_stock_status": ("库存状态", "global", "available:可用;lent:借出;quarantine:待检;blocked:冻结;defective:不合格"),
    "inv_stock_direction": ("库存方向", "global", "in:入库;out:出库;move:调拨;status:状态转换;adjust:调整"),
    "inv_stock_order_status": ("库存单据状态", "global", "draft:草稿;submitted:待审批;approved:已审批;confirmed:已确认;voided:已作废"),
    "inv_material_requisition_status": ("物资领用申请状态", "global", "pending_review:待前置审批;submitted:待审批;approved:待发放;rejected:已驳回;issued:已发放;withdrawn:已撤回;pending_receipt:待签收;receipt_exception:收货异常;received:已签收"),
    "inv_requisition_receipt_exception_type": ("领用收货异常类型", "global", "shortage:少发;wrong_item:错发;damaged:破损;not_received:未收到"),
    "inv_material_requisition_event_type": ("物资领用申请操作类型", "global", "submit:提交;review:前置审批通过;review_reject:前置审批驳回;review_transfer:转交前置审批;approve:审批通过;reject:驳回;withdraw:撤回;issue:发放;receive:确认收货;receipt_exception:收货异常;resolve_exception:异常处理"),
    "inv_handling_method": ("报损处理方式", "tenant", "scrap:报废;repair:维修;return_supplier:退回供应商;other:其他"),
    "inv_source_doc_type": ("上游业务单据类型", "global", "pur_order:采购订单;inv_requisition:领用申请;inv_lend_request:借用申请;mes_work_order:生产工单"),
    "inv_transaction_type": ("库存流水方向", "global", "in:入库;out:出库;move:移位;status:状态转换;adjust:调整"),
    "inv_requisition_status": ("物资领用申请状态", "global", "pending_review:待前置审批;submitted:待审批;approved:待发放;rejected:已驳回;issued:已发放;withdrawn:已撤回"),
    "inv_requisition_event_type": ("物资领用操作类型", "global", "submit:提交;review:前置审批通过;review_reject:前置审批驳回;review_transfer:转交前置审批;approve:审批通过;reject:驳回;withdraw:撤回;issue:发放"),
    "md_location_type": ("物理位置类型", "tenant", "campus:校区;area:区域;building:建筑;floor:楼层;room:房间;point:具体点位;outdoor:室外场地"),
    "md_coordinate_system": ("位置坐标系", "global", "gcj02:GCJ-02;wgs84:WGS84;bd09:BD-09"),
    # 资产设备
    "asset_management_mode": ("资产登记方式", "global", "individual:单件登记;batch:按数量登记"),
    "asset_acquisition_source": ("资产登记来源", "global", "historical:历史盘点补录;donation:受赠直接登记;direct_delivery:验收后直接交付;stock_receipt:仓库收货登记;stock_opening:期初库存人工关联"),
    "asset_type": ("资产类型", "tenant", "furniture:家具;equipment:设备;instrument:器材;dormitory_facility:宿舍设施;teaching_equipment:教学设备;it_equipment:信息化设备;other:其他"),
    "asset_status": ("资产状态", "global", "in_use:在用;idle:闲置;maintenance:维修中;pending_disposal:待报废处置;disposed:已报废"),
    "asset_location_type": ("资产位置类型", "tenant", "campus:校区;building:楼栋;floor:楼层;room:房间;training_room:实训室;dormitory:宿舍;office:办公室;warehouse:仓库;public_area:公共区域;other:其他"),
    "asset_change_event_type": ("资产变更类型", "global", "created:建档;updated:信息修改;registration_confirmed:登记确认;registration_voided:登记作废;quantity_adjusted:数量调整;transfer_out:调拨出;transfer_in:调拨入;handover:责任移交;transfer:位置调拨;status_changed:状态变更"),
    "asset_change_source_type": ("资产变更来源类型", "global", "manual:人工操作;asset_handover:资产交接;repair_order:维修工单;asset_disposal:报废处置;stock_order_line:库存明细"),
    "asset_registration_status": ("资产登记确认状态", "global", "pending_confirmation:待确认;confirmed:已登记;voided:已作废"),
    "asset_handover_source_type": ("资产交接来源类型", "global", "manual:人工发起;teacher_offboarding:教师离职交接"),
    "asset_handover_status": ("资产交接单状态", "global", "draft:草稿;awaiting_receipt:待接收;completed:已完成;voided:已作废"),
    "asset_handover_line_status": ("资产交接明细状态", "global", "pending:待接收;rejected:已拒收;received:已接收"),
    "asset_handover_disposition": ("资产交接处理方式", "global", "transfer_teacher:移交接任教师;return_logistics:退回后勤"),
    "asset_device_category": ("设备资产类别", "tenant", "teaching:教学设备;office:办公设备;it:信息化设备;utilities:水电设施;furniture:门窗家具;security:消防安防;other:其他"),
    "asset_disposal_status": ("设备报废处置状态", "global", "pending_disposal:待处置;disposed:已处置;voided:已作废"),
    "asset_disposal_method": ("设备报废处置方式", "tenant", "recycle:回收;destroy:销毁;transfer:移交;other:其他"),
    # 工作流
    "wf_business_type": ("审批业务类型", "tenant", "student_leave:学生请假;student_leave_extension:学生续假;student_exit:学生离校;student_exit_asset_check:学生离校资产核查;schedule_change:调代课;score_change:成绩修改;fee_waiver:收费减免;fee_refund:退费;inventory_order:库存单据;registration_change:学籍异动;edu_att_review:缺勤核验"),
    "wf_definition_version_status": ("流程版本状态", "global", "draft:草稿;published:已发布;offline:已下线"),
    "wf_ai_analysis_status": ("待办AI分析状态", "global", "not_applicable:未接入;pending:待分析;processing:分析中;succeeded:已生成;failed:分析失败"),
    "wf_instance_status": ("流程实例状态", "global", "running:进行中;completed:已完成;rejected:已驳回;cancelled:已撤销"),
    "wf_task_status": ("审批任务状态", "global", "pending:待处理;completed:已处理;cancelled:已取消"),
    "wf_assignee_type": ("审批人类型", "global", "user:指定用户;department_manager:部门负责人;business_owner:业务负责人;initiator_leader:发起人上级;permission:拥有权限的用户;starter:发起人本人;starter_select:发起人自选"),
    "wf_approval_mode": ("多人审批方式", "global", "single:单人;any:任一人通过;all:全部通过"),
    "wf_task_outcome": ("审批结果", "global", "approved:同意;rejected:驳回;returned:退回"),
    "wf_action": ("审批动作", "global", "submit:提交;approve:同意;reject:驳回;return:退回;transfer:转办;add_sign:加签;withdraw:撤回;cc:抄送;comment:评论"),
    "wf_cc_type": ("抄送对象类型", "global", "user:用户;department_manager:部门负责人;business_owner:业务负责人;initiator_leader:发起人上级;permission:拥有权限的用户;starter:发起人本人;starter_select:发起人自选"),
    "wf_read_status": ("阅读状态", "global", "unread:未读;read:已读"),
    # 通知
    "ntf_notice_type": ("公告类型", "tenant", "notice:通知;announcement:公告"),
    "ntf_notice_status": ("公告状态", "global", "draft:草稿;published:已发布;offline:已下线"),
    "ntf_target_type": ("接收对象类型", "global", "all:全部;role:角色;user:用户;permission:权限;actor:业务相关人"),
    "ntf_severity": ("重要程度", "global", "normal:普通;important:重要;urgent:紧急"),
    "ntf_channel": ("通知渠道", "global", "in_app:站内信;wechat_service:微信服务号;wechat_miniapp_subscribe:小程序订阅消息;sms:短信;email:邮件"),
    "ntf_fallback_policy": ("渠道降级策略", "global", "none:不降级;all:全部渠道"),
    "ntf_route_org_scope": ("通知组织范围", "global", "none:不限;event_organization:事件所属组织"),
    "ntf_notification_status": ("通知状态", "global", "created:已创建;cancelled:已取消"),
    "ntf_recipient_status": ("阅读状态", "global", "unread:未读;read:已读;archived:已归档"),
    "ntf_delivery_status": ("投递状态", "global", "pending:待发送;sent:已发送;failed:失败;skipped:已跳过"),
    "ntf_provider": ("通知服务商", "global", "wechat:微信;aliyun_sms:阿里云短信;smtp:邮件服务"),
    "ntf_event_status": ("事件处理结果", "global", "processed:已处理;skipped:已跳过;failed:失败"),
    # 审计集成
    "audit_action": ("操作类型", "global", "create:新增;update:修改;delete:删除;submit:提交;approve:审批;export:导出;import:导入;login:登录"),
    "audit_target_type": ("操作对象类型", "global", "user:用户;role:角色;student:学生;class:班级;score:成绩;leave_request:请假;fee_bill:账单;stock_order:库存单据;score_sheet:成绩单;lesson_evaluation:评课;survey:问卷"),
    "int_event_type": ("事件类型", "global", "leave_approved:请假已批准;score_published:成绩已发布;bill_created:账单已生成;stock_confirmed:库存单据已确认"),
    "int_outbox_status": ("出站状态", "global", "pending:待发送;published:已发送;failed:失败;dead:死信"),
}

T_ = []
def T(name, label, domain, kind, grain, profile, desc, cols, org=True, schema="edu", unique=None, rules=None, time_field=None, owner=None, notes=None, source=None, checks=None, on_delete=None, unique_constraints=False):
    T_.append(dict(name=name, label=label, domain=domain, kind=kind, grain=grain, profile=profile, desc=desc,
                   cols=cols.strip(), org=org, schema=schema, unique=unique or [], rules=rules or [],
                   time_field=time_field, owner=owner, notes=notes or [], source=source,
                   checks=checks or [], on_delete=on_delete or {}, unique_constraints=unique_constraints))

# ───────────────────────── 登录认证（public） ─────────────────────────
T("auth_user", "登录账号", "auth", "entity", "一个可以登录的账号（全局唯一，不属于任何租户）", "auth",
  "统一登录的账号。登录成功后，进入哪个租户、看到哪些数据，由该租户 schema 中的租户内用户 `sys_user` 决定。", """
email|str255|登录邮箱|PU|全局唯一
mobile|str32|登录手机号|PU|全局唯一
password_hash|str255|密码哈希|C|只供认证服务读取
is_active|bool|是否启用|R|停用后不能登录
is_email_verified|bool|邮箱是否已验证|R|
password_changed_at|ts|最近改密时间||
is_password_change_required|bool|下次登录必须改密|R|
failed_login_count|int|连续登录失败次数|R|达到阈值后锁定
locked_until|ts|锁定截止时间||
""", org=False, schema="public", source="users")
T("auth_identity", "外部身份", "auth", "entity", "一个账号绑定的一个外部登录身份", "auth",
  "微信、企业微信等外部身份与登录账号的绑定，用于扫码或一键登录。", """
auth_user_id|ref:auth_user|登录账号|R|
provider|code:ntf_provider|身份提供方|R|
appid|str128|应用 ID|R|
external_user_no|str128|外部用户标识|RP|如微信 openid
unionid|str128|微信 unionid|P|
""", org=False, schema="public")
T("auth_password_history", "密码历史", "auth", "log", "一次密码设置", "auth_log",
  "用于“不得与最近 N 次密码相同”的校验。", """
auth_user_id|ref:auth_user|登录账号|R|
password_hash|str255|历史密码哈希|RC|
""", org=False, schema="public")
T("auth_tenant", "租户", "auth", "dimension", "一个租户（一个教育集团或一所学校）", "auth",
  "租户目录。每个租户的业务数据在自己的 schema 中（`schema_name`），不同租户互不可见；登录时据此切换 schema。", """
tenant_no|str32|租户编号|RU|小写字母、数字、下划线；schema 名为 t_<租户编号>
tenant_name|name|租户名称|R|
schema_name|str63|租户 schema|RU|如 t_edu；创建后不修改
is_active|bool|是否启用|R|停用后该租户的用户不能登录
""", org=False, schema="public")
T("auth_tenant_plugin", "租户启用的能力包", "auth", "bridge", "某个租户对某个能力包的启用状态", "auth",
  "租户级能力包开通记录；ready 且 is_active 才允许请求，停用保留业务数据。", """
tenant_id|ref:auth_tenant|所属租户|R|删除租户时级联删除
plugin_key|str64|能力包稳定标识|R|与 plugin.toml 的 key 一致
installed_version|str32|最近成功开通的代码版本||迁移修订以租户 alembic_version 为准
provisioning_status_code|code:auth_tenant_plugin_provisioning_status|开通状态|R|pending、installing、ready、failed
is_active|bool|是否启用|R|只有 ready 且启用时开放入口
enabled_at|ts|最近一次启用时间||
last_error_type|str64|最近开通失败的异常类别||不包含连接串、凭据或个人信息
""", org=False, schema="public", unique=[("tenant_id", "plugin_key")])
T("auth_membership", "账号可进入的租户", "auth", "bridge", "一个账号可以进入的一个租户", "auth",
  "登录后供用户选择进入哪个租户。由开通、停用租户内用户的流程同步维护。", """
auth_user_id|ref:auth_user|登录账号|R|
tenant_id|ref:auth_tenant|租户|R|
last_entered_at|ts|最近进入时间||
is_active|bool|是否可进入|R|
""", org=False, schema="public", unique=[("auth_user_id", "tenant_id")])
T("auth_login_log", "登录日志", "auth", "log", "一次登录尝试", "auth_log",
  "成功和失败的登录都记录。", """
auth_user_id|ref:auth_user|登录账号||登录失败且账号不存在时为空
login_name|str128|登录名|P|用户输入的邮箱或手机号
ip_address|str64|IP 地址|P|
user_agent|text|终端信息||
is_success|bool|是否成功|R|
message|text|结果说明||
""", org=False, schema="public", time_field="created_at", source="login_logs")

# ───────────────────────── 组织 ─────────────────────────
T("sys_org", "组织", "org", "dimension", "组织树中的一个节点（集团、学校或校区）", "master",
  "本租户内部的组织架构。教学数据的 `org_id` 指向校区；只有一个校区的学校，校区即学校本身。", """
org_no|no|组织编号|RU|
org_name|name|组织名称|R|
org_type_code|code:sys_org_type|组织类型|R|
parent_id|ref:sys_org|上级组织||
contact_name|str64|联系人|P|
contact_phone|str32|联系电话|P|
province|str64|省||
city|str64|市||
district|str64|区县||
address|str255|详细地址||
sort_no|int|排序||
is_active|bool|是否启用|R|
remark|text|备注||
""", org=False, source="organizations")
T("sys_department", "部门", "org", "dimension", "一个部门（如教务科、学生科、教研组）", "master",
  "部门树；负责人引用租户内用户。", """
department_no|no|部门编号|RO|
department_name|name|部门名称|R|
parent_id|ref:sys_department|上级部门||
manager_user_id|ref:sys_user|部门负责人||
sort_no|int|排序||
is_active|bool|是否启用|R|
remark|text|备注||
""", source="departments")
T("sys_setting", "系统参数", "org", "entity", "一个系统参数", "master",
  "代码读取的系统参数，`setting_key` 由代码定义，创建后不可修改。", """
setting_key|key|参数标识|RU|代码中引用，如 password_min_length
setting_name|name|参数名称|R|
setting_value|str2048|参数值||
value_type_code|code:sys_value_type|值类型|R|
setting_group_code|code:sys_setting_group|参数分组||
description|str512|说明||
is_active|bool|是否启用|R|
""", org=False, source="system_settings")

# ───────────────────────── 用户与权限 ─────────────────────────
T("sys_user", "租户内用户", "rbac", "entity", "一个登录账号在一个租户中的用户身份", "master",
  "用户进入租户后的身份：所属组织、部门、角色都挂在这里。姓名、电话等人员信息在 `md_person`（经 `md_person.user_id` 关联）。", """
auth_user_id|ref:auth_user|登录账号|R|跨 schema 引用 `public.auth_user`；本租户内唯一
display_name|name|显示名称|RP|
avatar_url|url|头像||
department_id|ref:sys_department|所属部门||
org_access_mode_code|code:sys_org_access_mode|组织访问方式|R|
is_active|bool|是否启用|R|
""", unique=[("auth_user_id",)], source="user_profiles")
T("sys_user_org", "用户可访问的组织", "rbac", "bridge", "一个用户被授权访问的一个组织", "txn",
  "用户除主组织外还能访问的组织（如集团管理人员访问多个校区）。", """
user_id|ref:sys_user|用户|R|
access_type_code|code:sys_user_org_access_type|授权类型|R|
is_primary|bool|是否主组织|R|
""", unique=[("user_id", "org_id")], source="user_profile_organizations")
T("sys_role", "角色", "rbac", "entity", "一个角色", "master",
  "角色是学校配置的权限与数据范围组合。代码不按角色名判断；内置管理员角色以 `is_builtin` 防止删除，数据范围为全部、拥有全部权限。", """
role_no|no|角色编号|RU|
role_name|name|角色名称|R|
description|text|说明||
data_scope_code|code:sys_data_scope|数据范围|R|
is_builtin|bool|是否内置|R|内置角色不可删除
is_active|bool|是否启用|R|
""", org=False, source="roles")
T("sys_user_role", "用户角色", "rbac", "bridge", "一个用户拥有的一个角色", "txn", "", """
user_id|ref:sys_user|用户|R|
role_id|ref:sys_role|角色|R|
""", org=False, unique=[("user_id", "role_id")], source="user_roles")
T("sys_permission", "权限", "rbac", "entity", "一个功能权限点", "master",
  "权限由代码定义，开通租户时从模板生成；接口按 `permission_key` 校验。", """
permission_key|key|权限标识|RU|如 leave:approve
permission_name|name|权限名称|R|
module_code|code:sys_module|所属模块|R|
is_active|bool|是否启用|R|
""", org=False, source="permissions")
T("sys_role_permission", "角色权限", "rbac", "bridge", "一个角色拥有的一个权限", "txn", "", """
role_id|ref:sys_role|角色|R|
permission_id|ref:sys_permission|权限|R|
data_scope_code|code:sys_data_scope|数据范围||为空时取角色的数据范围
""", org=False, unique=[("role_id", "permission_id")], source="role_permissions")
T("sys_menu", "菜单", "rbac", "entity", "管理端的一个菜单、目录或按钮", "master",
  "菜单每个租户一份，`menu_key` 对应前端页面组件。", """
menu_key|key|菜单标识|RU|
menu_name|name|菜单名称|R|
menu_type_code|code:sys_menu_type|菜单类型|R|
parent_id|ref:sys_menu|上级菜单||
path|str255|路由路径||
component|str255|页面组件||
icon|str128|图标||
permission_id|ref:sys_permission|所需权限||
is_external|bool|是否外链|R|
external_url|url|外链地址||
open_target_code|code:sys_open_target|打开方式||
sort_no|int|排序||
is_visible|bool|是否显示|R|
is_active|bool|是否启用|R|
remark|text|备注||
""", org=False, source="system_menus")
T("sys_role_menu", "角色菜单", "rbac", "bridge", "一个角色可见的一个菜单", "txn", "", """
role_id|ref:sys_role|角色|R|
menu_id|ref:sys_menu|菜单|R|
""", org=False, unique=[("role_id", "menu_id")], source="role_menus")
T("sys_user_favorite", "用户菜单收藏", "rbac", "bridge", "一个租户用户收藏的一个管理端菜单", "txn",
  "用户只能收藏当前角色授权菜单树中启用、可见、非外链且可直接打开的叶子页面；`sort_no` 保存用户拖拽后的展示顺序。", """
user_id|ref:sys_user|收藏用户|R|
menu_id|ref:sys_menu|收藏菜单|R|
sort_no|int|收藏展示顺序|R|从 0 开始
""", org=False, unique=[("user_id", "menu_id"), ("user_id", "sort_no")])
T("sys_miniapp_menu", "小程序菜单", "rbac", "entity", "小程序某个门户中的一个菜单项", "master", "", """
portal_code|code:sys_miniapp_portal|门户|R|
menu_key|key|菜单标识|R|门户内唯一
menu_name|name|菜单名称|R|
group_key|key|分组标识||
group_name|name|分组名称||
path|str512|页面路径||
sort_no|int|排序||
is_active|bool|是否启用|R|
""", org=False, unique=[("portal_code", "menu_key")], source="miniapp_menus")
T("sys_user_miniapp_favorite", "用户小程序常用菜单", "rbac", "bridge", "一个租户用户固定的一个小程序入口", "txn",
  "用户只能选择当前角色已授权、已启用且可直接打开的小程序菜单；数量不设业务上限，`sort_no` 保存用户调整后的首页展示顺序。", """
user_id|ref:sys_user|收藏用户|R|
miniapp_menu_id|ref:sys_miniapp_menu|小程序菜单|R|
sort_no|int|常用菜单展示顺序|R|从 0 开始
""", org=False, unique=[("user_id", "miniapp_menu_id"), ("user_id", "sort_no")])
T("sys_role_miniapp_menu", "角色小程序菜单", "rbac", "bridge", "一个角色在小程序中可见的一个菜单", "txn", "", """
role_id|ref:sys_role|角色|R|
miniapp_menu_id|ref:sys_miniapp_menu|小程序菜单|R|
""", org=False, unique=[("role_id", "miniapp_menu_id")], source="role_miniapp_menus")

# ───────────────────────── 数据字典 ─────────────────────────
T("sys_dict", "字典", "dict", "dimension", "一个字典（如“请假类型”）", "master",
  "每个租户 schema 一份完整字典。内置字典由平台定义，开通租户时生成、升级时同步。", """
dict_code|str64|字典编码|R|如 edu_leave_type；字典表自身豁免“_code 引用字典”规则
dict_name|name|字典名称|R|
description|text|说明||
is_tenant_extensible|bool|学校可否扩展|R|是否允许学校增加自己的字典项
is_active|bool|是否启用|R|
""", org=False, unique=[("dict_code",)], source="dictionaries")
T("sys_dict_item", "字典项", "dict", "dimension", "字典中的一个取值", "master",
  "业务表 `_code` 字段存的就是 `item_code`。内置项由平台定义，学校自己增加的项 `is_builtin` 为否。", """
dict_id|ref:sys_dict|所属字典|R|
item_code|str64|取值编码|R|小写英文，业务表中保存的值
item_name|name|取值名称|R|界面显示的中文
sort_no|int|排序||
is_builtin|bool|是否内置|R|平台定义的内置项不可删除，只能停用
is_active|bool|是否启用|R|
remark|text|备注||
""", org=False, unique=[("dict_id", "item_code")], source="dictionary_items")

# ───────────────────────── 人员与主体 ─────────────────────────
T("md_party", "主体", "person", "entity", "一个参与业务的主体（自然人或机构）", "master",
  "人员和外部机构的共同父表。", """
party_type_code|code:md_party_type|主体类型|R|
display_name|name|显示名称|R|
is_active|bool|是否有效|R|
""", org=False)
T("md_person", "人员", "person", "entity", "一个人（终身一条）", "master",
  "子类型表，主键为 `party_id`。学生、教师、监护人都通过 `party_id` 关联到这里。", """
full_name|name|姓名|RP|
gender_code|code:md_gender|性别||
birth_date|date|出生日期|P|
ethnicity_code|code:md_ethnicity|民族|P|
native_place|str128|籍贯|P|
user_id|ref:sys_user|租户内用户||有账号的人才有；本租户内唯一
photo_file_id|uuid|照片文件|P|引用文件中心
""", org=False, notes=["主键为 `party_id`（引用 `md_party.id`），不是 `id`。"])
T("md_person_pii", "人员身份信息", "person", "entity", "一个人的一种证件（personal identity information）", "master",
  "人员身份信息（personal identity information）：证件类机密信息，单独授权。AI 和报表不可读取。", """
party_id|ref:md_person|人员|R|
identity_type_code|code:md_identity_type|证件类型|R|
identity_no|str64|证件号（明文）|C|居民身份证录入、导入及精确匹配使用
identity_no_encrypted|text|证件号（密文）|C|保留旧数据
identity_no_hash|str128|证件号哈希|C|保留旧数据
identity_no_masked|str64|证件号（脱敏）|C|如 3501**********1234
""", org=False, unique=[("identity_type_code", "identity_no_hash"), ("identity_type_code", "identity_no")])
T("md_person_contact", "人员联系方式", "person", "entity", "一个人的一个联系方式", "master",
  "一人可有多个手机号、住址等；登录手机号在 `public.auth_user`，与这里含义不同。", """
party_id|ref:md_person|人员|R|
contact_type_code|code:md_contact_type|联系方式类型|R|
contact_value|str512|联系方式|RP|
contact_value_hash|str128|联系方式哈希||按手机号查人用
purpose_code|code:md_contact_purpose|用途||
is_primary|bool|是否主要联系方式|R|
is_verified|bool|是否已验证|R|
verified_at|ts|验证时间||
""", org=False)
T("md_organization", "外部机构", "person", "entity", "一个与业务往来的外部机构", "master",
  "生源学校、实习企业、供应商等外部机构；不是本租户的组织架构（那是 `sys_org`）。子类型表，主键为 `party_id`。", """
legal_name|name|法定名称|R|
credit_no|str64|统一社会信用代码||
organization_type_code|code:md_organization_type|机构类型|R|
""", org=False, notes=["主键为 `party_id`（引用 `md_party.id`）。"])
T("hr_employee_bank_account", "员工银行账户", "person", "entity", "一名员工的一个收款账户", "master",
  "机密信息，单独授权，加密存储。", """
party_id|ref:md_person|人员|R|
account_name|str128|户名|RC|
account_no_encrypted|text|账号（密文）|RC|
account_no_masked|str64|账号（脱敏）|C|
bank_name|str128|开户行|C|
is_primary|bool|是否主要账户|R|
""", org=False, source="user_profiles（银行字段）")

# ───────────────────────── 学年与教学资源 ─────────────────────────
T("edu_academic_year", "学年", "calendar", "dimension", "一个学年", "master", "", """
academic_year_no|no|学年编号|RO|如 2026-2027
start_date|date|开始日期|R|
end_date|date|结束日期|R|
""")
T("edu_term", "学期", "calendar", "dimension", "一个学期", "master",
  "“本学期”统一指本组织 `is_current = true` 的学期。", """
academic_year_id|ref:edu_academic_year|学年|R|
term_name|name|学期名称|R|如 2026 秋季学期
term_no|int|学期序号|R|1 或 2
start_date|date|开始日期|R|
end_date|date|结束日期|R|
teaching_weeks|int|教学周数||
is_current|bool|是否当前学期|R|同一组织同时只有一个当前学期
is_active|bool|是否启用|R|
""", unique=[("org_id", "academic_year_id", "term_no")], time_field="start_date", source="edu_terms")
T("edu_time_slot", "节次", "calendar", "dimension", "一天中的一个节次", "master", "", """
slot_name|name|节次名称|R|如 第一节
sort_no|int|排序|R|
start_time|time|开始时间|R|
end_time|time|结束时间|R|
slot_type_code|code:edu_slot_type|节次类型|R|
is_schedulable|bool|是否可排课|R|
is_teaching|bool|是否计入课时|R|
is_shown_in_timetable|bool|是否在课表显示|R|
is_active|bool|是否启用|R|
""", source="edu_time_slots")
T("edu_room", "教室场地", "calendar", "entity", "一个教室或场地", "master", "", """
room_no|no|场地编号|RO|
room_name|name|场地名称|R|
room_type_code|code:edu_room_type|场地类型|R|
capacity|int|容纳人数||
is_active|bool|是否启用|R|
""", source="edu_rooms")
T("edu_major", "专业", "calendar", "dimension", "一个专业", "master", "", """
major_no|no|专业编号|RO|
major_name|name|专业名称|R|
department_id|ref:sys_department|所属系部||
is_active|bool|是否启用|R|
""", source="edu_majors")
T("edu_course", "课程", "calendar", "dimension", "一门课程", "master", "", """
course_no|no|课程编号|RO|
course_name|name|课程名称|R|
major_id|ref:edu_major|所属专业||公共课为空
course_type_code|code:edu_course_type|课程类型|R|
required_room_type_code|code:edu_room_type|课程要求场地类型||空值沿用原机房实训要求
is_lab_required|bool|是否需要机房或实训室|R|
default_consecutive_periods|int|默认连排节数||
is_active|bool|是否启用|R|
""", source="edu_courses")

# ───────────────────────── 学生与学籍 ─────────────────────────
T("edu_student", "学生（在校身份）", "student", "entity", "一个人在一所学校的在校身份；同一人在不同学校各一行", "master",
  "角色表：以 `id` 为主键，`party_id` 关联人员。班级、考勤、请假、成绩、收费都关联这里的 `id`（即 `student_id`）。", """
portrait_scope_revision|int|画像取数范围修订号|R|默认0；人工调整纳入范围后递增
party_id|ref:md_person|人员|R|
student_no|no|学号|RO|本校编号
admission_date|date|入学日期||
is_work_study|bool|是否参加勤工俭学||班主任津贴按统计日在班且在籍的学生统计；已标记学生同时计入在校人数和勤工俭学人数
status_code|code:edu_student_status|在校状态|R|
""", unique=[("org_id", "student_no"), ("party_id", "org_id")])
T("edu_registration", "学籍", "student", "entity", "一个在校身份从入学到离校的一条学籍", "master",
  "学籍状态只能经学籍异动改变。", """
student_id|ref:edu_student|学生|R|
registration_no|no|全国学籍号||通常终身不变，可关联同一人在各校的记录
cohort|int|届（入学年份）|R|如 2024
major_id|ref:edu_major|专业||
study_years|int|学制（年）||
study_mode_code|code:edu_study_mode|学习形式||
status_code|code:edu_registration_status|学籍状态|R|
valid_from|date|生效日期|R|
valid_to|date|失效日期||为空表示至今有效
""", time_field="valid_from")
T("edu_registration_change", "学籍异动", "student", "fact", "一次学籍异动", "txn", "", """
registration_id|ref:edu_registration|学籍|R|
change_type_code|code:edu_registration_change_type|异动类型|R|
effective_date|date|生效日期|R|
from_class_id|ref:edu_class|原班级||
to_class_id|ref:edu_class|新班级||
from_major_id|ref:edu_major|原专业||
to_major_id|ref:edu_major|新专业||
reason|text|原因|P|
wf_instance_id|ref:wf_instance|审批实例||
status_code|code:fee_approval_status|审批状态|R|
""", time_field="effective_date")
T("edu_grad_exit", "学生离校联办", "student", "fact", "一个学生的一次离校联办申请", "master",
  "现有学生档案业务表；状态和类型字段仍使用历史字段名，由后续相关整改统一转换为字典编码字段。", """
student_id|ref:edu_student|学生|R|
date_of_leaving|date|离校日期|R|
leaving_type|str32|离校类型|R|历史字段
destination|str255|离校去向||
leaving_certificate_number|str128|离校证明编号||
reason_for_leaving|text|离校原因|R|
status|str32|联办状态|R|历史字段
""")
T("edu_grad_exit_refund", "离校退费关联", "student", "fact", "一张离校单关联的一张应收退费单", "master",
  "退款独立跟进；edu_grad_exit_task.is_refund_required 为旧联办核定字段，保留历史但不用于 student_exit 审批放行，该历史任务表不在本设计字典范围。", """
student_id|ref:edu_student|学生|R|
exit_id|ref:edu_grad_exit|离校单|R|
refund_id|uuid|退费单|RU|实际外键 ar_refund.id；AR 当前模型不在此历史字典范围
request_key|uuid|客户端提交幂等键|R|同一离校单内唯一；不复用为实体主键
""", on_delete={"exit_id": "restrict", "student_id": "restrict"})
T("edu_grad_asset_check", "离校资产核查", "student", "fact", "一个离校申请对应的一次后勤资产核查", "txn",
  "班主任审批后，由宿管或后勤复查个人领用物品和宿舍共享资产。", """
exit_id|ref:edu_grad_exit|学生离校申请|RU|
student_id|ref:edu_student|学生|R|
class_id|ref:edu_class|提交时所在班级||
class_name_snapshot|name|班级名称快照|S|
dorm_assignment_id|uuid|提交时有效住宿分配||实际模型外键为 edu_dorm_assignment.id；该住宿表不在当前设计态字典范围
dorm_room_snapshot|str255|宿舍房间快照|S|
has_dormitory_assignment|bool|是否需要宿舍复查|R|
status_code|code:edu_grad_asset_check_status|核查状态|R|
result_code|code:edu_grad_asset_check_result|核查结果||
wf_instance_id|ref:wf_instance|班主任审批流程实例||
homeroom_approved_at|ts|班主任审批通过时间||
homeroom_approved_by|ref:sys_user|班主任审批人||
inspected_at|ts|现场复查时间||
inspected_by|ref:sys_user|现场复查人||
inspection_note|text|现场复查说明||
completed_at|ts|核查完成时间||
completed_by|ref:sys_user|核查完成人||
version_no|int|乐观锁版本号|R|
""", on_delete={"exit_id": "restrict", "student_id": "restrict", "class_id": "restrict", "wf_instance_id": "restrict", "homeroom_approved_by": "restrict", "inspected_by": "restrict", "completed_by": "restrict"})
T("edu_grad_asset_check_line", "离校资产核查明细", "student", "fact", "离校资产核查中的一个个人物品或宿舍共享资产项目", "txn",
  "库存借用来源使用受控多态 UUID，由库存公开服务核验是否完成归还。", """
check_id|ref:edu_grad_asset_check|离校资产核查单|R|
source_code|code:edu_grad_asset_check_source|项目来源|R|
source_id|uuid|来源业务记录||库存借用时为 inv_stock_order_line.id
category_code|code:edu_grad_asset_check_item_category|项目类别|R|
item_no_snapshot|no|物品编号快照|S|
item_name_snapshot|name|物品名称快照|RS|
specification_snapshot|str255|规格快照|S|
quantity|qty|应核查数量|R|正数
unit_name_snapshot|str32|单位名称快照|RS|
result_code|code:edu_grad_asset_check_line_result|明细核查结果|R|
is_blocking|bool|是否阻断退房或完成离校|R|
note|text|损坏、缺失或归还说明||
inspected_at|ts|本项核查时间||
inspected_by|ref:sys_user|本项核查人||
sort_no|int|显示顺序|R|
""", checks=[("quantity_positive", "quantity > 0")], on_delete={"check_id": "cascade", "inspected_by": "restrict"})
T("edu_grad_asset_check_action", "离校资产核查操作流水", "student", "log", "离校资产核查的一次业务动作", "append",
  "只追加，用于还原创建、班主任审批、现场复查、整改和完成过程。", """
check_id|ref:edu_grad_asset_check|离校资产核查单|R|
event_code|code:edu_grad_asset_check_event|操作类型|R|
actor_user_id|ref:sys_user|动作人||
actor_name_snapshot|name|动作人姓名快照|SP|
note|text|操作说明||
""", on_delete={"check_id": "restrict", "actor_user_id": "restrict"})

# ───────────────────────── 班级 ─────────────────────────
T("edu_class", "班级", "class", "entity", "一个班级", "master",
  "当前班主任见班主任任职；班级人数是指标（统计日有效成员数），不存储。", """
class_no|no|班级编号|RO|
class_name|name|班级名称|R|
cohort|int|届|R|入学年份
grade_level|int|当前年级||由届与当前学年推算
class_type_code|code:edu_class_type|班级类型|R|
default_room_id|ref:edu_room|固定教室||
is_active|bool|是否启用|R|
""", source="edu_classes")
T("edu_class_major", "班级专业", "class", "bridge", "班级与专业的一种对应", "txn", "", """
class_id|ref:edu_class|班级|R|
major_id|ref:edu_major|专业|R|
is_primary|bool|是否主专业|R|
study_mode_code|code:edu_study_mode|学习形式||
group_name|name|专业方向组名称||
group_size|int|组人数||
""", unique=[("class_id", "major_id")], source="edu_class_majors")
T("edu_class_member", "班级成员", "class", "bridge", "学生在某个班级的一段在班期间", "txn",
  "有效期建模：转班时关闭旧记录、插入新记录。“某日在班”= 有效期包含该日。", """
class_id|ref:edu_class|班级|R|
student_id|ref:edu_student|学生|R|
member_role_code|code:edu_class_member_role|成员角色|R|
valid_from|date|入班日期|R|
valid_to|date|离班日期||为空表示仍在班
""", time_field="valid_from", rules=["同一学生同一时间只属于一个行政班（需判断班级类型，由触发器或应用校验）"], source="edu_class_students")
T("edu_class_head_teacher", "班主任任职", "class", "bridge", "一位教师担任某班班主任的一段期间", "txn", "", """
class_id|ref:edu_class|班级|R|
teacher_id|ref:edu_teacher|教师|R|
valid_from|date|开始日期|R|
valid_to|date|结束日期||为空表示仍在任
""", time_field="valid_from", rules=["一个班级同一时间只有一位班主任（排除约束）"])

# ───────────────────────── 教师 ─────────────────────────
T("edu_teacher", "教师", "teacher", "entity", "一个人在本租户的教师身份", "master",
  "角色表：姓名、出生日期在人员表。集团统一工号、在多个校区任课时只有一行。", """
party_id|ref:md_person|人员|R|
teacher_no|no|教师工号|RU|
is_head_teacher|bool|是否具有班主任身份|R|默认否；班级范围以有效班主任任职为准
is_labor_dispatch|bool|是否劳务派遣|R|默认否；供财务核对教师工资
department_id|ref:sys_department|所属部门||
teacher_type_code|code:edu_teacher_type|教师类型|R|
title_code|code:edu_teacher_title|职称||
education_level_code|code:edu_education_level|学历||
hire_date|date|入职日期||
employment_status_code|code:edu_employment_status|任职状态|R|
""", source="edu_teachers")
T("edu_teacher_course", "教师课程能力", "teacher", "bridge", "教师可教的一门课程", "txn", "", """
teacher_id|ref:edu_teacher|教师|R|
course_id|ref:edu_course|课程|R|
capability_code|code:edu_teacher_capability|能力|R|
is_preferred|bool|是否优先安排|R|
""", unique=[("teacher_id", "course_id")], source="edu_teacher_courses")
T("edu_teacher_schedule_profile", "教师排课配置", "teacher", "entity", "一位教师的排课配置", "txn", "", """
teacher_id|ref:edu_teacher|教师|RU|
can_teach_offline|bool|可线下授课|R|
can_teach_online|bool|可线上授课|R|
max_online_classes|int|最多线上班级数||
max_weekly_periods|int|每周最多课时||
is_active|bool|是否启用|R|
""", source="edu_teacher_schedule_profiles")
T("edu_teacher_unavailable", "教师不可排时间", "teacher", "entity", "教师在某学期某周几某节次不可排课", "txn", "", """
term_id|ref:edu_term|学期|R|
teacher_id|ref:edu_teacher|教师|R|
weekday|int|星期几|R|1–7
time_slot_id|ref:edu_time_slot|节次|R|
reason|text|原因||
""", unique=[("term_id", "teacher_id", "weekday", "time_slot_id")], source="edu_teacher_unavailable")

# ───────────────────────── 开课与课表 ─────────────────────────
T("edu_course_offering", "开课计划", "schedule", "fact", "某学期某班级的一门课程", "txn",
  "任课、课表、成绩、课件都挂在开课计划上。", """
offering_no|no|开课编号|RO|
term_id|ref:edu_term|学期|R|
class_id|ref:edu_class|班级|R|
course_id|ref:edu_course|课程|R|
class_major_id|ref:edu_class_major|专业方向组||按方向组授课时
target_scope_code|code:edu_offering_target_scope|授课对象范围|R|
expected_student_count|int|计划预计人数||仅无实际人数时作场地容量参考
weekly_periods|int|周课时||
total_periods|int|学期总课时||
delivery_mode_code|code:edu_delivery_mode|授课方式|R|
joint_group_no|no|联班组编号||线上联班
is_lab_required|bool|是否需要机房||覆盖课程默认值
consecutive_periods|int|连排节数||
fixed_room_id|ref:edu_room|固定场地||
priority|int|排课优先级||
status_code|code:edu_offering_status|状态|R|
""", time_field=None, source="edu_course_offerings")
T("edu_offering_teacher", "任课", "schedule", "bridge", "一位教师在一个开课计划中的角色", "txn", "", """
offering_id|ref:edu_course_offering|开课计划|R|
teacher_id|ref:edu_teacher|教师|R|
teacher_role_code|code:edu_teacher_role|任课角色|R|
valid_from|date|开始日期|R|
valid_to|date|结束日期||学期中换老师时关闭
""", time_field="valid_from")
T("edu_scheduling_rule", "排课规则", "schedule", "entity", "一个学期的一条排课约束", "master", "", """
term_id|ref:edu_term|学期|R|
rule_no|no|规则编号|R|学期内唯一
rule_name|name|规则名称|R|
rule_type_code|code:edu_scheduling_rule_type|约束类型|R|
weight|int|权重||软约束使用
description|text|说明||
is_active|bool|是否启用|R|
""", unique=[("term_id", "rule_no")], source="edu_scheduling_rules")
T("edu_schedule_plan", "课表方案", "schedule", "entity", "一个学期的一版课表", "master", "", """
term_id|ref:edu_term|学期|R|
plan_no|no|方案编号|RO|
plan_name|name|方案名称|R|
version_no|int|版本号|R|
status_code|code:edu_schedule_plan_status|状态|R|
is_current|bool|是否当前方案|R|
description|text|说明||
published_at|ts|发布时间||
published_by|ref:sys_user|发布人||
""", source="edu_schedule_plans")
T("edu_schedule_entry", "课表条目", "schedule", "fact", "每周固定的一次课", "txn",
  "任课教师由开课计划的任课关系获得；某日实际课表 = 当前方案的条目 + 当日生效的调代课。", """
plan_id|ref:edu_schedule_plan|课表方案|R|
offering_id|ref:edu_course_offering|开课计划|R|
weekday|int|星期几|R|1–7
start_slot_id|ref:edu_time_slot|开始节次|R|
consecutive_periods|int|连排节数|R|
room_id|ref:edu_room|上课地点||
week_pattern_code|code:edu_week_pattern|周次规则|R|
source_code|code:edu_schedule_entry_source|来源|R|
remark|text|备注||
""", source="edu_schedule_entries")
T("edu_schedule_change", "调代课", "schedule", "fact", "一次调课、代课或改自习", "txn", "", """
change_no|no|申请编号|RO|
change_type_code|code:edu_schedule_change_type|类型|R|
original_entry_id|ref:edu_schedule_entry|原课次|R|
original_date|date|原上课日期|R|
target_entry_id|ref:edu_schedule_entry|调换后的课次||
target_date|date|调换后的日期||
applicant_teacher_id|ref:edu_teacher|申请教师|R|
counterpart_teacher_id|ref:edu_teacher|对方或代课教师||
reason|text|原因||
status_code|code:edu_schedule_change_status|状态|R|
submitted_at|ts|提交时间||
counterpart_confirmed_at|ts|对方确认时间||
wf_instance_id|ref:wf_instance|审批实例||
""", time_field="original_date", source="edu_schedule_change_requests")

# ───────────────────────── 考勤与请假 ─────────────────────────
T("edu_attendance_session", "考勤场次", "attendance", "fact", "一次点名（一节课或一次活动）", "txn", "", """
session_type_code|code:edu_attendance_session_type|点名类型|R|
session_date|date|日期|R|
schedule_entry_id|ref:edu_schedule_entry|课表条目||课堂点名时
class_id|ref:edu_class|班级|R|
time_slot_id|ref:edu_time_slot|节次||
taken_by|ref:sys_user|点名人|R|
taken_at|ts|点名时间|R|
""", time_field="session_date")
T("edu_attendance_record", "考勤记录", "attendance", "fact", "一名学生在一次点名中的结果", "txn",
  "已批准的请假覆盖的考勤自动记为请假并关联请假单。", """
can_use_in_portrait|bool|是否纳入学生画像|R|默认是；同时控制画像展示与AI取数，独立于家长发布
session_id|ref:edu_attendance_session|考勤场次|R|
student_id|ref:edu_student|学生|R|
attendance_status_code|code:edu_attendance_status|考勤结果|R|
leave_request_id|ref:edu_leave_request|关联请假单||
remark|text|备注||
""", unique=[("session_id", "student_id")])
# 增量仅登记新核验对象；原字典的 edu_attendance_record 是当前 edu_att_record 的历史设计名。
T("edu_att_record_history", "考勤登记历史", "attendance", "log", "一次已确认人工登记的原始结果", "log",
  "只追加，不覆盖教师和班主任各自的登记依据；旧登记按 legacy 保存。", """
record_id|ref:edu_attendance_record|考勤记录|R|实际 ORM 引用 edu_att_record.id
source_code|code:edu_attendance_record_source|登记来源|R|
attendance_status_code|code:edu_attendance_status|原始登记结果|R|不会被请假匹配覆盖
remark|text|登记备注|P|默认不向 AI 发布
""", owner="education", time_field="created_at")
T("edu_att_review", "缺勤核验单", "attendance", "fact", "一名学生一次考勤的核验闭环", "txn",
  "关闭不改考勤事实；同一单据重开保留历史。目标库须显式迁移。", """
record_id|ref:edu_attendance_record|考勤记录|R|实际 ORM 引用 edu_att_record.id
class_id|ref:edu_class|异常发生时班级|R|
assignee_user_id|ref:sys_user|负责人||为空时待分派
status_code|code:edu_attendance_review_status|核验状态|R|
issue_code|code:edu_attendance_review_issue|异常类型|R|
attendance_status_snapshot|str64|最近核对的考勤结果快照|RS|字典 edu_attendance_status；对应原考勤外键 record_id
source_history_id|ref:edu_att_record_history|最近核对的登记依据||
due_at|ts|处理截止时间|R|
conclusion_code|code:edu_attendance_review_conclusion|核验结论||
student_location|text|学生去向|P|默认不向 AI 发布
is_location_confirmed|bool|是否已核实去向和安全|R|
needs_parent_contact|bool|是否要求联系家长|R|
contact_result|text|本轮人工联系结果|P|默认不向 AI 发布
is_parent_contact_completed|bool|是否完成本轮家长沟通|R|未接通和家长回执不算完成
close_note|text|关闭说明|P|默认不向 AI 发布
closed_at|ts|关闭时间||
closed_by|ref:sys_user|关闭人||系统处理时为空
version_no|int|并发版本号|R|正整数，每次变更递增
is_notification_pending|bool|是否有待发送负责人通知|R|
reminded_at|ts|本轮超期提醒时间||
""", unique=[("record_id",)], owner="education", time_field="created_at",
  checks=[("version_no_positive", "version_no > 0")])
T("edu_att_review_log", "缺勤核验处理日志", "attendance", "log", "一次核验处理动作", "log",
  "只追加；记录分派、跟进、联系、关闭、重开和依据变化。", """
review_id|ref:edu_att_review|核验单|R|
version_no|int|操作后版本号|R|
action_code|code:edu_attendance_review_action|处理动作|R|
status_code|code:edu_attendance_review_status|操作后状态|R|
assignee_user_id|ref:sys_user|操作后负责人||
note|text|处理说明|RP|默认不向 AI 发布
""", unique=[("review_id", "version_no")], owner="education", time_field="created_at")
T("edu_leave_request", "学生请假", "attendance", "fact", "一条请假申请", "txn",
  "请假时的班级同时保存外键与名称快照。按班统计有两种口径（规则 R-LEAVE-03）：按请假当时的班级（`class_id`），或按学生当前班级（经班级成员）。", """
can_use_in_portrait|bool|是否纳入学生画像|R|默认是；同时控制画像展示与AI取数，独立于家长发布
request_no|no|请假单号|RU|
student_id|ref:edu_student|学生|R|
class_id|ref:edu_class|请假时班级|R|提交时的班级
class_name_snapshot|name|请假时班级名称|S|
leave_type_code|code:edu_leave_type|请假类型|R|
from_at|ts|开始时间|R|
to_at|ts|结束时间|R|晚于开始时间
leave_days|qty|请假天数（天）|R|按工作日计算
reason|text|请假事由|P|
applicant_type_code|code:edu_leave_applicant_type|申请人类型|R|
applicant_user_id|ref:sys_user|申请人|R|
status_code|code:edu_leave_status|状态|R|
returned_at|ts|销假时间||
return_reminder_due_at_snapshot|ts|本轮未归提醒的批准结束时间快照||续假获批后重新计算
return_reminder_count|int|本轮已产生未归通知轮数|R|默认0，上限3；超过3轮历史按3记录，原通知保留
return_reminder_last_at|ts|本轮最近一次未归通知产生时间||
return_reminder_closed_at|ts|核实并关闭本轮未归提醒时间||不代表返校或销假
return_reminder_closed_by|ref:sys_user|核实并关闭未归提醒的租户用户||删除用户时置空
return_reminder_close_reason|text|核实并关闭未归提醒的原因|P|不作为返校证明
wf_instance_id|ref:wf_instance|审批实例||
attachment_file_id|uuid|附件||引用文件中心（如病历照片）
""", time_field="from_at", rules=["R-LEAVE-01 结束时间晚于开始时间", "R-LEAVE-03 按班统计的两种口径"], source="student_leaves")

# ───────────────────────── 考试与成绩 ─────────────────────────
T("edu_exam", "考试", "score", "entity", "一次考试安排", "master", "", """
term_id|ref:edu_term|学期|R|
exam_type_code|code:edu_exam_type|考试类型|R|
exam_name|name|考试名称|R|
start_date|date|开始日期||
end_date|date|结束日期||
scope_code|code:edu_exam_scope|考试范围|R|
""", time_field="start_date")
T("edu_score_sheet", "成绩登记单", "score", "fact", "一个开课计划在一次考试中的成绩单", "txn",
  "学期、班级、课程、教师通过开课计划获得，不在此冗余。", """
sheet_no|no|成绩单号|RO|
offering_id|ref:edu_course_offering|开课计划|R|
exam_id|ref:edu_exam|考试|R|
teacher_id|ref:edu_teacher|登记教师||
full_score|money|满分|R|
source_code|code:edu_score_sheet_source|来源|R|
status_code|code:edu_score_sheet_status|状态|R|
submitted_at|ts|提交时间||
published_at|ts|发布时间||
import_batch_id|uuid|导入批次||
""", unique=[("offering_id", "exam_id")], source="edu_grade_sheets")
T("edu_score", "成绩", "score", "fact", "一名学生在一张成绩单上的成绩", "txn",
  "学生按成绩单所属开课计划的班级归属（规则 R-SCORE-06）。", """
can_use_in_portrait|bool|是否纳入学生画像|R|默认是；同时控制画像展示与AI取数，独立于家长发布
sheet_id|ref:edu_score_sheet|成绩单|R|
student_id|ref:edu_student|学生|R|
score_value|money|分数||缺考时为空
score_level_code|code:edu_score_level|等级||发布时按有效的等级规则计算
is_absent|bool|是否缺考|R|
is_makeup|bool|是否补考|R|
remark|text|备注||
""", unique=[("sheet_id", "student_id")], rules=["R-SCORE-01 0 ≤ 分数 ≤ 满分", "R-SCORE-05 平均分默认排除缺考"], source="edu_grade_records")
T("edu_score_level_rule", "成绩等级规则", "score", "dimension", "一个分数段与等级的对应", "master", "", """
level_code|code:edu_score_level|等级|R|
level_label|name|等级显示名||
min_score|money|最低分|R|
max_score|money|最高分|R|
valid_from|date|生效日期|R|
valid_to|date|失效日期||
""", source="edu_grade_rules")
T("edu_score_history", "成绩修改历史", "score", "log", "一次成绩修改", "log",
  "成绩发布后的每次修改都留痕。", """
score_id|ref:edu_score|成绩|R|
old_score_value|money|修改前分数||
new_score_value|money|修改后分数||
reason|text|修改原因|R|
actor_user_id|ref:sys_user|修改人|R|
""", source="edu_grade_audits（成绩值部分）")

# ───────────────────────── 监护与家校 ─────────────────────────
T("edu_guardian", "监护人", "guardian", "entity", "一个人的监护人身份", "master", "", """
party_id|ref:md_person|人员|RU|
occupation|str128|职业|P|
work_unit|str255|工作单位|P|
""")
T("edu_student_guardian", "监护关系", "guardian", "bridge", "一名监护人与一名学生（人员）的一段监护关系", "txn",
  "关联学生的人员而不是在校身份：升学、转学后关系不变。", """
can_use_in_portrait|bool|是否纳入学生画像|R|默认是；同时控制画像展示与AI取数，独立于家长发布
student_party_id|ref:md_person|被监护学生（人员）|R|
guardian_id|ref:edu_guardian|监护人|R|
relation_code|code:edu_guardian_relation|关系|R|
valid_from|date|开始日期|R|
valid_to|date|结束日期||
""", time_field="valid_from")
T("edu_guardian_binding", "家校绑定申请", "guardian", "fact", "一次家长绑定孩子的申请", "txn",
  "家长在小程序申请；审核通过后建立监护人身份与监护关系。", """
binding_no|no|申请编号|RO|
student_id|ref:edu_student|申请绑定的学生|R|用于核验的在校身份
applicant_user_id|ref:sys_user|申请人|R|
claimed_relation_code|code:edu_guardian_relation|自述关系|R|
request_note|text|申请说明|P|
status_code|code:edu_binding_status|状态|R|
reviewed_by|ref:sys_user|审核人||
reviewed_at|ts|审核时间||
reject_reason|text|驳回原因||
unbound_by|ref:sys_user|解绑人||
unbound_at|ts|解绑时间||
""", source="edu_family_bindings")

# ───────────────────────── 评教与满意度 ─────────────────────────
T("edu_lesson_evaluation_template", "听评课模板", "evaluation", "entity", "一个评分模板", "master", "", """
template_name|name|模板名称|RO|
description|text|说明||
dimension_config|json|评分维度配置|R|
is_active|bool|是否启用|R|
""", source="edu_lesson_evaluation_templates")
T("edu_lesson_evaluation_task", "听评课任务", "evaluation", "fact", "一次听评课安排", "txn", "", """
task_no|no|任务编号|RO|
evaluation_type_code|code:edu_evaluation_type|听评课类型|R|
schedule_entry_id|ref:edu_schedule_entry|听课的课表条目|R|
scheduled_date|date|听课日期|R|
teacher_id|ref:edu_teacher|授课教师|R|
template_id|ref:edu_lesson_evaluation_template|评分模板|R|
template_snapshot|json|模板快照|S|
deadline_at|ts|截止时间||
status_code|code:edu_evaluation_task_status|状态|R|
published_at|ts|发布时间||
remark|text|备注||
""", time_field="scheduled_date", source="edu_lesson_evaluation_tasks")
T("edu_lesson_evaluation_assignment", "评课记录", "evaluation", "fact", "一位评课人对一次听课的评价", "txn", "", """
task_id|ref:edu_lesson_evaluation_task|听评课任务|R|
evaluator_user_id|ref:sys_user|评课人|R|
total_score|money|总分||
score_level_code|code:edu_score_level|等级||
highlights|text|亮点||
issues|text|问题||
suggestions|text|建议||
status_code|code:edu_evaluation_assignment_status|状态|R|
submitted_at|ts|提交时间||
reviewed_by|ref:sys_user|审核人||
""", unique=[("task_id", "evaluator_user_id")], source="edu_lesson_evaluation_assignments")
T("edu_lesson_evaluation_score", "评课维度得分", "evaluation", "fact", "一条评课记录在一个维度上的得分", "txn", "", """
assignment_id|ref:edu_lesson_evaluation_assignment|评课记录|R|
dimension_key|key|维度标识|R|对应模板的评分维度
dimension_name_snapshot|name|维度名称|S|
score_value|money|得分|R|
""", unique=[("assignment_id", "dimension_key")])
T("edu_survey", "满意度调查", "evaluation", "entity", "一个班级一个月的一次教师授课满意度调查", "master", "", """
month_start_date|date|调查月份|R|存当月第一天
class_id|ref:edu_class|班级|R|
title|title|标题|R|
deadline_at|ts|截止时间||
status_code|code:edu_survey_status|状态|R|
published_at|ts|发布时间||
closed_at|ts|结束时间||
last_reminded_at|ts|最近提醒时间||
reminder_count|int|提醒次数||
""", unique=[("org_id", "month_start_date", "class_id")], time_field="month_start_date", source="edu_satisfaction_surveys")
T("edu_survey_item", "调查项", "evaluation", "entity", "调查中的一门课程及其教师", "txn", "", """
survey_id|ref:edu_survey|调查|R|
course_id|ref:edu_course|课程|R|
teacher_id|ref:edu_teacher|教师|R|
course_name_snapshot|name|课程名称|S|
teacher_name_snapshot|name|教师姓名|S|
sort_no|int|排序||
""", unique=[("survey_id", "course_id", "teacher_id")], source="edu_satisfaction_survey_items")
T("edu_survey_participant", "调查参与学生", "evaluation", "bridge", "一名应参与调查的学生", "txn", "", """
survey_id|ref:edu_survey|调查|R|
student_id|ref:edu_student|学生|R|
first_seen_at|ts|首次查看时间||
last_notified_at|ts|最近提醒时间||
""", unique=[("survey_id", "student_id")], source="edu_satisfaction_participants")
T("edu_survey_submission", "调查提交", "evaluation", "fact", "一名学生的一次提交", "txn",
  "匿名提交时不保存学生。", """
survey_id|ref:edu_survey|调查|R|
respondent_user_id|ref:sys_user|提交人||匿名时为空
identity_mode_code|code:edu_survey_identity_mode|提交方式|R|
submitted_at|ts|提交时间|R|
""", source="edu_satisfaction_submissions")
T("edu_survey_answer", "调查答案", "evaluation", "fact", "一次提交中对一个调查项的评价", "txn", "", """
submission_id|ref:edu_survey_submission|提交|R|
item_id|ref:edu_survey_item|调查项|R|
rating_code|code:edu_satisfaction_rating|满意度|R|
explanation|text|说明||
""", unique=[("submission_id", "item_id")], source="edu_satisfaction_answers")

# ───────────────────────── 教案、作业与班主任考核 ─────────────────────────
T("edu_lesson_plan_check_task", "教案检查任务", "evaluation", "entity", "一个组织一个月份的教案检查任务", "master",
  "发布时冻结教师和课表范围。", """
title|title|任务名称|R|
month|date|检查月份|R|固定为当月第一天
deadline_at|ts|提交截止时间|R|
status_code|code:edu_lesson_plan_task_status|任务状态|R|
teacher_count|int|教师数|R|
expected_count|int|应交教案数|R|
snapshot_at|ts|范围冻结时间||
published_at|ts|发布时间||
published_by|ref:sys_user|发布人||
""", unique=[("org_id", "month")])
T("edu_lesson_plan_task_teacher", "教案任务选中教师", "evaluation", "bridge", "一个草稿任务选中的一位教师", "txn", "", """
task_id|ref:edu_lesson_plan_check_task|教案检查任务|R|
teacher_id|ref:edu_teacher|教师|R|
""", unique=[("task_id", "teacher_id")])
T("edu_lesson_plan_assignment", "教师教案任务", "evaluation", "fact", "月度教案任务分配给一位教师的汇总快照", "txn", "", """
task_id|ref:edu_lesson_plan_check_task|教案检查任务|R|
teacher_id|ref:edu_teacher|教师|R|
teacher_user_id|ref:sys_user|教师租户用户||发布时关联的有效租户用户；未关联账号时为空，不影响任务分配和应交统计
department_id|ref:sys_department|发布时所属部门||
teacher_name_snapshot|name|教师姓名|SP|
department_name_snapshot|name|部门名称|S|
expected_count|int|应交教案数|R|
""", unique=[("task_id", "teacher_id")])
T("edu_lesson_plan_requirement", "应交教案", "evaluation", "fact", "按月课表展开的一堂课及其应交教案", "txn", "", """
task_id|ref:edu_lesson_plan_check_task|教案检查任务|R|
assignment_id|ref:edu_lesson_plan_assignment|教师任务|R|
teacher_id|ref:edu_teacher|教师|R|
schedule_entry_id|ref:edu_schedule_entry|课表条目|R|
offering_id|ref:edu_course_offering|开课计划|R|
lesson_date|date|授课日期|R|
weekday|int|授课星期|R|ISO 1 至 7
consecutive_periods|int|连续课时数|R|
course_name_snapshot|name|课程名称|S|
class_name_snapshot|name|班级名称|S|
slot_name_snapshot|name|起始节次名称|S|
status_code|code:edu_lesson_plan_requirement_status|应交状态|R|
""", unique=[("task_id", "teacher_id", "schedule_entry_id", "lesson_date")])
T("edu_lesson_plan_submission", "教案提交版本", "evaluation", "fact", "教师对一堂课提交的一版教案", "txn",
  "附件通过统一文件服务关联，不在本表保存 ID 数组。", """
requirement_id|ref:edu_lesson_plan_requirement|应交教案|R|
version_no|int|提交版本号|R|
submit_note|text|提交说明||
status_code|code:edu_lesson_plan_requirement_status|审核状态|R|
submitted_at|ts|提交时间|R|
submitted_by|ref:sys_user|提交人|R|
reviewed_at|ts|审核时间||
reviewed_by|ref:sys_user|审核人||
reject_reason|text|驳回原因||
""", unique=[("requirement_id", "version_no")], time_field="submitted_at")
T("edu_homework_task", "作业收集任务", "evaluation", "entity", "教师面向一个班级发布的一次作业收集任务", "master", "", """
offering_id|ref:edu_course_offering|开课计划|R|
course_id|ref:edu_course|课程|R|
class_id|ref:edu_class|班级|R|
teacher_id|ref:edu_teacher|发布教师|R|
teacher_user_id|ref:sys_user|发布教师租户用户||管理人员代未关联账号的教师发起时为空，实际发起人记入 created_by
title|title|作业标题|R|
description|text|作业要求|R|
course_name_snapshot|name|课程名称|S|
class_name_snapshot|name|班级名称|S|
teacher_name_snapshot|name|教师姓名|SP|
deadline_at|ts|提交截止时间|R|
status_code|code:edu_homework_task_status|任务状态|R|
student_count|int|发布时学生数|R|
published_at|ts|发布时间|R|
""", time_field="published_at")
T("edu_homework_recipient", "学生作业任务", "evaluation", "fact", "作业任务分配给一名学生的状态", "txn", "", """
task_id|ref:edu_homework_task|作业任务|R|
student_id|ref:edu_student|学生|R|
student_user_id|ref:sys_user|学生租户用户||未开通账号时为空
student_no_snapshot|no|学号|S|
student_name_snapshot|name|学生姓名|SP|
status_code|code:edu_homework_recipient_status|提交状态|R|
is_sampled|bool|是否被教师抽检|R|
""", unique=[("task_id", "student_id")])
T("edu_homework_submission", "学生作业提交版本", "evaluation", "fact", "一名学生提交的一版作业", "txn",
  "附件通过统一文件服务关联，不在本表保存 ID 数组。", """
recipient_id|ref:edu_homework_recipient|学生作业任务|R|
version_no|int|提交版本号|R|
submit_note|text|提交说明||
submitted_at|ts|提交时间|R|
submitted_by|ref:sys_user|提交人|R|
reviewed_at|ts|批阅时间||
reviewed_by|ref:sys_user|批阅人||
teacher_comment|text|教师评语||
score_level_code|code:edu_homework_score_level|评价等级||
""", unique=[("recipient_id", "version_no")], time_field="submitted_at")
T("edu_homeroom_ledger", "班主任考核台账", "evaluation", "fact", "一个班级一次班主任考核加扣分记录", "master", "", """
class_id|ref:edu_class|被考核班级|R|
teacher_id|ref:edu_teacher|登记时首位有效班主任|R|
class_name_snapshot|name|班级名称|S|
teacher_name_snapshot|str1024|全部有效班主任姓名|SP|
record_date|date|登记日期|R|
ledger_type_code|code:edu_homeroom_ledger_type|账本类型|R|
item_key|key|固定考核项目标识||
item_name_snapshot|name|考核项目名称|S|
score|money|加扣分值|R|正数加分、负数扣分
note|text|登记说明||
source_code|code:edu_homeroom_record_source|登记来源|R|
recorder_name_snapshot|name|登记人姓名|SP|
request_id|uuid|客户端幂等请求标识|R|
version|int|乐观锁版本号|R|
""", unique=[("org_id", "request_id")], time_field="record_date")
T("edu_homeroom_performance", "班主任月度绩效", "evaluation", "fact", "一个班级一个月份的班主任绩效名单快照", "master", "", """
month|date|考核月份|R|固定为当月第一天
class_id|ref:edu_class|考核班级|R|
teacher_id|ref:edu_teacher|生成时首位有效班主任|R|
class_no_snapshot|no|班级编号|S|
class_name_snapshot|name|班级名称|S|
teacher_name_snapshot|str1024|全部有效班主任姓名|SP|
category_code|code:edu_homeroom_category|班主任类别|R|
remark|text|考核备注||
version|int|乐观锁版本号|R|
""", unique=[("org_id", "month", "class_id")])
T("edu_homeroom_performance_grade_rule", "班主任绩效考核准则", "evaluation", "entity", "一个组织当前使用的 A、C 档名额", "master", "其余名次为 B。校区沿用上级学校的名额。", """
a_count|int|A档名额|R|按排名从高到低占用，默认 2
c_count|int|C档名额|R|A档占用后从排名末尾占用，默认 2
version|int|乐观锁版本号|R|
""", unique=[("org_id",)])
T("edu_homeroom_base_allowance_rule", "班主任基础津贴规则", "evaluation", "entity", "一个组织当前使用的一套班主任基础管理津贴规则", "master", "", """
base_student_count|int|基础在校人数|R|
minimum_allowance_amount|money|最低班级管理津贴|R|
excess_student_amount|money|超基础人数每人津贴|R|
work_study_student_amount|money|勤工学生每人津贴|R|
version|int|乐观锁版本号|R|
""", unique=[("org_id",)])
T("edu_homeroom_base_allowance", "班主任基础管理津贴", "evaluation", "fact", "一个班级一个月份的基础管理津贴核算快照", "master", "", """
month|date|核算月份|R|
count_date|date|人数统计日期|R|
class_id|ref:edu_class|核算班级|R|
teacher_id|ref:edu_teacher|生成时首位有效班主任|R|
class_no_snapshot|no|班级编号|S|
class_name_snapshot|name|班级名称|S|
teacher_name_snapshot|str1024|全部有效班主任姓名|SP|
category_code|code:edu_homeroom_category|班主任类别|R|
class_size|int|班级总人数|R|
enrolled_count|int|在校人数|R|含勤工俭学的在籍学生
work_study_count|int|勤工学生人数|R|在校人数中已标记勤工俭学的学生
rule_snapshot|json|核算规则快照|S|
class_allowance_amount|money|班级管理津贴|R|
student_allowance_amount|money|勤工学生管理津贴|R|
base_allowance_amount|money|基础管理津贴合计|R|
remark|text|核算备注||
version|int|乐观锁版本号|R|
""", unique=[("org_id", "month", "class_id")])
T("edu_homeroom_performance_allowance_rule", "班主任绩效津贴规则", "evaluation", "entity", "一个组织当前使用的一套绩效档次津贴规则", "master", "", """
a_amount|money|A 档绩效津贴|R|
b_amount|money|B 档绩效津贴|R|
c_amount|money|C 档绩效津贴|R|
version|int|乐观锁版本号|R|
""", unique=[("org_id",)])
T("edu_homeroom_allowance", "班主任月度津贴汇总", "evaluation", "fact", "一个班级一个月份的应计津贴汇总", "master",
  "仅表示核算结果，不代表正式 HR 薪资或支付记录。", """
month|date|核算月份|R|
class_id|ref:edu_class|核算班级|R|
teacher_id|ref:edu_teacher|生成时首位有效班主任|R|
class_no_snapshot|no|班级编号|S|
class_name_snapshot|name|班级名称|S|
teacher_name_snapshot|str1024|全部有效班主任姓名|SP|
category_code|code:edu_homeroom_category|班主任类别|R|
base_allowance_id|ref:edu_homeroom_base_allowance|基础管理津贴记录|R|
base_allowance_version|int|基础津贴来源版本|S|
performance_id|ref:edu_homeroom_performance|绩效考核记录|R|
performance_version|int|绩效来源版本|S|
performance_score|money|绩效总分|R|
performance_rank|int|月度绩效排名|R|
cohort_count|int|参与排名班级数|R|
performance_level_code|code:edu_homeroom_performance_level|绩效档次|R|
base_allowance_amount|money|基础管理津贴|R|
performance_allowance_amount|money|绩效档次津贴|R|
rule_snapshot|json|档次津贴规则快照|S|
other_amount|money|其他津贴金额|R|
adjustment_amount|money|人工奖扣调整金额|R|
payable_amount|money|应计津贴合计|R|
remark|text|核算备注||
calculated_at|ts|最近核算时间|R|
version|int|乐观锁版本号|R|
""", unique=[("org_id", "month", "class_id")], time_field="calculated_at")

# ───────────────────────── 招生 ─────────────────────────
T("edu_adm_teacher", "招生老师", "admission", "entity", "一个人在一个学校或校区的招生身份", "master",
  "招生身份独立于教学教师、员工及登录账号；姓名和联系方式通过人员主数据读取。", """
party_id|ref:md_person|人员|R|引用 md_person.party_id
teacher_no|no|招生老师编号|RU|有效记录内唯一，留空由接口生成
responsible_area|str255|负责区域||人工填写的招生地域说明，可包含多个地区；默认不开放 AI
employment_type_code|code:hr_employee_type|任职类型|R|regular 全职、part_time 兼职；不代表已建立员工档案
is_active|bool|是否在职|R|离职保留历史身份
""", unique=[("org_id", "party_id")], notes=["唯一约束只覆盖 deleted_at 为空的记录。删除只软删除招生身份，不删除主数据。"])
T("edu_adm_work_log", "招生工作记录", "admission", "entity", "一个招生老师的一次工作留痕", "master", "照片使用统一附件绑定，不保存 URL 数组。", """
teacher_id|ref:edu_adm_teacher|招生老师|R|
punched_at|ts|工作时间|R|
location|str255|工作地点|P|
description|text|工作说明|RP|默认不开放 AI
""")
T("edu_adm_settlement", "招生核算", "admission", "entity", "一个招生老师一个月的核算快照", "master", "按招生申请的缴费日期归月；学费单缴清后才计入。不读取学生档案，不代表发薪。", """
teacher_id|ref:edu_adm_teacher|招生老师|R|
period_start|date|核算月首日|R|
period_end|date|下月首日|R|左闭右开
base_per_student_snapshot|money|每人佣金|RS|元
reduction_factor_snapshot|rate|减免扣减系数|RS|
student_count|int|招生人数|RS|
paid_count|int|已缴清人数|RS|
commission_amount|money|佣金合计|R|元
adjustment_amount|money|人工调整|R|元，可为负
total_amount|money|核算金额|R|元，不能为负
remark|text|核算说明|P|人工调整时必填
submitted_at|ts|提交财务时间||为空表示尚未提交
submitted_by|ref:sys_user|提交财务操作人||
""", unique=[("teacher_id", "period_start")], notes=["唯一约束只覆盖未软删除的记录。"])
T("edu_adm_settlement_line", "招生核算明细", "admission", "entity", "一张核算单中的一个学生快照", "txn", "仅随核算单保存，不接受客户端计算金额。", """
settlement_id|ref:edu_adm_settlement|核算单|R|
application_id|ref:edu_adm_application|招生申请||按缴费日期核算
student_id|ref:edu_student|学生在校身份||历史核算行可空
student_no_snapshot|str64|编号|RS|报名编号或学号
student_name_snapshot|name|姓名|RPS|申请人或学生
paid_on_snapshot|date|缴费日期|S|
has_bill_snapshot|bool|是否已生成学费单|RS|
is_paid_snapshot|bool|是否已缴清|RS|
tuition_reduction_snapshot|money|申请学费减免|RS|元
commission_amount|money|佣金|R|元
""", unique=[("settlement_id", "student_id")])
T("edu_adm_campaign", "招生计划", "admission", "entity", "一个学年的招生", "master", "", """
academic_year_id|ref:edu_academic_year|学年|R|
campaign_name|name|计划名称|R|
introduction|text|招生简章简介||纯文本
start_date|date|开始日期|R|
end_date|date|结束日期|R|
status_code|code:adm_campaign_status|状态|R|
""", unique=[("org_id", "academic_year_id")], notes=["有效计划同组织同学年唯一；招生简介与结构化专业名额一起维护。"])
T("edu_adm_campaign_quota", "招生名额", "admission", "entity", "计划中一个专业的名额", "txn", "", """
campaign_id|ref:edu_adm_campaign|招生计划|R|
major_id|ref:edu_major|专业|R|
study_mode_code|code:edu_study_mode|学习形式||
quota|int|名额|R|
""", unique=[("campaign_id", "major_id")])
T("adm_lead", "招生线索", "admission", "fact", "一个潜在生源", "master",
  "潜在生源多为未成年人：联系电话加密存储，按哈希去重。", """
lead_no|no|线索编号|RU|
campaign_id|ref:edu_adm_campaign|招生计划|R|
party_id|ref:md_person|人员||建档后关联
display_name|name|姓名|RP|
contact_phone_encrypted|text|联系电话（密文）|C|
contact_phone_hash|str128|联系电话哈希||同一计划内去重
source_school_id|ref:md_organization|生源学校||
channel_code|code:adm_channel|招生渠道|R|
intended_major_id|ref:edu_major|意向专业||
advisor_user_id|ref:sys_user|招生顾问||
status_code|code:adm_lead_status|线索状态|R|
""", unique=[("campaign_id", "contact_phone_hash")], time_field="created_at")
T("adm_follow_up", "跟进记录", "admission", "fact", "对线索的一次跟进", "txn", "", """
lead_id|ref:adm_lead|线索|R|
follow_up_type_code|code:adm_follow_up_type|跟进方式|R|
followed_at|ts|跟进时间|R|
followed_by|ref:sys_user|跟进人|R|
content|text|跟进内容|P|
next_follow_up_date|date|下次跟进日期||
""", time_field="followed_at")
T("edu_adm_application", "报名", "admission", "fact", "一次报名", "txn", "", """
application_no|no|报名编号|RU|
lead_id|ref:adm_lead|来源线索||直接登记时为空
campaign_id|ref:edu_adm_campaign|招生计划|R|
major_id|ref:edu_major|报名专业|R|
party_id|ref:md_person|申请人员|R|不代表已入学
teacher_id|ref:edu_adm_teacher|招生老师||与申请同组织
term_id|ref:edu_term|意向学期||须属于计划学年
cohort|int|届（入学年份）|R|与班级/学籍对齐，如 2026
residence_type_code|code:edu_adm_residence_type|意向住宿||
category_code|code:edu_adm_category|招生类别||
is_payment_confirmed|bool|缴费登记|R|学费单缴清后回写
paid_on|date|缴费日期||缴清当日；招生核算按此归月
tuition_bill_id|ref:ar_bill|入学阶段学费单||新建申请时生成
requested_tuition_reduction|money|申请学费减免|R|元；生成学费单和核算佣金时扣减
applied_at|ts|报名时间|R|
status_code|code:adm_application_status|状态|R|
""", time_field="applied_at")
T("adm_offer", "录取", "admission", "fact", "一次录取决定", "txn",
  "报到时生成学生在校身份与学籍。", """
offer_no|no|录取编号|RU|
application_id|ref:edu_adm_application|报名|R|
major_id|ref:edu_major|录取专业|R|
offered_at|ts|录取时间|R|
offer_status_code|code:adm_offer_status|录取状态|R|
student_id|ref:edu_student|报到后的学生||
""", time_field="offered_at")

# ───────────────────────── 收费 ─────────────────────────
T("fee_item", "收费项目", "fee", "dimension", "一个收费项目", "master", "", """
item_no|no|项目编号|RU|
item_name|name|项目名称|R|
item_type_code|code:fee_item_type|项目类型|R|
is_refundable|bool|是否可退|R|
is_active|bool|是否启用|R|
""")
T("fee_standard", "收费标准", "fee", "entity", "一个收费项目在某适用范围内一段有效期的金额", "master",
  "调整标准不影响已生成账单（账单保存金额快照）。", """
fee_item_id|ref:fee_item|收费项目|R|
major_id|ref:edu_major|适用专业||空表示全部
cohort|int|适用届||
grade_level|int|适用年级||
study_mode_code|code:edu_study_mode|适用学习形式||
amount|money|金额|R|
currency_code|code:md_currency|币种|R|
billing_cycle_code|code:fee_billing_cycle|计费周期|R|
valid_from|date|生效日期|R|
valid_to|date|失效日期||
""", time_field="valid_from", rules=["同一适用范围内有效期不重叠"])
T("fee_bill", "账单", "fee", "fact", "一名学生在一个计费周期的账单", "txn",
  "应收、实收、欠费按账单的计费周期统计，而不是按收款日期（R-FEE-05）。状态由明细金额自动推导。", """
bill_no|no|账单号|RU|
student_id|ref:edu_student|学生|R|
term_id|ref:edu_term|学期||按学期计费时
academic_year_id|ref:edu_academic_year|学年||按学年计费时
bill_date|date|出账日期|R|
due_date|date|应缴日期||
total_amount|money|应收金额|R|
waived_amount|money|减免金额|R|
paid_amount|money|已收金额|R|
currency_code|code:md_currency|币种|R|
status_code|code:fee_bill_status|账单状态|R|
""", time_field="bill_date")
T("fee_bill_line", "账单明细", "fee", "fact", "账单中的一个收费项目", "txn", "", """
bill_id|ref:fee_bill|账单|R|
line_no|int|行号|R|
fee_item_id|ref:fee_item|收费项目|R|
fee_standard_id|ref:fee_standard|收费标准||
amount_snapshot|money|应收金额|RS|生成账单时的标准金额
waived_amount|money|减免金额|R|
paid_amount|money|已收金额|R|收款分配之和减退费
""", unique=[("bill_id", "line_no")])
T("fee_waiver", "减免", "fee", "fact", "对一条账单明细的一次减免", "txn", "", """
waiver_no|no|减免编号|RU|
bill_line_id|ref:fee_bill_line|账单明细|R|
waiver_type_code|code:fee_waiver_type|减免类型|R|
amount|money|减免金额|R|
reason|text|原因|P|
wf_instance_id|ref:wf_instance|审批实例||
status_code|code:fee_approval_status|审批状态|R|
""")
T("fee_payment", "收款", "fee", "fact", "一笔收款", "txn", "", """
payment_no|no|收款编号|RU|
student_id|ref:edu_student|学生|R|
payer_name|name|缴费人|P|
amount|money|收款金额|R|
currency_code|code:md_currency|币种|R|
pay_method_code|code:fee_pay_method|缴费方式|R|
channel_trade_no|str128|第三方交易号|U|防止重复入账
paid_at|ts|到账时间|R|
status_code|code:fee_payment_status|状态|R|
""", time_field="paid_at")
T("fee_payment_allocation", "收款分配", "fee", "bridge", "一笔收款分配到一条账单明细的金额", "txn", "", """
payment_id|ref:fee_payment|收款|R|
bill_line_id|ref:fee_bill_line|账单明细|R|
amount|money|分配金额|R|
""")
T("fee_refund", "退费", "fee", "fact", "一笔退费", "txn", "", """
refund_no|no|退费编号|RU|
payment_id|ref:fee_payment|原收款|R|
bill_line_id|ref:fee_bill_line|账单明细|R|
amount|money|退费金额|R|
reason|text|原因|P|
wf_instance_id|ref:wf_instance|审批实例||
refunded_at|ts|退款时间||
status_code|code:fee_refund_status|状态|R|
""", time_field="refunded_at")

# ───────────────────────── 物资与库存 ─────────────────────────
T("md_item_category", "物料分类", "inventory", "dimension", "一个物料分类", "master", "", """
category_name|name|分类名称|RU|
parent_id|ref:md_item_category|上级分类||
description|text|说明||
""", org=False, source="inventory_product_categories")
T("md_item", "物料", "inventory", "dimension", "一种物料（办公用品、耗材、教具、设备等）", "master",
  "唯一的物料主数据；库存数量不在这里，在库存余额。", """
item_no|no|物料编号|RU|
item_name|name|物料名称|R|
category_id|ref:md_item_category|物料分类||
specification|str128|规格型号||
unit_code|code:md_unit|基本单位|R|
sub_unit_code|code:md_unit|辅助单位||
unit_price|money|参考单价||
default_supplier_id|ref:md_supplier|默认供应商||
is_lot_controlled|bool|是否批次管理|R|
is_asset_managed|bool|是否纳入实物资产管理（非财务认定）|R|
default_asset_type_code|code:asset_type|默认资产类型||
default_asset_management_mode_code|code:asset_management_mode|历史资产登记方式||仅兼容旧数据；新资产固定逐件编号；旧值不再控制新收货
shelf_life_days|int|保质期（天）||
min_quantity|qty|旧全局库存下限||仅迁移兼容留存；当前预警使用 inv_item_warehouse_setting，不自动分配旧阈值到仓库
max_quantity|qty|旧全局库存上限||仅迁移兼容留存；当前预警使用 inv_item_warehouse_setting，不自动分配旧阈值到仓库
is_active|bool|是否启用|R|
remark|text|备注||
""", org=False, source="inventory_products + inventory_items（主数据部分）")
T("md_supplier_category", "供应商分类", "inventory", "dimension", "一个供应商分类", "master", "", """
category_name|name|分类名称|RU|
is_active|bool|是否启用|R|
""", org=False, source="supplier_categories")
T("md_supplier", "供应商", "inventory", "entity", "一个供应商角色", "master",
  "名称和主体类型取自 md_party；机构身份信息取自 md_organization。", """
supplier_no|no|供应商编号|RU|
party_id|ref:md_party|主体|R|供应商是主体的角色
category_id|ref:md_supplier_category|分类||
contact_name|str64|联系人|P|
contact_phone|str32|联系电话|P|
settlement_method_code|code:md_settlement_method|结算方式||
settlement_cycle_code|code:md_settlement_cycle|结算周期||
is_active|bool|是否启用|R|
""", org=False, source="suppliers", unique=[("party_id",)])
T("md_supplier_bank_account", "供应商收款账户", "inventory", "entity", "一个供应商的一个收款账户", "master",
  "商业机密，单独授权，加密存储。", """
supplier_id|ref:md_supplier|供应商|R|
account_name|str128|户名|RC|
account_no_encrypted|text|账号（密文）|RC|
account_no_masked|str64|账号（脱敏）|C|
bank_name|str128|开户行|C|
is_primary|bool|是否主要账户|R|
""", org=False, source="suppliers（收款字段）")
T("inv_warehouse", "仓库", "inventory", "dimension", "一个仓库", "master", "", """
warehouse_no|no|仓库编号|RO|
warehouse_name|name|仓库名称|R|
is_requisition_review_required|bool|是否启用申领前置审批|R|默认关闭；仅对之后的新申请生效，不改变在途申请
location_id|ref:md_location|统一物理位置||新建必填；历史仓库待人工关联
requisition_approval_department_id|ref:sys_department|领用审批展示部门||可选本级及有效下级组织的启用部门；按当前配置展示，不授予权限，不作为历史审批快照
default_asset_department_id|ref:sys_department|仓库责任部门||可选本级及有效下级组织中已启用且未删除的部门；入库时默认带出且可调整；不按名称自动回填
default_asset_custodian_user_id|ref:sys_user|仓库资产保管人|P|本级及有效下级组织的启用租户用户；资产登记时默认带出，可调整
location|str255|补充位置说明||保留历史自由文本，不以同名自动匹配位置
is_active|bool|是否启用|R|
""", on_delete={"location_id": "restrict", "default_asset_department_id": "restrict", "default_asset_custodian_user_id": "restrict", "requisition_approval_department_id": "restrict"})
T("inv_warehouse_requisition_org", "仓库申领共享组织", "inventory", "bridge", "仓库向指定组织开放申领的一段有效关系", "txn",
  "仅用于申领候选与提交校验；撤销时结束有效期，保留历史；org_id 为仓库所属组织，当前关系按 valid_to 为空做部分唯一。", """
warehouse_id|ref:inv_warehouse|共享仓库|R|与 org_id 组织一致
recipient_org_id|ref:sys_org|获准申领的组织|R|精确匹配申请人当前主组织，不自动包含下级
valid_from|ts|授权生效时间|R|左闭右开
valid_to|ts|授权终止时间||空表示持续有效
""", checks=[("period", "valid_to IS NULL OR valid_to >= valid_from")])
T("inv_warehouse_user", "仓库账号授权", "inventory", "bridge", "一个账号管理或查询一个仓库的一段有效关系", "txn",
  "配合关联数据范围使用；不授予功能权限、不扩大组织范围；撤销结束有效期，保留历史。", """
warehouse_id|ref:inv_warehouse|授权仓库|R|与 org_id 组织一致
user_id|ref:sys_user|获授权租户账号|R|不代表已获得仓储功能权限
is_record_viewer|bool|是否仅查询出入库记录|R|默认否，保留原管理关系；为是时仅开放仓库查询、出入库单查询与详情及库存流水
valid_from|ts|授权生效时间|R|左闭右开
valid_to|ts|授权终止时间||空表示持续有效
""", checks=[("period", "valid_to IS NULL OR valid_to >= valid_from")],
  on_delete={"warehouse_id": "restrict", "user_id": "restrict"})
T("inv_warehouse_review_rule", "仓库前置审批规则", "inventory", "bridge", "一种申领人分类指定审批人的有效期间", "txn",
  "仓库显式启用；变更结束旧关系并新增，保留历史；同一仓库及分类仅允许一条 valid_to 为空的当前配置（ORM 部分唯一索引）；分类语义由插件注册，不按角色名称判断。", """
warehouse_id|ref:inv_warehouse|适用仓库|R|与 org_id 组织一致
applicant_type_key|str64|插件申领人分类标识|R|稳定程序标识
reviewer_user_id|ref:sys_user|指定前置审批人|RP|仍校验前置审批权限及组织范围
valid_from|ts|配置生效时间|R|左闭右开
valid_to|ts|配置终止时间||空表示持续有效
""", checks=[("period", "valid_to IS NULL OR valid_to >= valid_from")],
  on_delete={"warehouse_id": "restrict", "reviewer_user_id": "restrict"})
T("inv_item_warehouse", "物料适用仓库", "inventory", "bridge", "一种物料允许进入一个仓库的一段有效关系", "txn",
  "关系独立于库存数量和安全阈值；普通入库候选及保存、确认均校验；撤销结束有效期，保留历史。", """
item_id|ref:md_item|适用物料|R|
warehouse_id|ref:inv_warehouse|允许入库的仓库|R|与 org_id 组织一致
valid_from|ts|适用关系生效时间|R|左闭右开
valid_to|ts|适用关系终止时间||空表示持续有效
""", checks=[("period", "valid_to IS NULL OR valid_to >= valid_from")],
  on_delete={"item_id": "restrict", "warehouse_id": "restrict"})
T("inv_item_warehouse_setting", "物料仓库设置", "inventory", "bridge", "一种物料在一个仓库的安全库存阈值", "master",
  "阈值按物料 × 仓库独立配置；缺少设置表示尚未配置预警。", """
item_id|ref:md_item|物料|R|
warehouse_id|ref:inv_warehouse|仓库|R|
min_quantity|qty|安全库存下限|R|可用库存小于或等于该值时预警
max_quantity|qty|补货目标及库存上限|R|必须大于安全库存下限
""", unique=[("item_id", "warehouse_id")])
T("inv_lot", "批次", "inventory", "entity", "一种物料的一个批次", "master", "", """
item_id|ref:md_item|物料|R|
lot_no|no|批次号|R|物料内唯一
production_date|date|生产日期||
expiry_date|date|有效期至||
supplier_id|ref:md_supplier|供应商||
""", unique=[("item_id", "lot_no")])
T("inv_stock_balance", "库存余额", "inventory", "fact", "一种物料在一个仓库、批次、库存状态下的当前余额", "txn",
  "当前状态，只能由库存流水驱动更新；不能与流水直接相加。历史时点库存由流水回推。", """
item_id|ref:md_item|物料|R|
warehouse_id|ref:inv_warehouse|仓库|R|
lot_id|ref:inv_lot|批次||
stock_status_code|code:inv_stock_status|库存状态|R|
owner_party_id|ref:md_party|库存所有者||空表示自有
quantity|qty|账面数量|R|
reserved_quantity|qty|预留数量|R|
version_no|int|版本号|R|乐观锁
""", unique=[("item_id", "warehouse_id", "lot_id", "stock_status_code", "owner_party_id")])
T("inv_stock_transaction", "库存流水", "inventory", "fact", "一次库存变化", "append",
  "只由库存单据确认时生成，只追加不修改。", """
transaction_no|no|流水号|RU|
transaction_type_code|code:inv_transaction_type|流水方向|R|
item_id|ref:md_item|物料|R|
from_warehouse_id|ref:inv_warehouse|来源仓库||入库为空
to_warehouse_id|ref:inv_warehouse|目标仓库||出库为空
lot_id|ref:inv_lot|批次||
from_stock_status_code|code:inv_stock_status|来源库存状态||
to_stock_status_code|code:inv_stock_status|目标库存状态||
quantity|qty|数量|R|正数
stock_order_id|ref:inv_stock_order|库存单据|R|
stock_order_line_id|ref:inv_stock_order_line|单据明细|R|
occurred_at|ts|业务发生时间|R|
""", time_field="occurred_at", source="inventory_stock_movements")
T("inv_stock_order_type", "库存单据类型", "inventory", "dimension", "一种库存单据类型（如采购入库、领用出库、调拨、借出）", "master",
  "类型是租户可配置的数据；代码按 `direction_code` 等属性记账。", """
type_no|no|类型编号|RU|
type_name|name|类型名称|R|
direction_code|code:inv_stock_direction|方向|R|
default_from_status_code|code:inv_stock_status|默认来源库存状态||
default_to_status_code|code:inv_stock_status|默认目标库存状态||
is_approval_required|bool|是否需要审批|R|
wf_definition_id|ref:wf_definition|审批流程||
required_field_config|json|必填字段配置||
is_negative_allowed|bool|是否允许负库存|R|
is_builtin|bool|是否内置|R|
is_active|bool|是否启用|R|
sort_no|int|排序||
""", org=False)
T("inv_stock_order", "库存单据", "inventory", "fact", "一张库存单据（入库、出库、调拨、借出、归还、报损、盘点调整等）", "txn",
  "所有改变库存的动作都用这一张单据，按类型区分；确认（记账）后不可修改，更正只能冲销。", """
order_no|no|单号|RU|
order_type_id|ref:inv_stock_order_type|单据类型|R|
status_code|code:inv_stock_order_status|单据状态|R|
business_date|date|业务日期|R|
from_warehouse_id|ref:inv_warehouse|默认来源仓库||
to_warehouse_id|ref:inv_warehouse|默认目标仓库||
counterparty_party_id|ref:md_party|往来方||供应商、领用人、借用人
counterparty_name_snapshot|name|往来方名称|S|
department_id|ref:sys_department|领用部门||
purpose|text|用途||
reason|text|原因||
handling_method_code|code:inv_handling_method|报损处理方式||
expected_return_date|date|预计归还日期||
source_doc_type_code|code:inv_source_doc_type|上游单据类型||
source_doc_id|uuid|上游单据||多态引用：采购订单、领用申请、借用申请、生产工单
reversal_of_order_id|ref:inv_stock_order|冲销的原单据||
total_amount|money|金额合计||
currency_code|code:md_currency|币种||
wf_instance_id|ref:wf_instance|审批实例||
confirmed_at|ts|确认（记账）时间||
confirmed_by|ref:sys_user|确认人||
voided_at|ts|作废时间||
voided_by|ref:sys_user|作废人||
void_reason|text|作废原因||
remark|text|备注||
""", time_field="business_date",
  source="inventory_inbound/outbound/transfer/lend/damage_orders")
T("inv_stock_order_line", "库存单据明细", "inventory", "fact", "单据中的一个物料行", "txn", "", """
stock_order_id|ref:inv_stock_order|库存单据|R|
line_no|int|行号|R|
item_id|ref:md_item|物料|R|
lot_id|ref:inv_lot|批次||
from_warehouse_id|ref:inv_warehouse|来源仓库||为空时取单据默认值
to_warehouse_id|ref:inv_warehouse|目标仓库||为空时取单据默认值
from_stock_status_code|code:inv_stock_status|来源库存状态||为空时取类型默认值
to_stock_status_code|code:inv_stock_status|目标库存状态||为空时取类型默认值
quantity|qty|数量|R|正数
unit_code|code:md_unit|单位|R|
unit_price|money|单价||
amount|money|金额||
source_line_id|ref:inv_stock_order_line|关联明细||归还行引用借出行、冲销行引用原行
counted_quantity|qty|实盘数量||盘点调整
remark|text|备注||
""", unique=[("stock_order_id", "line_no")],
  source="inventory_*_lines")
T("inv_material_requisition", "物资领用申请", "inventory", "fact", "一次提交按仓库拆分后的一张领用申请", "txn",
  "同一提交批次可拆成总仓库、食堂仓库两张申请；每张申请只对应一个发放仓库。", """
request_no|no|申请单号|RU|
submission_batch_no|no|提交批次号|R|同一次混合物料申请拆分出的申请共用
warehouse_id|ref:inv_warehouse|发放仓库|R|
applicant_user_id|ref:sys_user|申请人|R|
applicant_name_snapshot|name|申请人姓名|SP|
applicant_org_id|ref:sys_org|申请来源组织||提交时主组织，历史不推断回填
applicant_org_name_snapshot|name|申请来源组织名称|S|按提交时组织名称留档
department_id|ref:sys_department|申请部门||
department_name_snapshot|name|申请部门名称|S|
purpose|text|领用用途|R|
custody_location_note|str200|使用地点说明||个人保管选填，不绑定固定位置；未审核自由文本不进入模型上下文
status_code|code:inv_material_requisition_status|申请状态|R|
review_type_key|str64|提交时匹配的申领人分类||历史与无前置审批时为空
review_label_snapshot|name|前置审批环节名称|S|按提交时名称留档
reviewer_user_id|ref:sys_user|本单指定前置审批人|P|配置更新不自动改派；转交须显式操作并留痕
reviewer_name_snapshot|name|指定前置审批人姓名|SP|
reviewed_by|ref:sys_user|前置审批通过人||
reviewed_by_name_snapshot|name|前置审批通过人姓名|SP|
reviewed_at|ts|前置审批通过时间||带时区
review_note|str500|前置审批意见||未审核自由文本，不进入模型上下文
approval_note|text|审批意见||
approved_by|ref:sys_user|审批人||
approved_by_name_snapshot|name|审批人姓名|SP|
approved_at|ts|审批通过时间||
rejected_by|ref:sys_user|驳回人||
rejected_by_name_snapshot|name|驳回人姓名|SP|
rejected_at|ts|驳回时间||
withdrawn_at|ts|撤回时间||
issued_by|ref:sys_user|发放人||
issued_by_name_snapshot|name|发放人姓名|SP|
issued_at|ts|发放时间||
received_by|ref:sys_user|签收人||
received_by_name_snapshot|name|签收人姓名|SP|
received_at|ts|实际签收时间||历史记录不自动补录
stock_order_id|ref:inv_stock_order|发放出库单||
version_no|int|版本号|R|乐观锁
""")
T("inv_material_requisition_line", "物资领用申请明细", "inventory", "fact", "领用申请中的一个物料行", "log", "", """
requisition_id|ref:inv_material_requisition|领用申请|R|
line_no|int|行号|R|
item_id|ref:md_item|物料|R|
item_no_snapshot|no|物料编号|S|
item_name_snapshot|name|物料名称|S|
specification_snapshot|str128|规格型号|S|
unit_code_snapshot|code:md_unit|计量单位|RS|
quantity|qty|申请数量|R|正数
issued_quantity|qty|实际发放数量||历史记录为空，按当时整单发放规则核对申请数量
""", unique=[("requisition_id", "line_no")], checks=[("quantity_positive", "quantity > 0"), ("issued_quantity", "issued_quantity IS NULL OR (issued_quantity > 0 AND issued_quantity <= quantity)")])
T("inv_material_requisition_event", "物资领用操作记录", "inventory", "log", "领用申请的一次状态操作", "log",
  "只追加，不提供修改和删除接口。", """
requisition_id|ref:inv_material_requisition|领用申请|R|
event_type_code|code:inv_material_requisition_event_type|操作类型|R|
from_status_code|code:inv_material_requisition_status|操作前状态||
to_status_code|code:inv_material_requisition_status|操作后状态|R|
note|text|操作说明||
operator_user_id|ref:sys_user|操作人|R|
operator_name_snapshot|name|操作人姓名|RSP|
""")

T("inv_material_requisition_receipt_line", "领用收货核对明细", "inventory", "fact", "一次签收或异常反馈中的一条物资核对结果", "append",
  "只追加；通过 event_id 追溯申请及操作人；标准字段以实际 ORM 为准。", """
event_id|ref:inv_material_requisition_event|所属收货事件|R|
requisition_line_id|ref:inv_material_requisition_line|被核对的领用明细|R|
received_quantity|qty|实际收到数量|R|单位沿用领用明细，含破损或错发数量
exception_quantity|qty|问题数量|R|单位沿用领用明细
exception_type_code|code:inv_requisition_receipt_exception_type|异常类型||正常签收为空
""", unique=[("event_id", "requisition_line_id")], checks=[("nonnegative", "received_quantity >= 0 AND exception_quantity >= 0")])

T("md_location", "物理位置", "location", "dimension", "一个校区、区域、建筑、楼层、房间或室外点位", "master",
  "跨业务物理位置唯一维护源；所有位置经纬度必填，坐标系必须明确；上级停用时后代不可用于新业务。", """
location_no|no|位置编号|R|
location_name|name|位置名称|R|
location_type_code|code:md_location_type|位置类型|R|
parent_id|ref:md_location|上级物理位置||必须与本位置同组织；禁止循环
latitude|coordinate|纬度|R|单位：度；范围 -90 至 90；内部定位信息，不默认发布给 AI
longitude|coordinate|经度|R|单位：度；范围 -180 至 180；内部定位信息，不默认发布给 AI
coordinate_system_code|code:md_coordinate_system|坐标系|R|
location_description|str500|位置补充说明||
sort_no|int|显示顺序|R|
is_active|bool|是否启用|R|
version_no|int|乐观锁版本号|R|
remark|text|备注||自由文本不默认发布给 AI
""", owner="inv", unique=[("org_id", "location_no")],
  on_delete={"parent_id": "restrict"}, checks=[("latitude_range", "latitude BETWEEN -90 AND 90"), ("longitude_range", "longitude BETWEEN -180 AND 180")])

# ───────────────────────── 资产与设备 ─────────────────────────
T("asset_location", "资产位置", "asset", "dimension", "一个历史资产地点标识或内部资产关联记录", "master",
  "资产地点兼容记录；多个旧地点可关联同一统一位置。旧 ID、编号及资产历史引用保留，名称和类型随统一位置展示，默认责任信息仅留存历史值。", """
physical_location_id|ref:md_location|统一物理位置||历史地点待人工关联；多个旧地点可归同一统一位置，保留旧标识及编号，不合并资产历史
location_no|no|资产位置编号|R|
location_name|name|资产位置名称|R|
location_type_code|code:asset_location_type|位置类型|R|
parent_id|ref:asset_location|上级资产位置||
default_department_id|ref:sys_department|历史默认责任部门||仅保留旧值，当前资产登记不再使用
default_custodian_user_id|ref:sys_user|历史默认保管人|P|仅保留旧值，当前资产登记不再使用；租户内用户
is_active|bool|是否启用|R|
version_no|int|乐观锁版本号|R|
remark|text|备注||
""", unique=[("org_id", "location_no")], on_delete={"parent_id": "restrict", "default_department_id": "restrict", "default_custodian_user_id": "restrict"})
T("asset_location_item", "场所数量资产", "asset", "fact", "固定位置数量或一笔个人保管分配", "master",
  "历史数量资产兼容台账；不再用于新登记。新资产包括家具均逐件生成编号；原记录仍支持查询、减少数量及调拨、移交。", """
acquisition_source_code|code:asset_acquisition_source|登记来源|R|历史记录默认历史盘点；不补造入库关系
location_id|ref:asset_location|固定资产位置||为空表示个人保管，此时保管人必填
custody_location_note|str200|个人保管地点说明||选填，不代表固定位置；未审核自由文本不进入模型上下文
item_id|ref:md_item|物料|R|定义资产名称、规格和基本单位
asset_type_code|code:asset_type|资产类型|R|
quantity|qty|当前数量|R|按物料基本单位计量；不得小于零
unit_code_snapshot|code:md_unit|单位快照|RS|保存建档时的物料基本单位
department_id|ref:sys_department|责任部门||
custodian_user_id|ref:sys_user|保管人|P|租户内用户
status_code|code:asset_status|使用状态|R|
registration_status_code|code:asset_registration_status|登记确认状态|R|确认后原始登记信息不可修改
registered_at|ts|登记确认时间||
registered_by|ref:sys_user|登记确认人||
voided_at|ts|登记作废时间||
voided_by|ref:sys_user|登记作废人||
void_reason|text|登记作废原因||
version_no|int|乐观锁版本号|R|
remark|text|备注||
""", unique=[("location_id", "item_id")], checks=[("custody_reference", "location_id is not null or custodian_user_id is not null"), ("quantity_nonnegative", "quantity >= 0")],
  on_delete={"location_id": "restrict", "item_id": "restrict", "department_id": "restrict", "custodian_user_id": "restrict", "registered_by": "restrict", "voided_by": "restrict"})
T("asset_register", "单件设备台账", "asset", "entity", "一件需要独立编号和生命周期跟踪的资产", "master",
  "所有纳入资产管理的新实物均逐件登记；每个资产编号对应一件实物，可关联维修工单和报废处置。", """
acquisition_source_code|code:asset_acquisition_source|登记来源|R|历史记录默认历史盘点；不补造入库关系
asset_no|no|资产编号|R|组织内有效记录唯一
item_id|ref:md_item|物料|R|定义资产名称、规格和基本单位
asset_type_code|code:asset_type|资产类型|R|
serial_no|no|生产序列号||出厂编号
location_id|ref:asset_location|固定资产位置||为空表示个人保管，此时保管人必填
custody_location_note|str200|个人保管地点说明||选填，不代表固定位置；未审核自由文本不进入模型上下文
department_id|ref:sys_department|责任部门||
custodian_user_id|ref:sys_user|保管人|P|租户内用户
status_code|code:asset_status|资产状态|R|
acquired_date|date|购置日期||
original_amount|money|购置原值||人民币元；一期仅记录，不计提折旧
registration_status_code|code:asset_registration_status|登记确认状态|R|确认后原始登记信息不可修改
registered_at|ts|登记确认时间||
registered_by|ref:sys_user|登记确认人||
voided_at|ts|登记作废时间||
voided_by|ref:sys_user|登记作废人||
void_reason|text|登记作废原因||
version_no|int|乐观锁版本号|R|
remark|text|备注||
""", unique=[("org_id", "asset_no")], checks=[("custody_reference", "location_id is not null or custodian_user_id is not null"), ("original_amount_nonnegative", "original_amount is null or original_amount >= 0")],
  on_delete={"item_id": "restrict", "location_id": "restrict", "department_id": "restrict", "custodian_user_id": "restrict", "registered_by": "restrict", "voided_by": "restrict"})
T("asset_stock_registration_plan", "入库资产登记配置", "asset", "fact", "一条库存明细的资产责任、编号与原值配置", "txn",
  "由资产模块拥有；草稿随库存明细替换；新收货确认时与库存和资产登记共用事务。", """
stock_order_line_id|ref:inv_stock_order_line|来源库存明细|R|唯一
department_id|ref:sys_department|本次资产责任部门||为空时取收货仓库默认部门
custodian_user_id|ref:sys_user|本次资产保管人|P|可选
asset_no|no|本次指定资产编号||仅数量为一可填；空值自动逐件生成
acquired_date|date|购置日期||可选
original_amount|money|资产单件原值||元；空值表示未知，零表示已知为零
""", owner="asset_management", unique=[("stock_order_line_id",)],
  checks=[("original_amount_nonnegative", "original_amount IS NULL OR original_amount >= 0")],
  on_delete={"stock_order_line_id": "cascade", "department_id": "restrict", "custodian_user_id": "restrict"})
T("asset_stock_receipt", "资产收货登记任务", "asset", "fact", "一条入库流水或一次期初库存人工核对的资产登记任务", "txn",
  "新收货来源唯一；期初核对不补造流水。已关联数量包含待确认登记，不因领用和退库重复累计。", """
stock_transaction_id|ref:inv_stock_transaction|来源入库流水||与期初余额二选一，唯一
source_balance_id|ref:inv_stock_balance|期初核对余额||与来源流水二选一，唯一
stock_order_line_id|ref:inv_stock_order_line|来源入库明细||期初人工核对为空
warehouse_id|ref:inv_warehouse|收货仓库|R|
item_id|ref:md_item|物料|R|
lot_id|ref:inv_lot|来源批次||
management_mode_code_snapshot|code:asset_management_mode|登记方式快照|RS|新收货固定 individual；保留历史 batch 快照
asset_type_code_snapshot|code:asset_type|资产类型快照|RS|
stock_status_code_snapshot|code:inv_stock_status|来源库存状态快照|RS|
quantity|qty|应登记数量|R|物料基本单位
registered_quantity|qty|累计已关联数量|R|不超过应登记数量
is_reversed|bool|来源入库是否冲销|R|
""", owner="asset_management", unique=[("stock_transaction_id",), ("source_balance_id",)],
  checks=[("one_source", "(stock_transaction_id is not null) <> (source_balance_id is not null)"),
          ("quantity", "quantity > 0 and registered_quantity >= 0 and registered_quantity <= quantity")],
  on_delete={"stock_transaction_id": "restrict", "source_balance_id": "restrict", "stock_order_line_id": "restrict", "warehouse_id": "restrict", "item_id": "restrict", "lot_id": "restrict"})
T("asset_stock_binding", "资产实物分配", "asset", "fact", "同来源、同资产和同库存状态的一段当前实物数量", "txn",
  "仓库为空表示已领用；零数量保留流转历史，不与资产总量相加。单件资产仅允许一条正数量分配。", """
receipt_id|ref:asset_stock_receipt|原始登记任务|R|退库不变更
previous_binding_id|ref:asset_stock_binding|拆分前实物分配||保留原始借出身份链
acquisition_source_code_snapshot|code:asset_acquisition_source|期初关联前登记来源快照|S|解除未流转期初关联时恢复
asset_register_id|ref:asset_register|单件资产||与数量资产二选一
location_item_id|ref:asset_location_item|数量资产||与单件资产二选一
warehouse_id|ref:inv_warehouse|当前账面仓库||已领用时为空；借出仍按库存状态记账
stock_status_code|code:inv_stock_status|当前库存状态|R|
quantity|qty|当前分配数量|R|基本单位；流转后可为零
""", owner="asset_management", checks=[("one_asset", "(asset_register_id is not null) <> (location_item_id is not null)"), ("quantity", "quantity >= 0"), ("individual_quantity", "asset_register_id is null or quantity in (0, 1)")],
  on_delete={"receipt_id": "restrict", "previous_binding_id": "restrict", "asset_register_id": "restrict", "location_item_id": "restrict", "warehouse_id": "restrict"})
T("asset_stock_selection", "库存明细资产选择", "asset", "fact", "一条库存明细选择的一段实物及交付目标", "txn",
  "草稿随明细替换；确认后保留输入和结果分配供追溯。不在 JSON 中存关联 ID 数组。", """
stock_order_line_id|ref:inv_stock_order_line|库存明细|R|
binding_id|ref:asset_stock_binding|来源实物分配|R|
result_binding_id|ref:asset_stock_binding|过账结果分配||未过账时为空
quantity|qty|流转数量|R|基本单位
asset_no_snapshot|str64|资产编号快照|S|数量资产为空
management_mode_code_snapshot|code:asset_management_mode|登记方式快照|RS|
target_location_id|ref:md_location|交付统一位置||调拨和退库以仓库位置为准
department_id|ref:sys_department|目标责任部门||发放时必填
custodian_user_id|ref:sys_user|目标保管人|P|
""", owner="asset_management", unique=[("stock_order_line_id", "binding_id")], checks=[("quantity", "quantity > 0")],
  on_delete={"stock_order_line_id": "cascade", "binding_id": "restrict", "result_binding_id": "restrict", "target_location_id": "restrict", "department_id": "restrict", "custodian_user_id": "restrict"})
T("asset_handover", "资产交接单", "asset", "fact", "一次固定资产责任关系交接", "txn",
  "教师离职或人工发起的资产交接单；接任教师逐项接收，退回后勤的资产由后勤确认。", """
handover_no|no|交接单号|R|组织内唯一
source_type_code|code:asset_handover_source_type|来源类型|R|
source_id|uuid|来源业务记录||受控多态引用，不声明外键
transferor_user_id|ref:sys_user|交出人||
transferor_name_snapshot|name|交出人姓名快照|RSP|
status_code|code:asset_handover_status|交接状态|R|
submitted_at|ts|提交接收时间||
submitted_by|ref:sys_user|提交人||
completed_at|ts|完成时间||
completed_by|ref:sys_user|完成人||
voided_at|ts|作废时间||
voided_by|ref:sys_user|作废人||
void_reason|text|作废原因||
version_no|int|乐观锁版本号|R|
remark|text|交接备注||
""", unique=[("org_id", "handover_no")], on_delete={"transferor_user_id": "restrict", "submitted_by": "restrict", "completed_by": "restrict", "voided_by": "restrict"})
T("asset_handover_line", "资产交接明细", "asset", "fact", "资产交接单中的一个资产接收项", "txn",
  "单件资产与场所数量资产二选一；保存交接发生时的责任关系与资产信息快照。", """
handover_id|ref:asset_handover|资产交接单|R|
asset_register_id|ref:asset_register|单件设备||与场所数量资产二选一
location_item_id|ref:asset_location_item|场所数量资产||与单件设备二选一
asset_no_snapshot|no|资产编号快照|S|
asset_name_snapshot|name|资产名称快照|RS|
specification_snapshot|str255|规格快照|S|
quantity|qty|交接数量|R|正数；单件资产恒为一
unit_code_snapshot|code:md_unit|单位快照|RS|
disposition_code|code:asset_handover_disposition|处理方式|R|
from_location_id|ref:asset_location|原资产位置||个人保管时为空，保留原保管人
from_department_id|ref:sys_department|原责任部门||
from_custodian_user_id|ref:sys_user|原保管人|P|
to_location_id|ref:asset_location|目标资产位置|R|
to_department_id|ref:sys_department|目标责任部门|R|
to_custodian_user_id|ref:sys_user|目标保管人|P|移交接任教师时必填；退回后勤时为空
status_code|code:asset_handover_line_status|接收状态|R|
rejection_reason|text|拒收原因||
confirmed_at|ts|确认接收时间||
confirmed_by|ref:sys_user|确认接收人||
sort_no|int|显示顺序|R|
""", checks=[("one_target", "(asset_register_id is not null) <> (location_item_id is not null)"), ("quantity_positive", "quantity > 0"), ("individual_quantity_one", "asset_register_id is null or quantity = 1")],
  on_delete={"handover_id": "cascade", "asset_register_id": "restrict", "location_item_id": "restrict", "from_location_id": "restrict", "from_department_id": "restrict", "from_custodian_user_id": "restrict", "to_location_id": "restrict", "to_department_id": "restrict", "to_custodian_user_id": "restrict", "confirmed_by": "restrict"})
T("asset_change_event", "资产变更事件", "asset", "fact", "一次资产数量、地点、责任人或状态变化", "append",
  "只追加、不修改和删除；单件设备与场所数量资产二选一。来源业务记录使用受控多态引用。", """
asset_register_id|ref:asset_register|单件设备||与场所数量资产二选一
location_item_id|ref:asset_location_item|场所数量资产||与单件设备二选一
event_type_code|code:asset_change_event_type|变更类型|R|
quantity_before|qty|变更前数量||单件设备为空
quantity_after|qty|变更后数量||单件设备为空
from_location_id|ref:asset_location|变更前资产位置||
to_location_id|ref:asset_location|变更后资产位置||
from_department_id|ref:sys_department|变更前责任部门||
to_department_id|ref:sys_department|变更后责任部门||
from_custodian_user_id|ref:sys_user|变更前保管人|P|
to_custodian_user_id|ref:sys_user|变更后保管人|P|
from_status_code|code:asset_status|变更前状态||
from_custody_location_note_snapshot|str200|变更前个人保管地点说明快照|S|作废本次责任移交时恢复；敏感级别：内部
to_status_code|code:asset_status|变更后状态||
source_type_code|code:asset_change_source_type|来源类型|R|
source_id|uuid|来源业务记录||维修或报废等跨模块多态引用，不声明外键；由服务校验
note|text|变更原因|R|
operator_user_id|ref:sys_user|操作人|R|
operator_name_snapshot|name|操作人姓名快照|RSP|
""", checks=[("one_target", "(asset_register_id is not null) <> (location_item_id is not null)")],
  on_delete={"asset_register_id": "restrict", "location_item_id": "restrict", "from_location_id": "restrict", "to_location_id": "restrict", "from_department_id": "restrict", "to_department_id": "restrict", "from_custodian_user_id": "restrict", "to_custodian_user_id": "restrict", "operator_user_id": "restrict"})
T("asset_disposal", "设备报废处置", "asset", "fact", "一台设备的一次报废处置过程", "txn",
  "支持维修工单转入和后勤直接登记；附件通过统一文件服务关联。", """
disposal_no|no|报废处置单号|RU|
asset_id|ref:asset_register|关联单件资产||直接登记非台账设备时为空
source_repair_order_id|uuid|来源维修工单||直接登记时为空；工单域不在本设计态字典范围，应用模型中声明外键 tkt_repair_order.id
source_repair_progress_id|uuid|本次转报废的维修进度||旧记录为空；工单域不在本设计态字典范围，应用模型声明外键 tkt_repair_progress.id；保留重复转报废的各次照片关联
source_repair_order_no_snapshot|no|来源维修工单号|S|
receiver_user_id|ref:sys_user|后勤接收账号|P|旧记录未补办接收时为空
receiver_name_snapshot|name|后勤接收人姓名快照|SP|
receiver_department_id|ref:sys_department|接收时责任部门||由接收账号当前有效部门确定
receiver_department_name_snapshot|name|接收时责任部门名称快照|S|
custody_event_id|ref:asset_change_event|本次接收的资产责任变更事件||保留原保管人、部门、位置及状态供作废回退
custody_asset_version_no|int|接收完成后的资产版本||完成处置和作废时核验
handler_user_id|ref:sys_user|实际处置经办账号|P|旧记录仅保留姓名快照
applicant_name_snapshot|name|登记人姓名|SP|
device_name_snapshot|name|设备名称|S|
category_code|code:asset_device_category|设备类别|R|
asset_no_snapshot|no|资产编号|S|
brand_model_snapshot|str128|品牌型号|S|
department_name_snapshot|name|使用部门名称|S|
location_snapshot|str255|设备存放地点|S|
disposal_reason|text|报废原因|R|
assessment_note|text|技术判断说明||
remark|text|备注||
status_code|code:asset_disposal_status|处置状态|R|
disposal_method_code|code:asset_disposal_method|处置方式||
disposal_date|date|实际处置日期||
handler_name_snapshot|name|处置人姓名|SP|
disposal_note|text|处置说明||
disposed_at|ts|完成处置时间||
disposed_by|ref:sys_user|完成处置人||
voided_at|ts|作废时间||
voided_by|ref:sys_user|作废人||
void_reason|text|作废原因||
version|int|乐观锁版本号|R|
""", unique=[("disposal_no",)], time_field="created_at", rules=["未作废记录的来源维修工单唯一；活动模型使用部分唯一索引。"],
  on_delete={"asset_id": "restrict", "receiver_user_id": "restrict", "receiver_department_id": "restrict", "custody_event_id": "restrict", "handler_user_id": "restrict"})
# 来源维修工单仅限制未作废的报废单唯一；活动模型中的部分唯一索引为最终定义。

# ───────────────────────── 审批流程 ─────────────────────────
T("wf_definition", "流程定义", "workflow", "entity", "一个审批流程", "master", "", """
definition_no|no|流程编号|RU|
definition_name|name|流程名称|R|
business_type_code|code:wf_business_type|业务类型|R|
description|text|说明||
current_version_id|ref:wf_definition_version|当前版本||
is_default|bool|是否为组织同业务类型默认流程；非默认启用流程供明确指定使用|R|默认启用，兼容原有流程选择
is_active|bool|是否启用|R|
""", source="workflow_definitions")
T("wf_definition_version", "流程版本", "workflow", "entity", "流程的一个版本", "txn", "", """
definition_id|ref:wf_definition|流程定义|R|
version_no|int|版本号|R|
bpmn_process_no|str128|BPMN 流程标识|R|
bpmn_xml|text|BPMN 定义||
spiff_spec_snapshot|json|引擎规格快照|S|
status_code|code:wf_definition_version_status|状态|R|
published_at|ts|发布时间||
""", org=False, unique=[("definition_id", "version_no")], source="workflow_definition_versions")
T("wf_instance", "流程实例", "workflow", "fact", "一次审批流程的运行", "txn", "", """
definition_id|ref:wf_definition|流程定义|R|
version_id|ref:wf_definition_version|流程版本|R|
business_type_code|code:wf_business_type|业务类型|R|
business_id|uuid|业务单据|R|多态引用，类型见业务类型
status_code|code:wf_instance_status|状态|R|
ai_analysis_status_code|code:wf_ai_analysis_status|AI分析状态|R|默认not_applicable，不影响审批状态
ai_analysis|text|AI参考分析||各节点共用，与人工审批意见分开，按业务读取权限返回
ai_analysis_model|str128|分析模型||不保存密钥
ai_analysis_source_hash|str64|分析事实指纹||脱敏事实的SHA-256
ai_analysis_generated_at|ts|分析完成时间||
ai_analysis_started_at|ts|分析执行租约开始时间||
ai_analysis_error|str300|分析失败原因||不保存模型原始响应
bpmn_activity_no|str128|当前节点||
workflow_state_snapshot|json|引擎状态|S|
started_by|ref:sys_user|发起人|R|
started_at|ts|发起时间|R|
ended_at|ts|结束时间||
""", time_field="started_at", source="workflow_instances")
T("wf_task", "审批任务", "workflow", "fact", "流程中的一个待办审批任务", "txn", "", """
instance_id|ref:wf_instance|流程实例|R|
task_key|key|节点标识|R|BPMN 中的任务节点
task_name|name|任务名称|R|
spiff_task_no|str64|引擎任务标识||
assignee_type_code|code:wf_assignee_type|审批人类型|R|
assignee_value|str256|审批人配置||
approval_mode_code|code:wf_approval_mode|多人审批方式|R|
assignee_user_id|ref:sys_user|处理人||
status_code|code:wf_task_status|状态|R|
arrived_at|ts|到达时间|R|
completed_at|ts|完成时间||
completed_by|ref:sys_user|完成人||
outcome_code|code:wf_task_outcome|审批结果||
comment|text|审批意见||
""", time_field="arrived_at", source="workflow_tasks")
T("wf_task_candidate", "审批候选人", "workflow", "bridge", "一个审批任务的一个候选处理人", "txn", "", """
task_id|ref:wf_task|审批任务|R|
user_id|ref:sys_user|候选人|R|
""", unique=[("task_id", "user_id")], source="workflow_tasks.candidate_profile_ids")
T("wf_task_action", "审批记录", "workflow", "log", "一次审批动作", "log", "", """
instance_id|ref:wf_instance|流程实例|R|
task_id|ref:wf_task|审批任务||
action_code|code:wf_action|动作|R|
actor_user_id|ref:sys_user|操作人|R|
comment|text|意见||
payload|json|附加信息||
""", source="workflow_task_actions")
T("wf_cc_record", "抄送记录", "workflow", "fact", "一次抄送给一个人", "txn", "", """
instance_id|ref:wf_instance|流程实例|R|
task_id|ref:wf_task|审批任务||
task_key|key|节点标识||
business_type_code|code:wf_business_type|业务类型|R|
business_id|uuid|业务单据|R|多态引用
cc_type_code|code:wf_cc_type|抄送对象类型|R|
recipient_user_id|ref:sys_user|接收人|R|
status_code|code:wf_read_status|阅读状态|R|
read_at|ts|阅读时间||
payload|json|附加信息||
""", source="workflow_cc_records")

# ───────────────────────── 通知与公告 ─────────────────────────
T("ntf_notice", "公告", "notify", "entity", "一条通知公告", "master", "", """
title|title|标题|R|
summary|text|内容||
notice_type_code|code:ntf_notice_type|公告类型|R|
is_shown_on_home|bool|是否在首页显示|R|
status_code|code:ntf_notice_status|状态|R|
published_by|ref:sys_user|发布人||
publisher_name_snapshot|name|发布人姓名|S|
published_at|ts|发布时间||
""", time_field="published_at", source="notice_announcements")
T("ntf_notice_target", "公告接收范围", "notify", "bridge", "一条公告的一个接收对象", "txn", "", """
notice_id|ref:ntf_notice|公告|R|
target_type_code|code:ntf_target_type|对象类型|R|
role_id|ref:sys_role|角色||
user_id|ref:sys_user|用户||
""", source="notice_announcement_targets")
T("ntf_notice_read", "公告阅读记录", "notify", "fact", "一个用户阅读一条公告", "txn", "", """
notice_id|ref:ntf_notice|公告|R|
user_id|ref:sys_user|用户|R|
read_at|ts|阅读时间|R|
""", unique=[("notice_id", "user_id")], source="notice_announcement_reads")
T("ntf_scene", "通知场景", "notify", "entity", "一个由业务代码触发的通知场景", "master",
  "`scene_key` 由代码定义，如 leave_approved。", """
scene_key|key|场景标识|RU|
scene_name|name|场景名称|R|
module_code|code:sys_module|所属模块|R|
description|text|说明||
severity_code|code:ntf_severity|重要程度|R|
fallback_policy_code|code:ntf_fallback_policy|渠道降级策略|R|
is_active|bool|是否启用|R|
""", org=False, source="notification_scenes")
T("ntf_scene_channel", "场景渠道", "notify", "bridge", "一个通知场景启用的一个渠道", "txn", "", """
scene_id|ref:ntf_scene|通知场景|R|
channel_code|code:ntf_channel|渠道|R|
is_active|bool|是否启用|R|
""", org=False, unique=[("scene_id", "channel_code")], source="notification_scenes 渠道开关")
T("ntf_template", "通知模板", "notify", "entity", "一个场景在一个渠道上的模板", "master", "", """
scene_id|ref:ntf_scene|通知场景|R|
channel_code|code:ntf_channel|渠道|R|
title_template|str512|标题模板||
content_template|text|内容模板||
wechat_template_no|str128|微信模板标识||
data_mapping_config|json|字段映射配置||
is_active|bool|是否启用|R|
""", org=False, unique=[("scene_id", "channel_code")], source="notification_templates")
T("ntf_route", "通知路由", "notify", "entity", "一个场景的一条接收人规则", "master", "", """
scene_id|ref:ntf_scene|通知场景|R|
target_type_code|code:ntf_target_type|接收对象类型|R|
role_id|ref:sys_role|角色||
user_id|ref:sys_user|用户||
permission_id|ref:sys_permission|权限||
actor_key|key|业务相关人标识||如 applicant、homeroom_teacher
org_scope_code|code:ntf_route_org_scope|组织范围|R|
is_active|bool|是否启用|R|
""", org=False, source="notification_routes")
T("ntf_notification", "站内通知", "notify", "fact", "一次业务事件产生的一条通知", "txn", "", """
scene_id|ref:ntf_scene|通知场景|R|
scene_name_snapshot|name|场景名称|S|
title|title|标题|R|
content|text|内容||
severity_code|code:ntf_severity|重要程度|R|
status_code|code:ntf_notification_status|状态|R|
source_module_code|code:sys_module|来源模块||
business_type_code|code:wf_business_type|业务类型||
business_id|uuid|业务单据||多态引用
event_key|key|事件幂等键|U|
redirect_url|url|跳转地址||
payload|json|附加信息||
occurred_at|ts|发生时间|R|
""", time_field="occurred_at", source="notifications")
T("ntf_recipient", "通知接收人", "notify", "fact", "一条通知的一个接收人", "txn", "", """
notification_id|ref:ntf_notification|通知|R|
user_id|ref:sys_user|接收人|R|
status_code|code:ntf_recipient_status|阅读状态|R|
read_at|ts|阅读时间||
""", unique=[("notification_id", "user_id")], source="notification_recipients")
T("ntf_preference", "通知偏好", "notify", "entity", "一个用户对一个场景一个渠道的偏好", "txn", "", """
user_id|ref:sys_user|用户|R|
scene_id|ref:ntf_scene|通知场景|R|
channel_code|code:ntf_channel|渠道|R|
is_enabled_by_user|bool|是否接收|R|
""", org=False, unique=[("user_id", "scene_id", "channel_code")], source="notification_preferences")
T("ntf_channel_binding", "通知渠道绑定", "notify", "entity", "一个用户在一个外部渠道的绑定", "master", "", """
user_id|ref:sys_user|用户|R|
channel_code|code:ntf_channel|渠道|R|
provider_code|code:ntf_provider|服务商|R|
appid|str128|应用 ID|R|
external_user_no|str128|外部用户标识|RP|如 openid
unionid|str128|unionid|P|
bound_at|ts|绑定时间||
is_active|bool|是否有效|R|
""", org=False, unique=[("channel_code", "provider_code", "appid", "external_user_no")], source="user_notification_channel_bindings")
T("ntf_delivery_log", "通知投递日志", "notify", "log", "一次渠道投递尝试", "log", "", """
recipient_id|ref:ntf_recipient|通知接收人|R|
channel_code|code:ntf_channel|渠道|R|
provider_code|code:ntf_provider|服务商||
target_address|str255|投递地址|P|openid 或手机号
status_code|code:ntf_delivery_status|投递状态|R|
request_payload|json|请求报文||
response_payload|json|响应报文||
error_message|text|错误信息||
""", source="notification_delivery_logs")
T("ntf_event_log", "通知事件日志", "notify", "log", "一次业务事件的处理记录", "log", "", """
scene_id|ref:ntf_scene|通知场景||
business_type_code|code:wf_business_type|业务类型||
business_id|uuid|业务单据||多态引用
status_code|code:ntf_event_status|处理结果|R|
message|text|说明||
payload|json|事件内容||
""", source="notification_event_logs")

# ───────────────────────── 审计与集成 ─────────────────────────
T("audit_operation_log", "操作日志", "audit", "log", "一次操作或已登记的敏感数据访问请求", "log",
  "只追加，不可修改、删除。", """
module_code|code:sys_module|模块|R|
action_code|code:audit_action|操作类型|R|
target_type_code|code:audit_target_type|操作对象类型||
target_id|uuid|操作对象||多态引用
actor_user_id|ref:sys_user|操作人||
is_agent_action|bool|是否智能体代为操作|R|
is_sensitive|bool|是否已登记的敏感数据操作|R|历史记录默认否
request_id|uuid|请求审计关联标识||服务端生成；非业务外键
request_method|str8|HTTP 方法||
request_path|str512|HTTP 路由模板||不含业务值、查询参数或令牌
http_status|int|HTTP 响应状态||不等同于完成文件下载
content|text|操作摘要||
request_payload|text|脱敏后的 JSON 请求正文|P|详情权限可见
response_payload|text|脱敏后的 JSON 响应正文|P|详情权限可见
ip_address|str64|IP 地址|P|
""", source="operation_logs + 各类 *_audits")
T("int_outbox_event", "事件出站", "audit", "fact", "一个待发送或已发送的领域事件", "txn",
  "事务内写入，再由后台投递；通知、待办、智能体触发都从这里获取事件。", """
producer_module_code|code:sys_module|生产模块|R|
event_type_code|code:int_event_type|事件类型|R|
exchange|str128|交换机|R|
routing_key|str128|路由键|R|
payload|json|事件内容|R|
header_meta|json|报文头||
status_code|code:int_outbox_status|状态|R|
retry_count|int|已重试次数|R|
max_retries|int|最多重试次数|R|
next_attempt_at|ts|下次尝试时间||
last_error|text|最近错误||
published_at|ts|发送时间||
""", org=False, source="message_outbox_events")

# ───────────────────────── AI 资源检索（租户内平台配置） ─────────────────────────
T("ai_resource_bundle", "AI 资源索引版本", "ai", "entity", "当前租户一个命名空间的一次元数据索引发布", "txn",
  "只保存已审核元数据的向量模型身份和版本；不包含业务记录、聊天或模型密钥。", """
namespace|str128|目录命名空间|R|服务端定义的资源目录命名空间
revision|str64|版本摘要|R|目录与向量模型身份的 SHA256 版本摘要
model|text|向量模型身份|R|包含接口、模型、维度和文本版本，不含密钥
dimensions|int|向量维度|R|正整数；所属定义向量的实际维度
  """, org=False, unique=[("namespace", "revision")], checks=[("dimensions", "dimensions > 0")],
  on_delete={"created_by": "SET NULL", "updated_by": "SET NULL"}, unique_constraints=True,
  rules=["租户通过 schema 隔离；namespace 由服务端提供", "同一 namespace 与 revision 的模型身份和维度不可变"],
  notes=["ORM 定义由 app/modules/harness_discovery/index_models.py 维护；迁移由用户生成和执行"])

T("ai_resource_document", "AI 资源索引定义", "ai", "entity", "一个索引版本内的一份已审核表、接口或指标定义的向量", "txn",
  "只保存审核元数据的稠密向量和内容摘要，不包含业务记录。", """
bundle_id|ref:ai_resource_bundle|所属索引版本|R|引用 ai_resource_bundle.id；命名空间与版本摘要从所属版本取得
document_key|text|稳定定义标识|R|由服务端生成，如 resource:edu_teacher；不是业务实体主键
content_hash|str64|定义内容摘要|R|审核定义的 SHA256 摘要；检索时核对当前授权定义
embedding|vector|元数据向量|R|pgvector 稠密向量；维度由所属索引版本记录，不包含业务行
  """, org=False, unique=[("bundle_id", "document_key")], unique_constraints=True,
  on_delete={"bundle_id": "CASCADE", "created_by": "SET NULL", "updated_by": "SET NULL"},
  rules=["检索按当前用户的允许定义与内容摘要过滤后计算距离", "不重复存储 namespace 与 revision 字符串关联"])

T("ai_resource_active", "AI 资源活动索引", "ai", "entity", "当前租户一个目录命名空间的活动索引版本指针", "txn",
  "发布事务内原子切换；构建失败保留旧版本。", """
namespace|str128|目录命名空间|RU|服务端定义的资源目录命名空间；租户内唯一
bundle_id|ref:ai_resource_bundle|活动索引版本|R|引用 ai_resource_bundle.id；发布事务内原子切换
  """, org=False, unique_constraints=True,
  on_delete={"bundle_id": "RESTRICT", "created_by": "SET NULL", "updated_by": "SET NULL"},
  rules=["活动版本的命名空间必须与指针一致，发布与检索均校验", "活动指针仍引用的版本不能删除"])

# ───────── 学业预警与帮扶（2026-10-28；源码定义，不证明目标库已迁移） ─────────
DICTS.update({
    "edu_student_warning_status": ("学业预警状态", "global", "open:待核实;following:帮扶中;reviewing:待结案;closed:已解除"),
    "edu_student_warning_conclusion": ("预警帮扶结案结论", "global", "resolved:达标结案;exception:主管特殊结案;invalid:误报作废"),
    "edu_student_warning_followup_kind": ("预警帮扶记录类型", "global", "talk:学生谈话;parent:家长沟通;tutoring:学习辅导;homework:作业督促;review:阶段复查;other:其他;system:流程记录"),
})
T("edu_warn_rule", "学业预警规则", "student", "entity", "一个组织的一条固定预警规则参数", "master",
  "兼容已有 rule_code、is_enabled 字段；仅支持三类规则，不增加通用表达式。", """
rule_code|str64|固定规则标识|R|兼容已有字段；absence_streak、failing_score、homework_overdue
is_enabled|bool|是否启用|R|兼容已有字段
threshold_value|rate|触发阈值||天数或及格百分比，按规则解释；ORM numeric(8,2)
recovery_days|int|连续正常教学日数|R|
response_hours|int|首次响应小时数|R|
review_days|int|默认复查周期天数|R|
""", unique=[("org_id", "rule_code")], owner="education")
T("edu_warn_ticket", "学业预警单", "student", "fact", "一名学生因一条规则产生的一轮预警", "master",
  "沿用原预警实体；同组织学生同规则同时仅一张未结案单；既有字段不无关改名。", """
ticket_no|no|预警单号|RO|
student_id|ref:edu_student|学生|R|
class_id|ref:edu_class|触发班级|R|
term_id|ref:edu_term|触发学期||旧单可能为空
rule_code|str64|固定规则标识|R|兼容原字段
category|str16|预警类别|R|兼容原字段
level|str8|预警等级|R|兼容原字段
status_code|code:edu_student_warning_status|预警状态|R|
trigger_date|date|首次命中日期|R|
summary|text|命中说明|RP|不向 AI 发布
evidence|json|当前事实摘要|RP|窗口、描述、数量及是否可解除，不存关联 ID 数组
owner_name|str128|责任人展示姓名|RP|兼容原字段；实际责任关系由 assignee_user_id 表达
assignee_user_id|ref:sys_user|主责任人||为空时待分派
due_at|ts|首次响应截止时间||
last_hit_at|ts|最近命中时间||
verified_note|text|问题核实说明|P|不向 AI 发布
conclusion_code|code:edu_student_warning_conclusion|结案结论||
rule_snapshot|json|首次规则参数快照|RS|threshold_value、recovery_days、response_hours、review_days
is_ready_to_close|bool|风险条件是否消除|R|
is_notification_pending|bool|是否待发送责任通知|R|
reminded_at|ts|超期提醒时间||
review_reminded_at|ts|复查前提醒时间||
review_invalidated_at|ts|复查依据变更时间||通知投递不影响复查
close_note|text|结案说明|P|不向 AI 发布
closed_at|ts|结案时间||
closed_by|ref:sys_user|结案人||
""", owner="education", rules=["达标结案要求核实、计划、最新有效复查、目标达成且风险消除，未完成措施如实保留", "特殊结案仍要求必需措施完成", "高等级普通结案及特殊结案要求复核权限"])
T("edu_warn_followup", "预警帮扶跟进", "student", "fact", "一次帮扶或流程跟进记录", "master",
  "沿用原表，只追加业务记录；不允许客户端冒用登记人姓名。", """
ticket_id|ref:edu_warn_ticket|预警单|R|
visitor_name|str128|登记人姓名快照|RP|兼容原字段，实际动作人由 created_by 表达
kind_code|code:edu_student_warning_followup_kind|记录类型|R|
content|text|跟进内容|RP|不向 AI 发布；向家长发送须另填已确认公开内容
""", owner="education")
T("edu_stu_help_plan", "学生帮扶计划", "student", "entity", "一张预警的帮扶目标和计划周期", "txn",
  "调整过程写入原跟进表；措施通过子表表达。", """
ticket_id|ref:edu_warn_ticket|预警单|RU|
goal|text|帮扶目标|RP|不向 AI 发布
criteria|text|可验证达标条件|RP|不向 AI 发布
start_date|date|开始日期|R|
review_date|date|复查日期|R|
""", unique=[("ticket_id",)], owner="education")
T("edu_stu_help_measure", "学生帮扶措施", "student", "fact", "计划下的一项帮扶措施", "txn", "", """
plan_id|ref:edu_stu_help_plan|帮扶计划|R|
executor_user_id|ref:sys_user|执行人|R|
content|text|措施内容|RP|不向 AI 发布
due_date|date|完成期限|R|
is_required|bool|是否为计划必需措施|R|达标结案可保留未完成；特殊结案仍须完成
completed_at|ts|完成时间||
result_note|text|执行结果|P|不向 AI 发布
""", owner="education")
T("edu_stu_help_review", "学生帮扶复查", "student", "fact", "一次帮扶复查及结论", "append",
  "只追加；无修改、删除接口。", """
ticket_id|ref:edu_warn_ticket|预警单|R|
is_goal_met|bool|目标是否达成|R|人工确认
is_source_resolved|bool|风险条件是否消除|R|系统核验
note|text|复查结论|RP|不向 AI 发布
""", owner="education", time_field="created_at")
T("edu_stu_warning_basis", "学生预警依据", "student", "fact", "预警关联的一条业务事实及首次快照", "txn",
  "沿用原字典实体名引用；ORM 外键分别指向 edu_att_record、edu_exam_score、edu_homework_recipient。", """
ticket_id|ref:edu_warn_ticket|预警单|R|
basis_key|key|来源稳定标识|R|来源类型加主键；关系仍由以下外键表达
attendance_record_id|ref:edu_attendance_record|来源考勤||与成绩、学生作业三选一
score_id|ref:edu_score|来源成绩||与考勤、学生作业三选一
homework_recipient_id|ref:edu_homework_recipient|来源学生作业||与考勤、成绩三选一
resolution_score_id|ref:edu_score|后续同课程及格成绩||须同一学生、课程且晚于原考核；允许跨学期、开课计划
description_snapshot|text|首次命中事实快照|RPS|不向 AI 发布
occurred_date_snapshot|date|业务日期快照|S|
is_resolved|bool|最近核验是否消除|R|
""", unique=[("ticket_id", "basis_key")], owner="education",
  checks=[("one_source", "num_nonnulls(attendance_record_id, score_id, homework_recipient_id) = 1")])
