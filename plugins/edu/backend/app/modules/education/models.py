"""表模型（edu_academic_year、edu_term、edu_time_slot、edu_room、edu_major、edu_course、edu_student、edu_registration、edu_registration_change、edu_class、edu_class_major、edu_class_member、edu_class_head_teacher、edu_teacher、edu_sched_teacher_course、edu_sched_teacher_profile、edu_sched_teacher_unavailable、edu_sched_course_offering、edu_sched_offering_teacher、edu_sched_rule、edu_sched_plan、edu_sched_entry、edu_att_session、edu_att_record、edu_att_duty_rule、edu_att_access_point、edu_att_access_event、edu_att_duty_daily、edu_att_duty_warning、edu_eval_quality_task、edu_eval_quality_task_teacher、edu_eval_quality_record、edu_eval_quality_metric、edu_eval_portrait_dimension、edu_eval_portrait_metric、edu_eval_portrait_snapshot、edu_eval_portrait_growth、edu_guardian、edu_student_guardian、edu_res_lab、edu_res_lab_device、edu_res_lab_usage、edu_res_lab_fault、edu_res_textbook、edu_res_textbook_issue）。

初始版本由 docs/foundation-platform/data-dictionary/tools/gen_models.py 按数据字典生成，之后以本文件为准维护。
"""

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import DateTime, Index, Numeric, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel

from app.framework.db.models import (
    audit_user_field,
    bool_field,
    created_at_field,
    deleted_at_field,
    flex_form_field,
    id_field,
    org_field,
    updated_at_field,
    utc_now,
)
from .lesson_resource_models import (  # noqa: F401 -- 随教育模型加载，不依赖 API 导入顺序
    EduResLessonBooking, EduResLessonRequirement, EduResLessonCheck, EduResLessonCheckItem, EduResLessonFault, EduResLessonTodo,
)
from .registration_compare_models import EduStuRegistrationComparison, EduStuRegistrationDifference  # noqa: F401
from .student_digital_resume_models import (  # noqa: F401
    EduStudentDigitalEvidence,
    EduStudentDigitalResumeAudit,
    EduStudentDigitalResumeConsent,
    EduStudentDigitalResumeVideo,
)


