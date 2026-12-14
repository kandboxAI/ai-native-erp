"""教务基础接口模型（Create / Update / Item / ListQuery）。

字段名与数据库字段名一致（snake_case），表结构见 models.py 与数据字典。
"""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.db.pagination import PageParams
from .lab_schemas import LabRoomDetailsPayload

NON_TEACHING_SLOT_TYPES = {"break", "activity"}


class OwnedBase(BaseModel):
    org_id: UUID | None = None


class ItemMixin(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    org_id: UUID
    created_at: datetime
    updated_at: datetime
    created_by: UUID | None = None
    updated_by: UUID | None = None


def _check_period(start, end, message: str = "结束日期不能早于开始日期") -> None:
    if start is not None and end is not None and end < start:
        raise ValueError(message)


# ───────── 学年、学期、节次、场地、专业、课程 ─────────
class AcademicYearCreate(OwnedBase):
    academic_year_no: str = Field(..., min_length=1, max_length=64)
    start_date: date
    end_date: date

    @model_validator(mode="after")
    def _dates(self):
        _check_period(self.start_date, self.end_date)
        return self


class AcademicYearUpdate(BaseModel):
    org_id: UUID | None = None
    academic_year_no: str | None = Field(default=None, min_length=1, max_length=64)
    start_date: date | None = None
    end_date: date | None = None


class AcademicYearItem(AcademicYearCreate, ItemMixin):
    org_id: UUID


class TermCreate(OwnedBase):
    academic_year_id: UUID
    term_name: str = Field(..., min_length=1, max_length=128)
    term_no: int = Field(..., ge=1, le=4)
    start_date: date
    end_date: date
    teaching_weeks: int | None = Field(default=None, ge=1, le=60)
    is_current: bool = False
    is_active: bool = True

    @model_validator(mode="after")
    def _dates(self):
        _check_period(self.start_date, self.end_date)
        return self


class TermUpdate(BaseModel):
    org_id: UUID | None = None
    academic_year_id: UUID | None = None
    term_name: str | None = Field(default=None, min_length=1, max_length=128)
    term_no: int | None = Field(default=None, ge=1, le=4)
    start_date: date | None = None
    end_date: date | None = None
    teaching_weeks: int | None = Field(default=None, ge=1, le=60)
    is_current: bool | None = None
    is_active: bool | None = None


class TermItem(TermCreate, ItemMixin):
    org_id: UUID


class TimeSlotCreate(OwnedBase):
    slot_name: str = Field(..., min_length=1, max_length=64)
    sort_no: int = Field(default=0, ge=0, le=999)
    start_time: time
    end_time: time
    slot_type_code: str = Field(default="class", max_length=64)
    is_schedulable: bool = True
    is_teaching: bool = True
    is_shown_in_timetable: bool = True
    is_active: bool = True

    @model_validator(mode="after")
    def _times(self):
        if self.end_time < self.start_time:
            raise ValueError("结束时间不能早于开始时间")
        if self.slot_type_code in NON_TEACHING_SLOT_TYPES and self.is_teaching:
            raise ValueError("非教学作息不能计入教学课时")
        return self


class TimeSlotUpdate(BaseModel):
    org_id: UUID | None = None
    slot_name: str | None = Field(default=None, min_length=1, max_length=64)
    sort_no: int | None = Field(default=None, ge=0, le=999)
    start_time: time | None = None
    end_time: time | None = None
    slot_type_code: str | None = Field(default=None, max_length=64)
    is_schedulable: bool | None = None
    is_teaching: bool | None = None
    is_shown_in_timetable: bool | None = None
    is_active: bool | None = None


class TimeSlotItem(TimeSlotCreate, ItemMixin):
    org_id: UUID


class RoomCreate(OwnedBase):
    room_no: str = Field(..., min_length=1, max_length=64)
    room_name: str = Field(..., min_length=1, max_length=128)
    room_type_code: str = Field(default="classroom", max_length=64)
    capacity: int | None = Field(default=50, ge=1, le=10000)
    is_active: bool = True
    lab_details: LabRoomDetailsPayload | None = None


class RoomUpdate(BaseModel):
    org_id: UUID | None = None
    room_no: str | None = Field(default=None, min_length=1, max_length=64)
    room_name: str | None = Field(default=None, min_length=1, max_length=128)
    room_type_code: str | None = Field(default=None, max_length=64)
    capacity: int | None = Field(default=None, ge=1, le=10000)
    is_active: bool | None = None
    lab_details: LabRoomDetailsPayload | None = None


class RoomItem(RoomCreate, ItemMixin):
    org_id: UUID


class MajorCreate(OwnedBase):
    major_no: str = Field(..., min_length=1, max_length=64)
    major_name: str = Field(..., min_length=1, max_length=128)
    department_id: UUID | None = None
    is_active: bool = True


class MajorUpdate(BaseModel):
    org_id: UUID | None = None
    major_no: str | None = Field(default=None, min_length=1, max_length=64)
    major_name: str | None = Field(default=None, min_length=1, max_length=128)
    department_id: UUID | None = None
    is_active: bool | None = None


class MajorItem(MajorCreate, ItemMixin):
    org_id: UUID


class CourseBase(OwnedBase):
    course_no: str = Field(..., min_length=1, max_length=64)
    course_name: str = Field(..., min_length=1, max_length=128)
    major_id: UUID | None = None
    course_type_code: str = Field(default="professional", max_length=64)
    required_room_type_code: str | None = Field(default=None,max_length=64)
    is_lab_required: bool = False
    default_consecutive_periods: int | None = Field(default=1, ge=1, le=4)
    is_active: bool = True


class CourseCreate(CourseBase):
    create_knowledge_base: bool = Field(default=False, description="保存时创建课程知识库并同步已有课件")
    is_knowledge_review_exempt: bool = Field(default=True, description="新建的课程知识库是否整库免审")


class CourseUpdate(BaseModel):
    create_knowledge_base: bool = Field(default=False, description="补建课程知识库并同步缺失的课件")
    is_knowledge_review_exempt: bool = Field(default=True, description="新建知识库的免审设置，或明确指定关联库时修改该库的免审设置")
    knowledge_base_id: UUID | None = Field(default=None, description="课程知识库绑定；明确传空解除绑定")
    org_id: UUID | None = None
    course_no: str | None = Field(default=None, min_length=1, max_length=64)
    course_name: str | None = Field(default=None, min_length=1, max_length=128)
    major_id: UUID | None = None
    course_type_code: str | None = Field(default=None, max_length=64)
    required_room_type_code: str | None = Field(default=None,max_length=64)
    is_lab_required: bool | None = None
    default_consecutive_periods: int | None = Field(default=None, ge=1, le=4)
    is_active: bool | None = None


class CourseItem(CourseBase, ItemMixin):
    org_id: UUID


# ───────── 教师（edu_teacher + md_person） ─────────
class TeacherCreate(OwnedBase):
    is_labor_dispatch: bool = False
    email: str | None = Field(default=None, max_length=255)
    is_head_teacher: bool = False
    teacher_no: str = Field(..., min_length=1, max_length=64)
    full_name: str = Field(..., min_length=1, max_length=128)
    gender_code: str | None = Field(default=None, max_length=64)
    birth_date: date | None = None
    user_id: UUID | None = None
    login_mobile: str | None = Field(default=None, max_length=32)
    account_link_mode: Literal["auto", "existing"] = "auto"
    teacher_type_code: str = Field(default="full_time", max_length=64)
    is_active: bool = True
    # 以下人事字段存放在员工与主岗任职（hr_），只对专任、兼职教师生效
    department_id: UUID | None = None
    title_level_code: str | None = Field(default=None, max_length=64)
    education_level_code: str | None = Field(default=None, max_length=64)
    hire_date: date | None = None
    employment_status_code: str | None = Field(default="active", max_length=64)


class TeacherUpdate(BaseModel):
    is_labor_dispatch: bool | None = None
    email: str | None = Field(default=None, max_length=255)
    is_head_teacher: bool | None = None
    org_id: UUID | None = None
    teacher_no: str | None = Field(default=None, min_length=1, max_length=64)
    full_name: str | None = Field(default=None, min_length=1, max_length=128)
    gender_code: str | None = Field(default=None, max_length=64)
    birth_date: date | None = None
    user_id: UUID | None = None
    login_mobile: str | None = Field(default=None, max_length=32)
    account_link_mode: Literal["auto", "existing"] = "auto"
    teacher_type_code: str | None = Field(default=None, max_length=64)
    is_active: bool | None = None
    department_id: UUID | None = None
    title_level_code: str | None = Field(default=None, max_length=64)
    education_level_code: str | None = Field(default=None, max_length=64)
    hire_date: date | None = None
    employment_status_code: str | None = Field(default=None, max_length=64)


class TeacherItem(TeacherCreate, ItemMixin):
    org_id: UUID
    full_name: str | None = None
    party_id: UUID
    login_mobile_masked: str | None = None
    account_status: str = "unlinked"
    employee_id: UUID | None = None


class TeacherCourseCreate(OwnedBase):
    teacher_id: UUID
    course_id: UUID
    capability_code: str = Field(default="qualified", max_length=64)
    is_preferred: bool = False


class TeacherCourseUpdate(BaseModel):
    org_id: UUID | None = None
    teacher_id: UUID | None = None
    course_id: UUID | None = None
    capability_code: str | None = Field(default=None, max_length=64)
    is_preferred: bool | None = None


class TeacherCourseItem(TeacherCourseCreate, ItemMixin):
    org_id: UUID


class TeacherScheduleProfileCreate(OwnedBase):
    teacher_id: UUID
    can_teach_offline: bool = True
    can_teach_online: bool = False
    max_online_classes: int | None = Field(default=1, ge=1, le=20)
    max_weekly_periods: int | None = Field(default=24, ge=1, le=80)
    is_active: bool = True


class TeacherScheduleProfileUpdate(BaseModel):
    org_id: UUID | None = None
    teacher_id: UUID | None = None
    can_teach_offline: bool | None = None
    can_teach_online: bool | None = None
    max_online_classes: int | None = Field(default=None, ge=1, le=20)
    max_weekly_periods: int | None = Field(default=None, ge=1, le=80)
    is_active: bool | None = None


class TeacherScheduleProfileItem(TeacherScheduleProfileCreate, ItemMixin):
    org_id: UUID


class TeacherUnavailableCreate(OwnedBase):
    term_id: UUID
    teacher_id: UUID
    weekday: int = Field(..., ge=1, le=7)
    time_slot_id: UUID
    reason: str | None = Field(default=None, max_length=256)


class TeacherUnavailableUpdate(BaseModel):
    org_id: UUID | None = None
    term_id: UUID | None = None
    teacher_id: UUID | None = None
    weekday: int | None = Field(default=None, ge=1, le=7)
    time_slot_id: UUID | None = None
    reason: str | None = Field(default=None, max_length=256)


class TeacherUnavailableItem(TeacherUnavailableCreate, ItemMixin):
    org_id: UUID


# ───────── 班级 ─────────
HomeroomCategory = Literal["unassigned", "full_time_first", "full_time_second", "part_time"]


class ClassBase(OwnedBase):
    class_no: str = Field(..., min_length=1, max_length=64)
    class_name: str = Field(..., min_length=1, max_length=128)
    cohort: int = Field(..., ge=2000, le=2200)
    grade_level: int | None = Field(default=None, ge=1, le=12)
    class_type_code: str = Field(default="administrative", max_length=64)
    default_room_id: UUID | None = None
    is_active: bool = True
    # 便捷字段：保存时维护班主任任职（edu_class_head_teacher）
    head_teacher_id: UUID | None = None
    head_teacher_category_code: HomeroomCategory = "unassigned"


class ClassCreate(ClassBase):
    create_knowledge_base: bool = Field(default=False, description="本次新增时创建班级知识库；不影响未传选项的导入")
    is_knowledge_review_exempt: bool = Field(default=True, description="新建的班级知识库是否整库免审")


class ClassUpdate(BaseModel):
    create_knowledge_base: bool = Field(default=False, description="仅在班级尚未绑定知识库时补建")
    is_knowledge_review_exempt: bool = Field(default=True, description="新建知识库的免审设置，或明确指定关联库时修改该库的免审设置")
    knowledge_base_id: UUID | None = None
    org_id: UUID | None = None
    class_no: str | None = Field(default=None, min_length=1, max_length=64)
    class_name: str | None = Field(default=None, min_length=1, max_length=128)
    cohort: int | None = Field(default=None, ge=2000, le=2200)
    grade_level: int | None = Field(default=None, ge=1, le=12)
    class_type_code: str | None = Field(default=None, max_length=64)
    default_room_id: UUID | None = None
    is_active: bool | None = None
    head_teacher_id: UUID | None = None
    head_teacher_category_code: HomeroomCategory | None = None


class ClassItem(ClassBase, ItemMixin):
    org_id: UUID
    org_name: str | None = None
    head_teacher_name: str | None = None
    major_names: str = Field(default="", description="班级关联的全部未删除专业名称，按主专业优先排列")
    student_count: int = 0


class ClassMajorCreate(OwnedBase):
    class_id: UUID
    major_id: UUID
    is_primary: bool = False
    group_name: str | None = Field(default=None, max_length=64)
    group_size: int | None = Field(default=None, ge=0, le=1000)


class ClassMajorUpdate(BaseModel):
    org_id: UUID | None = None
    class_id: UUID | None = None
    major_id: UUID | None = None
    is_primary: bool | None = None
    group_name: str | None = Field(default=None, max_length=64)
    group_size: int | None = Field(default=None, ge=0, le=1000)


class ClassMajorItem(ClassMajorCreate, ItemMixin):
    org_id: UUID
    group_size: int | None = Field(default=0, ge=0)


class ValidityBase(OwnedBase):
    valid_from: date
    valid_to: date | None = None

    @model_validator(mode="after")
    def _period(self):
        if self.valid_to is not None and self.valid_to <= self.valid_from:
            raise ValueError("结束日期必须晚于开始日期（有效期左闭右开）")
        return self


class ClassHeadTeacherCreate(ValidityBase):
    class_id: UUID
    teacher_id: UUID
    category_code: HomeroomCategory = "unassigned"


class ClassHeadTeacherUpdate(BaseModel):
    org_id: UUID | None = None
    class_id: UUID | None = None
    teacher_id: UUID | None = None
    category_code: HomeroomCategory | None = None
    valid_from: date | None = None
    valid_to: date | None = None


class ClassHeadTeacherItem(ClassHeadTeacherCreate, ItemMixin):
    org_id: UUID


class ClassMemberCreate(ValidityBase):
    class_id: UUID
    student_id: UUID
    member_role_code: str = Field(default="student", max_length=64)


class ClassMemberUpdate(BaseModel):
    org_id: UUID | None = None
    class_id: UUID | None = None
    student_id: UUID | None = None
    member_role_code: str | None = Field(default=None, max_length=64)
    valid_from: date | None = None
    valid_to: date | None = None


class ClassMemberItem(ClassMemberCreate, ItemMixin):
    org_id: UUID


# ───────── 开课、任课、规则 ─────────
class CourseOfferingCreate(OwnedBase):
    offering_no: str = Field(..., min_length=1, max_length=64)
    term_id: UUID
    class_id: UUID
    course_id: UUID
    class_major_id: UUID | None = None
    target_scope_code: str = Field(default="whole_class", max_length=64)
    expected_student_count: int | None = Field(default=None,ge=0,le=10000)
    weekly_periods: int | None = Field(default=None, ge=1, le=40)
    total_periods: int | None = Field(default=None, ge=1, le=1000)
    delivery_mode_code: str = Field(default="offline", max_length=64)
    joint_group_no: str | None = Field(default=None, max_length=64)
    is_lab_required: bool | None = None
    consecutive_periods: int | None = Field(default=None, ge=1, le=4)
    fixed_room_id: UUID | None = None
    priority: int | None = Field(default=50, ge=0, le=100)
    status_code: str = Field(default="draft", max_length=64)
    # 便捷字段：保存时维护任课（edu_sched_offering_teacher）
    lead_teacher_id: UUID | None = None
    assistant_teacher_id: UUID | None = None

    @model_validator(mode="after")
    def _offering(self):
        if self.target_scope_code == "major_group" and self.class_major_id is None:
            raise ValueError("专业分组开课必须选择班级专业")
        if self.delivery_mode_code in {"online", "online_joint"} and self.assistant_teacher_id is None:
            raise ValueError("线上授课必须指定现场协助教师")
        if self.delivery_mode_code == "online_joint" and not (self.joint_group_no or "").strip():
            raise ValueError("线上联班授课必须填写联班组编号")
        if self.delivery_mode_code not in {"offline", "online_joint"} and self.joint_group_no:
            raise ValueError("仅线下合班或线上联班授课可以填写联班组编号")
        if self.assistant_teacher_id is not None and self.assistant_teacher_id == self.lead_teacher_id:
            raise ValueError("主讲教师和协助教师不能是同一人")
        if self.status_code == "ready" and self.weekly_periods is None:
            raise ValueError("已确认的开课计划必须填写周课时")
        if self.status_code == "ready" and self.lead_teacher_id is None:
            raise ValueError("已确认的开课计划必须指定主讲教师")
        return self


class CourseOfferingUpdate(BaseModel):
    org_id: UUID | None = None
    offering_no: str | None = Field(default=None, min_length=1, max_length=64)
    term_id: UUID | None = None
    class_id: UUID | None = None
    course_id: UUID | None = None
    class_major_id: UUID | None = None
    target_scope_code: str | None = Field(default=None, max_length=64)
    expected_student_count: int | None = Field(default=None,ge=0,le=10000)
    weekly_periods: int | None = Field(default=None, ge=1, le=40)
    total_periods: int | None = Field(default=None, ge=1, le=1000)
    delivery_mode_code: str | None = Field(default=None, max_length=64)
    joint_group_no: str | None = Field(default=None, max_length=64)
    is_lab_required: bool | None = None
    consecutive_periods: int | None = Field(default=None, ge=1, le=4)
    fixed_room_id: UUID | None = None
    priority: int | None = Field(default=None, ge=0, le=100)
    status_code: str | None = Field(default=None, max_length=64)
    lead_teacher_id: UUID | None = None
    assistant_teacher_id: UUID | None = None


class CourseOfferingItem(CourseOfferingCreate, ItemMixin):
    org_id: UUID

    @model_validator(mode="after")
    def _offering(self):  # 读出时不重复校验
        return self


class OfferingTeacherCreate(ValidityBase):
    offering_id: UUID
    teacher_id: UUID
    teacher_role_code: str = Field(default="lead", max_length=64)


class OfferingTeacherUpdate(BaseModel):
    org_id: UUID | None = None
    offering_id: UUID | None = None
    teacher_id: UUID | None = None
    teacher_role_code: str | None = Field(default=None, max_length=64)
    valid_from: date | None = None
    valid_to: date | None = None


class OfferingTeacherItem(OfferingTeacherCreate, ItemMixin):
    org_id: UUID


class SchedulingRuleCreate(OwnedBase):
    term_id: UUID
    rule_no: str = Field(..., min_length=1, max_length=64)
    rule_name: str = Field(..., min_length=1, max_length=128)
    rule_type_code: Literal["hard", "soft"]
    weight: int | None = Field(default=100, ge=0, le=100)
    description: str | None = Field(default=None, max_length=512)
    is_active: bool = True


class SchedulingRuleUpdate(BaseModel):
    org_id: UUID | None = None
    term_id: UUID | None = None
    rule_no: str | None = Field(default=None, min_length=1, max_length=64)
    rule_name: str | None = Field(default=None, min_length=1, max_length=128)
    rule_type_code: Literal["hard", "soft"] | None = None
    weight: int | None = Field(default=None, ge=0, le=100)
    description: str | None = Field(default=None, max_length=512)
    is_active: bool | None = None


class SchedulingRuleItem(SchedulingRuleCreate, ItemMixin):
    org_id: UUID


class SchedulePlanCreate(OwnedBase):
    term_id: UUID
    plan_no: str = Field(..., min_length=1, max_length=64)
    plan_name: str = Field(..., min_length=1, max_length=128)
    version_no: int = Field(default=1, ge=1, le=9999)
    status_code: Literal["draft", "published", "archived"] = "draft"
    is_current: bool = False
    description: str | None = Field(default=None, max_length=512)


class ScheduleEntryCreate(OwnedBase):
    plan_id: UUID
    offering_id: UUID
    weekday: int = Field(..., ge=1, le=5)
    start_slot_id: UUID
    consecutive_periods: int = Field(default=1, ge=1, le=4)
    room_id: UUID | None = None
    week_pattern_code: str = Field(default="every", max_length=64)
    source_code: str = Field(default="manual", max_length=64)
    remark: str | None = Field(default=None, max_length=256)


# ───────── 学生、学籍 ─────────
class StudentFoundationFields(BaseModel):
    political_status: Literal["群众", "共青团员", "中共党员", "其他"] | None = None
    league_join_date: date | None = None
    league_certificate_received_date: date | None = None
    admissions_teacher_id: UUID | None = None
    is_work_study: bool = False
    is_active: bool = True
    mobile: str | None = Field(default=None, max_length=32)
    address: str | None = Field(default=None, max_length=512)
    insurance_student: bool = False
    insurance_family: bool = False
    insurance_campus: bool = False
    insurance_remark: str | None = Field(default=None, max_length=500)
    insurance_year: int = Field(default_factory=lambda: date.today().year, ge=2000, le=2200)


class StudentCreate(OwnedBase, StudentFoundationFields):
    mobile: str | None = Field(default=None, max_length=32)
    is_account_creation_enabled: bool = Field(default=True, description="有有效手机号时开通账号；明确关闭时仅建学生档案")

    @field_validator("mobile")
    @classmethod
    def valid_mobile(cls, value):
        if value is None or not str(value).strip():
            return None
        from app.auth.login_email import normalize_login_mobile
        return normalize_login_mobile(value)

    student_no: str = Field(..., min_length=1, max_length=64)
    full_name: str = Field(..., min_length=1, max_length=128)
    gender_code: str | None = Field(default=None, max_length=64)
    birth_date: date | None = None
    ethnicity_code: str | None = Field(default=None, max_length=64)
    native_place: str | None = Field(default=None, max_length=128)
    admission_date: date | None = None
    status_code: str = Field(default="enrolled", max_length=64)
    # 便捷字段：当前班级（维护 edu_class_member）与当前学籍（维护 edu_registration）
    class_id: UUID | None = None
    registration_no: str | None = Field(default=None, max_length=64)
    cohort: int | None = Field(default=None, ge=2000, le=2200)
    major_id: UUID | None = None
    study_years: int | None = Field(default=None, ge=1, le=8)
    registration_status_code: str | None = Field(default=None, max_length=64)


class StudentUpdate(BaseModel):
    @field_validator("mobile")
    @classmethod
    def valid_mobile(cls, value):
        from app.auth.login_email import normalize_login_mobile
        return normalize_login_mobile(value)


    political_status: Literal["群众", "共青团员", "中共党员", "其他"] | None = None
    league_join_date: date | None = None
    league_certificate_received_date: date | None = None
    admissions_teacher_id: UUID | None = None
    is_work_study: bool | None = None
    is_active: bool | None = None
    mobile: str | None = Field(default=None, max_length=32)
    address: str | None = Field(default=None, max_length=512)
    insurance_student: bool | None = None
    insurance_family: bool | None = None
    insurance_campus: bool | None = None
    insurance_remark: str | None = Field(default=None, max_length=500)
    insurance_year: int = Field(default_factory=lambda: date.today().year, ge=2000, le=2200)

    org_id: UUID | None = None
    student_no: str | None = Field(default=None, min_length=1, max_length=64)
    full_name: str | None = Field(default=None, min_length=1, max_length=128)
    gender_code: str | None = Field(default=None, max_length=64)
    birth_date: date | None = None
    ethnicity_code: str | None = Field(default=None, max_length=64)
    native_place: str | None = Field(default=None, max_length=128)
    admission_date: date | None = None
    status_code: str | None = Field(default=None, max_length=64)
    class_id: UUID | None = None
    registration_no: str | None = Field(default=None, max_length=64)
    cohort: int | None = Field(default=None, ge=2000, le=2200)
    major_id: UUID | None = None
    study_years: int | None = Field(default=None, ge=1, le=8)
    registration_status_code: str | None = Field(default=None, max_length=64)


class StudentItem(StudentCreate, ItemMixin):
    is_account_creation_enabled: bool = Field(default=True, exclude=True)
    mobile: str | None = None

    @field_validator("mobile")
    @classmethod
    def valid_mobile(cls, value):
        return value

    org_id: UUID
    full_name: str | None = None
    party_id: UUID
    user_id: UUID | None = None
    class_name: str | None = None
    major_name: str | None = None
    registration_id: UUID | None = None


class RegistrationCreate(OwnedBase):
    student_id: UUID
    registration_no: str | None = Field(default=None, max_length=64)
    cohort: int = Field(..., ge=2000, le=2200)
    major_id: UUID | None = None
    study_years: int | None = Field(default=None, ge=1, le=8)
    status_code: str = Field(default="enrolled", max_length=64)
    valid_from: date
    valid_to: date | None = None


class RegistrationUpdate(BaseModel):
    org_id: UUID | None = None
    registration_no: str | None = Field(default=None, max_length=64)
    cohort: int | None = Field(default=None, ge=2000, le=2200)
    major_id: UUID | None = None
    study_years: int | None = Field(default=None, ge=1, le=8)
    status_code: str | None = Field(default=None, max_length=64)
    valid_from: date | None = None
    valid_to: date | None = None


class RegistrationItem(RegistrationCreate, ItemMixin):
    org_id: UUID


# ───────── 监护 ─────────
class GuardianCreate(OwnedBase):
    full_name: str = Field(..., min_length=1, max_length=128)
    gender_code: str | None = Field(default=None, max_length=64)
    mobile: str | None = Field(default=None, max_length=32)
    occupation: str | None = Field(default=None, max_length=128)
    work_unit: str | None = Field(default=None, max_length=255)
    user_id: UUID | None = None


class GuardianUpdate(BaseModel):
    org_id: UUID | None = None
    full_name: str | None = Field(default=None, min_length=1, max_length=128)
    gender_code: str | None = Field(default=None, max_length=64)
    mobile: str | None = Field(default=None, max_length=32)
    occupation: str | None = Field(default=None, max_length=128)
    work_unit: str | None = Field(default=None, max_length=255)
    user_id: UUID | None = None


class GuardianItem(GuardianCreate, ItemMixin):
    org_id: UUID
    full_name: str | None = None
    party_id: UUID
    account_created: bool = False
    account_notice: str | None = None


class StudentGuardianCreate(ValidityBase):
    can_use_in_portrait: bool | None = None
    student_party_id: UUID
    guardian_id: UUID
    relation_code: str = Field(default="other", max_length=64)
    is_primary: bool = False
    can_pickup: bool = False


class StudentGuardianUpdate(BaseModel):
    can_use_in_portrait: bool | None = None
    org_id: UUID | None = None
    student_party_id: UUID | None = None
    guardian_id: UUID | None = None
    relation_code: str | None = Field(default=None, max_length=64)
    is_primary: bool | None = None
    can_pickup: bool | None = None
    valid_from: date | None = None
    valid_to: date | None = None


class StudentGuardianItem(StudentGuardianCreate, ItemMixin):
    org_id: UUID


# ───────── 考勤 ─────────
class AttendanceSessionCreate(OwnedBase):
    session_type_code: str = Field(default="class", max_length=64)
    session_date: date
    schedule_entry_id: UUID | None = None
    class_id: UUID
    time_slot_id: UUID | None = None
    taken_by: UUID | None = None
    taken_at: datetime | None = None


class AttendanceSessionUpdate(BaseModel):
    org_id: UUID | None = None
    session_type_code: str | None = Field(default=None, max_length=64)
    session_date: date | None = None
    schedule_entry_id: UUID | None = None
    class_id: UUID | None = None
    time_slot_id: UUID | None = None


class AttendanceSessionItem(AttendanceSessionCreate, ItemMixin):
    org_id: UUID
    taken_by: UUID
    taken_at: datetime


class AttendanceRecordCreate(OwnedBase):
    can_use_in_portrait: bool | None = None
    session_id: UUID
    student_id: UUID
    attendance_status_code: str = Field(default="present", max_length=64)
    leave_request_id: UUID | None = None
    remark: str | None = Field(default=None, max_length=500)


class AttendanceRecordUpdate(BaseModel):
    can_use_in_portrait: bool | None = None
    org_id: UUID | None = None
    attendance_status_code: str | None = Field(default=None, max_length=64)
    leave_request_id: UUID | None = None
    remark: str | None = Field(default=None, max_length=500)


class AttendanceRecordItem(AttendanceRecordCreate, ItemMixin):
    org_id: UUID


class AttendanceTakeRecord(BaseModel):
    student_id: UUID
    attendance_status_code: str = Field(default="present", max_length=64)
    remark: str | None = Field(default=None, max_length=500)


class AttendanceTake(BaseModel):
    session_id: UUID | None = None
    session_type_code: str = Field(default="class", max_length=64)
    session_date: date
    class_id: UUID
    schedule_entry_id: UUID | None = None
    time_slot_id: UUID | None = None
    records: list[AttendanceTakeRecord] = Field(default_factory=list)


# ───────── 调代课 ─────────
ScheduleChangeType = Literal["swap", "substitute", "self_study"]
ScheduleChangeStatus = Literal[
    "draft", "pending_counterpart", "pending_approval", "approved", "rejected", "withdrawn"
]


class ScheduleChangeCreate(BaseModel):
    change_type_code: ScheduleChangeType
    applicant_teacher_id: UUID | None = None
    original_entry_id: UUID
    original_date: date
    target_entry_id: UUID | None = None
    target_date: date | None = None
    counterpart_teacher_id: UUID | None = None
    reason: str = Field(..., min_length=2, max_length=500)

    @model_validator(mode="after")
    def _branch(self):
        if self.change_type_code == "swap":
            if self.target_entry_id is None or self.target_date is None:
                raise ValueError("调课必须选择被调课程及其上课日期")
        elif self.change_type_code == "substitute":
            if self.target_entry_id is not None or self.target_date is not None:
                raise ValueError("代课不需要选择被调课程")
        elif self.target_entry_id is not None or self.target_date is not None:
            raise ValueError("改自习不需要选择被调课程")
        return self


class ScheduleChangeDecision(BaseModel):
    approved: bool
    note: str | None = Field(default=None, max_length=500)
    counterpart_teacher_id: UUID | None = None


class ScheduleChangeListQuery(BaseModel):
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=20, ge=1, le=100)
    keyword: str | None = Field(default=None, max_length=128)
    change_type_code: ScheduleChangeType | None = None
    status_code: ScheduleChangeStatus | None = None
    applicant_teacher_id: UUID | None = None
    counterpart_teacher_id: UUID | None = None
    class_id: UUID | None = None


