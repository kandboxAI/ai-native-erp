"""开课矩阵持久化与已鉴权学校内的只读候选契约；只有此层执行SQL。"""
from collections import defaultdict
from sqlalchemy import or_,text
from sqlmodel import select
from .models import (EduAcademicYear,EduTerm,EduClass,EduMajor,EduClassMajor,EduCourse,EduTeacher,EduCourseOffering,
    EduOfferingTeacher,EduTeacherCourse,EduTeacherScheduleProfile,EduRoom,EduScheduleEntry,EduSchedulePlan)
from .offering_matrix_models import EduOfferingMatrixImport as Batch,EduOfferingMatrixItem as Item,EduCourseRoom
from .repository import persons_by_party

async def rows(session,model,org,**filters):
    q=select(model).where(model.org_id==org)
    if hasattr(model,'deleted_at'):q=q.where(model.deleted_at.is_(None))
    for key,value in filters.items():q=q.where(getattr(model,key)==value)
    return list((await session.exec(q)).all())

async def lock(session,org,term_id):
    if session.get_bind().dialect.name=='postgresql':
        await session.exec(text('SELECT pg_advisory_xact_lock(hashtextextended(:key,0))').bindparams(key=f'offering-matrix:{org}:{term_id}'))
    return (await session.exec(select(EduTerm).where(EduTerm.org_id==org,EduTerm.id==term_id,EduTerm.deleted_at.is_(None)).with_for_update())).first()

async def context(session,org,term_id):
    terms=await rows(session,EduTerm,org)
    target=next((t for t in terms if t.id==term_id),None)
    if target is None:return None
    teachers=await rows(session,EduTeacher,org)
    people=await persons_by_party(session,{t.party_id for t in teachers})
    models={'classes':EduClass,'majors':EduMajor,'groups':EduClassMajor,'courses':EduCourse,
        'offerings':EduCourseOffering,'appointments':EduOfferingTeacher,'capabilities':EduTeacherCourse,
        'profiles':EduTeacherScheduleProfile,'rooms':EduRoom,'course_rooms':EduCourseRoom}
    data={key:await rows(session,model,org) for key,model in models.items()}
    data.update(term=target,terms=terms,teachers=teachers,teacher_names={t.id:people[t.party_id].full_name if t.party_id in people else t.teacher_no for t in teachers})
    years=await rows(session,EduAcademicYear,org,id=target.academic_year_id)
    data['academic_start_year']=years[0].start_date.year if years else None
    history=(await session.exec(select(Item,Batch).join(Batch,Batch.id==Item.import_id).where(
        Item.org_id==org,Batch.org_id==org,Item.deleted_at.is_(None),Batch.deleted_at.is_(None))
        .order_by(Batch.created_at.desc(),Batch.id.desc(),Item.source_row_no,Item.source_column_no))).all()
    class_aliases=defaultdict(set);course_aliases=defaultdict(set);seen_class={};seen_course={};owned=set()
    for item,batch in history:
        if batch.reverted_at is not None:continue
        if batch.term_id==term_id and item.offering_id:owned.add(item.offering_id)
        if item.row_kind_key=='class':
            name=item.source_class_name_snapshot
            if name not in seen_class:seen_class[name]=batch.id
            if seen_class[name]==batch.id:class_aliases[name].add(item.class_id)
        if item.course_id:
            name=item.source_course_path_snapshot
            if name not in seen_course:seen_course[name]=batch.id
            if seen_course[name]==batch.id:course_aliases[name].add(item.course_id)
    data['import_revision']=str(history[0][1].id) if history else ''
    data.update(class_aliases={k:next(iter(v)) for k,v in class_aliases.items() if len(v)==1},
        course_aliases={k:next(iter(v)) for k,v in course_aliases.items() if len(v)==1},owned=owned)
    from .schedule_source_models import EduSchedulePlanRevision
    data['published']=bool((await session.exec(select(EduSchedulePlan.id).outerjoin(
        EduSchedulePlanRevision,EduSchedulePlanRevision.plan_id==EduSchedulePlan.id).where(
        EduSchedulePlan.org_id==org,EduSchedulePlan.term_id==term_id,EduSchedulePlan.deleted_at.is_(None),
        or_(EduSchedulePlan.status_code=='published',EduSchedulePlanRevision.id.is_not(None))).limit(1))).first())
    entries=(await session.exec(select(EduScheduleEntry.offering_id).join(EduSchedulePlan,EduSchedulePlan.id==EduScheduleEntry.plan_id).where(
        EduScheduleEntry.org_id==org,EduSchedulePlan.org_id==org,EduSchedulePlan.term_id==term_id,EduSchedulePlan.deleted_at.is_(None)))).all()
    from .models import EduClassMember
    from .repository import open_condition
    from .base_data_repository import class_major_sizes
    from app.framework.datetime_local import local_now
    from sqlalchemy import func
    at=min(max(local_now().date(),target.start_date),target.end_date)
    data['class_sizes']=dict((await session.exec(select(EduClassMember.class_id,func.count()).where(EduClassMember.org_id==org,open_condition(EduClassMember,at)).group_by(EduClassMember.class_id))).all())
    sizes=await class_major_sizes(session,{g.class_id for g in data['groups']},at)
    data['group_sizes']={g.id:sizes.get((g.class_id,g.major_id),0) for g in data['groups']}
    data['scheduled']=set(entries)
    return data

