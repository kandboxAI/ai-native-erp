"""基础资料的区间、班级专业统计与批量导出查询。"""
from datetime import date
from uuid import UUID

from sqlalchemy import func, text
from sqlmodel import select

from app.core.exceptions import AppException
from .models import EduClass, EduClassMajor, EduClassMember, EduMajor, EduRegistration, EduStudent, EduTerm


async def interval_conflict(session, entity, payload, org_id, item_id):
    # 作息可能包含嵌套活动；只有学期需要互斥区间。
    if entity != "term":
        return None
    # 所有该组织同类时间配置写入串行化，锁保持到 CRUD 提交。
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
                          {"key": f"education:{entity}:{org_id}"})
    table = EduTerm
    start_key, end_key = "start_date", "end_date"
    start, end = payload.get(start_key), payload.get(end_key)
    if start is None or end is None:
        return None
    conditions = [table.org_id == org_id, table.deleted_at.is_(None)]
    if item_id:
        conditions.append(table.id != item_id)
    conditions += [table.start_date <= end, table.end_date >= start]
    return (await session.exec(select(table).where(*conditions).limit(1))).first()


async def class_major_sizes(session, class_ids, today=None):
    """仅返回已授权班级的聚合数；学生与成员须同组织，学籍采用当前最新一条。"""
    today = today or date.today()
    current = select(
        EduRegistration.student_id, EduRegistration.major_id, EduRegistration.org_id,
        func.row_number().over(partition_by=EduRegistration.student_id,
                               order_by=[EduRegistration.valid_from.desc(), EduRegistration.created_at.desc(), EduRegistration.id.desc()]).label("rn"),
    ).where(EduRegistration.deleted_at.is_(None), EduRegistration.valid_from <= today,
            (EduRegistration.valid_to.is_(None) | (EduRegistration.valid_to > today))).subquery()
    statement = (select(EduClassMember.class_id, current.c.major_id, func.count(func.distinct(EduStudent.id)))
        .join(EduStudent, EduStudent.id == EduClassMember.student_id)
        .join(EduClass, EduClass.id == EduClassMember.class_id)
        .join(current, (current.c.student_id == EduStudent.id) & (current.c.rn == 1))
        .where(EduClassMember.class_id.in_(class_ids), EduStudent.deleted_at.is_(None),
               EduStudent.is_active.is_(True), EduStudent.status_code == "enrolled",
               EduStudent.org_id == EduClass.org_id, EduClassMember.org_id == EduClass.org_id,
               current.c.org_id == EduStudent.org_id,
               EduClassMember.valid_from <= today,
               (EduClassMember.valid_to.is_(None) | (EduClassMember.valid_to > today)))
        .group_by(EduClassMember.class_id, current.c.major_id))
    return {(class_id, major_id): count for class_id, major_id, count in (await session.exec(statement)).all()}


async def class_major_names(session, class_ids):
    """已授权班级的展示字段；只读取同机构未删除的专业名称，不暴露专业其他资料。"""
    statement = (select(EduClassMajor.class_id, EduMajor.major_name)
        .join(EduClass, EduClass.id == EduClassMajor.class_id)
        .join(EduMajor, EduMajor.id == EduClassMajor.major_id)
        .where(EduClassMajor.class_id.in_(class_ids), EduClass.deleted_at.is_(None),
               EduMajor.deleted_at.is_(None), EduClassMajor.org_id == EduClass.org_id,
               EduMajor.org_id == EduClass.org_id)
        .order_by(EduClassMajor.is_primary.desc(), EduMajor.major_no, EduMajor.id))
    names = {}
    for class_id, name in (await session.exec(statement)).all():
        names.setdefault(class_id, []).append(name)
    return {class_id: "、".join(values) for class_id, values in names.items()}


async def require_class_major(session, class_id, major_id, org_id):
    if not class_id or not major_id:
        return
    found = (await session.exec(select(EduClassMajor.id).where(
        EduClassMajor.class_id == UUID(str(class_id)), EduClassMajor.major_id == UUID(str(major_id)),
        EduClassMajor.org_id == org_id,
    ).with_for_update(read=True, key_share=True))).first()
    if found is None:
        raise AppException("所选专业尚未绑定到该班级，请先在班级专业中维护", status_code=409)