class EducationListQuery(PageParams):
    """通用列表查询；其余过滤条件由各实体的 filterable_columns 决定。"""

    model_config = ConfigDict(extra="allow")

    org_id: UUID | None = None


# ───────── 教师坐班（需求 10 / P1-3）：坐班规则、门禁点位 ─────────
class DutyRuleCreate(OwnedBase):
    rule_no: str = Field(..., min_length=1, max_length=64)
    rule_name: str = Field(..., min_length=1, max_length=128)
    department_id: UUID | None = None
    start_time: time
    end_time: time
    late_after_time: time
    absent_after_time: time
    early_leave_before_time: time
    allowed_leave_minutes: int = Field(default=0, ge=0, le=1440)
    enable_late: bool = True
    enable_absent: bool = True
    enable_temporary_leave: bool = True
    enable_early_leave: bool = False
    effective_from: date
    effective_to: date | None = None
    is_active: bool = True
    remark: str | None = None

    @model_validator(mode="after")
    def _rule(self):
        if self.end_time <= self.start_time:
            raise ValueError("坐班结束时间必须晚于开始时间")
        if not self.start_time <= self.late_after_time <= self.absent_after_time:
            raise ValueError("判定时间必须落在坐班开始时间与「未到岗」时间之间")
        if self.early_leave_before_time > self.end_time:
            raise ValueError("早退判定时间不能晚于坐班结束时间")
        _check_period(self.effective_from, self.effective_to)
        return self


