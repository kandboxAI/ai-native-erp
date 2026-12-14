"""特殊待遇名单查询和关系持久化；所有入口由真实权限及数据范围约束。"""
from sqlalchemy import or_, and_, func, select as sql_select
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from .fee_treatment_models import EduFeeTreatmentGroup, EduFeeTreatmentMember
from .models import EduStudent, EduRegistration, EduClass, EduClassMember, EduMajor

PERMISSION = "ar_fee_standard:manage"


class FeeTreatmentRepository:
    def active_members(self):
        now = utc_now()
        return (EduFeeTreatmentMember.valid_from <= now,
                or_(EduFeeTreatmentMember.valid_to.is_(None), EduFeeTreatmentMember.valid_to > now))

    async def group_page(self, session, user, params):
        q = select(EduFeeTreatmentGroup).where(EduFeeTreatmentGroup.org_id == params.org_id,
            *scoped_conditions(EduFeeTreatmentGroup, user, PERMISSION))
        if params.keyword and params.keyword.strip():
            q = q.where(EduFeeTreatmentGroup.group_name.ilike(f"%{params.keyword.strip()}%"))
        total = (await session.exec(select(func.count()).select_from(q.subquery()))).one()
        groups = (await session.exec(q.order_by(EduFeeTreatmentGroup.group_name, EduFeeTreatmentGroup.id)
            .offset((params.page - 1) * params.page_size).limit(params.page_size))).all()
        counts = (await session.exec(select(EduFeeTreatmentMember.group_id, func.count()).join(
            EduStudent, and_(EduStudent.id == EduFeeTreatmentMember.student_id, EduStudent.org_id == EduFeeTreatmentMember.org_id)).where(
            EduFeeTreatmentMember.group_id.in_([g.id for g in groups]), *self.active_members(),
            *scoped_conditions(EduStudent, user, PERMISSION)).group_by(EduFeeTreatmentMember.group_id))).all() if groups else []
        return groups, dict(counts), total

    def student_list_query(self, user, org_id):
        from app.modules.masterdata.models import MdPerson
        from app.framework.datetime_local import local_now
        from .repository import open_registration_ids
        today = local_now().date()
        # 多条班级历史只取当前最近的一条，不因关联造成学生重复及分页失真。
        classes = select(EduClassMember.student_id, EduClass.id.label("class_id"), EduClass.org_id,
            EduClass.class_name, EduClass.grade_level, EduClass.cohort).join(EduClass, EduClass.id == EduClassMember.class_id).where(
            EduClassMember.valid_from <= today, or_(EduClassMember.valid_to.is_(None), EduClassMember.valid_to > today),
            *scoped_conditions(EduClass, user, PERMISSION)).distinct(EduClassMember.student_id).order_by(
            EduClassMember.student_id, EduClassMember.valid_from.desc(), EduClassMember.id.desc()).subquery()
        return select(EduStudent.id, EduStudent.student_no, MdPerson.full_name.label("student_name"),
            classes.c.class_id, classes.c.class_name, classes.c.grade_level,
            func.coalesce(EduRegistration.cohort, classes.c.cohort).label("cohort"),
            EduRegistration.major_id, EduMajor.major_name).select_from(EduStudent).outerjoin(MdPerson, and_(
            MdPerson.party_id == EduStudent.party_id, MdPerson.deleted_at.is_(None))).outerjoin(classes, and_(
            classes.c.student_id == EduStudent.id, classes.c.org_id == EduStudent.org_id)).outerjoin(EduRegistration, and_(
            EduRegistration.student_id == EduStudent.id, EduRegistration.org_id == EduStudent.org_id,
            EduRegistration.id.in_(open_registration_ids()))).outerjoin(EduMajor, and_(
            EduMajor.id == EduRegistration.major_id, EduMajor.org_id == EduStudent.org_id,
            *scoped_conditions(EduMajor, user, PERMISSION))).where(
            EduStudent.org_id == org_id, *scoped_conditions(EduStudent, user, PERMISSION))

    async def student_page(self, session, group, user, params):
        from app.modules.masterdata.models import MdPerson
        q = self.student_list_query(user, group.org_id).subquery()
        membership = select(EduFeeTreatmentMember.id).where(EduFeeTreatmentMember.group_id == group.id,
            EduFeeTreatmentMember.student_id == q.c.id, EduFeeTreatmentMember.org_id == group.org_id,
            *self.active_members()).exists()
        query = sql_select(q).where(membership if params.membership_key == "member" else ~membership)
        if params.keyword and params.keyword.strip():
            word = f"%{params.keyword.strip()}%"
            query = query.where(or_(q.c.student_no.ilike(word), q.c.student_name.ilike(word)))
        for key in ("class_id", "major_id", "cohort", "grade_level"):
            if getattr(params, key) is not None:
                query = query.where(q.c[key] == getattr(params, key))
        total = (await session.exec(select(func.count()).select_from(query.subquery()))).one()
        rows = (await session.exec(query.order_by(q.c.student_no, q.c.id).offset(
            (params.page - 1) * params.page_size).limit(params.page_size))).mappings().all()
        return [dict(r) for r in rows], total

    async def import_students(self, session, org_id, student_nos, user):
        from .fee_management_repository import repository as management
        return (await session.exec(management.student_query(user, PERMISSION).where(
            EduStudent.org_id == org_id, EduStudent.student_no.in_(student_nos)))).all()

    async def create(self, session, org_id, body, user):
        group = EduFeeTreatmentGroup(org_id=org_id, group_name=body.group_name, created_by=user.user_id)
        session.add(group)
        await session.flush()
        return group

    async def rename(self, session, group, name, user, *, remark=None, update_remark=False):
        group.group_name = name
        if update_remark:group.remark = remark.strip() if remark else None
        group.updated_by = user.user_id
        group.updated_at = utc_now()
        session.add(group)
        await session.flush()

    async def student_options(self, session, user, org_id, ids):
        from .fee_management_repository import repository as management
        if not ids:
            return []
        rows = (await session.exec(management.student_query(user, PERMISSION).where(
            EduStudent.org_id == org_id, EduStudent.id.in_(ids)))).all()
        return [dict(value=str(s.id), label=f"{s.student_no} {name or ''}") for s, name in rows]

    async def groups(self, session, user, org_id):
        return (await session.exec(select(EduFeeTreatmentGroup).where(
            EduFeeTreatmentGroup.org_id == org_id,
            *scoped_conditions(EduFeeTreatmentGroup, user, PERMISSION)
        ).order_by(EduFeeTreatmentGroup.group_name))).all()

    async def group(self, session, ident, user, permission=PERMISSION, lock=False):
        q = select(EduFeeTreatmentGroup).where(EduFeeTreatmentGroup.id == ident,
            *scoped_conditions(EduFeeTreatmentGroup, user, permission))
        return (await session.exec(q.with_for_update() if lock else q)).first()

    async def current_members(self, session, group_ids):
        if not group_ids:
            return []
        now = utc_now()
        return (await session.exec(select(EduFeeTreatmentMember).where(
            EduFeeTreatmentMember.group_id.in_(group_ids), EduFeeTreatmentMember.valid_from <= now,
            or_(EduFeeTreatmentMember.valid_to.is_(None), EduFeeTreatmentMember.valid_to > now)))).all()

    async def allowed_students(self, session, user, org_id, ids):
        if not ids:
            return set()
        return set((await session.exec(select(EduStudent.id).where(EduStudent.id.in_(ids),
            EduStudent.org_id == org_id, *scoped_conditions(EduStudent, user, PERMISSION)))).all())

    async def save(self, session, group, body, user):
        current = await self.current_members(session, [group.id])
        old_ids = {m.student_id for m in current}
        desired = set(body.student_ids)
        if await self.allowed_students(session, user, group.org_id, old_ids | desired) != old_ids | desired:
            raise AppException("待遇名单学生不存在、机构不一致或不在授权范围内，不能覆盖名单", 403)
        group.group_name = body.group_name.strip()
        if "remark" in getattr(body,"model_fields_set",set()):group.remark = body.remark.strip() if body.remark else None
        group.updated_at = utc_now()
        group.updated_by = user.user_id
        session.add(group)
        now = utc_now()
        for member in current:
            if member.student_id not in desired:
                member.valid_to = now
                member.updated_at = now
                member.updated_by = user.user_id
                session.add(member)
        for ident in desired - old_ids:
            session.add(EduFeeTreatmentMember(org_id=group.org_id, group_id=group.id, student_id=ident,
                valid_from=now, created_by=user.user_id))
        await session.flush()


repository = FeeTreatmentRepository()
