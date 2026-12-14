"""主数据历史引用契约：仅在父对象已鉴权后，检查当前租户的引用存在性。

跨模块只读契约：从当前部署注册模型的显式外键取引用列，只读布尔存在性；
包含软删除、已结束和其它组织的历史，绝不返回子记录内容。不能完成检查时拒绝删除。
不扫描自由文本/任意JSON，也不以名称相似猜测关系。
"""
from sqlalchemy import literal, or_, select, union_all
from sqlalchemy.exc import ProgrammingError, OperationalError
from sqlmodel import SQLModel
from uuid import UUID

from app.auth.scope_filters import scoped_conditions
from app.core.exceptions import AppException

MASTER_DATA = {
    'academicYear': '学年', 'term': '学期', 'major': '专业', 'teacher': '教师',
    'course': '课程', 'room': '场地', 'timeSlot': '作息节次', 'class': '班级',
    'classMajor': '班级专业', 'courseOffering': '开课计划', 'student': '学生',
    'guardian': '监护人',
}


def reference_columns(target_table):
    """已部署模型声明的全部入向引用；复合外键按实际指向主键的列检查。"""
    return tuple((table, tuple(column for column in table.c if any(
        fk.target_fullname == f'{target_table.name}.id' for fk in column.foreign_keys
    ))) for table in sorted(SQLModel.metadata.tables.values(), key=lambda t: t.key)
        if table.schema is None and any(
            fk.target_fullname == f'{target_table.name}.id' for fk in table.foreign_keys))


async def require_deletable(session, spec, item_id, user):
    # Match relationship mutations' lock order before acquiring class/student row locks.
    if spec.key in {'class', 'student'}:
        from .relationship_governance_repository import lock_relationships
        await lock_relationships(session)
    row = (await session.exec(spec.repository._scoped_detail_statement(
        str(item_id), user, action='delete', for_update=True))).one_or_none()
    if row is None:
        raise AppException('记录不存在或无权删除', status_code=404)
    references = reference_columns(spec.repository.table_model.__table__)
    if spec.key == 'courseOffering':
        from .models import EduOfferingTeacher
        # 任课关系是开课计划自身的子记录，不是外部业务；其历史引用仍须检查。
        references = [(table, columns) for table, columns in references
                      if table.name != EduOfferingTeacher.__tablename__]
    if spec.key == 'room':
        from .models import EduResLab
        # 自动生成的一对一扩展属于场地自身，不能当成外部业务引用。
        # 它的所有其它入向引用仍要保留检查，删除由场地服务同事务软删除扩展。
        references = [(table, columns) for table, columns in references if table.name != EduResLab.__tablename__]
    branches = [select(literal(True)).where(or_(*(column == row.id for column in columns)))
                for table, columns in references]
    if spec.key == 'courseOffering':
        appointment_ids = select(EduOfferingTeacher.id).where(EduOfferingTeacher.offering_id == row.id)
        branches.append(select(literal(True)).where(EduOfferingTeacher.offering_id == row.id,
            EduOfferingTeacher.org_id.is_distinct_from(row.org_id)))
        branches.extend(select(literal(True)).select_from(table).where(
            or_(*(column.in_(appointment_ids) for column in columns)))
            for table, columns in reference_columns(EduOfferingTeacher.__table__))
    if spec.key == 'room':
        archive_ids = select(EduResLab.id).where(EduResLab.room_id == row.id)
        branches.append(select(literal(True)).where(
            EduResLab.room_id == row.id, EduResLab.org_id.is_distinct_from(row.org_id)))
        branches.extend(select(literal(True)).select_from(table).where(
            or_(*(column.in_(archive_ids) for column in columns)))
            for table, columns in reference_columns(EduResLab.__table__))
    if spec.key == 'student' and hasattr(row, 'party_id'):
        # Guardianship belongs to the natural person, so there is no student_id FK.
        from .models import EduStudentGuardian
        branches.append(select(literal(True)).where(EduStudentGuardian.student_party_id == row.party_id))
    if spec.key == 'classMajor' and hasattr(row, 'class_id'):
        # Enrollment stores the major and class membership separately, not class_major_id.
        from .models import EduRegistration, EduClassMember
        branches.append(select(literal(True)).select_from(EduRegistration).join(
            EduClassMember, EduClassMember.student_id == EduRegistration.student_id,
        ).where(EduRegistration.major_id == row.major_id, EduClassMember.class_id == row.class_id))
    if not branches:
        return row
    statement = union_all(*branches).limit(1)
    try:
        if spec.key == 'courseOffering':
            await session.exec(select(EduOfferingTeacher.id).where(EduOfferingTeacher.offering_id == row.id)
                               .order_by(EduOfferingTeacher.id).with_for_update())
        if spec.key == 'room':
            # 先锁自有档案再检查其引用，避免检查后新增对档案的外键引用。
            await session.exec(select(EduResLab.id).where(EduResLab.room_id == row.id)
                               .order_by(EduResLab.id).with_for_update())
        exists = (await session.exec(statement)).first() is not None
    except (ProgrammingError, OperationalError) as exc:
        # Missing target structures cannot be interpreted as 'unused'. Do not expose SQL.
        await session.rollback()
        raise AppException('暂时无法完整核对关联资料，未执行删除。请管理员检查数据库结构后重试', status_code=409) from exc
    if exists:
        raise AppException(
            f'该{MASTER_DATA[spec.key]}已有业务或历史资料引用，不能删除。'
            '关联资料停用、结束或软删除后，历史引用仍会保留，请保留此记录', status_code=409)
    return row