class DutyRuleUpdate(BaseModel):
    org_id: UUID | None = None
    rule_no: str | None = Field(default=None, min_length=1, max_length=64)
    rule_name: str | None = Field(default=None, min_length=1, max_length=128)
    department_id: UUID | None = None
    start_time: time | None = None
    end_time: time | None = None
    late_after_time: time | None = None
    absent_after_time: time | None = None
    early_leave_before_time: time | None = None
    allowed_leave_minutes: int | None = Field(default=None, ge=0, le=1440)
    enable_late: bool | None = None
    enable_absent: bool | None = None
    enable_temporary_leave: bool | None = None
    enable_early_leave: bool | None = None
    effective_from: date | None = None
    effective_to: date | None = None
    is_active: bool | None = None
    remark: str | None = None


class DutyRuleItem(DutyRuleCreate, ItemMixin):
    org_id: UUID
    department_name: str | None = None
    updated_by_name: str | None = None
    updated_at_display: str | None = None


class AccessPointCreate(OwnedBase):
    point_no: str = Field(..., min_length=1, max_length=64)
    point_name: str = Field(..., min_length=1, max_length=128)
    point_type_code: str = Field(default="gate", max_length=64)
    device_code: str | None = Field(default=None, max_length=128)
    area_name: str | None = Field(default=None, max_length=128)
    is_active: bool = True
    remark: str | None = None