class EduAcademicYear(SQLModel, table=True):
    """学年：一行为一个学年。"""

    __tablename__ = "edu_academic_year"
    __table_args__ = (
        Index("uk_edu_academic_year_org_id_academic_year_no", "org_id", "academic_year_no", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '学年：一行为一个学年。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    academic_year_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '学年编号；如 2026-2027'})
    start_date: date = Field(nullable=False, sa_column_kwargs={'comment': '开始日期'})
    end_date: date = Field(nullable=False, sa_column_kwargs={'comment': '结束日期'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduTerm(SQLModel, table=True):
    """学期：一行为一个学期。"""

    __tablename__ = "edu_term"
    __table_args__ = (
        Index("uk_edu_term_org_id_academic_year_id_term_no", "org_id", "academic_year_id", "term_no", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '学期：一行为一个学期。“本学期”统一指本组织 `is_current = true` 的学期。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    academic_year_id: UUID = Field(foreign_key="edu_academic_year.id", index=True, nullable=False, sa_column_kwargs={'comment': '学年'})
    term_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '学期名称；如 2026 秋季学期'})
    term_no: int = Field(nullable=False, sa_column_kwargs={'comment': '学期序号；1 或 2'})
    start_date: date = Field(nullable=False, sa_column_kwargs={'comment': '开始日期'})
    end_date: date = Field(nullable=False, sa_column_kwargs={'comment': '结束日期'})
    teaching_weeks: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '教学周数'})
    is_current: bool = bool_field('是否当前学期；同一组织同时只有一个当前学期', default=False)
    is_active: bool = bool_field('是否启用', default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduTimeSlot(SQLModel, table=True):
    """节次：一行为一天中的一个节次。"""

    __tablename__ = "edu_time_slot"
    __table_args__ = (
        {'comment': '节次：一行为一天中的一个节次。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    slot_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '节次名称；如 第一节'})
    sort_no: int = Field(nullable=False, sa_column_kwargs={'comment': '排序'})
    start_time: time = Field(nullable=False, sa_column_kwargs={'comment': '开始时间'})
    end_time: time = Field(nullable=False, sa_column_kwargs={'comment': '结束时间'})
    slot_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '节次类型；字典 edu_slot_type'})
    is_schedulable: bool = bool_field('是否可排课', default=False)
    is_teaching: bool = bool_field('是否计入课时', default=False)
    is_shown_in_timetable: bool = bool_field('是否在课表显示', default=False)
    is_active: bool = bool_field('是否启用', default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduRoom(SQLModel, table=True):
    """教室场地：一行为一个教室或场地。"""

    __tablename__ = "edu_room"
    __table_args__ = (
        Index("uk_edu_room_org_id_room_no", "org_id", "room_no", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '教室场地：一行为一个教室或场地。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    room_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '场地编号'})
    room_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '场地名称'})
    room_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '场地类型；字典 edu_room_type'})
    capacity: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '容纳人数'})
    is_active: bool = bool_field('是否启用', default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduMajor(SQLModel, table=True):
    """专业：一行为一个专业。"""

    __tablename__ = "edu_major"
    __table_args__ = (
        Index("uk_edu_major_org_id_major_no", "org_id", "major_no", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '专业：一行为一个专业。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    major_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '专业编号'})
    major_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '专业名称'})
    department_id: UUID | None = Field(default=None, foreign_key="sys_department.id", index=True, nullable=True, sa_column_kwargs={'comment': '所属系部'})
    is_active: bool = bool_field('是否启用', default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduCourse(SQLModel, table=True):
    """课程：一行为一门课程。"""

    __tablename__ = "edu_course"
    __table_args__ = (
        Index("uk_edu_course_org_id_course_no", "org_id", "course_no", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '课程：一行为一门课程。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    course_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '课程编号'})
    course_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '课程名称'})
    major_id: UUID | None = Field(default=None, foreign_key="edu_major.id", index=True, nullable=True, sa_column_kwargs={'comment': '所属专业；公共课为空'})
    course_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '课程类型；字典 edu_course_type'})
    required_room_type_code: str | None = Field(default=None,max_length=64,sa_column_kwargs={'comment':'课程要求的场地类型；字典 edu_room_type；空值沿用原机房实训要求'})
    is_lab_required: bool = bool_field('是否需要机房或实训室', default=False)
    default_consecutive_periods: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '默认连排节数'})
    is_active: bool = bool_field('是否启用', default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduStudent(SQLModel, table=True):
    """学生（在校身份）：一行为一个人在一所学校的在校身份；同一人在不同学校各一行。"""

    __tablename__ = "edu_student"
    portrait_scope_revision: int = Field(default=0, nullable=False, sa_column_kwargs={"server_default": "0", "comment": "学生画像取数范围修订号；调整纳入开关时递增"})
    __table_args__ = (
        Index("uk_edu_student_org_id_student_no", "org_id", "student_no", unique=True, postgresql_where=text("deleted_at is null")),
        Index("uk_edu_student_party_id_org_id", "party_id", "org_id", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '学生（在校身份）：一行为一个人在一所学校的在校身份；同一人在不同学校各一行。角色表：以 `id` 为主键，`party_id` 关联人员。班级、考勤、请假、成绩、收费都关联这里的 `id`（即 `student_id`）。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    party_id: UUID = Field(foreign_key="md_person.party_id", nullable=False, sa_column_kwargs={'comment': '人员'})
    student_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '学号；本校编号'})
    admission_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '入学日期'})
    political_status: str | None = Field(default=None, max_length=32, sa_column_kwargs={"comment": '政治面貌；敏感：个人信息，沿用旧接口字段'})
    league_certificate_received_date: date | None = Field(default=None, sa_column_kwargs={"comment": "团员证领取月份；按当月1日存储；敏感：个人信息"})
    league_join_date: date | None = Field(default=None, sa_column_kwargs={'comment': '入团日期；敏感：个人信息'})
    admissions_teacher_id: UUID | None = Field(default=None, foreign_key="edu_adm_teacher.id", ondelete="RESTRICT", index=True, sa_column_kwargs={"comment": "招生老师；引用 edu_adm_teacher.id；与教学教师身份分离"})
    is_work_study: bool = bool_field("是否参加勤工俭学；班主任津贴按统计日在班且在籍的学生计数，已标记学生同时计入在校人数和勤工俭学人数")
    is_active: bool = bool_field('是否启用', default=True)

    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '在校状态；字典 edu_student_status'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduStuLeagueApplication(SQLModel, table=True):
    __tablename__ = "edu_stu_league_application"
    __table_args__ = (
        Index("uk_edu_stu_league_application_student_id", "student_id", unique=True),
        {"comment": "入团办理：一行记录一名学生的当前入团进度，正式团籍以学生档案为准。"},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(ondelete="RESTRICT")
    student_id: UUID = Field(foreign_key="edu_student.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "申请入团的学生"})
    status_code: str = Field(max_length=32, sa_column_kwargs={"comment": "办理进度；字典 edu_stu_league_application_status"})
    application_draft: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "已保存给学生查看的入团申请书草稿；敏感：个人信息"})
    volunteer_draft: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "已保存给学生查看的入团志愿书草稿；敏感：个人信息"})
    application_text: str | None = Field(default=None, sa_type=Text, sa_column_kwargs={"comment": "学生提交的入团申请书；敏感：个人信息"})
    wf_instance_id: UUID | None = Field(default=None, foreign_key="wf_instance.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "本次入团申请的审批实例"})
    interview_log_id: UUID | None = Field(default=None, foreign_key="edu_stu_class_log.id", ondelete="RESTRICT", sa_column_kwargs={"comment": "本次入团办理的谈心谈话班务日志"})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field("登记人", ondelete="RESTRICT")
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field("最后办理人", ondelete="RESTRICT")
    flex_form: dict[str, Any] = flex_form_field()


class EduRegistration(SQLModel, table=True):
    """学籍：一行为一个在校身份从入学到离校的一条学籍。"""

    __tablename__ = "edu_registration"
    __table_args__ = (
        {'comment': '学籍：一行为一个在校身份从入学到离校的一条学籍。学籍状态只能经学籍异动改变。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, nullable=False, sa_column_kwargs={'comment': '学生'})
    registration_no: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '全国学籍号；通常终身不变，可关联同一人在各校的记录'})
    cohort: int = Field(nullable=False, sa_column_kwargs={'comment': '届（入学年份）；如 2024'})
    major_id: UUID | None = Field(default=None, foreign_key="edu_major.id", index=True, nullable=True, sa_column_kwargs={'comment': '专业'})
    study_years: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '学制（年）'})
    study_mode_code: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '学习形式；字典 edu_study_mode'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '学籍状态；字典 edu_registration_status'})
    valid_from: date = Field(nullable=False, sa_column_kwargs={'comment': '生效日期'})
    valid_to: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '失效日期；为空表示至今有效'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduRegistrationChange(SQLModel, table=True):
    """学籍异动：一行为一次学籍异动。"""

    __tablename__ = "edu_registration_change"
    __table_args__ = (
        {'comment': '学籍异动：一行为一次学籍异动。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    registration_id: UUID = Field(foreign_key="edu_registration.id", index=True, nullable=False, sa_column_kwargs={'comment': '学籍'})
    change_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '异动类型；字典 edu_registration_change_type'})
    effective_date: date = Field(nullable=False, sa_column_kwargs={'comment': '生效日期'})
    from_class_id: UUID | None = Field(default=None, foreign_key="edu_class.id", index=True, nullable=True, sa_column_kwargs={'comment': '原班级'})
    to_class_id: UUID | None = Field(default=None, foreign_key="edu_class.id", index=True, nullable=True, sa_column_kwargs={'comment': '新班级'})
    from_major_id: UUID | None = Field(default=None, foreign_key="edu_major.id", index=True, nullable=True, sa_column_kwargs={'comment': '原专业'})
    to_major_id: UUID | None = Field(default=None, foreign_key="edu_major.id", index=True, nullable=True, sa_column_kwargs={'comment': '新专业'})
    reason: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '原因；敏感：个人'})
    wf_instance_id: UUID | None = Field(default=None, foreign_key="wf_instance.id", index=True, nullable=True, sa_column_kwargs={'comment': '审批实例'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '审批状态；字典 edu_registration_change_status'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduClass(SQLModel, table=True):
    """班级：一行为一个班级。"""

    __tablename__ = "edu_class"
    __table_args__ = (
        Index("uk_edu_class_org_id_class_no", "org_id", "class_no", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '班级：一行为一个班级。当前班主任见班主任任职；班级人数是指标（统计日有效成员数），不存储。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    class_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '班级编号'})
    class_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '班级名称'})
    cohort: int = Field(nullable=False, sa_column_kwargs={'comment': '届；入学年份'})
    grade_level: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '当前年级；由届与当前学年推算'})
    class_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '班级类型；字典 edu_class_type'})
    default_room_id: UUID | None = Field(default=None, foreign_key="edu_room.id", index=True, nullable=True, sa_column_kwargs={'comment': '固定教室'})
    is_active: bool = bool_field('是否启用', default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduClassMajor(SQLModel, table=True):
    """班级专业：一行为班级与专业的一种对应。"""

    __tablename__ = "edu_class_major"
    __table_args__ = (
        Index("uk_edu_class_major_class_id_major_id", "class_id", "major_id", unique=True),
        {'comment': '班级专业：一行为班级与专业的一种对应。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    class_id: UUID = Field(foreign_key="edu_class.id", nullable=False, sa_column_kwargs={'comment': '班级'})
    major_id: UUID = Field(foreign_key="edu_major.id", index=True, nullable=False, sa_column_kwargs={'comment': '专业'})
    is_primary: bool = bool_field('是否主专业', default=False)
    study_mode_code: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '学习形式；字典 edu_study_mode'})
    group_name: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '专业方向组名称'})
    group_size: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '组人数'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduClassMember(SQLModel, table=True):
    """班级成员：一行为学生在某个班级的一段在班期间。"""

    __tablename__ = "edu_class_member"
    __table_args__ = (
        {'comment': '班级成员：一行为学生在某个班级的一段在班期间。有效期建模：转班时关闭旧记录、插入新记录。“某日在班”= 有效期包含该日。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, nullable=False, sa_column_kwargs={'comment': '班级'})
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, nullable=False, sa_column_kwargs={'comment': '学生'})
    member_role_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '成员角色；字典 edu_class_member_role'})
    valid_from: date = Field(nullable=False, sa_column_kwargs={'comment': '入班日期'})
    valid_to: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '离班日期；为空表示仍在班'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduClassHeadTeacher(SQLModel, table=True):
    """班主任任职：一行为一位教师担任某班班主任的一段期间。"""

    __tablename__ = "edu_class_head_teacher"
    __table_args__ = (
        {'comment': '班主任任职：一行为一位教师担任某班班主任的一段期间。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, nullable=False, sa_column_kwargs={'comment': '班级'})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={'comment': '教师'})
    category_code: str = Field(default="unassigned", max_length=32, nullable=False,
        sa_column_kwargs={'server_default': text("'unassigned'"), 'comment': '本段班主任任职类别；字典 edu_homeroom_category；未配置为 unassigned'})
    valid_from: date = Field(nullable=False, sa_column_kwargs={'comment': '开始日期'})
    valid_to: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '结束日期；为空表示仍在任'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduTeacher(SQLModel, table=True):
    """教师：一行为一个人在本租户的教师身份。"""

    __tablename__ = "edu_teacher"
    __table_args__ = (
        Index("uk_edu_teacher_teacher_no", "teacher_no", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '教师：一行为一个人在本租户的教师身份（L3 教育角色）。姓名、出生日期在人员表；部门、入职、在职状态、学历、职称在员工与任职（hr_）。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    party_id: UUID = Field(foreign_key="md_person.party_id", index=True, nullable=False, sa_column_kwargs={'comment': '人员'})
    teacher_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '教师工号'})
    is_head_teacher: bool = bool_field('是否具有班主任身份；班级管理范围仍以有效班主任任职为准', default=False)
    is_labor_dispatch: bool = bool_field('是否劳务派遣教师；供财务核对工资，默认否', default=False)
    employee_id: UUID | None = Field(default=None, foreign_key="hr_employee.id", index=True, nullable=True, sa_column_kwargs={'comment': '员工；专任、兼职教师必填，企业导师、外聘教师为空'})
    teacher_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '教师类型；字典 edu_teacher_type'})
    is_active: bool = bool_field('是否在任；员工离职时自动置为否，外聘教师手工维护。在任与在职是两件事', default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduTeacherCourse(SQLModel, table=True):
    """教师课程能力：一行为教师可教的一门课程。"""

    __tablename__ = "edu_sched_teacher_course"
    __table_args__ = (
        Index("uk_edu_sched_teacher_course_teacher_id_course_id", "teacher_id", "course_id", unique=True),
        {'comment': '教师课程能力：一行为教师可教的一门课程。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", nullable=False, sa_column_kwargs={'comment': '教师'})
    course_id: UUID = Field(foreign_key="edu_course.id", index=True, nullable=False, sa_column_kwargs={'comment': '课程'})
    capability_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '能力；字典 edu_teacher_capability'})
    is_preferred: bool = bool_field('是否优先安排', default=False)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduTeacherScheduleProfile(SQLModel, table=True):
    """教师排课配置：一行为一位教师的排课配置。"""

    __tablename__ = "edu_sched_teacher_profile"
    __table_args__ = (
        Index("uk_edu_sched_teacher_profile_teacher_id", "teacher_id", unique=True),
        {'comment': '教师排课配置：一行为一位教师的排课配置。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", nullable=False, sa_column_kwargs={'comment': '教师'})
    can_teach_offline: bool = bool_field('可线下授课', default=False)
    can_teach_online: bool = bool_field('可线上授课', default=False)
    max_online_classes: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '最多线上班级数'})
    max_weekly_periods: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '每周最多课时'})
    is_active: bool = bool_field('是否启用', default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduTeacherUnavailable(SQLModel, table=True):
    """教师不可排时间：一行为教师在某学期某周几某节次不可排课。"""

    __tablename__ = "edu_sched_teacher_unavailable"
    __table_args__ = (
        Index("uk_edu_sched_teacher_unavailable_term_teacher_slot", "term_id", "teacher_id", "weekday", "time_slot_id", unique=True),
        {'comment': '教师不可排时间：一行为教师在某学期某周几某节次不可排课。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    term_id: UUID = Field(foreign_key="edu_term.id", nullable=False, sa_column_kwargs={'comment': '学期'})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={'comment': '教师'})
    weekday: int = Field(nullable=False, sa_column_kwargs={'comment': '星期几；1–7'})
    time_slot_id: UUID = Field(foreign_key="edu_time_slot.id", index=True, nullable=False, sa_column_kwargs={'comment': '节次'})
    reason: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '原因'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduCourseOffering(SQLModel, table=True):
    """开课计划：一行为某学期某班级的一门课程。"""

    __tablename__ = "edu_sched_course_offering"
    __table_args__ = (
        Index("uk_edu_sched_course_offering_org_id_offering_no", "org_id", "offering_no", unique=True),
        {'comment': '开课计划：一行为某学期某班级的一门课程。任课、课表、成绩、课件都挂在开课计划上。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    offering_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '开课编号'})
    term_id: UUID = Field(foreign_key="edu_term.id", index=True, nullable=False, sa_column_kwargs={'comment': '学期'})
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, nullable=False, sa_column_kwargs={'comment': '班级'})
    course_id: UUID = Field(foreign_key="edu_course.id", index=True, nullable=False, sa_column_kwargs={'comment': '课程'})
    class_major_id: UUID | None = Field(default=None, foreign_key="edu_class_major.id", index=True, nullable=True, sa_column_kwargs={'comment': '专业方向组；按方向组授课时'})
    target_scope_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '授课对象范围；字典 edu_offering_target_scope'})
    weekly_periods: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '周课时'})
    expected_student_count: int | None = Field(default=None,nullable=True,sa_column_kwargs={'comment':'计划预计人数；仅无实际班级或方向组人数时作场地容量参考，不改学生或班级资料'})
    total_periods: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '学期总课时'})
    delivery_mode_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '授课方式；字典 edu_delivery_mode'})
    joint_group_no: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '联班组编号；线上联班'})
    is_lab_required: bool | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '是否需要机房；覆盖课程默认值'})
    consecutive_periods: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '连排节数'})
    fixed_room_id: UUID | None = Field(default=None, foreign_key="edu_room.id", index=True, nullable=True, sa_column_kwargs={'comment': '固定场地'})
    priority: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '排课优先级'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 edu_offering_status'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；撤销导入时保留原计划及导入历史',ondelete='RESTRICT')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduOfferingTeacher(SQLModel, table=True):
    """任课：一行为一位教师在一个开课计划中的角色。"""

    __tablename__ = "edu_sched_offering_teacher"
    __table_args__ = (
        {'comment': '任课：一行为一位教师在一个开课计划中的角色。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    offering_id: UUID = Field(foreign_key="edu_sched_course_offering.id", index=True, nullable=False, sa_column_kwargs={'comment': '开课计划'})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={'comment': '教师'})
    teacher_role_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '任课角色；字典 edu_teacher_role'})
    valid_from: date = Field(nullable=False, sa_column_kwargs={'comment': '开始日期'})
    valid_to: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '结束日期；学期中换老师时关闭'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduSchedulingRule(SQLModel, table=True):
    """排课规则：一行为一个学期的一条排课约束。"""

    __tablename__ = "edu_sched_rule"
    __table_args__ = (
        Index("uk_edu_sched_rule_term_id_rule_no", "term_id", "rule_no", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '排课规则：一行为一个学期的一条排课约束。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    term_id: UUID = Field(foreign_key="edu_term.id", nullable=False, sa_column_kwargs={'comment': '学期'})
    rule_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '规则编号；学期内唯一'})
    rule_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '规则名称'})
    rule_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '约束类型；字典 edu_scheduling_rule_type'})
    weight: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '权重；软约束使用'})
    description: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '说明'})
    is_active: bool = bool_field('是否启用', default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduSchedulePlan(SQLModel, table=True):
    """课表方案：一行为一个学期的一版课表。"""

    __tablename__ = "edu_sched_plan"
    __table_args__ = (
        Index("uk_edu_sched_plan_org_id_plan_no", "org_id", "plan_no", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '课表方案：一行为一个学期的一版课表。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    term_id: UUID = Field(foreign_key="edu_term.id", index=True, nullable=False, sa_column_kwargs={'comment': '学期'})
    plan_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '方案编号'})
    plan_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '方案名称'})
    version_no: int = Field(nullable=False, sa_column_kwargs={'comment': '版本号'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 edu_schedule_plan_status'})
    is_current: bool = bool_field('是否当前方案', default=False)
    description: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '说明'})
    published_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '发布时间'})
    published_by: UUID | None = Field(default=None, foreign_key="sys_user.id", index=True, nullable=True, sa_column_kwargs={'comment': '发布人'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduScheduleEntry(SQLModel, table=True):
    """课表条目：一行为每周固定的一次课。"""

    __tablename__ = "edu_sched_entry"
    __table_args__ = (
        {'comment': '课表条目：一行为每周固定的一次课。任课教师由开课计划的任课关系获得；某日实际课表 = 当前方案的条目 + 当日生效的调代课。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    plan_id: UUID = Field(foreign_key="edu_sched_plan.id", index=True, nullable=False, sa_column_kwargs={'comment': '课表方案'})
    offering_id: UUID = Field(foreign_key="edu_sched_course_offering.id", index=True, nullable=False, sa_column_kwargs={'comment': '开课计划'})
    weekday: int = Field(nullable=False, sa_column_kwargs={'comment': '星期几；1–7'})
    start_slot_id: UUID = Field(foreign_key="edu_time_slot.id", index=True, nullable=False, sa_column_kwargs={'comment': '开始节次'})
    consecutive_periods: int = Field(nullable=False, sa_column_kwargs={'comment': '连排节数'})
    room_id: UUID | None = Field(default=None, foreign_key="edu_room.id", index=True, nullable=True, sa_column_kwargs={'comment': '上课地点'})
    week_pattern_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '周次规则；字典 edu_week_pattern'})
    source_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '来源；字典 edu_schedule_entry_source'})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduAttendanceSession(SQLModel, table=True):
    """考勤场次：一行为一次点名（一节课或一次活动）。"""

    __tablename__ = "edu_att_session"
    __table_args__ = (
        {'comment': '考勤场次：一行为一次点名（一节课或一次活动）。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    session_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '点名类型；字典 edu_attendance_session_type'})
    session_date: date = Field(nullable=False, sa_column_kwargs={'comment': '日期'})
    schedule_entry_id: UUID | None = Field(default=None, foreign_key="edu_sched_entry.id", index=True, nullable=True, sa_column_kwargs={'comment': '课表条目；课堂点名时'})
    class_id: UUID = Field(foreign_key="edu_class.id", index=True, nullable=False, sa_column_kwargs={'comment': '班级'})
    time_slot_id: UUID | None = Field(default=None, foreign_key="edu_time_slot.id", index=True, nullable=True, sa_column_kwargs={'comment': '节次'})
    taken_by: UUID = Field(foreign_key="sys_user.id", index=True, nullable=False, sa_column_kwargs={'comment': '点名人'})
    taken_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={'comment': '点名时间'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduAttendanceRecord(SQLModel, table=True):
    """考勤记录：一行为一名学生在一次点名中的结果。"""

    __tablename__ = "edu_att_record"
    can_use_in_portrait: bool = Field(default=True, nullable=False, sa_column_kwargs={"server_default": "true", "comment": "是否纳入学生画像展示和AI生成；独立于家长发布，默认纳入"})
    __table_args__ = (
        Index("uk_edu_att_record_session_id_student_id", "session_id", "student_id", unique=True),
        {'comment': '考勤记录：一行为一名学生在一次点名中的结果。已批准的请假覆盖的考勤自动记为请假并关联请假单。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    session_id: UUID = Field(foreign_key="edu_att_session.id", nullable=False, sa_column_kwargs={'comment': '考勤场次'})
    student_id: UUID = Field(foreign_key="edu_student.id", index=True, nullable=False, sa_column_kwargs={'comment': '学生'})
    attendance_status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '考勤结果；字典 edu_attendance_status'})
    leave_request_id: UUID | None = Field(default=None, foreign_key="edu_att_leave_request.id", index=True, nullable=True, sa_column_kwargs={'comment': '关联请假单'})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduGuardian(SQLModel, table=True):
    """监护人：一行为一个人的监护人身份。"""

    __tablename__ = "edu_guardian"
    __table_args__ = (
        Index("uk_edu_guardian_party_id", "party_id", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '监护人：一行为一个人的监护人身份。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    party_id: UUID = Field(foreign_key="md_person.party_id", nullable=False, sa_column_kwargs={'comment': '人员'})
    occupation: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '职业；敏感：个人'})
    work_unit: str | None = Field(default=None, max_length=255, nullable=True, sa_column_kwargs={'comment': '工作单位；敏感：个人'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduStudentGuardian(SQLModel, table=True):
    """监护关系：一行为一名监护人与一名学生（人员）的一段监护关系。"""

    __tablename__ = "edu_student_guardian"
    can_use_in_portrait: bool = Field(default=True, nullable=False, sa_column_kwargs={"server_default": "true", "comment": "是否纳入学生画像展示和AI生成；独立于家长发布，默认纳入"})
    __table_args__ = (
        {'comment': '监护关系：一行为一名监护人与一名学生（人员）的一段监护关系。关联学生的人员而不是在校身份：升学、转学后关系不变。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    student_party_id: UUID = Field(foreign_key="md_person.party_id", index=True, nullable=False, sa_column_kwargs={'comment': '被监护学生（人员）'})
    guardian_id: UUID = Field(foreign_key="edu_guardian.id", index=True, nullable=False, sa_column_kwargs={'comment': '监护人'})
    relation_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '关系；字典 edu_guardian_relation'})
    is_primary: bool = bool_field('是否主要联系人', default=False)
    can_pickup: bool = bool_field('可否接送', default=False)
    valid_from: date = Field(nullable=False, sa_column_kwargs={'comment': '开始日期'})
    valid_to: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '结束日期'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduDutyRule(SQLModel, table=True):
    """坐班规则：一行为一套坐班时段与判定参数（按组织生效，可限定部门与有效期）。"""

    __tablename__ = "edu_att_duty_rule"
    __table_args__ = (
        Index("uk_edu_att_duty_rule_org_id_rule_no", "org_id", "rule_no", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '坐班规则：一行为一套坐班时段与判定参数。同一组织可有历史多套，用 effective_from/effective_to 区分生效区间。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    rule_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '规则编号；组织内唯一；编码规则 ZB'})
    rule_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '规则名称'})
    department_id: UUID | None = Field(default=None, foreign_key="sys_department.id", index=True, nullable=True, sa_column_kwargs={'comment': '适用部门；为空表示全组织'})
    start_time: time = Field(nullable=False, sa_column_kwargs={'comment': '坐班开始时间；如 08:00'})
    end_time: time = Field(nullable=False, sa_column_kwargs={'comment': '坐班结束时间；如 12:20'})
    late_after_time: time = Field(nullable=False, sa_column_kwargs={'comment': '晚于此时间首次进校记为迟到'})
    absent_after_time: time = Field(nullable=False, sa_column_kwargs={'comment': '到此时间仍无进校记录记为未到岗'})
    early_leave_before_time: time = Field(nullable=False, sa_column_kwargs={'comment': '早于此时间离校记为早退'})
    allowed_leave_minutes: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '允许的累计离岗分钟数；超出记为中途离岗'})
    enable_late: bool = bool_field('是否启用迟到判定', default=True)
    enable_absent: bool = bool_field('是否启用未到岗判定', default=True)
    enable_temporary_leave: bool = bool_field('是否启用中途离岗判定', default=True)
    enable_early_leave: bool = bool_field('是否启用早退判定', default=False)
    effective_from: date = Field(nullable=False, sa_column_kwargs={'comment': '生效起始日期'})
    effective_to: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '生效结束日期；为空表示长期有效'})
    is_active: bool = bool_field('是否启用', default=True)
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduAccessPoint(SQLModel, table=True):
    """门禁点位：一行为一个可读取教师打卡的点位（校门 / 宿舍 / 教学楼等）。"""

    __tablename__ = "edu_att_access_point"
    __table_args__ = (
        Index("uk_edu_att_access_point_org_id_point_no", "org_id", "point_no", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '门禁点位：打卡事件的发生位置。点位只做登记与数据采集口径，不与门禁厂商设备做协议对接。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    point_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '点位编号；组织内唯一'})
    point_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '点位名称'})
    point_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '点位类型；字典 edu_duty_point_type'})
    device_code: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '设备编码；厂家设备号，仅作人工对照，不做协议对接'})
    area_name: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '所在区域'})
    is_active: bool = bool_field('是否启用', default=True)
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduAccessEvent(SQLModel, table=True):
    """打卡事件：一行为一次门禁读取（进或出）。日汇总与预警的唯一数据源。"""

    __tablename__ = "edu_att_access_event"
    __table_args__ = (
        Index("uk_edu_att_access_event_org_id_external_no", "org_id", "external_no", unique=True, postgresql_where=text("external_no is not null and deleted_at is null")),
        Index("idx_edu_att_access_event_teacher_occurred", "teacher_id", "occurred_at"),
        {'comment': '打卡事件：一行为一次门禁读取（进或出）。人工录入或 Excel/CSV 批量导入，不做门禁厂商协议对接。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={'comment': '教师'})
    point_id: UUID | None = Field(default=None, foreign_key="edu_att_access_point.id", index=True, nullable=True, sa_column_kwargs={'comment': '门禁点位；人工录入时可为空'})
    occurred_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={'comment': '打卡时间'})
    direction_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '进出方向；字典 edu_duty_access_direction'})
    method_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '识别方式；字典 edu_duty_access_method'})
    result_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '识别结果；字典 edu_duty_access_result'})
    source_code: str = Field(default="manual", max_length=64, nullable=False, sa_column_kwargs={'comment': '数据来源；字典 edu_duty_access_source'})
    external_no: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '外部流水号；导入幂等键，同组织内不重复'})
    confidence: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '识别置信度百分比；刷脸时有值'})
    note: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduDutyDaily(SQLModel, table=True):
    """坐班日汇总：一行为一名教师一天的坐班结果。由打卡事件按坐班规则重算。"""

    __tablename__ = "edu_att_duty_daily"
    __table_args__ = (
        Index("uk_edu_att_duty_daily_org_id_teacher_id_duty_date", "org_id", "teacher_id", "duty_date", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '坐班日汇总：一行为一名教师一天的坐班结果。重算时软删旧行再插入新行，保证幂等。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={'comment': '教师'})
    duty_date: date = Field(index=True, nullable=False, sa_column_kwargs={'comment': '坐班日期'})
    rule_id: UUID | None = Field(default=None, foreign_key="edu_att_duty_rule.id", index=True, nullable=True, sa_column_kwargs={'comment': '命中的坐班规则'})
    status_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '坐班结果；字典 edu_duty_status'})
    first_in_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '首次进校时间'})
    last_out_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '最后离校时间'})
    late_minutes: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '迟到分钟数'})
    early_leave_minutes: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '早退分钟数'})
    leave_minutes: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '累计离岗分钟数'})
    punch_count: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '打卡次数'})
    warning_count: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '产生的预警条数'})
    exception_type_code: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '有效例外类型；字典 edu_duty_exception_type'})
    computed_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={'comment': '本次汇总计算时间'})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduDutyWarning(SQLModel, table=True):
    """离岗预警：一行为一条按坐班规则算出的异常提醒（迟到 / 未到岗 / 中途离岗 / 早退）。"""

    __tablename__ = "edu_att_duty_warning"
    __table_args__ = (
        Index("uk_edu_att_duty_warning_org_id_warning_no", "org_id", "warning_no", unique=True, postgresql_where=text("deleted_at is null")),
        Index("uk_edu_att_duty_warning_teacher_date_type", "teacher_id", "duty_date", "warning_type_code", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '离岗预警：一行为一条按坐班规则算出的异常提醒。同一教师同一天同一类型只保留一条，重算即覆盖。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field()
    warning_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '预警编号；组织内唯一；编码规则 YJ'})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={'comment': '教师'})
    duty_date: date = Field(index=True, nullable=False, sa_column_kwargs={'comment': '坐班日期'})
    warning_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '预警类型；字典 edu_duty_warning_type'})
    severity_code: str = Field(default="normal", max_length=64, nullable=False, sa_column_kwargs={'comment': '严重程度；字典 edu_duty_warning_severity'})
    triggered_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={'comment': '触发时间'})
    duration_minutes: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '异常持续分钟数；未到岗为 0'})
    evidence: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '判定依据；引用打卡事件或时长'})
    status_code: str = Field(default="pending", max_length=64, nullable=False, sa_column_kwargs={'comment': '处置状态；字典 edu_duty_warning_status'})
    conclusion: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '核实结论'})
    handler_id: UUID | None = Field(default=None, foreign_key="sys_user.id", index=True, nullable=True, sa_column_kwargs={'comment': '处置人'})
    handled_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '处置时间'})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


