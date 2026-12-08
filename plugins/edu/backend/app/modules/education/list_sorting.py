"""本模块拥有的列表展示排序声明，保留原有查询权限与数据范围。"""
from app.framework.db.list_sorting import DISPLAY_FIELDS, ListSortPolicy

LIST_FIELDS = DISPLAY_FIELDS | frozenset(
    """
    a_amount a_count abbreviation abnormal_student absent_count academic_term academic_year
    academic_year_id academic_year_name academic_year_no account account_no accounts
    accumulated_depreciation_account accumulated_depreciation_amount action action_code
    activity_type actor_name actual actual_amount actual_salary address_name adjusted_amount
    admissions_teacher advance_amount affair_count affair_no after_recipe_name age alert_count
    alert_days amount appearance_rating applicant_name applicant_name_snapshot
    applicant_teacher_id applicant_teacher_name application_no applied_at approval_level
    approval_note approved_count area arrange_label arranged_count assessment_criteria
    assessment_date assessment_group assessment_group_name assessment_name assessor asset
    asset_category asset_category_name asset_count asset_name asset_no assets assignee_name
    assignment assistant_teacher_id associated_student_names attachments attempt_date attendance
    attendance_abnormal_count attendance_count attendance_date attendance_rate
    attendance_status_code attendance_time audience author author_name available available_count
    available_for_use_date available_machines available_quantity average_rating average_salary
    awarded_date b_amount balance_amount balance_quantity base_salary base_version_no_snapshot
    batch_name batch_no bed_count bed_no before_recipe_name benchmark bill_count bill_date
    bill_no billing_cycle_code binding_no birth_date bmi bonus brand_model bucket budget_against
    budget_amount building building_name business_date busy_period_count button_permissions
    c_amount c_count calcium_mg calculate_depreciation campaign_id campaign_name campus
    can_teach_offline can_teach_online canteen capability_code capacity categories category
    category_code category_id category_label category_name category_no certificate_no change_no
    change_rate change_type change_type_code change_type_label chapter chapter_name chapter_no
    check_date check_in_date check_no check_time check_type checked_at claimed_amount class_id
    class_ids class_major_id class_name class_name_snapshot class_no class_size code cohort
    collected_at comment commission_amount company company_name company_school completion_date
    completion_rate compliance conclusion confidence confirmed_by_name connection_name
    consecutive_periods content conversion_rate correction correction_completed_count
    correction_pending_count cost_center cost_center_name count country counts course course_id
    course_name course_no course_schedule course_type_code created_at creator_name credit
    credit_to currency currency_code current_location current_status custodian cycle data_scope
    data_source date date_range days deadline deadline_at debit decided_at deduct_amount
    deduct_mode deduction_amount default_consecutive_periods default_currency default_room_id
    delivery_mode_code department department_code department_name departments departure_date
    depreciation_amount depreciation_expense_account depreciation_method depreciation_schedule
    depreciation_start_date description destination_type detail device_code device_name
    difficulty difficulty_code dimension_config direction disabled dish_count dish_name dish_no
    display_name disposal_no disposition disposition_status distance_m doctype document_name
    document_status domain_label dorm_abnormal_count dorm_room_snapshot dormitory downtime
    due_at due_date duration_minutes duty_student early_leave_count edible_rate edition
    education_level_code effective_date effective_from effective_to email employed employee_name
    employment employment_id employment_rate employment_status_code employment_type_code
    enable_cwip_accounting enabled end_at end_date end_time energy_kcal enrolled enrollment_date
    enrollment_status entered_count equipment_name evaluation_type_code evaluation_type_label
    evaluator_name evaluator_user_ids event event_type evidence exam_date exam_name exam_no
    exam_type_label exception exception_days exception_type_code excluded_at exclusion_reason
    expected_count expected_date expense_account expense_type expiry_date exported_at
    exported_by extra_rate failure_date fault_type fee_item_id fee_item_name fee_status
    feedback_no feedback_type_code field file_name file_size finance_book finance_books
    first_arrival fiscal_year fixed_asset_account fixed_room_id floor floor_no follow_date
    food_category formula_status free_count free_times frequency_of_depreciation from_at
    from_date from_employee from_time full_name full_score further further_rate gender
    gender_code generated_at grade grade_level grading_scale_name grand_total gross_amount group
    group_name group_size guardian_name handler_name handling_note handling_result handover_date
    handover_no happened_at head_teacher head_teacher_id height_cm hire_date honor_level
    hospital_name house_name id identifier inbound_at inbound_date inbound_jin inbound_no
    incident_no incident_type_code ingredients inspection_date inspection_type inspector
    inspector_name instructor instructor_id instructor_name insurance_campus insurance_family
    insurance_remark insurance_student insurance_year intervals introduction
    invigilator_teacher_name ip is_absent is_active is_blocking is_container is_current
    is_formula_confirmed is_group is_lab_required is_nutrition_complete is_payment_confirmed
    is_preferred is_primary is_refundable is_return is_schedulable is_shown_in_timetable
    is_teaching is_work_study issue issue_code issue_count issue_date issued_at issuer item_code
    item_count item_id item_key item_label item_name item_name_snapshot item_names item_no
    item_no_snapshot item_type_code item_values items joining_date joint_group_no journal_entry
    key kind kind_label knowledge_base_name knowledge_point lab_id label last_departure late
    late_correction_count late_count late_first_count latest latest_access_label
    latest_exam_date latest_risk latitude lead_teacher_id leader league_join_date league_stage
    leave_count leave_date leave_days leave_minutes leave_no leave_reason leave_type
    leave_type_code leave_type_label lesson_date level lines location location_description
    location_name location_no log_type lot_no lower_limit lower_quantity machine_no major
    major_code major_id major_ids major_label major_name major_no manager manual
    manual_purchase_price marks material_id material_name material_request material_request_type
    material_status max_attempts max_online_classes max_quantity max_weekly_periods
    maximum_score meal_standard meal_type meal_type_label member_count menu_permissions message
    meter_type method metric metric_scores min_quantity minimum_fee missed mode mode_of_payment
    month monthly_salary name net_amount net_purchase_amount non_depreciable_category
    normal_days normal_required_periods note nutrition_passed nutrition_per_serving occupation
    occupied_count occurred_at occurrence_count occurrence_date offboarding_no offering_count
    offering_id offering_no offering_nos old_score_value on_hand_quantity on_leave_count
    only_arrears opening_accumulated_depreciation operator operator_name opinion order_no
    order_type_name org_id org_name original_date original_entry original_entry_id other_fee
    outstanding_amount overall_rating owner owner_name paid paid_amount paid_at paid_at_end
    paid_at_start paid_on paper_version papers parent_cost_center parent_location parent_name
    party_name party_type_code pass_time passing_score pay_channel_label pay_method_code
    payable_amount payment_date payment_no payment_type pending_count per_billed per_received
    performance_base performance_score period period_count period_end period_label period_price
    period_start person_name person_type place plan_name plan_no planned_at planned_purchase_jin
    point point_id point_name point_no political_status portion_rating position
    position_allowance position_major positive_rate post_kind posting_date posting_time
    present_count price_model_code primary priority priority_code
    procurement_execution_status_code production_date program progress protein_g
    publication_status publish_time published publisher punched_at purchase_date purchase_order
    purchase_receipt purpose qty quadrant quant_score quantity quantity_change quantity_kg
    question question_no question_number question_type question_type_code quota quotas radius
    radius_m range range_status_label rank rate rated_dish_count read_time reading reason
    reason_label received_qty receiver receiver_name recipe_id recipe_name record_no recorder
    reduction_applied reference reference_no refund_method_label refund_no refunded_at region
    rejected_count rejected_qty relation remaining_count remaining_periods remaining_quantity
    remark remarks repair_hours repair_no repair_status report_no report_time reported_at
    reporter reporter_class reporter_name reporter_name_snapshot reporter_student request_no
    requested_tuition_reduction required_days required_number required_periods reserved_quantity
    residence_type residence_type_code resolve_number response_count responsible_area result
    result_code result_label review_date review_note review_opinion review_status
    review_status_code reviewed_at reviewed_count reviewer_name risk_level role_code role_name
    room room_name room_no room_number room_type_code routine_score row row_count row_number
    rule rule_name rule_no rule_title rule_type_code safety_no safety_stock sales_invoice
    sample_retained sampled_count sampled_reviewed_count satisfaction satisfaction_rate
    scenario_key schedule schedule_date schedule_entry_id scheduled_date scheduled_periods
    schooling_length scope scope_code score score_level_label score_value security_checks
    sell_through_rate seq service_date session session_date session_name session_type_code
    set_warehouse settlement_cycle_code settlement_method_code severity shared_class_ids sheet
    sheet_no sla_status slot_label slot_name slot_type slot_type_code sold_quantity sort sort_no
    source source_code source_is_absent source_key source_label source_level source_location
    source_name source_no source_repair_order_no source_type specification
    specification_snapshot standard standard_name standard_unit_price start_date start_slot_name
    start_time starts_at state_label status status_code status_label status_text stem stock
    stock_after stock_before streak student student_batch_name student_count
    student_follow_status student_group student_id student_name student_no student_rate
    submission submitted_at submitted_count substitute_teacher_name suggested_purchase_jin
    summary supplied_quantity supplier supplier_group supplier_name supplier_no supplier_type
    target target_entry target_location target_scope_code target_stock task_code task_name
    task_no teacher teacher_count teacher_id teacher_ids teacher_name teacher_no
    teacher_role_code teacher_type_code teaching_age teaching_date teaching_quality_score
    teaching_weeks temperature temperature_rating template_id template_name
    temporary_leave_count term_id term_name term_no threshold ticket_no time time_slot_id title
    title_level_code title_snapshot to_at to_date to_employee to_status to_time today_usage
    topic_name total total_amount total_claimed_amount total_credit total_debit total_leave_days
    total_leave_minutes total_number_of_depreciations total_periods total_qty total_quantity_kg
    total_quota total_sanctioned_amount total_score tracking_owner transaction_date
    transaction_no triggered_at tuition_reduction type unallocated_amount unit unit_amount
    unit_name unit_price unit_type uom updated_at uploaded_at uploader_name upper_quantity
    urgency urgency_code used_count user_id user_remark username valid_from valid_to
    value_after_depreciation version_no visitor voucher_no voucher_type warehouse warehouse_id
    warehouse_name warehouse_no warning warning_no weekday weekly_periods weight
    wish_repeat_rate work_study year
    """.split()
)