class AccessPointUpdate(BaseModel):
    org_id: UUID | None = None
    point_no: str | None = Field(default=None, min_length=1, max_length=64)
    point_name: str | None = Field(default=None, min_length=1, max_length=128)
    point_type_code: str | None = Field(default=None, max_length=64)
    device_code: str | None = Field(default=None, max_length=128)
    area_name: str | None = Field(default=None, max_length=128)
    is_active: bool | None = None
    remark: str | None = None


class AccessPointItem(AccessPointCreate, ItemMixin):
    org_id: UUID


# ───────── 教师坐班：打卡录入 / 批量导入 ─────────
class AccessEventEntry(BaseModel):
    """单条打卡录入（人工录入与批量导入共用）。

    `confidence` 在库里是整数百分比，但识别设备与前端常给出 `98.6` 这类小数，
    直接按 `int` 校验会 422（"格式或取值不正确"），因此入口统一做**四舍五入取整**。
    """

    teacher_id: UUID
    occurred_at: datetime
    direction_code: Literal["enter", "leave"]
    method_code: str = Field(default="manual", max_length=64)
    result_code: Literal["success", "fail"] = "success"
    point_id: UUID | None = None
    external_no: str | None = Field(default=None, max_length=128)
    confidence: int | None = Field(default=None, ge=0, le=100)
    note: str | None = None

    @field_validator("confidence", mode="before")
    @classmethod
    def _coerce_confidence(cls, value: Any) -> Any:
        if value is None or value == "":
            return None
        try:
            return int(round(float(value)))
        except (TypeError, ValueError):
            return value  # 交回 pydantic 报「取值不正确」，保留原错误信息


