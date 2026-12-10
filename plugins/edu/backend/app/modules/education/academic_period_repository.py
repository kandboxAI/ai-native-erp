"""学年/学期保存事务内的引用锁和有界冲突检查；不返回隐藏资料。"""
from sqlmodel import select

from .models import EduAcademicYear, EduTerm


async def year_delete_reference(session, spec, year_id, user):
    """先锁定可删除的父记录，再只读存在性；隐藏/已软删引用也保护历史。

    引用跨组织按同租户完整检查，不把用户看不见的引用当作不存在。
    只返回引用类型，不返回子记录数量、名称或ID。
    """
    from app.core.exceptions import AppException
    row = (await session.exec(spec.repository._scoped_detail_statement(
        str(year_id), user, action='delete', for_update=True))).one_or_none()
    if row is None:
        raise AppException('学年不存在或无权删除', status_code=404)
    if (await session.exec(select(EduTerm.id).where(
        EduTerm.academic_year_id == row.id,
    ).limit(1))).first() is not None:
        return '学期'
    from app.modules.admission.service import has_academic_year_reference
    if await has_academic_year_reference(session, row.id):
        return '招生计划'
    from .fee_models import EduFeeBill
    if (await session.exec(select(EduFeeBill.bill_id).where(
        EduFeeBill.academic_year_id == row.id,
    ).limit(1))).first() is not None:
        return '学费账单'
    return None


async def lock_year(session, year_id):
    return (await session.exec(select(EduAcademicYear).where(
        EduAcademicYear.id == year_id,
        EduAcademicYear.deleted_at.is_(None),
    ).with_for_update())).one_or_none()


async def has_current_term(session, org_id, term_id):
    statement = select(EduTerm.id).where(
        EduTerm.org_id == org_id, EduTerm.is_current.is_(True),
        EduTerm.deleted_at.is_(None),
    )
    if term_id is not None:
        statement = statement.where(EduTerm.id != term_id)
    return (await session.exec(statement.limit(1))).first() is not None


async def has_incompatible_term(session, year_id, payload):
    # Same year row lock is acquired by term creation/editing before commit.
    # Existence covers all references, including other campuses under the legacy
    # shared-year contract; conflict errors never return IDs or names.
    from sqlalchemy import or_
    year = await lock_year(session, year_id)
    if year is None:
        return None
    statement = select(EduTerm.id).where(
        EduTerm.academic_year_id == year_id, EduTerm.deleted_at.is_(None),
    )
    if payload['org_id'] == year.org_id:
        statement = statement.where(or_(
            EduTerm.start_date < payload['start_date'],
            EduTerm.end_date > payload['end_date'],
        ))
    return (await session.exec(statement.limit(1))).first() is not None