# ───────── 教学质量评估（需求 16 / P2-1）：任务、教师范围、评估快照、指标定义 ─────────
class EduQualityMetric(SQLModel, table=True):
    """教学质量评估指标定义：一行为一个评估指标（含取数口径与默认权重）。

    指标分两组：`quality`（六项教学质量，按任务权重加权得教学质量综合分）与
    `performance`（绩效辅助分项：教学质量综合分、教师考勤、就业贡献）。
    `source_code` 标识取数来源，人工指标（`is_manual = true`）由教务在评估记录上补录。
    """

    __tablename__ = "edu_eval_quality_metric"
    __table_args__ = (
        Index("uk_edu_eval_quality_metric_org_id_metric_key", "org_id", "metric_key", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '教学质量评估指标定义：一行为一个指标及其取数口径与默认权重。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    metric_key: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '指标标识；如 classroom、satisfaction'})
    metric_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '指标名称'})
    short_name: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '指标简称'})
    metric_group_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '指标分组；字典 edu_quality_metric_group'})
    source_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '取数来源；字典 edu_quality_metric_source'})
    is_manual: bool = bool_field('是否人工评分', default=False)
    default_weight: Decimal = Field(default=Decimal("0"), sa_type=Numeric(9, 2), nullable=False, sa_column_kwargs={'comment': '默认权重；同一分组内合计 100'})
    description: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '取数口径说明'})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '排序'})
    is_active: bool = bool_field('是否启用', default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduQualityTask(SQLModel, table=True):
    """教学质量评估任务：一行为一次评估（按学期或学年）。

    任务冻结取数区间与教师范围，聚合时把各数据源按指标口径折算成 0-100 分写入评估记录。
    状态机：`draft`（草稿）→ `pending`（待发布，已聚合）→ `published`（已发布）→ `archived`（已归档）；
    重新聚合会把 `pending` 退回 `draft` 之外一律不改配置。
    """

    __tablename__ = "edu_eval_quality_task"
    __table_args__ = (
        Index("uk_edu_eval_quality_task_org_id_task_no", "org_id", "task_no", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '教学质量评估任务：一行为一次按学期或学年发起的多维综合评估。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    task_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '任务编号；组织内唯一；编码规则 ZL'})
    title: str = Field(max_length=160, nullable=False, sa_column_kwargs={'comment': '任务名称'})
    period_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '周期类型；字典 edu_quality_period_type'})
    period_label: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '周期标签；如 2026—2027 学年第一学期'})
    period_start: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '取数起始日期；为空按学期边界推导'})
    period_end: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '取数结束日期；为空按学期边界推导'})
    department_id: UUID | None = Field(default=None, foreign_key="sys_department.id", index=True, nullable=True, sa_column_kwargs={'comment': '适用部门；为空表示全校'})
    status_code: str = Field(default="draft", max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 edu_quality_task_status'})
    quality_weights: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '教学质量指标权重；{metric_key: weight}，合计 100'})
    performance_weights: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '绩效辅助指标权重；{metric_key: weight}'})
    teacher_count: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '聚合时纳入的教师数'})
    aggregated_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '最近聚合时间'})
    published_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '发布时间'})
    published_by: UUID | None = Field(default=None, foreign_key="sys_user.id", nullable=True, sa_column_kwargs={'comment': '发布人'})
    archived_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '归档时间'})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduQualityTaskTeacher(SQLModel, table=True):
    """评估任务教师范围：一行为任务纳入的一位教师（聚合时按部门与显式名单冻结）。

    重聚合直接按最新范围物理重建（无软删列），历史结论保存在评估记录中。
    """

    __tablename__ = "edu_eval_quality_task_teacher"
    __table_args__ = (
        Index("uk_edu_eval_quality_task_teacher_task_teacher", "task_id", "teacher_id", unique=True),
        {'comment': '评估任务教师范围：一行为任务纳入的一位教师，聚合时冻结。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    task_id: UUID = Field(foreign_key="edu_eval_quality_task.id", index=True, nullable=False, sa_column_kwargs={'comment': '评估任务'})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={'comment': '教师'})
    department_id: UUID | None = Field(default=None, foreign_key="sys_department.id", index=True, nullable=True, sa_column_kwargs={'comment': '冻结时教师所属部门'})
    teacher_no_snapshot: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '冻结时教师工号'})
    teacher_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '冻结时教师姓名；敏感级别：个人'})
    department_name_snapshot: str = Field(default="", max_length=128, nullable=False, sa_column_kwargs={'comment': '冻结时部门名称'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduQualityRecord(SQLModel, table=True):
    """教学质量评估记录：一行为一名教师在一次评估中的指标快照与结论。

    `metric_scores` / `source_snapshots` 是聚合结果的**快照**：聚合后源数据再变不会自动改这里，
    需要重新聚合（`POST /api/education/quality/tasks/{id}/aggregate`）才会刷新。
    `collaboration_score` 是人工指标，聚合时留空，由教务在「待发布」阶段补录。
    """

    __tablename__ = "edu_eval_quality_record"
    __table_args__ = (
        Index("uk_edu_eval_quality_record_task_teacher", "task_id", "teacher_id", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '教学质量评估记录：一行为一名教师在一次评估中的指标快照、综合分与等级。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    task_id: UUID = Field(foreign_key="edu_eval_quality_task.id", index=True, nullable=False, sa_column_kwargs={'comment': '评估任务'})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={'comment': '教师'})
    teacher_no_snapshot: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '教师工号快照'})
    teacher_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '教师姓名快照；敏感级别：个人'})
    department_id: UUID | None = Field(default=None, foreign_key="sys_department.id", index=True, nullable=True, sa_column_kwargs={'comment': '教师所属部门'})
    department_name_snapshot: str = Field(default="", max_length=128, nullable=False, sa_column_kwargs={'comment': '部门名称快照'})
    subject_name: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '任教学科简述'})
    metric_scores: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '各教学质量指标得分；{metric_key: 0-100 或 null}'})
    source_snapshots: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '各指标取数明细；{metric_key: {source, sampleSize, summary, updatedAt}}'})
    collaboration_remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '工作配合人工说明'})
    attendance: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '教师考勤/坐班快照；score、attendanceRate、lateCount 等'})
    employment: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '就业贡献快照；applicable、score、employmentRate 等'})
    teaching_quality_score: Decimal | None = Field(default=None, sa_type=Numeric(18, 2), nullable=True, sa_column_kwargs={'comment': '教学质量综合分；六项按任务权重加权'})
    performance_score: Decimal | None = Field(default=None, sa_type=Numeric(18, 2), nullable=True, sa_column_kwargs={'comment': '绩效辅助分；按绩效权重加权（就业不适用时按剩余权重折算）'})
    level_code: str | None = Field(default=None, max_length=16, nullable=True, sa_column_kwargs={'comment': '等级；字典 edu_quality_level'})
    department_rank: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '部门内排名；按教学质量综合分降序'})
    school_rank: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '全校排名；按教学质量综合分降序'})
    completeness: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '指标完整度百分比；六项取到几项'})
    alerts: list[Any] = Field(default_factory=list, sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '数据提示；如缺少指标数据、出勤率偏低'})
    suggestions: list[Any] = Field(default_factory=list, sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '改进建议'})
    computed_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={'comment': '本次聚合计算时间'})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduPortraitDimension(SQLModel, table=True):
    """教师画像维度：一行为一个评分维度（如课程设计、课堂组织）。"""

    __tablename__ = "edu_eval_portrait_dimension"
    __table_args__ = (
        Index("uk_edu_eval_portrait_dimension_org_id_dimension_key", "org_id", "dimension_key", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '教师画像维度：一行为一个评分维度。画像与教学质量评估的分工是——评估出“分”，画像出“人”（含结构信息与成长任务）。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    dimension_key: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '维度标识；程序用，如 courseDesign、classroomOrg'})
    dimension_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '维度名称；如 课程设计'})
    short_name: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '简称；雷达图轴标签'})
    dimension_group_code: str = Field(default="ability", max_length=64, nullable=False, sa_column_kwargs={'comment': '维度分组；字典 edu_portrait_dimension_group：ability 能力维度、structure 结构维度'})
    description: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '维度口径说明；写明由哪些指标按什么权重合成'})
    weight: Decimal = Field(default=Decimal("0"), sa_type=Numeric(9, 2), nullable=False, sa_column_kwargs={'comment': '维度权重（%）；同一分组内合计须为 100'})
    color: str | None = Field(default=None, max_length=32, nullable=True, sa_column_kwargs={'comment': '展示色值；雷达图与进度条用，如 #3178d4'})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '排序号；越小越靠前'})
    is_active: bool = bool_field('是否启用', default=True)
    visible_to_teacher: bool = bool_field('教师本人是否可见；否 = 仅教务可见（如考核类维度）', default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduPortraitMetric(SQLModel, table=True):
    """教师画像指标：一行为某维度下的一个取数指标。"""

    __tablename__ = "edu_eval_portrait_metric"
    __table_args__ = (
        Index("uk_edu_eval_portrait_metric_org_id_dimension_id_metric_key", "org_id", "dimension_id", "metric_key", unique=True, postgresql_where=text("deleted_at is null")),
        Index("idx_edu_eval_portrait_metric_dimension_id", "dimension_id"),
        {'comment': '教师画像指标：一行为某维度下的一个取数指标。同一个取数 key 可在多个维度里各挂一行（唯一键含 dimension_id）；取数一律走 education/metrics.py（只读、只取已发布数据）。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    dimension_id: UUID = Field(foreign_key="edu_eval_portrait_dimension.id", nullable=False, sa_column_kwargs={'comment': '所属维度'})
    metric_key: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '指标标识；程序用，取值与 metrics.py 的取数 key 一致（classroom、satisfaction、lessonPlan、exam、homework、attendance、employment、teachingQuality、manual）'})
    metric_name: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '指标名称；如 教案提交率'})
    source_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '数据来源；字典 edu_portrait_metric_source'})
    weight: Decimal = Field(default=Decimal("0"), sa_type=Numeric(9, 2), nullable=False, sa_column_kwargs={'comment': '指标在维度内的权重（%）；同一维度内合计须为 100'})
    is_manual: bool = bool_field('是否人工录入；是 = 聚合时留空待教务补录', default=False)
    visible_to_teacher: bool = bool_field('教师本人是否可见', default=True)
    description: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '指标口径说明'})
    sort_no: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '排序号'})
    is_active: bool = bool_field('是否启用', default=True)
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduPortraitSnapshot(SQLModel, table=True):
    """教师画像快照：一行为一位教师在一个周期的画像结果。"""

    __tablename__ = "edu_eval_portrait_snapshot"
    __table_args__ = (
        Index("uk_edu_eval_portrait_snapshot_teacher_period", "teacher_id", "period_type_code", "period_label", unique=True, postgresql_where=text("deleted_at is null")),
        Index("idx_edu_eval_portrait_snapshot_department_id", "department_id"),
        {'comment': '教师画像快照：一行为一位教师在一个周期的画像结果。重算按“软删旧行 + 落新行”保持幂等。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={'comment': '教师'})
    teacher_no_snapshot: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '工号快照'})
    teacher_name_snapshot: str = Field(max_length=128, nullable=False, sa_column_kwargs={'comment': '姓名快照'})
    department_id: UUID | None = Field(default=None, foreign_key="sys_department.id", nullable=True, sa_column_kwargs={'comment': '部门；取主岗未结束的任职'})
    department_name_snapshot: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '部门名称快照'})
    subject_name: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '任教学科 / 主要任课课程；取该教师课时最多的一门课程'})
    period_type_code: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '周期类型；字典 edu_quality_period_type（学期/学年）'})
    period_label: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '周期标签；如 2026-2027 学年第一学期'})
    period_start: date = Field(nullable=False, sa_column_kwargs={'comment': '周期开始日期'})
    period_end: date = Field(nullable=False, sa_column_kwargs={'comment': '周期结束日期'})
    structure: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '结构信息快照；职称、学历、教龄、年龄、入职日期、班主任、任课门数等（汇总画像“教师结构”板块的数据源）'})
    dimension_scores: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '维度得分；{dimension_key: score}，雷达图数据源'})
    metric_scores: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '指标得分；{metric_key: score}，明细展开用'})
    source_snapshots: dict[str, Any] = Field(default_factory=dict, sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '取数快照；{metric_key: {score、source、sampleSize、summary、updatedAt}}，评审追溯“分数怎么来的”'})
    total_score: Decimal | None = Field(default=None, sa_type=Numeric(18, 2), nullable=True, sa_column_kwargs={'comment': '画像综合分；维度分按权重加权（考核类，教师本人默认不可见）'})
    level_code: str | None = Field(default=None, max_length=16, nullable=True, sa_column_kwargs={'comment': '等级；字典 edu_quality_level（考核类，教师本人默认不可见）'})
    department_rank: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '部门内排名（考核类）'})
    school_rank: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '全校排名（考核类）'})
    highlights: list[Any] = Field(default_factory=list, sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '优势项；得分最高的 2-3 个维度'})
    risks: list[Any] = Field(default_factory=list, sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '短板项；得分最低的维度与数据缺口'})
    suggestions: list[Any] = Field(default_factory=list, sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '改进建议'})
    completeness: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '指标完整度百分比'})
    visibility_code: str = Field(default="scoreless", max_length=64, nullable=False, sa_column_kwargs={'comment': '对教师本人可见范围；字典 edu_portrait_visibility：full 完整、scoreless 不含考核打分、hidden 不展示'})
    status_code: str = Field(default="draft", max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 edu_portrait_status'})
    computed_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={'comment': '本次计算时间'})
    published_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '发布给教师的时间；为空表示仅教务可见'})
    published_by: UUID | None = Field(default=None, foreign_key="sys_user.id", nullable=True, sa_column_kwargs={'comment': '发布人'})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduPortraitGrowth(SQLModel, table=True):
    """教师成长任务：一行为给某位教师的一条发展任务。"""

    __tablename__ = "edu_eval_portrait_growth"
    __table_args__ = (
        Index("idx_edu_eval_portrait_growth_snapshot_id", "snapshot_id"),
        Index("idx_edu_eval_portrait_growth_teacher_id", "teacher_id"),
        {'comment': '教师成长任务：一行为给某位教师的一条发展任务。重算画像时只重建 source_code=auto 的行，人工任务保留。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    snapshot_id: UUID | None = Field(default=None, foreign_key="edu_eval_portrait_snapshot.id", nullable=True, sa_column_kwargs={'comment': '所属画像快照；手工创建的任务可为空'})
    teacher_id: UUID = Field(foreign_key="edu_teacher.id", index=True, nullable=False, sa_column_kwargs={'comment': '教师'})
    dimension_key: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '关联维度；为空表示通用任务'})
    title: str = Field(max_length=256, nullable=False, sa_column_kwargs={'comment': '任务标题'})
    content: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '任务要求 / 验收标准'})
    source_code: str = Field(default="manual", max_length=64, nullable=False, sa_column_kwargs={'comment': '来源；字典 edu_portrait_growth_source：auto 系统生成、manual 教务录入、teacher 教师自建'})
    due_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '截止日期'})
    status_code: str = Field(default="pending", max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 edu_portrait_growth_status'})
    progress: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '完成进度（%）'})
    completed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '完成时间'})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注 / 验收结论'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduResLab(SQLModel, table=True):
    """实训室档案：一行为一间实训室 / 机房的扩展属性（场地本体仍是 edu_room）。"""

    __tablename__ = "edu_res_lab"
    __table_args__ = (
        Index("uk_edu_res_lab_org_id_lab_no", "org_id", "lab_no", unique=True, postgresql_where=text("deleted_at is null")),
        Index("uk_edu_res_lab_room_id", "room_id", unique=True, postgresql_where=text("deleted_at is null")),
        {'comment': '实训室档案：一行为一间实训室 / 机房的扩展属性。场地本体复用 edu_room（room_type_code 取 training_room / computer_lab），本表只放实训室专属字段，与 edu_room 一对一。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    room_id: UUID = Field(foreign_key="edu_room.id", index=True, nullable=False, sa_column_kwargs={'comment': '对应场地；与 edu_room 一对一'})
    lab_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '实训室编号；资产台账口径，可与场地编号不同'})
    building_name: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '所在楼栋'})
    floor_no: str | None = Field(default=None, max_length=32, nullable=True, sa_column_kwargs={'comment': '所在楼层'})
    manager_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", nullable=True, sa_column_kwargs={'comment': '实训室管理员账号'})
    manager_name_snapshot: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '管理员姓名快照'})
    planned_machine_count: int = Field(default=0, nullable=False, sa_column_kwargs={'comment': '规划机位数；与设备实到数对比看缺口'})
    open_status_code: str = Field(default="open", max_length=64, nullable=False, sa_column_kwargs={'comment': '开放状态；字典 edu_lab_open_status：open 开放使用、maintenance 维护中、closed 停止开放'})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduResLabDevice(SQLModel, table=True):
    """实训室设备实例：一行为一台可单独上报故障的机器。"""

    __tablename__ = "edu_res_lab_device"
    __table_args__ = (
        Index("uk_edu_res_lab_device_org_id_asset_no", "org_id", "asset_no", unique=True, postgresql_where=text("deleted_at is null")),
        Index("idx_edu_res_lab_device_room_id", "room_id"),
        Index("idx_edu_res_lab_device_status_code", "status_code"),
        {'comment': '实训室设备实例：一行为一台可单独上报故障的机器。机房「50 台中多少台可用」由本表 status_code 聚合得出。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    room_id: UUID = Field(foreign_key="edu_room.id", index=True, nullable=False, sa_column_kwargs={'comment': '所在实训室 / 机房'})
    asset_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '资产编号；设备唯一标识'})
    machine_no: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '机位号；面向师生的编号'})
    position: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '机位位置描述；如 A 排 12 号'})
    device_type_code: str = Field(default="computer", max_length=64, nullable=False, sa_column_kwargs={'comment': '设备类型；字典 edu_lab_device_type'})
    brand_model: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '品牌型号'})
    configuration: str | None = Field(default=None, max_length=512, nullable=True, sa_column_kwargs={'comment': '配置说明'})
    purchase_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '采购日期'})
    inbound_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '入库日期'})
    inbound_order_id: UUID | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '来源入库单；后勤入库生成的设备回填，手工登记为空'})
    status_code: str = Field(default="available", max_length=64, nullable=False, sa_column_kwargs={'comment': '设备状态；字典 edu_lab_device_status：available 可用、fault_pending 故障待处理、repairing 维修中、waiting_parts 待配件、disabled 停用、scrapped 报废'})
    allocation_status_code: str = Field(default="assigned", max_length=64, nullable=False, sa_column_kwargs={'comment': '分配状态；字典 edu_lab_device_allocation：assigned 已分配、unassigned 待分配'})
    current_fault_id: UUID | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '当前未闭环故障；故障完成或取消时清空'})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduResLabUsage(SQLModel, table=True):
    """实训室使用安排：一行为「某实训室在某时段给某个班使用」的一次占用。"""

    __tablename__ = "edu_res_lab_usage"
    __table_args__ = (
        Index("idx_edu_res_lab_usage_room_id", "room_id"),
        Index("idx_edu_res_lab_usage_class_id", "class_id"),
        Index("idx_edu_res_lab_usage_use_date", "use_date"),
        {'comment': '实训室使用安排：一行为「某实训室在某时段给某个班使用」的一次占用。多班级共用实训室靠本表落到具体班级。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    room_id: UUID = Field(foreign_key="edu_room.id", index=True, nullable=False, sa_column_kwargs={'comment': '实训室 / 机房'})
    usage_type_code: str = Field(default="fixed", max_length=64, nullable=False, sa_column_kwargs={'comment': '使用类型；字典 edu_lab_usage_type：fixed 固定教学、temporary 临时使用'})
    term_id: UUID | None = Field(default=None, foreign_key="edu_term.id", nullable=True, sa_column_kwargs={'comment': '学期'})
    term_label: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '学期名称快照'})
    class_id: UUID | None = Field(default=None, foreign_key="edu_class.id", nullable=True, sa_column_kwargs={'comment': '使用班级'})
    class_name_snapshot: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '班级名称快照'})
    course_id: UUID | None = Field(default=None, foreign_key="edu_course.id", nullable=True, sa_column_kwargs={'comment': '课程'})
    course_name_snapshot: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '课程名称快照'})
    teacher_id: UUID | None = Field(default=None, foreign_key="edu_teacher.id", nullable=True, sa_column_kwargs={'comment': '任课教师'})
    teacher_name_snapshot: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '任课教师姓名快照'})
    start_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '固定教学开始日期'})
    end_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '固定教学结束日期'})
    use_date: date | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '临时使用的具体日期'})
    weekday: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '星期；1=周一 … 7=周日'})
    session_range: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '节次范围；如 1-2'})
    start_time: time | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '开始时间'})
    end_time: time | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '结束时间'})
    status_code: str = Field(default="planned", max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 edu_lab_usage_status：planned 已排期、active 使用中、finished 已完成、cancelled 已取消'})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduResLabFault(SQLModel, table=True):
    """实训室故障上报：一行为一次设备 / 公共设施故障及其维修进度。"""

    __tablename__ = "edu_res_lab_fault"
    __table_args__ = (
        Index("uk_edu_res_lab_fault_org_id_fault_no", "org_id", "fault_no", unique=True, postgresql_where=text("deleted_at is null")),
        Index("idx_edu_res_lab_fault_device_id", "device_id"),
        Index("idx_edu_res_lab_fault_room_id", "room_id"),
        Index("idx_edu_res_lab_fault_status_code", "status_code"),
        {'comment': '实训室故障上报：一行为一次设备 / 公共设施故障及其维修进度。登记后同步建 tkt_repair_order（repair_order_id 回填），完成时报修单同步闭环。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    fault_no: str = Field(max_length=64, nullable=False, sa_column_kwargs={'comment': '故障单号'})
    room_id: UUID = Field(foreign_key="edu_room.id", index=True, nullable=False, sa_column_kwargs={'comment': '所在实训室 / 机房'})
    device_id: UUID | None = Field(default=None, foreign_key="edu_res_lab_device.id", nullable=True, sa_column_kwargs={'comment': '故障设备；公共设施报障时为空'})
    device_name_snapshot: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '设备名称快照；公共设施报障时填设施名'})
    target_type_code: str = Field(default="device", max_length=64, nullable=False, sa_column_kwargs={'comment': '报障对象；字典 edu_lab_fault_target：device 单台机器、facility 公共设备'})
    fault_type_code: str = Field(default="hardware", max_length=64, nullable=False, sa_column_kwargs={'comment': '故障类型；字典 edu_lab_fault_type'})
    description: str = Field(sa_type=Text, nullable=False, sa_column_kwargs={'comment': '故障描述'})
    urgency_code: str = Field(default="normal", max_length=64, nullable=False, sa_column_kwargs={'comment': '紧急程度；字典 edu_lab_fault_urgency：low 一般、normal 较急、urgent 紧急'})
    reporter_user_id: UUID | None = Field(default=None, foreign_key="sys_user.id", nullable=True, sa_column_kwargs={'comment': '上报人账号'})
    reporter_name_snapshot: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '上报人姓名快照'})
    reported_at: datetime = Field(sa_type=DateTime(timezone=True), nullable=False, sa_column_kwargs={'comment': '上报时间'})
    handler_name: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '处理人；后勤维修人员，文本记录'})
    accepted_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '受理时间'})
    repair_started_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '开始维修时间'})
    completed_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True), nullable=True, sa_column_kwargs={'comment': '维修完成时间'})
    status_code: str = Field(default="reported", max_length=64, nullable=False, sa_column_kwargs={'comment': '状态；字典 edu_lab_fault_status：reported 待受理、accepted 已受理、repairing 维修中、waiting_parts 待配件、completed 已完成、cancelled 已取消'})
    repair_order_id: UUID | None = Field(default=None, foreign_key="tkt_repair_order.id", nullable=True, sa_column_kwargs={'comment': '联动报修工单；登记故障时自动创建并回填'})
    repair_note: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '维修说明 / 处理结论'})
    image_file_ids: list[Any] = Field(default_factory=list, sa_type=JSONB, nullable=False, sa_column_kwargs={'comment': '故障现场图片；存 file_attachment 的 id 列表，不存 base64 或自建路径'})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduResTextbook(SQLModel, table=True):
    """教材书目：一行为一种教材 / 教辅的教务专属属性（物料本体仍是 md_item）。"""

    __tablename__ = "edu_res_textbook"
    __table_args__ = (
        Index("uk_edu_res_textbook_item_id", "item_id", unique=True, postgresql_where=text("deleted_at is null")),
        Index("idx_edu_res_textbook_isbn", "isbn"),
        Index("idx_edu_res_textbook_major_id", "applicable_major_id"),
        Index("idx_edu_res_textbook_course_id", "applicable_course_id"),
        {'comment': '教材书目：一行为一种教材 / 教辅的教务专属属性。物料本体复用 md_item（品名、规格、单位、启停），本表只放教材专属字段，与 md_item 一对一；库存阈值由 inv 按物料和仓库维护。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    item_id: UUID = Field(foreign_key="md_item.id", index=True, nullable=False, sa_column_kwargs={'comment': '对应物料；与 md_item 一对一'})
    isbn: str | None = Field(default=None, max_length=32, nullable=True, sa_column_kwargs={'comment': 'ISBN / 物品条码；教材填书号，其他物品填校内条码'})
    publisher: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '出版社'})
    edition: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '版次，如 第4版'})
    pub_year: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '出版年份'})
    applicable_major_id: UUID | None = Field(default=None, foreign_key="edu_major.id", nullable=True, sa_column_kwargs={'comment': '适用专业；为空表示全校通用'})
    applicable_course_id: UUID | None = Field(default=None, foreign_key="edu_course.id", nullable=True, sa_column_kwargs={'comment': '适用课程'})
    cohort: str | None = Field(default=None, max_length=16, nullable=True, sa_column_kwargs={'comment': '适用届别，如 2026；为空表示不限届别'})
    storage_location: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '教材在仓库内的存放位置文本提示，如 A区01架；不参与库存核算'})
    is_textbook: bool = bool_field('是否教材', default=True)
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')