class AccessEventBatch(BaseModel):
    items: list[AccessEventEntry] = Field(..., min_length=1, max_length=2000)
    source_code: Literal["manual", "import", "device"] = "manual"


class DutyTeacherQuery(PageParams):
    """坐班教师分页查询（`PageParams` 已带 `keyword`）。

    教师人数远超 `page_size` 上限 100，打卡录入的下拉与部门筛选都走真分页，
    不再「一次拉全」。
    """

    department_id: UUID | None = None


class AccessEventQuery(PageParams):
    keyword: str | None = None
    teacher_id: UUID | None = None
    point_id: UUID | None = None
    date_from: date | None = None
    date_to: date | None = None
    direction_code: str | None = None
    method_code: str | None = None
    result_code: str | None = None


# ───────── 教师坐班：重算与预警处置 ─────────
class DutyRecomputePayload(BaseModel):
    """重算日汇总与离岗预警。日期区间闭区间，最长 92 天。"""

    date_from: date
    date_to: date
    teacher_id: UUID | None = None

    @model_validator(mode="after")
    def _span(self):
        _check_period(self.date_from, self.date_to)
        if (self.date_to - self.date_from).days > 92:
            raise ValueError("单次重算区间不能超过 92 天")
        return self


class DutyWarningHandle(BaseModel):
    conclusion: str = Field(..., min_length=1, max_length=500)
    remark: str | None = Field(default=None, max_length=500)