async def add(session,obj):
    session.add(obj);await session.flush();return obj

async def template_head_teachers(session,org,ctx):
    """当前学校、目标学期有效日期的班主任最小展示字段。"""
    from .models import EduClassHeadTeacher
    from app.framework.datetime_local import local_now
    at=min(max(local_now().date(),ctx['term'].start_date),ctx['term'].end_date)
    teachers={t.id for t in ctx['teachers'] if t.is_active}
    names=defaultdict(set)
    for row in await rows(session,EduClassHeadTeacher,org):
        if row.teacher_id in teachers and row.valid_from<=at and (row.valid_to is None or at<row.valid_to):
            name=ctx['teacher_names'].get(row.teacher_id)
            if name:names[row.class_id].add(name)
    return {class_id:'、'.join(sorted(values)) for class_id,values in names.items()}

async def room_links(session,org,course_id,include_deleted=False):
    q=select(EduCourseRoom).where(EduCourseRoom.org_id==org,EduCourseRoom.course_id==course_id)
    if not include_deleted:q=q.where(EduCourseRoom.deleted_at.is_(None))
    return list((await session.exec(q)).all())

async def histories(session,org,term_id,page,page_size):
    from sqlalchemy import func
    q=select(Batch).where(Batch.org_id==org,Batch.deleted_at.is_(None))
    if term_id:q=q.where(Batch.term_id==term_id)
    total=(await session.exec(select(func.count()).select_from(q.subquery()))).one()
    batches=(await session.exec(q.order_by(Batch.created_at.desc(),Batch.id.desc()).offset((page-1)*page_size).limit(page_size))).all()
    term_names={t.id:t.term_name for t in await rows(session,EduTerm,org)}
    result=[]
    for b in batches:
        items=await rows(session,Item,org,import_id=b.id)
        result.append(dict(id=b.id,term_id=b.term_id,term_name=term_names.get(b.term_id,'已归档学期'),file_name=b.file_name_snapshot,sheet_name=b.sheet_name_snapshot,
            created_at=b.created_at,mode=b.update_mode_key,created=sum(i.action_key=='create' for i in items),
            updated=sum(i.action_key=='update' for i in items),stopped=sum(i.action_key=='stop' for i in items),
            unchanged=sum(i.action_key=='unchanged' for i in items),reverted_at=b.reverted_at))
    return dict(rows=result,total=total)