async def remove_unused_offering_teachers(session, offering_id, org_id):
    """仅供已完成父计划删除鉴权及全量历史引用检查的同事务派生动作。"""
    from .models import EduOfferingTeacher
    rows = (await session.exec(select(EduOfferingTeacher).where(
        EduOfferingTeacher.offering_id == UUID(str(offering_id)),
        EduOfferingTeacher.org_id == UUID(str(org_id))).with_for_update())).scalars().all()
    for row in rows:
        await session.delete(row)
    await session.flush()


async def history_target(session, spec, item_id, user, permission):
    table = spec.repository.table_model
    return (await session.exec(select(table).where(
        table.id == item_id, *scoped_conditions(table, user, permission, include_deleted=True),
    ))).one_or_none()


async def audit_snapshot(session, spec, item_id):
    """仅用于当前事务已鉴权且已写入的目标，不对外提供任意ID读取。"""
    row = await session.get(spec.repository.table_model, UUID(str(item_id)))
    return (await spec.repository.enrich(session, [row.model_dump(mode='json')]))[0]


async def singleton_audit_snapshots(session, spec, payload, item_id):
    """主专业切换同时改变原主专业；先锁定并保留这些隐式修改的前值。"""
    if spec.key != 'classMajor' or payload.get('is_primary') is not True:
        return []
    from .models import EduClassMajor
    statement = select(EduClassMajor).where(
        EduClassMajor.class_id == payload['class_id'], EduClassMajor.is_primary.is_(True))
    if item_id:
        statement = statement.where(EduClassMajor.id != item_id)
    rows = (await session.exec(statement.order_by(EduClassMajor.id).with_for_update())).scalars().all()
    return await spec.repository.enrich(session, [row.model_dump(mode='json') for row in rows])


async def display_references(session, spec, changes, user, permission):
    """保存当时可见的关联名称；仅限变更字段的两个ID及当前范围，不暴露隐藏资料。"""
    from .models import EduTeacher, EduClass
    from app.modules.organization.models import SysOrg
    refs = {**spec.references, 'org_id': SysOrg, 'head_teacher_id': EduTeacher,
            'lead_teacher_id': EduTeacher, 'assistant_teacher_id': EduTeacher,
            'class_id': EduClass}
    for change in changes:
        table = refs.get(change['field'])
        if table is None:
            continue
        label = next((getattr(table, name) for name in ('org_name', 'department_name', 'academic_year_no',
            'term_name', 'major_name', 'course_name', 'class_name', 'room_name', 'slot_name',
            'display_name', 'teacher_no', 'student_no', 'offering_no') if hasattr(table, name)), None)
        ids = set()
        for edge in ('before', 'after'):
            if change[edge]:
                ids.add(UUID(str(change[edge])))
        if not ids or label is None:
            continue
        rows = (await session.exec(select(table.id, label).where(
            table.id.in_(ids), *scoped_conditions(table, user, permission, include_deleted=True),
        ))).all()
        names = {str(row[0]): row[1] for row in rows}
        for edge in ('before', 'after'):
            if change[edge]:
                change[f'{edge}_display'] = names.get(str(change[edge]), '关联资料（当前不可查看）')
    # Resolve dictionary labels once, then freeze them in the event. Later renaming
    # a dictionary item must not rewrite the old change's displayed meaning.
    import re
    from app.modules.dictionary.service import labels_for_values
    coded = {}
    for change in changes:
        column = spec.repository.table_model.__table__.c.get(change['field'])
        match = re.search(r'字典\s+([a-z_][a-z0-9_]*)', column.comment or '') if column is not None else None
        if match:
            coded[change['field']] = match.group(1)
    pairs = {(coded[c['field']], str(c[edge])) for c in changes if c['field'] in coded
             for edge in ('before', 'after') if c[edge] is not None}
    labels = await labels_for_values(session, pairs)
    for change in changes:
        if change['field'] in coded:
            for edge in ('before', 'after'):
                label = labels.get((coded[change['field']], str(change[edge])))
                if label is not None:
                    change[f'{edge}_display'] = label