class DutyWarningQuery(PageParams):
    keyword: str = ""
    department_id: UUID | None = None
    teacher_id: UUID | None = None
    warning_type_code: str | None = None
    severity_code: str | None = None
    status_code: str | None = None
    date_from: date | None = None
    date_to: date | None = None


class DutyDailyQuery(PageParams):
    teacher_id: UUID | None = None
    status_code: str | None = None
    date_from: date | None = None
    date_to: date | None = None


class DutyExceptionPayload(BaseModel):
    """登记/撤销某教师某天的有效例外（整天免判）。传空 `exception_type_code` 即撤销。"""

    teacher_id: UUID
    duty_date: date
    exception_type_code: str | None = None
    remark: str | None = Field(default=None, max_length=500)


class DutyDashboardQuery(BaseModel):
    """坐班看板：`mine=true` 只看本人（教师个人画像入口），否则按数据范围看可管辖教师。"""

    mine: bool = False
    teacher_id: UUID | None = None
    month_start: date | None = None
    month_end: date | None = None


# ───────── 教学质量评估（需求 16 / P2-1）：指标定义、评估任务、评估记录 ─────────
class QualityMetricItem(BaseModel):
    """评估指标定义（读模型）。"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    org_id: UUID
    metric_key: str
    metric_name: str
    short_name: str
    metric_group_code: str
    source_code: str
    is_manual: bool
    default_weight: Decimal
    description: str | None = None
    sort_no: int
    is_active: bool


class QualityMetricUpdate(BaseModel):
    """调整指标的名称、口径说明与默认权重（`metric_key` 不可改）。"""

    metric_name: str | None = Field(default=None, min_length=1, max_length=128)
    short_name: str | None = Field(default=None, min_length=1, max_length=64)
    default_weight: Decimal | None = Field(default=None, ge=0, le=100)
    description: str | None = None
    sort_no: int | None = None
    is_active: bool | None = None


class QualityWeights(BaseModel):
    """指标权重表：`{metric_key: 权重}`；同一分组内合计必须为 100。"""

    quality_weights: dict[str, Decimal]
    performance_weights: dict[str, Decimal]


class QualityTaskCreate(OwnedBase):
    task_no: str | None = Field(default=None, max_length=64)
    title: str = Field(..., min_length=1, max_length=160)
    period_type_code: Literal["semester", "academic_year"] = "semester"
    period_label: str = Field(..., min_length=1, max_length=128)
    period_start: date | None = None
    period_end: date | None = None
    department_id: UUID | None = None
    teacher_ids: list[UUID] = Field(default_factory=list)
    quality_weights: dict[str, Decimal] | None = None
    performance_weights: dict[str, Decimal] | None = None
    remark: str | None = None

    @model_validator(mode="after")
    def _period(self):
        _check_period(self.period_start, self.period_end, "取数区间结束日期不能早于开始日期")
        return self


class QualityTaskUpdate(BaseModel):
    org_id: UUID | None = None
    title: str | None = Field(default=None, min_length=1, max_length=160)
    period_type_code: Literal["semester", "academic_year"] | None = None
    period_label: str | None = Field(default=None, min_length=1, max_length=128)
    period_start: date | None = None
    period_end: date | None = None
    department_id: UUID | None = None
    teacher_ids: list[UUID] | None = None
    quality_weights: dict[str, Decimal] | None = None
    performance_weights: dict[str, Decimal] | None = None
    remark: str | None = None


class QualityTaskItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    org_id: UUID
    task_no: str
    title: str
    period_type_code: str
    period_label: str
    period_start: date | None = None
    period_end: date | None = None
    department_id: UUID | None = None
    department_name: str | None = None
    status_code: str
    quality_weights: dict[str, Any] = Field(default_factory=dict)
    performance_weights: dict[str, Any] = Field(default_factory=dict)
    teacher_count: int = 0
    teacher_ids: list[UUID] = Field(default_factory=list)
    record_count: int = 0
    incomplete_count: int = 0
    aggregated_at: datetime | None = None
    published_at: datetime | None = None
    archived_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
    remark: str | None = None


class QualityTaskQuery(PageParams):
    status_code: str | None = None
    department_id: UUID | None = None
    period_type_code: str | None = None


class QualityAggregatePayload(BaseModel):
    """聚合评估：默认按任务冻结的范围与取数区间；可临时覆盖教师名单或区间。"""

    teacher_ids: list[UUID] | None = None
    date_from: date | None = None
    date_to: date | None = None

    @model_validator(mode="after")
    def _period(self):
        _check_period(self.date_from, self.date_to, "取数区间结束日期不能早于开始日期")
        return self


class QualityRecordQuery(PageParams):
    task_id: UUID | None = None
    department_id: UUID | None = None
    level_code: str | None = None
    min_score: Decimal | None = None
    max_score: Decimal | None = None


class QualityRecordItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    task_id: UUID
    teacher_id: UUID
    teacher_no: str
    teacher_name: str
    department_id: UUID | None = None
    department_name: str = ""
    subject_name: str | None = None
    metric_scores: dict[str, Any] = Field(default_factory=dict)
    source_snapshots: dict[str, Any] = Field(default_factory=dict)
    collaboration_remark: str | None = None
    attendance: dict[str, Any] = Field(default_factory=dict)
    employment: dict[str, Any] = Field(default_factory=dict)
    teaching_quality_score: Decimal | None = None
    performance_score: Decimal | None = None
    level_code: str | None = None
    department_rank: int | None = None
    school_rank: int | None = None
    completeness: int = 0
    alerts: list[Any] = Field(default_factory=list)
    suggestions: list[Any] = Field(default_factory=list)
    computed_at: datetime
    updated_at: datetime


class QualityManualScorePayload(BaseModel):
    """补录「平时工作配合」人工评分（`None` 表示清空该项）。"""

    record_id: UUID
    score: Decimal | None = Field(default=None, ge=0, le=100)
    remark: str | None = Field(default=None, max_length=1000)


class QualityDashboardQuery(BaseModel):
    task_id: UUID
    mine: bool = False


class QualityExportQuery(BaseModel):
    task_id: UUID
    department_id: UUID | None = None
    level_code: str | None = None


# ───────── 教师画像（需求 2 / P2-2） ─────────
class PortraitDimensionItem(BaseModel):
    """画像维度（读模型）。"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    org_id: UUID
    dimension_key: str
    dimension_name: str
    short_name: str | None = None
    dimension_group_code: str
    description: str | None = None
    weight: Decimal
    color: str | None = None
    sort_no: int
    is_active: bool
    visible_to_teacher: bool


