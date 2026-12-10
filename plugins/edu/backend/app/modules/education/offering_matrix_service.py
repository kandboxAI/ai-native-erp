"""学校开课表匹配、差异核对与原子保存，不在编排层执行SQL。"""
import hashlib
import json
from collections import defaultdict
from .self_study_rule import is_self_study
from datetime import timedelta
from uuid import UUID
from app.auth.scope_filters import resolve_write_org_id,resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.models import utc_now
from app.framework.db.ids import uuid7
from app.framework.db.session import get_session_context
from . import offering_matrix_repository as repo
from . import offering_matrix_excel as excel
from .offering_matrix_schemas import MatrixBody
from .service import service as education
from .repository import ENTITY_SPECS
from .models import EduTeacherCourse,EduTeacherScheduleProfile

IMPORT='education:import'


def organization(user,org_id=None,permission=IMPORT):
    if permission not in user.permissions:raise AppException('没有开课安排维护权限',403)
    if resolve_effective_data_scope(user,permission) not in {'all','organization'}:raise AppException('开课安排需要本单位教务维护范围',403)
    return resolve_write_org_id(user,org_id or user.org_id,permission)


def stamp(user):return dict(created_by=user.user_id,updated_by=user.user_id)


def active(rows):return {r.id:r for r in rows if not hasattr(r,'is_active') or r.is_active}


def require_context(ctx):
    if ctx is None:raise AppException('请选择当前学校的有效学期',422)
    if not ctx['term'].is_active:raise AppException('该学期已停用',409)
    return ctx


def leads(ctx):
    terms={t.id:t for t in ctx['terms']};offerings={o.id:o for o in ctx['offerings']};matches=defaultdict(set)
    for a in ctx['appointments']:
        offering=offerings.get(a.offering_id)
        if not offering or a.teacher_role_code!='lead':continue
        term=terms.get(offering.term_id)
        if not term:continue
        at=min(max(local_now().date(),term.start_date),term.end_date)
        if a.valid_from<=at and (a.valid_to is None or a.valid_to>at):matches[a.offering_id].add(a.teacher_id)
    return {oid:next(iter(values)) for oid,values in matches.items() if len(values)==1}


