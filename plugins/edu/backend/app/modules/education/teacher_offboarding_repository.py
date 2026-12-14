"""离职交接数据访问：只在本层写 SQL/ORM。"""

from uuid import UUID

from sqlalchemy import and_, func, or_, text
from sqlmodel import select

from app.modules.department.models import SysDepartment
from app.modules.masterdata.models import MdPerson
from app.modules.organization.models import SysOrg
from app.auth.scope_filters import register_related_scope, scoped_conditions

from .evaluation_support import parse_uuid
from .models import EduTeacher, EduTeacherCourse
from .organization_rules import school_family_ids
from .teacher_offboarding_models import (
    EduOffboardingAssetCheck,
    EduOffboardingHandoverItem,
    EduOffboardingProcedure,
    EduTeacherOffboarding,
)


register_related_scope(
    "edu_teacher_offboarding",
    lambda table, user: or_(
        table.teacher_user_id == user.user_id,
        table.receiver_user_id == user.user_id,
    ),
)


class TeacherOffboardingRepository:
    async def teacher_account_user_ids(self, session, teacher_ids: list[UUID], *, lock=False):
        if not teacher_ids:
            return {}
        statement = (
            select(EduTeacher.id, MdPerson.user_id)
            .join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
            .where(
                EduTeacher.id.in_(teacher_ids), EduTeacher.deleted_at.is_(None),
                MdPerson.deleted_at.is_(None),
            )
        )
        if lock:
            statement = statement.with_for_update(of=MdPerson)
        return {teacher_id: user_id for teacher_id, user_id in (await session.exec(statement)).all() if user_id is not None}

    async def asset_org_ids(self, session, org_id):
        """离职核对只跨同一学校及直属校区，不跨集团下的其他学校。"""
        from app.core.exceptions import AppException
        from app.modules.organization.models import SysOrg
        from .organization_rules import ORG_TYPE_CAMPUS, SCHOOL_LEVEL_TYPES

        org = (await session.exec(select(SysOrg).where(
            SysOrg.id == org_id, SysOrg.deleted_at.is_(None),
        ))).first()
        if org is not None and org.org_type_code == ORG_TYPE_CAMPUS:
            org = (await session.exec(select(SysOrg).where(
                SysOrg.id == org.parent_id, SysOrg.deleted_at.is_(None),
            ))).first()
        if org is None or org.org_type_code not in SCHOOL_LEVEL_TYPES:
            raise AppException("离职教师的学校或校区归属不完整，请先核实组织档案", 409)
        # 停用组织仍可能持有资产，不因停用而漏掉待交接台账。
        campuses = (await session.exec(select(SysOrg.id).where(
            SysOrg.parent_id == org.id, SysOrg.org_type_code == ORG_TYPE_CAMPUS,
            SysOrg.deleted_at.is_(None),
        ))).all()
        return sorted({org.id, *campuses}, key=str)

    async def add(self, session, row):
        session.add(row)
        await session.flush()
        return row

    async def active_teacher_by_user(self, session, user_id: UUID, org_id: UUID):
        """按租户用户确认其为当前学校或所属校区范围内的有效教师。"""
        org_ids = await school_family_ids(session, org_id)
        return (
            await session.exec(
                select(EduTeacher)
                .join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
                .where(
                    MdPerson.user_id == user_id,
                    EduTeacher.org_id.in_(org_ids),
                    EduTeacher.is_active.is_(True),
                    EduTeacher.deleted_at.is_(None),
                    MdPerson.deleted_at.is_(None),
                )
                .order_by((EduTeacher.org_id == org_id).desc(), EduTeacher.id)
            )
        ).first()

    # ───────── 教师 ─────────
    async def teacher_row(self, session, teacher_id: UUID, user=None, permission=None):
        """单个教师 → ``(教师, 人员, 主岗部门 | None)``。

        教师所属部门取有效主岗任职；同时保留离职交接的数据范围过滤。
        """
        from app.modules.hr.models import HrPositionAssignment

        conditions = [EduTeacher.id == teacher_id, EduTeacher.deleted_at.is_(None)]
        if user is not None:
            conditions.extend(scoped_conditions(EduTeacher, user, permission))
        return (
            await session.exec(
                select(EduTeacher, MdPerson, SysDepartment)
                .join(MdPerson, MdPerson.party_id == EduTeacher.party_id, isouter=True)
                .join(
                    HrPositionAssignment,
                    and_(
                        HrPositionAssignment.employee_id == EduTeacher.employee_id,
                        HrPositionAssignment.is_primary.is_(True),
                        HrPositionAssignment.valid_to.is_(None),
                    ),
                    isouter=True,
                )
                .join(SysDepartment, SysDepartment.id == HrPositionAssignment.department_id, isouter=True)
                .where(*conditions)
            )
        ).first()

    async def teacher_options(
        self,
        session,
        user,
        limit: int = 800,
        *,
        exclude_resigned: bool = False,
    ):
        """教师下拉 → ``(教师, 人员, 主岗部门 | None)``。

        部门取有效主岗任职；``exclude_resigned`` 使用教师在任状态；结果按当前用户
        的离职交接查看权限过滤。
        """
        from app.modules.hr.models import HrPositionAssignment

        conditions = [EduTeacher.deleted_at.is_(None)]
        conditions.extend(scoped_conditions(EduTeacher, user, "education:offboarding:view"))
        if exclude_resigned:
            conditions.append(EduTeacher.is_active.is_(True))
        return (
            await session.exec(
                select(EduTeacher, MdPerson, SysDepartment)
                .join(MdPerson, MdPerson.party_id == EduTeacher.party_id, isouter=True)
                .join(
                    HrPositionAssignment,
                    and_(
                        HrPositionAssignment.employee_id == EduTeacher.employee_id,
                        HrPositionAssignment.is_primary.is_(True),
                        HrPositionAssignment.valid_to.is_(None),
                    ),
                    isouter=True,
                )
                .join(SysDepartment, SysDepartment.id == HrPositionAssignment.department_id, isouter=True)
                .where(*conditions)
                .order_by(EduTeacher.teacher_no)
                .limit(limit)
            )
        ).all()

    async def teacher_course_count(self, session, teacher_id: UUID) -> int:
        return int(
            (
                await session.exec(
                    select(func.count())
                    .select_from(EduTeacherCourse)
                    .where(EduTeacherCourse.teacher_id == teacher_id)
                )
            ).one()
        )

    # ───────── 交接单 ─────────
    async def offboarding_no_sequence(self, session, prefix: str) -> int:
        await session.execute(text("SELECT pg_advisory_xact_lock(hashtext(current_schema()), hashtext(:prefix))"), {"prefix": prefix})
        return int(
            (
                await session.exec(
                    select(func.count())
                    .select_from(EduTeacherOffboarding)
                    .where(EduTeacherOffboarding.offboarding_no.like(f"{prefix}%"))
                )
            ).one()
        )

    async def lock_teacher(self, session, teacher_id):
        return (await session.exec(select(EduTeacher.id).where(EduTeacher.id == teacher_id).with_for_update())).first()

    async def current_application(self, session, teacher_id, user_id):
        return (await session.exec(select(EduTeacherOffboarding).where(
            EduTeacherOffboarding.teacher_id == teacher_id,
            EduTeacherOffboarding.teacher_user_id == user_id,
            EduTeacherOffboarding.deleted_at.is_(None),
            EduTeacherOffboarding.status_code != "completed",
        ).order_by(EduTeacherOffboarding.created_at.desc(), EduTeacherOffboarding.id.desc()).limit(1))).first()

    async def application_assets(self, session, offboarding_id):
        return (await session.exec(select(EduOffboardingAssetCheck).where(
            EduOffboardingAssetCheck.offboarding_id == offboarding_id,
        ).order_by(EduOffboardingAssetCheck.asset_name_snapshot, EduOffboardingAssetCheck.id))).all()

    async def organization_name(self, session, org_id: UUID) -> str | None:
        return (await session.exec(select(SysOrg.org_name).where(SysOrg.id == org_id, SysOrg.deleted_at.is_(None)))).first()

    @staticmethod
    def _read_scope(user, own_only):
        if own_only:
            return [EduTeacherOffboarding.teacher_user_id == user.user_id]
        return scoped_conditions(EduTeacherOffboarding, user, "education:offboarding:view")

    async def active_count_of_teacher(self, session, teacher_id: UUID, *, exclude_id: UUID | None = None) -> int:
        conditions = [
            EduTeacherOffboarding.teacher_id == teacher_id,
            EduTeacherOffboarding.deleted_at.is_(None),
            EduTeacherOffboarding.status_code != "completed",
        ]
        if exclude_id is not None:
            conditions.append(EduTeacherOffboarding.id != exclude_id)
        return int(
            (await session.exec(select(func.count()).select_from(EduTeacherOffboarding).where(*conditions))).one()
        )

    async def offboarding(self, session, offboarding_id: UUID, user=None, permission=None, *, lock: bool = False, own_only: bool = False) -> EduTeacherOffboarding | None:
        conditions = [EduTeacherOffboarding.id == offboarding_id, EduTeacherOffboarding.deleted_at.is_(None)]
        if own_only:
            conditions.append(EduTeacherOffboarding.teacher_user_id == user.user_id)
        elif user is not None:
            conditions.extend(scoped_conditions(EduTeacherOffboarding, user, permission))
        query = select(EduTeacherOffboarding).where(*conditions)
        return (await session.exec(query.with_for_update() if lock else query)).first()

    async def list_offboardings(self, session, params, user, *, own_only: bool = False):
        conditions = [
            EduTeacherOffboarding.deleted_at.is_(None),
            *self._read_scope(user, own_only),
        ]
        if getattr(params, "status", None):
            conditions.append(EduTeacherOffboarding.status_code == params.status)
        if getattr(params, "teacher_id", None):
            conditions.append(EduTeacherOffboarding.teacher_id == parse_uuid(params.teacher_id, "教师"))
        keyword = (getattr(params, "keyword", None) or "").strip()
        if keyword:
            like = f"%{keyword}%"
            conditions.append(
                or_(
                    EduTeacherOffboarding.offboarding_no.ilike(like),
                    EduTeacherOffboarding.teacher_name_snapshot.ilike(like),
                    EduTeacherOffboarding.receiver_name_snapshot.ilike(like),
                    EduTeacherOffboarding.department_name_snapshot.ilike(like),
                )
            )
        query = select(EduTeacherOffboarding).where(*conditions)
        total = (await session.exec(select(func.count()).select_from(query.subquery()))).one()
        rows = (
            await session.exec(
                query.order_by(EduTeacherOffboarding.created_at.desc())
                .offset((params.page - 1) * params.page_size)
                .limit(params.page_size)
            )
        ).all()
        return list(rows), int(total)

    async def status_counts(self, session, user, *, own_only: bool = False) -> dict[str, int]:
        rows = (
            await session.exec(
                select(EduTeacherOffboarding.status_code, func.count())
                .where(
                    EduTeacherOffboarding.deleted_at.is_(None),
                    *self._read_scope(user, own_only),
                )
                .group_by(EduTeacherOffboarding.status_code)
            )
        ).all()
        return {code: int(count) for code, count in rows}

    # ───────── 手续 ─────────
    async def procedures(self, session, offboarding_ids: list[UUID]) -> dict[UUID, list[EduOffboardingProcedure]]:
        if not offboarding_ids:
            return {}
        result: dict[UUID, list[EduOffboardingProcedure]] = {item: [] for item in offboarding_ids}
        rows = (
            await session.exec(
                select(EduOffboardingProcedure)
                .where(EduOffboardingProcedure.offboarding_id.in_(offboarding_ids))
                .order_by(EduOffboardingProcedure.sort_no, EduOffboardingProcedure.created_at)
            )
        ).all()
        for row in rows:
            result.setdefault(row.offboarding_id, []).append(row)
        return result

    async def procedure(self, session, procedure_id: UUID) -> EduOffboardingProcedure | None:
        return await session.get(EduOffboardingProcedure, procedure_id)

    async def delete_procedures(self, session, offboarding_id: UUID) -> None:
        rows = (
            await session.exec(
                select(EduOffboardingProcedure).where(EduOffboardingProcedure.offboarding_id == offboarding_id)
            )
        ).all()
        for row in rows:
            await session.delete(row)

    # ───────── 交接项 ─────────
    async def handover_items(self, session, offboarding_ids: list[UUID]) -> dict[UUID, list[EduOffboardingHandoverItem]]:
        if not offboarding_ids:
            return {}
        result: dict[UUID, list[EduOffboardingHandoverItem]] = {item: [] for item in offboarding_ids}
        rows = (
            await session.exec(
                select(EduOffboardingHandoverItem)
                .where(EduOffboardingHandoverItem.offboarding_id.in_(offboarding_ids))
                .order_by(EduOffboardingHandoverItem.sort_no, EduOffboardingHandoverItem.created_at)
            )
        ).all()
        for row in rows:
            result.setdefault(row.offboarding_id, []).append(row)
        return result

    async def handover_item(self, session, item_id: UUID) -> EduOffboardingHandoverItem | None:
        return await session.get(EduOffboardingHandoverItem, item_id)

    async def delete_handover_items(self, session, offboarding_id: UUID) -> None:
        rows = (
            await session.exec(
                select(EduOffboardingHandoverItem).where(
                    EduOffboardingHandoverItem.offboarding_id == offboarding_id
                )
            )
        ).all()
        for row in rows:
            await session.delete(row)


teacher_offboarding_repository = TeacherOffboardingRepository()
