"""就业/升学统计数据访问：只在本层写 SQL/ORM。"""

from datetime import date
from uuid import UUID

from sqlalchemy import and_, func, or_
from sqlmodel import select

from app.modules.department.models import SysDepartment
from app.modules.masterdata.models import MdPerson
from app.modules.user_profile.models import SysUser
from app.auth.scope_filters import scoped_conditions

from .employment_models import (
    EduEmploymentEvidence,
    EduEmploymentExportLog,
    EduEmploymentFollowup,
)
from .evaluation_support import parse_uuid
from .models import (
    EduClass,
    EduClassHeadTeacher,
    EduClassMember,
    EduMajor,
    EduRegistration,
    EduStudent,
    EduTeacher,
    EduRegistration,
)
from .repository import open_condition, open_registration_ids
from .student_archive_models import EduStudentEmployment


class EmploymentRepository:
    async def is_head_teacher_student(self, session, student_id, user):
        from .scope import head_teacher_class_ids
        today = date.today()
        statement = select(EduClassMember.student_id).where(
            EduClassMember.student_id == student_id,
            EduClassMember.class_id.in_(head_teacher_class_ids(user)),
            EduClassMember.valid_from <= today,
            or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > today),
        ).limit(1)
        return (await session.exec(statement)).first() is not None

    async def add(self, session, row):
        session.add(row)
        await session.flush()
        return row

    # ───────── 就业记录 ─────────
    async def employment_of_student(self, session, student_id: UUID) -> EduStudentEmployment | None:
        return (
            await session.exec(
                select(EduStudentEmployment)
                .where(
                    EduStudentEmployment.student_id == student_id,
                    EduStudentEmployment.deleted_at.is_(None),
                )
                .order_by(EduStudentEmployment.created_at.desc())
                .limit(1)
            )
        ).first()

    async def employment(self, session, employment_id: UUID) -> EduStudentEmployment | None:
        return (
            await session.exec(
                select(EduStudentEmployment).where(
                    EduStudentEmployment.id == employment_id,
                    EduStudentEmployment.deleted_at.is_(None),
                )
            )
        ).first()

    async def employment_detail_row(self, session, employment_id: UUID):
        return (
            await session.exec(
                select(EduStudentEmployment, EduStudent, MdPerson, EduClass, EduMajor, SysDepartment)
                .join(EduStudent, EduStudent.id == EduStudentEmployment.student_id, isouter=True)
                .join(MdPerson, MdPerson.party_id == EduStudent.party_id, isouter=True)
                .join(EduClass, EduClass.id == EduStudentEmployment.class_id, isouter=True)
                .join(EduMajor, EduMajor.id == EduStudentEmployment.major_id, isouter=True)
                .join(SysDepartment, SysDepartment.id == EduStudentEmployment.department_id, isouter=True)
                .where(
                    EduStudentEmployment.id == employment_id,
                    EduStudentEmployment.deleted_at.is_(None),
                )
            )
        ).first()

    async def pending_review_count(self, session) -> int:
        return int(
            (
                await session.exec(
                    select(func.count())
                    .select_from(EduStudentEmployment)
                    .where(
                        EduStudentEmployment.deleted_at.is_(None),
                        EduStudentEmployment.material_status_code == "submitted",
                    )
                )
            ).one()
        )

    async def destination_counts(self, session, cohort: int | None = None) -> dict[str, int]:
        conditions = [EduStudentEmployment.deleted_at.is_(None)]
        if cohort:
            conditions.append(EduStudentEmployment.cohort == cohort)
        rows = (
            await session.exec(
                select(EduStudentEmployment.destination_type_code, func.count())
                .where(*conditions)
                .group_by(EduStudentEmployment.destination_type_code)
            )
        ).all()
        return {(code or "unknown"): int(count) for code, count in rows}

    async def cohorts(self, session) -> list[int]:
        """毕业届别来源：教学班级主数据（`edu_class.cohort`），而非就业登记记录。"""
        rows = (
            await session.exec(
                select(EduClass.cohort)
                .where(
                    EduClass.cohort.is_not(None),
                    EduClass.is_active.is_(True),
                    EduClass.deleted_at.is_(None),
                )
                .group_by(EduClass.cohort)
                .order_by(EduClass.cohort.desc())
            )
        ).all()
        return [int(row) for row in rows]

    async def _with_student_majors(self, session, rows: list[tuple]) -> list[tuple]:
        """给班级行挂上在班学生的当前学籍专业。返回 (id, 名称, 届别, 专业名拼接, 部门, 专业名列表)。"""
        class_ids = [row[0] for row in rows]
        grouped: dict[UUID, list[str]] = {}
        if class_ids:
            linked = (
                await session.exec(
                    select(EduClassMember.class_id, EduMajor.major_name)
                    .join(
                        EduRegistration,
                        and_(
                            EduRegistration.student_id == EduClassMember.student_id,
                            EduRegistration.id.in_(open_registration_ids()),
                        ),
                    )
                    .join(EduMajor, and_(EduMajor.id == EduRegistration.major_id, EduMajor.deleted_at.is_(None)))
                    .where(EduClassMember.class_id.in_(class_ids), open_condition(EduClassMember))
                    .order_by(EduMajor.major_name)
                )
            ).all()
            for class_id, name in linked:
                if not name:
                    continue
                names = grouped.setdefault(class_id, [])
                if name not in names:
                    names.append(name)
        return [
            (class_id, class_name, cohort, "、".join(grouped.get(class_id, [])), "", grouped.get(class_id, []))
            for class_id, class_name, cohort in rows
        ]

    async def classes(self, session, cohort: int | None = None) -> list[tuple]:
        """班级选项。专业来自该班在读学生的学籍，不取班级主专业。"""
        query = select(EduClass.id, EduClass.class_name, EduClass.cohort).where(
            EduClass.is_active.is_(True), EduClass.deleted_at.is_(None)
        )
        if cohort:
            query = query.where(EduClass.cohort == cohort)
        rows = (await session.exec(query.order_by(EduClass.cohort.desc(), EduClass.class_name))).all()
        return await self._with_student_majors(session, list(rows))

    async def head_teacher_classes(self, session, user, cohort: int | None = None) -> list[tuple]:
        """当前用户作为班主任的班级。专业同样来自在班学生的学籍。"""
        party_id = getattr(user, "party_id", None)
        if not party_id:
            return []
        today = date.today()
        query = (
            select(EduClass.id, EduClass.class_name, EduClass.cohort)
            .join(EduClassHeadTeacher, EduClassHeadTeacher.class_id == EduClass.id)
            .join(EduTeacher, EduTeacher.id == EduClassHeadTeacher.teacher_id)
            .where(
                EduTeacher.party_id == party_id,
                EduTeacher.deleted_at.is_(None),
                EduClass.is_active.is_(True),
                EduClass.deleted_at.is_(None),
                EduClassHeadTeacher.valid_from <= today,
                or_(EduClassHeadTeacher.valid_to.is_(None), EduClassHeadTeacher.valid_to > today),
            )
            .distinct()
        )
        if cohort:
            query = query.where(EduClass.cohort == cohort)
        rows = (await session.exec(query.order_by(EduClass.cohort.desc(), EduClass.class_name))).all()
        return await self._with_student_majors(session, list(rows))

    async def majors(self, session, cohort: int | None = None) -> list[tuple]:
        """专业选项：在班学生当前学籍上的专业，与名单行的专业标签一致。"""
        query = (
            select(EduMajor.id, EduMajor.major_name)
            .join(EduRegistration, EduRegistration.major_id == EduMajor.id)
            .join(EduClassMember, EduClassMember.student_id == EduRegistration.student_id)
            .join(EduClass, EduClass.id == EduClassMember.class_id)
            .where(
                EduMajor.deleted_at.is_(None),
                EduRegistration.id.in_(open_registration_ids()),
                open_condition(EduClassMember),
                EduClass.is_active.is_(True),
                EduClass.deleted_at.is_(None),
            )
            .distinct()
        )
        if cohort:
            query = query.where(EduClass.cohort == cohort)
        return (await session.exec(query.order_by(EduMajor.major_name))).all()

    async def roster(self, session, params, scope_class_ids: list[UUID] | None = None) -> list[tuple]:
        """毕业生名单：以「在班学生」为主表，外连该生最新一条就业登记。

        与 `list_employments` 的区别：**未登记去向的学生也会返回**（employment 为 None）。
        `scope_class_ids` 为 None 表示全校范围；否则只返回这些班级的学生（班主任数据范围）。
        """
        latest_employment_id = (
            select(EduStudentEmployment.id)
            .where(
                EduStudentEmployment.student_id == EduStudent.id,
                EduStudentEmployment.deleted_at.is_(None),
            )
            .order_by(EduStudentEmployment.created_at.desc())
            .limit(1)
            # 只允许关联外层 EduStudent；否则 SQLAlchemy 会把同名的 EduStudentEmployment 也自动关联掉
            .correlate(EduStudent)
            .scalar_subquery()
        )
        conditions = [
            EduStudent.deleted_at.is_(None),
            EduClass.deleted_at.is_(None),
            EduClass.is_active.is_(True),
            or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to >= func.current_date()),
        ]
        if scope_class_ids is not None:
            conditions.append(EduClass.id.in_(scope_class_ids))
        if getattr(params, "cohort", None):
            conditions.append(EduClass.cohort == params.cohort)
        if getattr(params, "class_id", None):
            conditions.append(EduClass.id == parse_uuid(params.class_id, "班级"))
        major_name = (getattr(params, "major", None) or "").strip()
        if major_name:
            conditions.append(
                EduStudent.id.in_(
                    select(EduRegistration.student_id)
                    .join(EduMajor, EduMajor.id == EduRegistration.major_id)
                    .where(
                        EduMajor.major_name == major_name,
                        EduMajor.deleted_at.is_(None),
                        EduRegistration.id.in_(open_registration_ids()),
                    )
                )
            )
        if getattr(params, "destination_type", None):
            conditions.append(EduStudentEmployment.destination_type_code == params.destination_type)
        keyword = (getattr(params, "keyword", None) or "").strip()
        query = (
            select(
                EduStudent,
                MdPerson,
                EduClass,
                EduStudentEmployment,
                EduMajor.major_name,
                SysDepartment.department_name,
            )
            .join(EduClassMember, EduClassMember.student_id == EduStudent.id)
            .join(EduClass, EduClass.id == EduClassMember.class_id)
            .join(MdPerson, MdPerson.party_id == EduStudent.party_id, isouter=True)
            .join(
                EduRegistration,
                and_(
                    EduRegistration.student_id == EduStudent.id,
                    EduRegistration.id.in_(open_registration_ids()),
                ),
                isouter=True,
            )
            .join(EduMajor, and_(EduMajor.id == EduRegistration.major_id, EduMajor.deleted_at.is_(None)), isouter=True)
            .join(SysDepartment, SysDepartment.id == EduMajor.department_id, isouter=True)
            .join(
                EduStudentEmployment,
                and_(
                    EduStudentEmployment.id == latest_employment_id,
                    EduStudentEmployment.deleted_at.is_(None),
                ),
                isouter=True,
            )
            .where(*conditions)
        )
        if keyword:
            like = f"%{keyword}%"
            query = query.where(
                or_(
                    EduStudent.student_no.ilike(like),
                    MdPerson.full_name.ilike(like),
                    EduStudentEmployment.employer_or_school.ilike(like),
                )
            )
        material_status = getattr(params, "material_status", None)
        if material_status:
            query = query.where(func.coalesce(EduStudentEmployment.material_status_code, "none") == material_status)
        return list((await session.exec(query.order_by(EduStudent.student_no))).all())

    async def roster_count(self, session, cohort: int | None = None) -> int:
        """毕业生总数（统计分母）。"""
        conditions = [
            EduStudent.deleted_at.is_(None),
            EduClass.deleted_at.is_(None),
            EduClass.is_active.is_(True),
            or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to >= func.current_date()),
        ]
        if cohort:
            conditions.append(EduClass.cohort == cohort)
        query = (
            select(func.count())
            .select_from(EduStudent)
            .join(EduClassMember, EduClassMember.student_id == EduStudent.id)
            .join(EduClass, EduClass.id == EduClassMember.class_id)
            .where(*conditions)
        )
        return int((await session.exec(query)).one())

    async def student_row(self, session, student_id: UUID):
        return (
            await session.exec(
                select(EduStudent, MdPerson)
                .join(MdPerson, MdPerson.party_id == EduStudent.party_id, isouter=True)
                .where(EduStudent.id == student_id, EduStudent.deleted_at.is_(None))
            )
        ).first()

    # ───────── 证据材料 ─────────
    async def evidence(self, session, employment_ids: list[UUID]) -> dict[UUID, list[EduEmploymentEvidence]]:
        if not employment_ids:
            return {}
        result: dict[UUID, list[EduEmploymentEvidence]] = {item: [] for item in employment_ids}
        rows = (
            await session.exec(
                select(EduEmploymentEvidence)
                .where(EduEmploymentEvidence.employment_id.in_(employment_ids))
                .order_by(EduEmploymentEvidence.sort_no, EduEmploymentEvidence.created_at)
            )
        ).all()
        for row in rows:
            result.setdefault(row.employment_id, []).append(row)
        return result

    async def evidence_item(self, session, evidence_id: UUID) -> EduEmploymentEvidence | None:
        return await session.get(EduEmploymentEvidence, evidence_id)

    async def evidence_count(self, session, employment_id: UUID) -> int:
        return int(
            (
                await session.exec(
                    select(func.count())
                    .select_from(EduEmploymentEvidence)
                    .where(EduEmploymentEvidence.employment_id == employment_id)
                )
            ).one()
        )

    # ───────── 跟进 ─────────
    async def followups(self, session, params=None, *, user=None) -> list[EduEmploymentFollowup]:
        # 该表无软删除列（与 evidence / export_log 一致），不要按 deleted_at 过滤
        query = select(EduEmploymentFollowup).order_by(EduEmploymentFollowup.created_at.desc())
        if user is not None:
            query = query.join(EduStudent,EduStudent.id==EduEmploymentFollowup.student_id).where(
                *scoped_conditions(EduStudent,user,"education:employment:view"))
        return list((await session.exec(query)).all())

    async def followup(self, session, followup_id: UUID, *, user=None, permission="education:employment:view") -> EduEmploymentFollowup | None:
        query=select(EduEmploymentFollowup).where(EduEmploymentFollowup.id==followup_id)
        if user is not None:
            query=query.join(EduStudent,EduStudent.id==EduEmploymentFollowup.student_id).where(*scoped_conditions(EduStudent,user,permission))
        return (await session.exec(query.with_for_update(of=EduEmploymentFollowup))).first()

    async def followup_student_contexts(self, session, ids, user, permission="education:employment:view"):
        today=date.today()
        klass = select(EduClassMember.class_id).where(
            EduClassMember.student_id==EduStudent.id,EduClassMember.org_id==EduStudent.org_id,
            EduClassMember.valid_from<=today,or_(EduClassMember.valid_to.is_(None),EduClassMember.valid_to>today)
        ).order_by(EduClassMember.valid_from.desc(),EduClassMember.id.desc()).limit(1).correlate(EduStudent).scalar_subquery()
        major = select(EduRegistration.major_id).where(
            EduRegistration.student_id==EduStudent.id,EduRegistration.org_id==EduStudent.org_id,
            EduRegistration.deleted_at.is_(None),EduRegistration.valid_from<=today,
            or_(EduRegistration.valid_to.is_(None),EduRegistration.valid_to>today)
        ).order_by(EduRegistration.valid_from.desc(),EduRegistration.created_at.desc(),EduRegistration.id.desc()).limit(1).correlate(EduStudent).scalar_subquery()
        rows=(await session.exec(select(EduStudent,MdPerson,EduClass.class_name,EduMajor.major_name)
            .outerjoin(MdPerson,MdPerson.party_id==EduStudent.party_id)
            .outerjoin(EduClass,(EduClass.id==klass)&(EduClass.deleted_at.is_(None)))
            .outerjoin(EduMajor,(EduMajor.id==major)&(EduMajor.deleted_at.is_(None)))
            .where(EduStudent.id.in_(ids),*scoped_conditions(EduStudent,user,permission)))).all()
        return {row[0].id:row for row in rows}

    async def user_names(self, session, ids):
        rows=(await session.exec(select(SysUser.id,SysUser.display_name).where(SysUser.id.in_({item for item in ids if item})))).all()
        return dict(rows)

    async def student_options(self, session, keyword: str = "", limit: int = 50):
        conditions = [EduStudent.deleted_at.is_(None), EduStudent.is_active.is_(True)]
        query = (
            select(EduStudent, MdPerson, EduClass)
            .join(MdPerson, MdPerson.party_id == EduStudent.party_id, isouter=True)
            .join(EduStudentEmployment, EduStudentEmployment.student_id == EduStudent.id, isouter=True)
            .join(EduClass, EduClass.id == EduStudentEmployment.class_id, isouter=True)
            .where(*conditions)
        )
        if keyword:
            like = f"%{keyword}%"
            query = query.where(or_(EduStudent.student_no.ilike(like), MdPerson.full_name.ilike(like)))
        return (await session.exec(query.order_by(EduStudent.student_no).limit(limit))).all()

    # ───────── 导出日志 ─────────
    async def export_logs(self, session, limit: int = 50, *, user=None) -> list[EduEmploymentExportLog]:
        return list(
            (
                await session.exec(
                    select(EduEmploymentExportLog)
                    .where(*(scoped_conditions(EduEmploymentExportLog,user,"education:employment:view") if user is not None else []))
                    .order_by(EduEmploymentExportLog.created_at.desc())
                    .limit(limit)
                )
            ).all()
        )


employment_repository = EmploymentRepository()