class EduResTextbookIssue(SQLModel, table=True):
    """教材领用去向：一条领用申请的班级 / 课程归属（领用单本体是 inv_material_requisition）。"""

    __tablename__ = "edu_res_textbook_issue"
    __table_args__ = (
        Index("uk_edu_res_textbook_issue_requisition_id", "requisition_id", unique=True, postgresql_where=text("deleted_at is null")),
        Index("idx_edu_res_textbook_issue_class_id", "class_id"),
        {'comment': '教材领用去向：一条领用申请的班级 / 课程 / 学期归属。领用单本体复用 inv_material_requisition，本表补教务维度，与领用单一对一。'},
    )

    id: UUID = id_field()
    org_id: UUID = org_field(index=False)
    requisition_id: UUID = Field(foreign_key="inv_material_requisition.id", index=True, nullable=False, sa_column_kwargs={'comment': '对应领用申请；与 inv_material_requisition 一对一'})
    class_id: UUID | None = Field(default=None, foreign_key="edu_class.id", nullable=True, sa_column_kwargs={'comment': '领用班级；按班级成套发放时填写'})
    class_name_snapshot: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '班级名称快照'})
    course_id: UUID | None = Field(default=None, foreign_key="edu_course.id", nullable=True, sa_column_kwargs={'comment': '领用课程'})
    course_name_snapshot: str | None = Field(default=None, max_length=128, nullable=True, sa_column_kwargs={'comment': '课程名称快照'})
    term_id: UUID | None = Field(default=None, foreign_key="edu_term.id", nullable=True, sa_column_kwargs={'comment': '领用学期'})
    student_count: int | None = Field(default=None, nullable=True, sa_column_kwargs={'comment': '发放学生人数；按班级成套发放时的册数口径'})
    receiver_name: str | None = Field(default=None, max_length=64, nullable=True, sa_column_kwargs={'comment': '实际接收人 / 经办人姓名'})
    remark: str | None = Field(default=None, sa_type=Text, nullable=True, sa_column_kwargs={'comment': '备注'})
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；系统任务创建时为空')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人')
    deleted_at: datetime | None = deleted_at_field()
    deleted_by: UUID | None = audit_user_field('删除人；与删除时间同时出现')
    flex_form: dict[str, Any] = flex_form_field('扩展字段；租户自定义字段，结构见动态表单定义；默认 {}')

from .offering_matrix_models import EduOfferingMatrixImport, EduOfferingMatrixItem, EduCourseRoom
