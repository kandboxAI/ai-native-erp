"""整批撤销开课导入：保留来源与审计，不绕过正式排课及后续变更。"""
import hashlib
import json
from datetime import datetime, timezone
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from . import offering_matrix_repository as repo
from .offering_matrix_service import organization
from .service import service as education
from .repository import ENTITY_SPECS


def logical(state):
    if state is None:return None
    # 撤销后一并更新审计时间，允许按相反顺序逐批撤销，不把新的审计时点当成业务变更。
    ignore={'updated_at','updated_by'}
    clean=lambda row:{k:v for k,v in row.items() if k not in ignore}
    return dict(version=state['version'],offering=clean(state['offering']),appointments=[clean(r) for r in state['appointments']])


def signature(value):return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()


def unchanged_legacy_create(item,state):
    if item.action_key!='create' or state is None:return False
    offering=state['offering']
    if offering.get('deleted_at') or str(offering['class_id'])!=str(item.class_id) or str(offering['course_id'])!=str(item.course_id) or offering['weekly_periods']!=item.weekly_periods:return False
    # 旧版没有完整快照，只允许撤销确实由该批次创建、之后未经编辑的计划。
    def epoch(value):
        stamp=datetime.fromisoformat(str(value));return stamp.replace(tzinfo=timezone.utc).timestamp() if stamp.tzinfo is None else stamp.timestamp()
    limit=epoch(item.created_at)
    if epoch(offering['created_at'])>limit or epoch(offering['updated_at'])>limit:return False
    if any(epoch(r['created_at'])>limit or epoch(r['updated_at'])>limit for r in state['appointments']):return False
    return True


async def prepare(session,user,org,batch_id):
    # 先定位学校内批次，再与导入/排课共用学期锁，固定父子顺序。
    batches=await repo.rows(session,repo.Batch,org,id=batch_id)
    if not batches:raise AppException('导入记录不存在或无权查看',404)
    first=batches[0]
    if not await repo.lock(session,org,first.term_id):raise AppException('学期不存在或无权维护',404)
    batch=await repo.reversal_batch(session,org,batch_id)
    items=await repo.rows(session,repo.Item,org,import_id=batch.id)
    changed=[i for i in items if i.row_kind_key=='course' and i.offering_id and i.action_key in {'create','update','stop'}]
    states={i.offering_id:await repo.offering_state(session,org,i.offering_id,lock_rows=True) for i in sorted(changed,key=lambda r:r.offering_id.int)}
    later=await repo.later_imports(session,org,batch,set(states))
    classes={r.id:r.class_name for r in await repo.rows(session,repo.EduClass,org)}
    courses={r.id:r.course_name for r in await repo.rows(session,repo.EduCourse,org)}
    reasons=[];details=[]
    if batch.reverted_at:reasons.append('该批次已经撤销，无需重复操作')
    for item in changed:
        permission='delete' if item.action_key=='create' else 'update'
        education.require(user,ENTITY_SPECS['courseOffering'],permission)
        # 动作范围不得小于本次明确的学校；related/self 不适用于整校矩阵。
        organization(user,org,f'education:{permission}')
        state=states[item.offering_id];label=f"{classes.get(item.class_id,item.source_class_name_snapshot)} · {courses.get(item.course_id,item.source_course_path_snapshot)}"
        if state is None or state['offering'].get('deleted_at'):
            reasons.append(label+'：计划已被删除或不存在');continue
        if item.offering_id in later:reasons.append(label+'：后续还有导入记录，请先撤销后续批次')
        if await repo.external_offering_reference(session,org,item.offering_id):reasons.append(label+'：已用于课表或其他业务，不能撤销')
        if item.after_snapshot is not None:
            if logical(state)!=logical(item.after_snapshot):reasons.append(label+'：导入后又被修改，请先核对后续调整')
        elif not unchanged_legacy_create(item,state):
            reasons.append(label+'：旧记录缺少完整撤销快照，无法安全还原，请手动核对调整')
        if item.action_key in {'update','stop'} and item.before_snapshot is None:reasons.append(label+'：缺少变更前快照，不能猜测恢复原计划')
        details.append(dict(offering_id=item.offering_id,class_name=classes.get(item.class_id,''),course_name=courses.get(item.course_id,''),
            action='移除本次新增' if item.action_key=='create' else '恢复导入前安排',weekly_periods=state['offering']['weekly_periods'],
            restored_periods=item.before_snapshot['offering']['weekly_periods'] if item.before_snapshot else None))
    result=dict(import_id=batch.id,file_name=batch.file_name_snapshot,can_reverse=not reasons,blocked_reasons=list(dict.fromkeys(reasons)),details=details,
        summary=dict(removed=sum(i.action_key=='create' for i in changed),restored=sum(i.action_key!='create' for i in changed),unchanged=sum(i.action_key=='unchanged' for i in items)))
    result['revision']=signature(dict(batch=str(batch.id),reverted_at=batch.reverted_at,states={str(k):v for k,v in states.items()},reasons=result['blocked_reasons']))
    return batch,changed,result


async def review(user,batch_id,org_id=None):
    org=organization(user,org_id)
    async with get_session_context() as session:
        _,_,result=await prepare(session,user,org,batch_id)
        return result


async def reverse(user,batch_id,body):
    org=organization(user,body.org_id)
    async with get_session_context() as session:
        batch,items,preview=await prepare(session,user,org,batch_id)
        if preview['blocked_reasons']:raise AppException(preview['blocked_reasons'][0],409)
        if body.expected_revision!=preview['revision']:raise AppException('预览后开课资料已发生变化，请重新核对撤销内容',409)
        from .master_data_repository import audit_snapshot
        from .master_data_audit import stage_change
        spec=ENTITY_SPECS['courseOffering']
        for item in items:
            before=await audit_snapshot(session,spec,item.offering_id)
            await repo.reverse_offering(session,org,item.offering_id,None if item.action_key=='create' else item.before_snapshot,user.user_id)
            await stage_change(session,spec,user,before,await audit_snapshot(session,spec,item.offering_id),'delete' if item.action_key=='create' else 'update')
        batch.reverted_at=utc_now();batch.reverted_by=user.user_id;batch.updated_at=utc_now();batch.updated_by=user.user_id
        await repo.add(session,batch);await session.commit()
        return preview['summary']