async def course_for_user(session,user,course_id,permission):
    from app.auth.scope_filters import scoped_conditions
    return (await session.exec(select(EduCourse).where(EduCourse.id==course_id,EduCourse.deleted_at.is_(None),*scoped_conditions(EduCourse,user,permission)))).first()


async def offering_state(session,org,offering_id,*,lock_rows=False):
    """导入前后历史快照契约；只含开课和自身任课关系，不含人员档案。"""
    query=select(EduCourseOffering).where(EduCourseOffering.org_id==org,EduCourseOffering.id==offering_id)
    offering=(await session.exec(query.with_for_update() if lock_rows else query)).first()
    if offering is None:return None
    query=select(EduOfferingTeacher).where(EduOfferingTeacher.org_id==org,EduOfferingTeacher.offering_id==offering_id).order_by(EduOfferingTeacher.id)
    appointments=(await session.exec(query.with_for_update() if lock_rows else query)).all()
    return dict(version=1,offering=offering.model_dump(mode='json'),appointments=[r.model_dump(mode='json') for r in appointments])


async def reversal_batch(session,org,batch_id):
    return (await session.exec(select(Batch).where(Batch.id==batch_id,Batch.org_id==org,Batch.deleted_at.is_(None)).with_for_update())).first()


async def later_imports(session,org,batch,offering_ids):
    if not offering_ids:return set()
    return set((await session.exec(select(Item.offering_id).join(Batch,Batch.id==Item.import_id).where(
        Item.org_id==org,Batch.org_id==org,Item.offering_id.in_(offering_ids),Item.deleted_at.is_(None),
        Batch.deleted_at.is_(None),Batch.reverted_at.is_(None),
        or_(Batch.created_at>batch.created_at,(Batch.created_at==batch.created_at)&(Batch.id>batch.id))))).all())


async def external_offering_reference(session,org,offering_id):
    """已鉴权父对象的引用存在性契约，包含停用和历史记录，不返回其他模块数据。"""
    from .master_data_repository import reference_columns
    from sqlalchemy import literal,union_all
    excluded={Item.__tablename__,EduOfferingTeacher.__tablename__}
    checks=[select(literal(True)).where(or_(*(c==offering_id for c in columns)))
        for table,columns in reference_columns(EduCourseOffering.__table__) if table.name not in excluded]
    appointment_ids=select(EduOfferingTeacher.id).where(EduOfferingTeacher.org_id==org,EduOfferingTeacher.offering_id==offering_id)
    checks.extend(select(literal(True)).where(or_(*(c.in_(appointment_ids) for c in columns)))
        for table,columns in reference_columns(EduOfferingTeacher.__table__))
    return bool(checks and (await session.exec(union_all(*checks).limit(1))).first())


async def reverse_offering(session,org,offering_id,before,actor_id):
    from app.framework.db.models import utc_now
    offering=(await session.exec(select(EduCourseOffering).where(EduCourseOffering.id==offering_id,EduCourseOffering.org_id==org).with_for_update())).one()
    appointments=(await session.exec(select(EduOfferingTeacher).where(EduOfferingTeacher.offering_id==offering_id,EduOfferingTeacher.org_id==org))).all()
    for appointment in appointments:await session.delete(appointment)
    await session.flush()
    if before is None:
        offering.deleted_at=utc_now();offering.deleted_by=actor_id;offering.status_code='disabled'
    else:
        restored=EduCourseOffering.model_validate(before['offering'])
        private={'id','org_id','created_at','created_by','updated_at','updated_by'}
        for column in EduCourseOffering.__table__.columns:
            if column.name not in private:setattr(offering,column.name,getattr(restored,column.name))
        for value in before['appointments']:
            row=EduOfferingTeacher.model_validate(value);row.updated_at=utc_now();row.updated_by=actor_id;session.add(row)
    offering.updated_at=utc_now();offering.updated_by=actor_id;session.add(offering);await session.flush()
