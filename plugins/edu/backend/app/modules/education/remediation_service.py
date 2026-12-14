"""需求99：发布等级驱动名单，补考重修只追加，不覆盖原分数。"""
from collections import defaultdict
from contextlib import asynccontextmanager
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID
from .evaluation_support import has_permission
from app.auth.scope_filters import scoped_conditions, ensure_org_access
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from .grade_models import EduScoreSheet
from .grade_service import grade_service as grades, PERM_ENTRY, PERM_VIEW
from .grade_repository import grade_repository
from . import remediation_repository as repo
from .remediation_models import EduExamRemediationAttempt as Attempt
from sqlalchemy.exc import ProgrammingError, OperationalError, IntegrityError


@asynccontextmanager
async def session_context():
    async with get_session_context() as session:
        try:
            yield session
        except (ProgrammingError, OperationalError) as exc:
            await session.rollback()
            raise AppException('补考重修资料暂不可用，请管理员检查当前租户数据库是否已升级；本次未保存',status_code=409) from exc
        except IntegrityError as exc:
            await session.rollback()
            raise AppException('补考重修结果已发生变化，请刷新名单后重试；本次未保存',status_code=409) from exc

PASS_LEVELS={'excellent','good','pass'}
STATE_LABELS={'pending_makeup':'待补考','pending_retake':'待重修','passed':'已通过',
              'source_resolved':'原成绩已更正通过','source_unpublished':'原成绩未发布，暂停处理',
              'source_unclassified':'原成绩等级待核对，暂停处理'}


def eligible(sheet, score):
    return sheet.status_code=='published' and (score.is_absent or score.score_level_code=='fail')


def outcome(sheet, score, latest):
    if sheet.status_code!='published': return 'source_unpublished'
    if not eligible(sheet,score):
        return 'source_resolved' if score.score_level_code in PASS_LEVELS else 'source_unclassified'
    if latest is None:return 'pending_makeup'
    if latest.is_absent:return 'pending_retake' if latest.kind_key=='retake' else 'pending_makeup'
    return 'passed' if latest.level_code_snapshot in PASS_LEVELS else 'pending_retake'


def attempt_item(row):
    return {'id':str(row.id),'attempt_no':row.attempt_no,'kind_key':row.kind_key,
        'kind_label':'补考' if row.kind_key=='makeup' else '重修','attempt_date':row.attempt_date,
        'score_value':row.score_value,'is_absent':row.is_absent,'level_code':row.level_code_snapshot,
        'is_passed':not row.is_absent and row.level_code_snapshot in PASS_LEVELS,
        'remark':row.remark,'actor_name':row.actor_name_snapshot,'recorded_at':row.created_at}


async def read(sheet_id, user, *, page=1, page_size=50):
    async with session_context() as session:
        sheet=await grades._visible_sheet(session,str(sheet_id),user)
        return await _read(session,sheet,user,page=page,page_size=page_size)


async def _read(session,sheet,user,*,page,page_size):
    scores,total=await repo.candidates(session,sheet,offset=(page-1)*page_size,limit=page_size)
    students=await grade_repository.student_rows(session,[r.student_id for r in scores])
    history=defaultdict(list)
    for attempt in await repo.attempts(session,[r.id for r in scores],sheet.org_id):
        history[attempt.score_id].append(attempt)
    teacher=await grades._require_teacher(session,user) if has_permission(user,PERM_ENTRY) else None
    can_edit=has_permission(user,PERM_ENTRY) and await grades._may_edit_sheet(session,sheet,user,teacher)
    if can_edit:
        try: ensure_org_access(user,sheet.org_id,PERM_ENTRY)
        except AppException: can_edit=False
    rows=[]
    for score in scores:
        student=students.get(score.student_id,{})
        attempts=history[score.id];latest=attempts[0] if attempts else None
        state=outcome(sheet,score,latest)
        rows.append({'score_id':str(score.id),'student_id':str(score.student_id),
            'student_no':student.get('student_no'),'student_name':student.get('name') or '历史学生',
            'source_score':score.score_value,'source_level_code':score.score_level_code,
            'source_is_absent':score.is_absent,
            'reason_label':'缺考' if (attempts[-1].is_source_absent_snapshot if attempts else score.is_absent) else '不及格',
            'state_key':state,'state_label':STATE_LABELS[state],
            'can_edit':bool(can_edit and eligible(sheet,score)),
            'latest':attempt_item(latest) if latest else None,
            'history':[attempt_item(r) for r in attempts]})
    return {'sheet_id':str(sheet.id),'full_score':sheet.full_score,'sheet_status':sheet.status_code,
        'list':rows,'total':total,'page':page,'page_size':page_size,
        'unclassified_count':await repo.unmatched_count(session,sheet)}


