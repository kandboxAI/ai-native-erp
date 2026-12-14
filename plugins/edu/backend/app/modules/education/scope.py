"""教务关系数据范围（data_scope = related）。

按关系数据（班主任任职、任课、班级成员、监护关系、本人身份）登记各表在 related 数据范围下的过滤条件，
不按角色判断。模块导入时由 repository 引入本文件完成登记。
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from sqlalchemy import or_, select

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import register_related_scope, alive_condition

from .models import (
    EduClassHeadTeacher,
    EduClassMember,
    EduClassMajor,
    EduCourseOffering,
    EduScheduleEntry,
    EduGuardian,
    EduOfferingTeacher,
    EduStudent,
    EduStudentGuardian,
    EduTeacher,
    EduTeacherCourse,
)
from .fee_models import EduFeeAccount, EduFeeBill
from .warning_models import EduWarnTicket

_NOBODY = UUID(int=0)


def _party_id(user: AuthenticatedUser) -> UUID:
    return user.party_id or _NOBODY


def _open(table, today: date | None = None):
    """有效期内（左闭右开，valid_to 为空表示至今有效）。"""
    today = today or date.today()
    return (table.valid_from <= today) & (or_(table.valid_to.is_(None), table.valid_to > today))


def my_teacher_ids(user: AuthenticatedUser):
    return select(EduTeacher.id).where(EduTeacher.party_id == _party_id(user), EduTeacher.deleted_at.is_(None))


def teacher_calendar_org_ids(user: AuthenticatedUser):
    """教师使用的公共日历：本人教师机构与账号获授权机构的交集。"""
    from app.auth.scope_filters import org_column_scope_condition
    condition = org_column_scope_condition(EduTeacher.org_id, user, "education:list")
    return select(EduTeacher.org_id).where(
        EduTeacher.id.in_(my_teacher_ids(user)), EduTeacher.is_active.is_(True),
        *([condition] if condition is not None else []),
    )


def my_guardian_ids(user: AuthenticatedUser):
    return select(EduGuardian.id).where(EduGuardian.party_id == _party_id(user), EduGuardian.deleted_at.is_(None))


def head_teacher_class_ids(user: AuthenticatedUser):
    return select(EduClassHeadTeacher.class_id).where(
        EduClassHeadTeacher.teacher_id.in_(my_teacher_ids(user)), _open(EduClassHeadTeacher)
    )


def teaching_offering_ids(user: AuthenticatedUser):
    return select(EduOfferingTeacher.offering_id).where(
        EduOfferingTeacher.teacher_id.in_(my_teacher_ids(user)),
        or_(EduOfferingTeacher.valid_to.is_(None), EduOfferingTeacher.valid_to > date.today()),
    )


def teaching_class_ids(user: AuthenticatedUser):
    return select(EduCourseOffering.class_id).where(EduCourseOffering.id.in_(teaching_offering_ids(user)))


def ward_party_ids(user: AuthenticatedUser):
    return select(EduStudentGuardian.student_party_id).where(
        EduStudentGuardian.guardian_id.in_(my_guardian_ids(user)), _open(EduStudentGuardian)
    )


def own_student_ids(user: AuthenticatedUser):
    """本人或被监护子女的学生身份。"""
    return select(EduStudent.id).where(
        EduStudent.deleted_at.is_(None),
        or_(EduStudent.party_id == _party_id(user), EduStudent.party_id.in_(ward_party_ids(user))),
    )


def own_class_ids(user: AuthenticatedUser):
    return select(EduClassMember.class_id).where(
        EduClassMember.student_id.in_(own_student_ids(user)), _open(EduClassMember)
    )


def staff_class_ids(user: AuthenticatedUser):
    """任班主任或任课的班级。"""
    return head_teacher_class_ids(user).union(teaching_class_ids(user))


def visible_class_condition(column, user: AuthenticatedUser):
    return or_(
        column.in_(head_teacher_class_ids(user)),
        column.in_(teaching_class_ids(user)),
        column.in_(own_class_ids(user)),
    )


def visible_student_condition(column, user: AuthenticatedUser):
    taught_students = select(EduClassMember.student_id).where(
        or_(
            EduClassMember.class_id.in_(head_teacher_class_ids(user)),
            EduClassMember.class_id.in_(teaching_class_ids(user)),
        ),
        _open(EduClassMember),
    )
    return or_(column.in_(taught_students), column.in_(own_student_ids(user)))


def _register() -> None:
    for name in ("edu_term", "edu_time_slot"):
        register_related_scope(name, lambda t, u: t.org_id.in_(teacher_calendar_org_ids(u)))
    register_related_scope("edu_major", lambda t, u: t.id.in_(
        select(EduClassMajor.major_id).where(visible_class_condition(EduClassMajor.class_id, u))
    ))
    register_related_scope("edu_res_question", lambda t,u: t.author_user_id == u.user_id)
    register_related_scope("edu_employment_export_log", lambda t,u: t.exported_by == u.user_id)
    # 任课课程和已登记可教课程是教师维护题库的业务关系，不按角色名称放行全校课程。
    register_related_scope("edu_course", lambda t,u: or_(
        t.id.in_(select(EduCourseOffering.course_id).where(
            EduCourseOffering.id.in_(teaching_offering_ids(u)))),
        t.id.in_(select(EduTeacherCourse.course_id).where(EduTeacherCourse.teacher_id.in_(my_teacher_ids(u)))),
    ))
    register_related_scope("edu_class", lambda t, u: visible_class_condition(t.id, u))
    register_related_scope("edu_class_major", lambda t, u: visible_class_condition(t.class_id, u))
    register_related_scope("edu_class_head_teacher", lambda t, u: visible_class_condition(t.class_id, u))
    register_related_scope("edu_class_member", lambda t, u: visible_student_condition(t.student_id, u))
    register_related_scope("edu_student", lambda t, u: visible_student_condition(t.id, u))
    register_related_scope("edu_stu_insurance", lambda t, u: visible_student_condition(t.student_id, u))
    register_related_scope("edu_stu_physical_exam", lambda t, u: visible_student_condition(t.student_id, u))
    for name in ("certificate", "skill", "employment", "employment_followup", "exit", "exit_task", "exit_action", "exit_followup"):
        register_related_scope("edu_student_" + name, lambda t, u: visible_student_condition(t.student_id, u))
    register_related_scope("edu_registration", lambda t, u: visible_student_condition(t.student_id, u))
    register_related_scope(
        "edu_sched_course_offering",
        lambda t, u: or_(t.id.in_(teaching_offering_ids(u)), visible_class_condition(t.class_id, u)),
    )
    register_related_scope(
        "edu_sched_offering_teacher",
        lambda t, u: or_(
            t.teacher_id.in_(my_teacher_ids(u)),
            t.offering_id.in_(select(EduCourseOffering.id).where(visible_class_condition(EduCourseOffering.class_id, u))),
        ),
    )
    register_related_scope("edu_teacher", lambda t, u: t.party_id == _party_id(u))
    register_related_scope("edu_sched_teacher_course", lambda t, u: t.teacher_id.in_(my_teacher_ids(u)))
    register_related_scope("edu_sched_teacher_profile", lambda t, u: t.teacher_id.in_(my_teacher_ids(u)))
    register_related_scope("edu_sched_teacher_unavailable", lambda t, u: t.teacher_id.in_(my_teacher_ids(u)))
    register_related_scope("edu_guardian", lambda t, u: or_(
        t.party_id == _party_id(u),
        t.id.in_(select(EduStudentGuardian.guardian_id).where(
            _open(EduStudentGuardian),
            EduStudentGuardian.student_party_id.in_(select(EduStudent.party_id).where(visible_student_condition(EduStudent.id, u))),
        )),
    ))
    register_related_scope(
        "edu_student_guardian",
        lambda t, u: or_(
            t.guardian_id.in_(my_guardian_ids(u)),
            t.student_party_id.in_(select(EduStudent.party_id).where(visible_student_condition(EduStudent.id, u))),
        ),
    )
    register_related_scope("edu_att_session", lambda t, u: visible_class_condition(t.class_id, u))
    register_related_scope("edu_att_record", lambda t, u: visible_student_condition(t.student_id, u))
    # 需求 3 / B-3：排考场次挂在开课计划上，可见范围与开课计划一致
    # （本人任课 / 本人当班主任的班级 / 本人就读或被监护的班级）。
    register_related_scope(
        "edu_exam_session",
        lambda t, u: t.offering_id.in_(
            select(EduCourseOffering.id).where(
                or_(
                    EduCourseOffering.id.in_(teaching_offering_ids(u)),
                    visible_class_condition(EduCourseOffering.class_id, u),
                )
            )
        ),
    )
    register_related_scope("edu_warn_ticket", lambda t, u: visible_student_condition(t.student_id, u))
    register_related_scope("edu_warn_followup", lambda t, u: t.ticket_id.in_(select(EduWarnTicket.id).where(visible_student_condition(EduWarnTicket.student_id, u))))
    register_related_scope(
        "edu_sched_change",
        lambda t, u: or_(
            t.applicant_teacher_id.in_(my_teacher_ids(u)),
            t.counterpart_teacher_id.in_(my_teacher_ids(u)),
            t.original_entry_id.in_(select(EduScheduleEntry.id).join(EduCourseOffering,
                EduCourseOffering.id == EduScheduleEntry.offering_id).where(
                    EduCourseOffering.class_id.in_(head_teacher_class_ids(u)), alive_condition(EduCourseOffering))),
            t.target_entry_id.in_(select(EduScheduleEntry.id).join(EduCourseOffering,
                EduCourseOffering.id == EduScheduleEntry.offering_id).where(
                    EduCourseOffering.class_id.in_(head_teacher_class_ids(u)), alive_condition(EduCourseOffering))),
        ),
    )
    # 学费：账单挂在 L2 的收费账户上，按“账户对应的学生”是否可见判定（需求 88 欠费权限）
    register_related_scope(
        "ar_bill",
        lambda t, u: t.id.in_(
            select(EduFeeBill.bill_id).where(visible_student_condition(EduFeeBill.student_id, u))
        ),
    )
    register_related_scope(
        "ar_payment",
        lambda t, u: t.account_id.in_(
            select(EduFeeAccount.account_id).where(visible_student_condition(EduFeeAccount.student_id, u))
        ),
    )


_register()

__all__ = [
    "head_teacher_class_ids",
    "my_guardian_ids",
    "my_teacher_ids",
    "own_student_ids",
    "staff_class_ids",
    "teaching_offering_ids",
    "visible_class_condition",
    "visible_student_condition",
]