async def require_unused_class_major(session, spec, item_id, user, action):
    row = (await session.exec(spec.repository._scoped_detail_statement(
        str(item_id), user, action=action, for_update=True))).one_or_none()
    if row is None:
        raise AppException("班级专业不存在或无权维护", status_code=404)
    sizes = await class_major_sizes(session, {row.class_id})
    count = sizes.get((row.class_id, row.major_id), 0)
    if count:
        names = (await session.exec(select(EduClass.class_name, EduMajor.major_name)
            .select_from(EduClassMajor)
            .join(EduClass, EduClass.id == EduClassMajor.class_id)
            .join(EduMajor, EduMajor.id == EduClassMajor.major_id)
            .where(EduClassMajor.id == row.id, EduClass.org_id == row.org_id,
                   EduMajor.org_id == row.org_id, EduClass.deleted_at.is_(None),
                   EduMajor.deleted_at.is_(None)))).first()
        target = f"“{names[0]}”的“{names[1]}”专业" if names else "该班级的此专业"
        operation = "移除该专业" if action == "delete" else "更换班级或专业"
        raise AppException(
            f"{target}仍有 {count} 名在籍学生，暂时不能{operation}，否则这些学生的专业将与班级设置不一致。"
            "请到“班内学生专业”中筛选该班级和专业，将相关学生调整到其他专业后再操作。",
            status_code=409)



async def current_student_major(session, student_id):
    today = date.today()
    row = (await session.exec(select(EduRegistration).where(
        EduRegistration.student_id == student_id, EduRegistration.deleted_at.is_(None),
        EduRegistration.valid_from <= today,
        (EduRegistration.valid_to.is_(None) | (EduRegistration.valid_to > today)),
    ).order_by(EduRegistration.valid_from.desc(), EduRegistration.created_at.desc(), EduRegistration.id.desc()).limit(1))).first()
    return row.major_id if row else None


async def update_student_major(session, student_id, class_id, major_id, user, permission):
    """仅修改当前有效学籍的专业；不经过可编辑整份学生档案的入口。"""
    from app.auth.scope_filters import scoped_conditions
    from app.framework.db.models import utc_now
    from .repository import ENTITY_SPECS, repository, open_condition

    student = (await session.exec(select(EduStudent).where(
        EduStudent.id == student_id, *scoped_conditions(EduStudent, user, permission)
    ).with_for_update())).one_or_none()
    if student is None:
        raise AppException("学生不存在或无权维护", status_code=403)
    if student.status_code != "enrolled" or not student.is_active:
        raise AppException("仅能维护当前在籍且启用的学生专业", status_code=409)
    member = (await session.exec(select(EduClassMember).where(
        EduClassMember.student_id == student_id, EduClassMember.org_id == student.org_id,
        open_condition(EduClassMember),
    ).order_by(EduClassMember.valid_from.desc(), EduClassMember.id.desc()).with_for_update())).first()
    if member is None:
        raise AppException("该学生暂无当前班级，请先维护班级成员", status_code=409)
    if class_id is not None and class_id != member.class_id:
        raise AppException("班级与学生当前班级不一致，此入口不能转班", status_code=409)
    class_id = member.class_id
    missing = await repository.validate_references(session, ENTITY_SPECS["studentMajor"],
        {"class_id": class_id, "major_id": major_id}, student.org_id)
    if missing:
        raise AppException("班级或专业不存在或不属于当前学校", status_code=409)
    await require_class_major(session, class_id, major_id, student.org_id)
    today = date.today()
    registration = (await session.exec(select(EduRegistration).where(
        EduRegistration.student_id == student_id, EduRegistration.org_id == student.org_id,
        EduRegistration.deleted_at.is_(None), open_condition(EduRegistration),
    ).order_by(EduRegistration.valid_from.desc(), EduRegistration.created_at.desc(), EduRegistration.id.desc())
      .with_for_update())).first()
    if registration is None:
        registration = EduRegistration(org_id=student.org_id, student_id=student_id,
            cohort=student.admission_date.year if student.admission_date else today.year,
            status_code="enrolled", valid_from=today, created_by=user.user_id, updated_by=user.user_id)
    registration.major_id = major_id
    registration.updated_by = user.user_id
    registration.updated_at = utc_now()
    session.add(registration)
    await session.flush()
    return {"id": str(student_id), "class_id": str(class_id), "major_id": str(major_id) if major_id else None}


async def export_rows(session, spec, params, user, limit=10000):
    _, statement = spec.repository._filtered_list_statements(params, user, action="export")
    statement = statement.order_by(*spec.repository.order_columns, spec.table.updated_at.desc(), spec.table.id)
    rows = (await session.exec(statement.limit(limit + 1))).all()
    if len(rows) > limit:
        raise AppException(f"单次最多导出 {limit} 条，请缩小筛选范围后重试", status_code=409)
    serialized = [spec.repository._serialize_list_entity(row) for row in rows]
    return await spec.repository.enrich(session, serialized)