def fingerprint(ctx,body):
    data={k:[v.model_dump(mode='json') for v in sorted(ctx[k],key=lambda r:str(r.id))] for k in ('terms','classes','groups','courses','teachers','rooms','course_rooms','offerings','appointments','capabilities','profiles')}
    data['import_revision']=ctx.get('import_revision','');data['effective_date']=str(local_now().date())
    data['academic_start_year']=ctx.get('academic_start_year')
    data['published']=ctx['published'];data['scheduled']=sorted(str(i) for i in ctx['scheduled'])
    data['class_sizes']={str(k):v for k,v in ctx.get('class_sizes',{}).items()};data['group_sizes']={str(k):v for k,v in ctx.get('group_sizes',{}).items()}
    data['body']=body.model_dump(mode='json',exclude={'expected_revision'})
    return hashlib.sha256(json.dumps(data,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()


def choices(ctx):
    current=leads(ctx)
    academic_start_year=ctx.get('academic_start_year')
    return dict(terms=[dict(id=t.id,name=t.term_name,is_current=t.is_current) for t in sorted(ctx['terms'],key=lambda t:t.start_date,reverse=True) if t.is_active],
        classes=[dict(id=c.id,name=c.class_name,no=c.class_no,grade_level=academic_start_year-c.cohort+1 if c.cohort and academic_start_year is not None else None) for c in active(ctx['classes']).values()],
        courses=[dict(id=c.id,name=c.course_name,no=c.course_no,major_id=c.major_id,course_type=c.course_type_code,room_type=c.required_room_type_code) for c in active(ctx['courses']).values() if not is_self_study(c)],
        groups=[dict(id=g.id,class_id=g.class_id,major_id=g.major_id,name=next((m.major_name for m in ctx['majors'] if m.id==g.major_id),'专业方向')) for g in ctx['groups']],
        teachers=[dict(id=t.id,name=ctx['teacher_names'].get(t.id,t.teacher_no),no=t.teacher_no) for t in active(ctx['teachers']).values()],
        capabilities=[dict(teacher_id=c.teacher_id,course_id=c.course_id,capability_code=c.capability_code,is_preferred=c.is_preferred) for c in ctx['capabilities']],
        existing_offerings=[dict(id=o.id,class_id=o.class_id,course_id=o.course_id,class_major_id=o.class_major_id,weekly_periods=o.weekly_periods or 0,teacher_id=current.get(o.id)) for o in ctx['offerings'] if o.term_id==ctx['term'].id and o.status_code!='disabled'],
        profiles=[dict(teacher_id=p.teacher_id,max_weekly_periods=p.max_weekly_periods,is_active=p.is_active,can_teach_offline=p.can_teach_offline) for p in ctx['profiles']],
        rooms=[dict(id=r.id,name=r.room_name,type=r.room_type_code,capacity=r.capacity) for r in active(ctx['rooms']).values()])


async def options(user,org_id=None,term_id=None):
    org=organization(user,org_id)
    async with get_session_context() as session:
        terms=await repo.rows(session,repo.EduTerm,org)
        target=term_id or next((t.id for t in terms if t.is_current),None) or next((t.id for t in sorted(terms,key=lambda t:t.start_date,reverse=True) if t.is_active),None)
        if not target:return dict(org_id=org,terms=[],classes=[],courses=[],groups=[],teachers=[],capabilities=[],profiles=[],rooms=[])
        ctx=require_context(await repo.context(session,org,target))
        return dict(org_id=org,term_id=target,**choices(ctx))


def match_source(rows,value,name_field,no_field,label):
    matches=[r.id for r in rows if excel.key(getattr(r,name_field))==excel.key(value) or excel.key(getattr(r,no_field))==excel.key(value)]
    if len(matches)==1:return matches[0],None
    if matches:return None,f'{label}“{value}”对应多条记录，请使用唯一编号，或先整理系统中的重名记录'
    return None,f'未找到启用的{label}“{value}”，请核对Excel中的名称或编号是否与系统一致'


def scope_for(ctx,class_id,course,path):
    groups=[g for g in ctx['groups'] if g.class_id==class_id]
    if course.course_type_code in {'public','activity','self_study'} or len(groups)<=1:return 'whole_class',None
    matches=[g for g in groups if g.major_id==course.major_id]
    if not matches:
        names={m.id:excel.key(m.major_name) for m in ctx['majors']}
        matches=[g for g in groups if names.get(g.major_id) and names[g.major_id] in excel.key(path)]
    return ('major_group',matches[0].id) if len(matches)==1 else (None,None)


def suggest_teacher(ctx,cid,course_id,group_id,current):
    enabled=active(ctx['teachers']);caps={c.teacher_id for c in ctx['capabilities'] if c.course_id==course_id and c.teacher_id in enabled}
    same=[o for o in ctx['offerings'] if o.term_id==ctx['term'].id and o.class_id==cid and o.course_id==course_id and o.class_major_id==group_id]
    if len(same)==1 and current.get(same[0].id) in enabled:return current[same[0].id]
    starts={t.id:t.start_date for t in ctx['terms']}
    older=sorted((o for o in ctx['offerings'] if o.class_id==cid and o.course_id==course_id and o.class_major_id==group_id and o.status_code!='disabled' and starts.get(o.term_id,ctx['term'].start_date)<ctx['term'].start_date),key=lambda o:starts[o.term_id],reverse=True)
    if older and current.get(older[0].id) in caps:return current[older[0].id]
    return next(iter(caps)) if len(caps)==1 else None


async def read(user,content,filename,term_id,org_id=None,sheet_name=''):
    org=organization(user,org_id);data=excel.parse(content,filename,sheet_name)
    async with get_session_context() as session:
        ctx=require_context(await repo.context(session,org,term_id));classes=active(ctx['classes']);courses=active(ctx['courses']);current=leads(ctx)
        for error in data['errors']:error['sheet_name']=data['sheet_name']
        if not any(row['cells'] for row in data['classes']):
            data['errors'].append(dict(sheet_name=data['sheet_name'],row=0,column=0,message='表格尚未填写周课时，请在班级与课程交叉的单元格填写后重新上传'))
        for column in data['columns']:
            column['course_id'],error=match_source(courses.values(),column['name'],'course_name','course_no','课程')
            if error:data['errors'].append(dict(sheet_name=data['sheet_name'],row=column['row_no'],column=column['column_no'],message=error))
        column_courses={column['column_no']:column['course_id'] for column in data['columns']}
        for row in data['classes']:
            cid,error=match_source(classes.values(),row['source_class_name'],'class_name','class_no','班级')
            if error:data['errors'].append(dict(sheet_name=data['sheet_name'],row=row['row_no'],column=data['class_column_no'],message=error))
            row['class_id']=cid if cid in classes else None
            for cell in row['cells']:
                cell['course_id']=column_courses[cell['column_no']]
                cell['target_scope_code']=None;cell['class_major_id']=None;cell['teacher_id']=None
                if row['class_id'] and cell['course_id']:
                    cell['target_scope_code'],cell['class_major_id']=scope_for(ctx,cid,courses[cell['course_id']],cell['source_course_path'])
                    cell['teacher_id']=suggest_teacher(ctx,cid,cell['course_id'],cell['class_major_id'],current)
        return dict(**data,org_id=org,term_id=term_id,choices=choices(ctx))


def prepare(ctx,body,user):
    classes=active(ctx['classes']);courses=active(ctx['courses']);teachers=active(ctx['teachers']);groups={g.id:g for g in ctx['groups']};current=leads(ctx)
    existing=defaultdict(list)
    for o in ctx['offerings']:
        if o.term_id==body.term_id:existing[(o.class_id,o.course_id,o.class_major_id if o.target_scope_code=='major_group' else None)].append(o)
    operations=[];errors=[];seen=set();covered=set();missing_caps=set();profiles={p.teacher_id:p for p in ctx['profiles']};capabilities={(c.teacher_id,c.course_id) for c in ctx['capabilities']}
    for row in body.classes:
        if row.class_id not in classes:errors.append(dict(row=row.row_no,column=0,message=f'请匹配班级：{row.source_class_name}'));continue
        if row.class_id in covered:errors.append(dict(row=row.row_no,column=0,message='同一班级在表中出现多次，请合并为一行'));continue
        covered.add(row.class_id)
        for cell in row.cells:
            error=lambda m:errors.append(dict(row=row.row_no,column=cell.column_no,message=m))
            course=courses.get(cell.course_id)
            if course is None:error('请匹配具体课程：'+cell.source_course_path);continue
            if is_self_study(course):error('自习由班主任巡视规则自动安排，每班每周4节，请移除表中的自习课程');continue
            if not cell.target_scope_code:error('请选择整班或具体专业方向');continue
            group=groups.get(cell.class_major_id) if cell.class_major_id else None
            if cell.target_scope_code=='major_group' and (not group or group.class_id!=row.class_id):error('专业方向组不属于该班级');continue
            if cell.target_scope_code=='whole_class' and cell.class_major_id:error('整班授课不能同时选择专业方向组');continue
            identity=(row.class_id,course.id,cell.class_major_id)
            if identity in seen:error('同班同方向的同一课程重复出现，请核对列的课程匹配');continue
            seen.add(identity);matches=existing[identity]
            enabled_matches=[o for o in matches if o.status_code!='disabled']
            if enabled_matches:matches=enabled_matches
            if len(matches)>1:error('该班该课程已有多条开课计划，不能自动选择，请先整理重复安排');continue
            old=matches[0] if matches else None
            from .course_room_rules import default_public_room
            fixed_room_id=(old.fixed_room_id if old else None) or default_public_room(classes[row.class_id],course,old)
            teacher=teachers.get(cell.teacher_id) if cell.teacher_id else None
            if cell.teacher_id and teacher is None:error('教师已停用、已删除或不属于当前学校');continue
            expected=cell.expected_student_count if cell.expected_student_count is not None else row.expected_student_count
            if expected is None and old:expected=old.expected_student_count
            item=dict(row_no=row.row_no,column_no=cell.column_no,source_class_name=row.source_class_name,source_course_path=cell.source_course_path,
                class_id=row.class_id,class_name=classes[row.class_id].class_name,course_id=course.id,course_name=course.course_name,
                class_major_id=cell.class_major_id,target_scope_code=cell.target_scope_code,weekly_periods=cell.weekly_periods,expected_student_count=expected,
                teacher_id=cell.teacher_id,teacher_name=ctx['teacher_names'].get(cell.teacher_id,''),offering_id=old.id if old else None,
                previous_weekly_periods=old.weekly_periods if old else None,previous_teacher_id=current.get(old.id) if old else None,
                fixed_room_id=fixed_room_id,fixed_room_name=next((r.room_name for r in ctx['rooms'] if r.id==fixed_room_id),''),
                status_code='draft',warnings=[],action='stop' if cell.weekly_periods==0 and old and old.status_code!='disabled' else 'unchanged' if cell.weekly_periods==0 else 'update' if old else 'create')
            if old and (old.delivery_mode_code!='offline' or old.joint_group_no):
                error('已有安排为线上或合班授课，请使用原开课编辑入口调整');continue
            if cell.weekly_periods>0:
                if not teacher:item['warnings'].append('尚未安排教师，保存为草稿')
                elif (teacher.id,course.id) not in capabilities:
                    if body.sync_capabilities:
                        education.require(user,ENTITY_SPECS['teacherCourse'],'create');missing_caps.add((teacher.id,course.id))
                    else:item['warnings'].append('教师未登记该课程授课能力，保存为草稿')
                if teacher and ((teacher.id,course.id) in capabilities or body.sync_capabilities):
                    profile=profiles.get(teacher.id)
                    if profile and (not profile.is_active or not profile.can_teach_offline):item['warnings'].append('教师排课配置已停用或未开启线下授课，保存为草稿')
                    else:
                        item['status_code']='ready'
                        if not profile:item['warnings'].append('将补齐默认排课配置：每周40节、线下授课')
            operations.append(item)
    if body.update_mode_key=='replace_imported':
        included={i['offering_id'] for i in operations if i['offering_id']}
        for old in ctx['offerings']:
            if old.term_id!=body.term_id or old.class_id not in covered or old.id not in ctx['owned'] or old.id in included or old.status_code=='disabled':continue
            if old.delivery_mode_code!='offline' or old.joint_group_no:
                errors.append(dict(row=0,column=0,message='拟停开的原导入课程现已改为线上或合班授课，请使用原开课编辑入口调整'));continue
            course=courses.get(old.course_id)
            row=next(r for r in body.classes if r.class_id==old.class_id)
            operations.append(dict(row_no=row.row_no,column_no=0,source_class_name=row.source_class_name,source_course_path=course.course_name if course else '已停用课程',class_id=old.class_id,class_name=classes[old.class_id].class_name,
                course_id=old.course_id,course_name=course.course_name if course else '已停用课程',class_major_id=old.class_major_id,target_scope_code=old.target_scope_code,
                weekly_periods=0,expected_student_count=old.expected_student_count,teacher_id=current.get(old.id),teacher_name=ctx['teacher_names'].get(current.get(old.id),''),
                offering_id=old.id,previous_weekly_periods=old.weekly_periods,previous_teacher_id=current.get(old.id),status_code='disabled',warnings=['本表已移除，拟停开'],action='stop'))
    loads=defaultdict(int);changed_ids={i['offering_id'] for i in operations if i['offering_id']}
    for o in ctx['offerings']:
        if o.term_id==body.term_id and o.status_code!='disabled' and o.id not in changed_ids and current.get(o.id):loads[current[o.id]]+=o.weekly_periods or 0
    for i in operations:
        if i['weekly_periods'] and i['teacher_id']:loads[i['teacher_id']]+=i['weekly_periods']
    by_id={o.id:o for o in ctx['offerings']}
    for i in operations:
        old=by_id.get(i['offering_id']);tid=i['teacher_id'];profile=profiles.get(tid)
        if i['weekly_periods'] and tid and loads[tid]>(profile.max_weekly_periods if profile else 40):
            i['status_code']='draft';i['warnings'].append('教师本学期总周课时超出配置上限，保存为草稿')
        if ctx['published'] and old and old.weekly_periods==i['weekly_periods'] and current.get(old.id)==tid and old.expected_student_count==i['expected_student_count'] and old.fixed_room_id==i.get('fixed_room_id'):i['status_code']=old.status_code
        if i['weekly_periods']>0:
            from types import SimpleNamespace
            from .course_room_rules import room_matches
            pool={}
            for link in ctx['course_rooms']:pool.setdefault(link.course_id,set()).add(link.room_id)
            course=courses.get(i['course_id'])
            actual=ctx.get('group_sizes',{}).get(i['class_major_id'],0) if i['target_scope_code']=='major_group' else ctx.get('class_sizes',{}).get(i['class_id'],0)
            size=actual or i['expected_student_count'] or 0
            offering=SimpleNamespace(course_id=i['course_id'],is_lab_required=old.is_lab_required if old else None)
            room_context=SimpleNamespace(course_room_ids=pool)
            available=[r for r in ctx['rooms'] if r.is_active and (r.capacity is None or r.capacity>=size) and (not i.get('fixed_room_id') or r.id==i['fixed_room_id']) and room_matches(room_context,offering,course,r)]
            if not available:
                if not ctx['published']:i['status_code']='draft'
                i['warnings'].append('尚无符合课程类型、适用名单或人数的场地'+('，请在原课表流程中调整' if ctx['published'] else '，保存为草稿'))
        if i['action']=='update' and old and old.weekly_periods==i['weekly_periods'] and current.get(old.id)==tid and old.status_code==i['status_code'] and old.expected_student_count==i['expected_student_count'] and old.fixed_room_id==i.get('fixed_room_id'):i['action']='unchanged'
        if i['action']!='unchanged':
            education.require(user,ENTITY_SPECS['courseOffering'],'create' if i['action']=='create' else 'update')
            if ctx['published']:errors.append(dict(row=i['row_no'],column=i['column_no'],message='该学期已有已发布或冻结课表，不能通过导入直接改变开课安排；请选择未发布学期'))
            elif old and old.id in ctx['scheduled']:errors.append(dict(row=i['row_no'],column=i['column_no'],message='该课程已用于排课，请先调整对应课表后再修改或停开'))
    return dict(operations=operations,errors=errors,missing_capabilities=missing_caps,teacher_loads=[dict(teacher_id=t,teacher_name=ctx['teacher_names'].get(t,''),weekly_periods=n,max_weekly_periods=profiles[t].max_weekly_periods if t in profiles else 40) for t,n in sorted(loads.items(),key=lambda pair:ctx['teacher_names'].get(pair[0],''))],
        summary={k:sum(i['action']==k for i in operations) for k in ('create','update','stop','unchanged')},draft_count=sum(i['weekly_periods']>0 and i['status_code']=='draft' for i in operations),revision=fingerprint(ctx,body))


async def review(user,body):
    org=organization(user,body.org_id)
    async with get_session_context() as session:
        ctx=require_context(await repo.context(session,org,body.term_id));result=prepare(ctx,body,user)
        return {**result,'missing_capabilities':len(result['missing_capabilities'])}


async def commit(user,body):
    org=organization(user,body.org_id)
    async with get_session_context() as session:
        if not await repo.lock(session,org,body.term_id):raise AppException('学期不存在或无权维护',404)
        ctx=require_context(await repo.context(session,org,body.term_id));prepared=prepare(ctx,body,user)
        if prepared['errors']:raise AppException(prepared['errors'][0]['message'],422)
        if not body.expected_revision or body.expected_revision!=prepared['revision']:raise AppException('安排或基础资料已改变，请重新核对差异后提交',409)
        from .offering_matrix_models import EduOfferingMatrixImport as Batch,EduOfferingMatrixItem as Item
        batch=await repo.add(session,Batch(org_id=org,term_id=body.term_id,file_name_snapshot=body.file_name,sheet_name_snapshot=body.sheet_name,file_digest=body.file_digest or hashlib.sha256(body.model_dump_json().encode()).hexdigest(),update_mode_key=body.update_mode_key,**stamp(user)))
        for row in body.classes:
            await repo.add(session,Item(org_id=org,import_id=batch.id,row_kind_key='class',source_row_no=row.row_no,source_class_name_snapshot=row.source_class_name,class_id=row.class_id,action_key='scope',**stamp(user)))
        for tid,cid in prepared['missing_capabilities']:
            await education.save_in_session(session,dict(entity='teacherCourse',org_id=org,teacher_id=tid,course_id=cid,capability_code='qualified',is_preferred=False),user)
        profiles={p.teacher_id:p for p in ctx['profiles']}
        for i in prepared['operations']:
            before=await repo.offering_state(session,org,i['offering_id']) if i['offering_id'] else None
            if i['action'] in {'create','update'} and i['weekly_periods'] and i['teacher_id'] and i['teacher_id'] not in profiles:
                education.require(user,ENTITY_SPECS['teacherScheduleProfile'],'create')
                p=await repo.add(session,EduTeacherScheduleProfile(org_id=org,teacher_id=i['teacher_id'],can_teach_offline=True,can_teach_online=False,max_online_classes=1,max_weekly_periods=40,is_active=True,**stamp(user)))
                profiles[p.teacher_id]=p
            if i['action'] in {'create','update'}:
                data=dict(entity='courseOffering',org_id=org,weekly_periods=i['weekly_periods'],expected_student_count=i['expected_student_count'],status_code=i['status_code'],lead_teacher_id=i['teacher_id'],fixed_room_id=i['fixed_room_id'])
                if i['offering_id']:data['id']=i['offering_id']
                else:data.update(offering_no='KC-'+uuid7().hex[-16:],term_id=body.term_id,class_id=i['class_id'],course_id=i['course_id'],class_major_id=i['class_major_id'],target_scope_code=i['target_scope_code'],delivery_mode_code='offline',priority=50)
                result=await education.save_in_session(session,data,user);i['offering_id']=UUID(str(result['id']))
            elif i['action']=='stop':await education.save_in_session(session,dict(entity='courseOffering',id=i['offering_id'],status_code='disabled'),user)
            after=await repo.offering_state(session,org,i['offering_id']) if i['offering_id'] else None
            await repo.add(session,Item(org_id=org,import_id=batch.id,row_kind_key='course',source_row_no=i['row_no'],source_column_no=i['column_no'],source_class_name_snapshot=i['source_class_name'],source_course_path_snapshot=i['source_course_path'],class_id=i['class_id'],course_id=i['course_id'],class_major_id=i['class_major_id'],offering_id=i['offering_id'],action_key=i['action'],weekly_periods=i['weekly_periods'],previous_weekly_periods=i['previous_weekly_periods'],teacher_id=i['teacher_id'],previous_teacher_id=i['previous_teacher_id'],before_snapshot=before,after_snapshot=after,**stamp(user)))
        await session.commit()
        return dict(import_id=batch.id,created=prepared['summary']['create'],updated=prepared['summary']['update'],stopped=prepared['summary']['stop'],unchanged=prepared['summary']['unchanged'],draft_count=prepared['draft_count'])


async def history(user,org_id=None,term_id=None,page=1,page_size=20):
    org=organization(user,org_id)
    async with get_session_context() as session:return await repo.histories(session,org,term_id,page,page_size)


async def resolve(user,body):
    org=organization(user,body.org_id)
    async with get_session_context() as session:
        ctx=require_context(await repo.context(session,org,body.term_id));courses=active(ctx['courses']);classes=active(ctx['classes']);current=leads(ctx)
        for row in body.classes:
            if row.class_id not in classes:continue
            for cell in row.cells:
                course=courses.get(cell.course_id)
                if not course:continue
                if not cell.target_scope_code:cell.target_scope_code,cell.class_major_id=scope_for(ctx,row.class_id,course,cell.source_course_path)
                if not cell.teacher_id:cell.teacher_id=suggest_teacher(ctx,row.class_id,course.id,cell.class_major_id,current)
        return body.model_dump(mode='json')


async def existing(user,org_id,term_id):
    org=organization(user,org_id)
    async with get_session_context() as session:
        ctx=require_context(await repo.context(session,org,term_id));course_map={c.id:c for c in ctx['courses']};current=leads(ctx);classes=active(ctx['classes']);buckets=defaultdict(list)
        for offering in ctx['offerings']:
            if offering.term_id!=term_id or offering.status_code=='disabled' or offering.class_id not in classes:continue
            course=course_map.get(offering.course_id)
            if not course or offering.delivery_mode_code!='offline' or offering.joint_group_no:continue
            buckets[offering.class_id].append(dict(column_no=len(buckets[offering.class_id])+1,source_course_path=course.course_name,course_id=course.id,class_major_id=offering.class_major_id,
                target_scope_code=offering.target_scope_code,weekly_periods=offering.weekly_periods or 0,expected_student_count=offering.expected_student_count,teacher_id=current.get(offering.id)))
        return dict(org_id=org,term_id=term_id,file_name='本学期任课安排',sheet_name='任课安排',file_digest='',update_mode_key='merge',sync_capabilities=False,
            classes=[dict(row_no=i+1,source_class_name=classes[cid].class_name,class_id=cid,cells=cells) for i,(cid,cells) in enumerate(buckets.items())])


async def inherit_assignments(user,body):
    """只预填上一学期的任课分工；当前已安排的教师不覆盖，确认前不写库。"""
    org=organization(user,body.org_id)
    async with get_session_context() as session:
        ctx=require_context(await repo.context(session,org,body.term_id))
        previous=sorted((t for t in ctx['terms'] if t.start_date<ctx['term'].start_date),key=lambda t:t.start_date,reverse=True)
        if not previous:raise AppException('没有可沿用的上一学期',422)
        source=previous[0];current=leads(ctx);teachers=active(ctx['teachers']);profiles={p.teacher_id:p for p in ctx['profiles']}
        caps={(c.teacher_id,c.course_id) for c in ctx['capabilities']};matches=defaultdict(set)
        for offering in ctx['offerings']:
            if offering.term_id!=source.id or offering.status_code=='disabled' or offering.delivery_mode_code!='offline' or offering.joint_group_no:continue
            tid=current.get(offering.id)
            if not tid or tid not in teachers or (tid,offering.course_id) not in caps:continue
            profile=profiles.get(tid)
            if profile and (not profile.is_active or not profile.can_teach_offline):continue
            matches[(offering.class_id,offering.course_id,offering.class_major_id if offering.target_scope_code=='major_group' else None)].add(tid)
        applied=0;pending=0
        for row in body.classes:
            for cell in row.cells:
                if cell.teacher_id or cell.weekly_periods<=0:continue
                candidates=matches[(row.class_id,cell.course_id,cell.class_major_id if cell.target_scope_code=='major_group' else None)]
                if len(candidates)==1:cell.teacher_id=next(iter(candidates));applied+=1
                else:pending+=1
        body.expected_revision=''
        return dict(document=body.model_dump(mode='json'),source_term_name=source.term_name,applied_count=applied,pending_count=pending)


async def course_rooms(user,course_id):
    permission='education:update' if 'education:update' in user.permissions else IMPORT if IMPORT in user.permissions else 'education:list'
    if permission not in user.permissions:raise AppException('没有课程场地查看权限',403)
    async with get_session_context() as session:
        course=await repo.course_for_user(session,user,course_id,permission)
        if course is None:raise AppException('课程不存在或无权查看',404)
        organization(user,course.org_id,permission)
        rooms=await repo.rows(session,repo.EduRoom,course.org_id)
        links=await repo.room_links(session,course.org_id,course_id)
        return dict(course_id=course.id,course_name=course.course_name,required_room_type_code=course.required_room_type_code,room_ids=[l.room_id for l in links],rooms=[dict(id=r.id,name=r.room_name,type=r.room_type_code,capacity=r.capacity) for r in rooms if r.is_active])


async def save_course_rooms(user,course_id,body):
    education.require(user,ENTITY_SPECS['course'],'update')
    async with get_session_context() as session:
        course=await repo.course_for_user(session,user,course_id,'education:update')
        if course is None:raise AppException('课程不存在或无权维护',404)
        org=organization(user,course.org_id,'education:update')
        if len(set(body.room_ids))!=len(body.room_ids):raise AppException('适用场地不能重复选择',422)
        if body.required_room_type_code=='training_room' and not body.room_ids:raise AppException('请为实训课程选择适用的专业实训室，避免排入其他专业场地',422)
        rooms={r.id:r for r in await repo.rows(session,repo.EduRoom,org) if r.is_active}
        for rid in body.room_ids:
            if rid not in rooms:raise AppException('适用场地不存在、已停用或不属于当前学校',422)
            if body.required_room_type_code and rooms[rid].room_type_code!=body.required_room_type_code:raise AppException('所选场地不符合课程要求的类型',422)
        old=await repo.room_links(session,org,course_id,include_deleted=True)
        previous=[rooms[l.room_id].room_name for l in old if l.deleted_at is None and l.room_id in rooms]
        payload=dict(entity='course',id=course_id,required_room_type_code=body.required_room_type_code)
        if body.required_room_type_code in {'computer_lab','training_room'} and (course.default_consecutive_periods or 1)<2:payload['default_consecutive_periods']=2
        await education.save_in_session(session,payload,user)
        by_room={l.room_id:l for l in old}
        for link in old:
            if link.room_id not in body.room_ids and link.deleted_at is None:link.deleted_at=utc_now();link.deleted_by=user.user_id;link.updated_at=utc_now();link.updated_by=user.user_id;await repo.add(session,link)
        for rid in body.room_ids:
            link=by_room.get(rid)
            if link:
                if link.deleted_at:link.deleted_at=None;link.deleted_by=None;link.updated_by=user.user_id;link.updated_at=utc_now();await repo.add(session,link)
            else:
                await repo.add(session,repo.EduCourseRoom(org_id=org,course_id=course_id,room_id=rid,**stamp(user)))
        after=[rooms[rid].room_name for rid in body.room_ids]
        if sorted(previous)!=sorted(after):
            from app.modules.operation_log.service import append_entity_change
            append_entity_change(session,module_code='education',entity_key='course',target_id=course.id,org_id=org,user=user,action='update',target_label=course.course_name,target_owner_id=course.created_by,
                changes=[dict(field='allowed_rooms',label='适用场地',before='、'.join(sorted(previous)) or '按类型自动选择',after='、'.join(sorted(after)) or '按类型自动选择')])
        await session.commit()
        return dict(saved=True)


async def download_template(user,org_id,term_id):
    org=organization(user,org_id)
    async with get_session_context() as session:
        ctx=require_context(await repo.context(session,org,term_id))
        heads=await repo.template_head_teachers(session,org,ctx)
        return excel.template(list(active(ctx['classes']).values()),list(active(ctx['courses']).values()),{m.id:m.major_name for m in ctx['majors']},
            academic_start_year=ctx.get('academic_start_year'),class_sizes=ctx.get('class_sizes'),head_teachers=heads)