LIST_SORT_POLICIES = (
    ListSortPolicy('GET', '/api/admission_application/list', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/admission_campaign/list', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/admission_teacher/list', fields=LIST_FIELDS),
    ListSortPolicy('POST', '/api/education/list', fields=LIST_FIELDS),
    ListSortPolicy('POST', '/api/education/grades/sheets/list', fields=LIST_FIELDS),
    ListSortPolicy('POST', '/api/education/exam-sessions/list', fields=LIST_FIELDS),
    ListSortPolicy('POST', '/api/education/schedule-changes/list', fields=LIST_FIELDS),
    ListSortPolicy('POST', '/api/education/teacher-leaves/list', fields=LIST_FIELDS),
    ListSortPolicy('POST', '/api/education/lesson-evaluations/tasks/list', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/lesson-plan-check/tasks', fields=LIST_FIELDS),
    ListSortPolicy('POST', '/api/education/question-bank/questions/list', fields=LIST_FIELDS),
    ListSortPolicy('POST', '/api/education/satisfaction/list', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/teaching-logs', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/courseware', fields=LIST_FIELDS,
                   aliases=(("updated_at", "courseware_updated_at"),)),
    ListSortPolicy('GET', '/api/education/duty/access-events', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/duty/daily', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/duty/warnings', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/quality/tasks', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/quality/records', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/inspection-tasks', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/student-works', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/teacher-offboardings', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/employment-statistics/students', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/teaching-checks/batches', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/teaching-checks/tasks', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/homework-collection/tasks', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/materials/items', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/materials/inbounds', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/materials/requests/mine', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/materials/requests', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/materials/movements', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/status-applications', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/attendance/sessions', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/attendance/records', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/attendance/reviews', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/warnings', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/phone/batches', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/dormitory/{kind}', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/student_leave/list', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/class_log', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/safety_incident', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/anonymous_report', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/hygiene', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/duty_eight', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/homeroom_ledger', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/student-exit-asset-checks', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/fee/standards', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/fee/bills', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/fee/payments', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/ar/fee-items', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/ar/refunds', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/education/payroll/salary-standards', fields=LIST_FIELDS),
    ListSortPolicy('POST', '/api/education/payroll/sheets/list', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/homeroom_payroll', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/homeroom_performance', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/homeroom_salary', fields=LIST_FIELDS),
    ListSortPolicy('POST', '/api/canteen/dishes/list', fields=LIST_FIELDS),
    ListSortPolicy('POST', '/api/canteen/surveys/list', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/canteen/ledger/records', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/canteen/ingredient/list', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/canteen/recipe/list', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/canteen/plan/list', fields=LIST_FIELDS),
    ListSortPolicy('POST', '/api/patrol/points/list', fields=LIST_FIELDS),
    ListSortPolicy('POST', '/api/patrol/records/list', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/asset-disposals', fields=LIST_FIELDS),
    ListSortPolicy('GET', '/api/repair_order/list', fields=LIST_FIELDS),
)