class PortraitDimensionCreate(OwnedBase):
    dimension_key: str = Field(..., min_length=1, max_length=64)
    dimension_name: str = Field(..., min_length=1, max_length=128)
    short_name: str | None = Field(default=None, max_length=64)
    dimension_group_code: str = Field(default="ability", max_length=64)
    description: str | None = None
    weight: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    color: str | None = Field(default=None, max_length=32)
    sort_no: int = 0
    is_active: bool = True
    visible_to_teacher: bool = True


class PortraitDimensionUpdate(BaseModel):
    """调整维度（`dimension_key` 不可改；改 key 会让已生成的快照对不上账）。"""

    dimension_name: str | None = Field(default=None, min_length=1, max_length=128)
    short_name: str | None = Field(default=None, max_length=64)
    dimension_group_code: str | None = Field(default=None, max_length=64)
    description: str | None = None
    weight: Decimal | None = Field(default=None, ge=0, le=100)
    color: str | None = Field(default=None, max_length=32)
    sort_no: int | None = None
    is_active: bool | None = None
    visible_to_teacher: bool | None = None


class PortraitMetricItem(BaseModel):
    """画像指标（读模型）。"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    org_id: UUID
    dimension_id: UUID
    metric_key: str
    metric_name: str
    source_code: str
    weight: Decimal
    is_manual: bool
    visible_to_teacher: bool
    description: str | None = None
    sort_no: int
    is_active: bool


class PortraitMetricCreate(OwnedBase):
    dimension_id: UUID
    metric_key: str = Field(..., min_length=1, max_length=64)
    metric_name: str = Field(..., min_length=1, max_length=128)
    source_code: str = Field(..., max_length=64)
    weight: Decimal = Field(default=Decimal("0"), ge=0, le=100)
    is_manual: bool = False
    visible_to_teacher: bool = True
    description: str | None = None
    sort_no: int = 0
    is_active: bool = True


class PortraitMetricUpdate(BaseModel):
    metric_name: str | None = Field(default=None, min_length=1, max_length=128)
    source_code: str | None = Field(default=None, max_length=64)
    weight: Decimal | None = Field(default=None, ge=0, le=100)
    is_manual: bool | None = None
    visible_to_teacher: bool | None = None
    description: str | None = None
    sort_no: int | None = None
    is_active: bool | None = None


class PortraitAggregatePayload(BaseModel):
    """计算画像快照的入参；周期留空则回落「当前学期」。"""

    period_type_code: Literal["semester", "academic_year"] | None = None
    period_label: str | None = Field(default=None, max_length=64)
    period_start: date | None = None
    period_end: date | None = None
    teacher_ids: list[UUID] | None = None
    department_id: UUID | None = None
    visibility_code: str | None = Field(default=None, max_length=64)
    remark: str | None = None


class PortraitManualScore(BaseModel):
    """人工指标补录（目前只有 `manual` 这类无自动数据源的指标）。"""

    teacher_id: UUID
    metric_key: str = Field(..., min_length=1, max_length=64)
    score: Decimal = Field(..., ge=0, le=100)
    remark: str | None = None
    period_type_code: Literal["semester", "academic_year"] | None = None
    period_label: str | None = Field(default=None, max_length=64)


class PortraitPublishPayload(BaseModel):
    snapshot_ids: list[UUID] | None = None
    period_type_code: Literal["semester", "academic_year"] | None = None
    period_label: str | None = Field(default=None, max_length=64)
    visibility_code: str | None = Field(default=None, max_length=64)


class PortraitSnapshotQuery(PageParams):
    period_type_code: str | None = None
    period_label: str | None = None
    department_id: UUID | None = None
    level_code: str | None = None
    status_code: str | None = None
    visibility_code: str | None = None
    teacher_id: UUID | None = None


class PortraitSnapshotItem(BaseModel):
    """画像快照（读模型）。`score_hidden` 为真表示调用者无权看考核打分。"""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    org_id: UUID
    teacher_id: UUID
    teacher_no: str
    teacher_name: str
    department_id: UUID | None = None
    department_name: str | None = None
    subject_name: str | None = None
    period_type_code: str
    period_label: str
    period_start: date
    period_end: date
    structure: dict[str, Any] = {}
    dimension_scores: dict[str, Any] = {}
    metric_scores: dict[str, Any] = {}
    source_snapshots: dict[str, Any] = {}
    total_score: Decimal | None = None
    level_code: str | None = None
    department_rank: int | None = None
    school_rank: int | None = None
    highlights: list[Any] = []
    risks: list[Any] = []
    suggestions: list[Any] = []
    completeness: int = 0
    visibility_code: str
    status_code: str
    score_hidden: bool = False
    computed_at: str | None = None
    published_at: str | None = None
    updated_at: str | None = None
    remark: str | None = None


class PortraitSummaryQuery(BaseModel):
    period_type_code: str | None = None
    period_label: str | None = None
    department_id: UUID | None = None


class PortraitExportQuery(PortraitSummaryQuery):
    pass


class PortraitGrowthQuery(PageParams):
    teacher_id: UUID | None = None
    dimension_key: str | None = None
    status_code: str | None = None
    source_code: str | None = None


class PortraitGrowthItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    org_id: UUID
    snapshot_id: UUID | None = None
    teacher_id: UUID
    teacher_name: str | None = None
    dimension_key: str | None = None
    title: str
    content: str | None = None
    source_code: str
    due_date: date | None = None
    status_code: str
    progress: int
    completed_at: str | None = None
    remark: str | None = None
    updated_at: str | None = None


class PortraitGrowthCreate(OwnedBase):
    teacher_id: UUID
    snapshot_id: UUID | None = None
    dimension_key: str | None = Field(default=None, max_length=64)
    title: str = Field(..., min_length=1, max_length=256)
    content: str | None = None
    source_code: str = Field(default="manual", max_length=64)
    due_date: date | None = None
    status_code: str = Field(default="pending", max_length=64)
    progress: int = Field(default=0, ge=0, le=100)
    remark: str | None = None


class PortraitGrowthUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=256)
    content: str | None = None
    dimension_key: str | None = Field(default=None, max_length=64)
    due_date: date | None = None
    status_code: str | None = Field(default=None, max_length=64)
    progress: int | None = Field(default=None, ge=0, le=100)
    remark: str | None = None