async def write(sheet_id,payload,user,*,identities=None):
    if not has_permission(user,PERM_ENTRY) or not has_permission(user,PERM_VIEW):
        raise AppException('没有补考重修成绩录入权限',status_code=403)
    async with session_context() as session:
        sheet=await grade_repository.sheet(session,UUID(str(sheet_id)),
            scoped_conditions(EduScoreSheet,user,PERM_VIEW),for_update=True)
        if sheet is None:raise AppException('成绩单不存在或无权查看',status_code=404)
        ensure_org_access(user,sheet.org_id,PERM_ENTRY)
        teacher=await grades._require_teacher(session,user)
        if not await grades._may_edit_sheet(session,sheet,user,teacher):
            raise AppException('只能录入本人任课成绩单的补考重修结果',status_code=403)
        if sheet.status_code!='published':
            raise AppException('原成绩单尚未发布或已撤回，暂不能录入补考重修结果',status_code=409)
        saved=0;unchanged=0
        for item in sorted(payload.rows,key=lambda r:str(r.score_id)):
            score=await repo.lock_score(session,sheet,item.score_id)
            if score is None or not eligible(sheet,score):
                raise AppException('名单已变化：学生不在当前成绩单的缺考或不及格名单中，请刷新后重试',status_code=409)
            if identities is not None:
                student=(await grade_repository.student_rows(session,[score.student_id])).get(score.student_id,{})
                expected_no,expected_name,line=identities[score.id]
                if expected_no!=str(student.get('student_no') or '') or expected_name!=str(student.get('name') or ''):
                    raise AppException(f'第{line}行学号或姓名与名单不符，请重新下载模板核对；本次未保存',status_code=409)
            old=await repo.attempts(session,[score.id],sheet.org_id);latest=old[0] if old else None
            value=grades._score(item.score_value,sheet.full_score) if not item.is_absent else None
            if latest and (latest.kind_key,latest.attempt_date,latest.score_value,latest.is_absent,latest.remark)==(
                    item.kind_key,item.attempt_date,value,item.is_absent,item.remark):
                unchanged+=1;continue
            if item.expected_latest_id!=(latest.id if latest else None):
                raise AppException('该学生的补考重修结果已被他人更新，请刷新名单后再录入',status_code=409)
            rule=None
            if not item.is_absent:
                rules=await grade_repository.level_rules(session,sheet.org_id,item.attempt_date)
                percent=(value*100/Decimal(sheet.full_score)).quantize(Decimal('0.1'),rounding=ROUND_HALF_UP)
                matches=[r for r in rules if r.min_score<=percent<=r.max_score]
                if len(matches)!=1 or matches[0].level_code not in PASS_LEVELS|{'fail'}:
                    raise AppException('处理日期的等级规则缺失、重叠或未定义及格含义，请先核对等级规则；本次未保存',status_code=409)
                rule=matches[0]
            await repo.append(session,Attempt(org_id=sheet.org_id,score_id=score.id,
                attempt_no=latest.attempt_no+1 if latest else 1,kind_key=item.kind_key,attempt_date=item.attempt_date,
                score_value=value,is_absent=item.is_absent,full_score_snapshot=sheet.full_score,
                level_code_snapshot=rule.level_code if rule else None,rule_id=rule.id if rule else None,
                rule_min_score_snapshot=rule.min_score if rule else None,rule_max_score_snapshot=rule.max_score if rule else None,
                source_score_value_snapshot=score.score_value,source_level_code_snapshot=score.score_level_code,
                is_source_absent_snapshot=score.is_absent,remark=item.remark,
                actor_name_snapshot=user.display_name,created_by=user.user_id))
            saved+=1
        await session.commit()
        return {'saved':saved,'unchanged':unchanged}
