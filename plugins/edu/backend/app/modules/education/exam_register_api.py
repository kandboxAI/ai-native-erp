"""统考整班成绩接口；新链路无开课计划或考试场次参数。"""
from uuid import UUID
from decimal import Decimal
from fastapi import APIRouter,Depends,Query,File,UploadFile
from fastapi.responses import Response
from app.auth.dependencies import require_permissions
from app.core.response import success_response
from app.core.exceptions import AppException
from . import exam_register_service as service
from .exam_register_schemas import SubjectWrite,ExamWrite,ConfigWrite,MarksWrite,ReasonWrite,FollowupWrite,ExamLevelRulesWrite,ArrangementWrite,PortraitScopeWrite
from . import exam_register_subject_service as subject_service
from . import exam_register_statistics as statistics_service
from datetime import date
router=APIRouter(prefix='/register',tags=['统考与整班成绩'])
VIEW,ENTRY,REVIEW,CONFIG=service.VIEW,service.ENTRY,service.REVIEW,service.CONFIG

@router.patch('/exams/{exam_id}/classes/{class_id}/marks/{mark_id}/portrait-scope')
async def portrait_scope(exam_id:UUID,class_id:UUID,mark_id:UUID,body:PortraitScopeWrite,user=Depends(require_permissions([VIEW,ENTRY]))):
    return success_response(await service.set_portrait_scope(user,exam_id,class_id,mark_id,body))

def xlsx(content,filename):return Response(content,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':f'attachment; filename={filename}.xlsx'})

@router.get('/statistics/exams')
async def statistics_exams(term_id:UUID|None=None,user=Depends(require_permissions([VIEW]))):
    return success_response(await statistics_service.exams(user,term_id))

@router.get('/statistics/exams/{exam_id}')
async def statistics_summary(exam_id:UUID,grade_level:int|None=Query(None,ge=1,le=3),class_id:UUID|None=None,subject_id:UUID|None=None,user=Depends(require_permissions([VIEW]))):
    return success_response(await statistics_service.summary(user,exam_id,grade_level,class_id,subject_id))

@router.get('/statistics/exams/{exam_id}/students')
async def statistics_students(exam_id:UUID,grade_level:int|None=Query(None,ge=1,le=3),class_id:UUID|None=None,subject_id:UUID|None=None,kind:str=Query('fail',pattern='^(all|fail|absent|missing|excellent|good|pass|unclassified)$'),keyword:str=Query('',max_length=100),page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100),full_score:Decimal|None=Query(None,gt=0,le=10000),user=Depends(require_permissions([VIEW]))):
    return success_response(await statistics_service.students(user,exam_id,grade_level,class_id,subject_id,kind,keyword,page,page_size,full_score))

@router.get('/entry/exams')
async def entry_exams(term_id:UUID|None=None,user=Depends(require_permissions([VIEW,ENTRY]))):
    return success_response(await service.exam_list(user,term_id,entry_only=True))

@router.get('/entry/exams/{exam_id}')
async def entry_detail(exam_id:UUID,class_id:UUID|None=None,page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100),keyword:str=Query('',max_length=100),grade_level:int|None=Query(None,ge=1,le=3),user=Depends(require_permissions([VIEW,ENTRY]))):
    return success_response(await service.detail(user,exam_id,class_id,page,page_size,keyword,grade_level,entry_only=True))

@router.get('/review/exams/{exam_id}')
async def review_progress(exam_id:UUID,page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100),grade_level:int|None=Query(None,ge=1,le=3),status_code:str=Query('',pattern='^(|not_submitted|pending_review|returned)$'),keyword:str=Query('',max_length=100),user=Depends(require_permissions([VIEW,REVIEW]))):
    return success_response(await service.review_progress(user,exam_id,page,page_size,grade_level,status_code,keyword))

@router.get('/review/exams/{exam_id}/export')
async def review_export(exam_id:UUID,user=Depends(require_permissions([VIEW,REVIEW,'education:grade:export']))):
    return xlsx(await service.export_results(user,exam_id,review_only=True),'exam-results')

@router.get('/review/exams/{exam_id}/classes/{class_id}')
async def review_class(exam_id:UUID,class_id:UUID,page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100),keyword:str=Query('',max_length=100),user=Depends(require_permissions([VIEW,REVIEW]))):
    return success_response(await service.detail(user,exam_id,class_id,page,page_size,keyword,review_only=True))

@router.get('/review/exams/{exam_id}/classes/{class_id}/marks/{mark_id}/history')
async def review_history(exam_id:UUID,class_id:UUID,mark_id:UUID,page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100),user=Depends(require_permissions([VIEW,REVIEW]))):
    return success_response(await service.history(user,exam_id,class_id,mark_id,page,page_size,review_only=True))

@router.get('/exams/{exam_id}/level-rules')
async def level_rules(exam_id:UUID,user=Depends(require_permissions([VIEW]))):return success_response(await service.exam_level_rules(user,exam_id))

@router.put('/exams/{exam_id}/level-rules')
async def save_level_rules(exam_id:UUID,body:ExamLevelRulesWrite,user=Depends(require_permissions([VIEW,CONFIG]))):return success_response(await service.exam_level_rules(user,exam_id,body))

@router.get('/options')
async def options(user=Depends(require_permissions([VIEW]))):return success_response(await service.options(user))

@router.get('/grade-options')
async def grade_options(term_id:UUID,on_date:date,user=Depends(require_permissions([VIEW,CONFIG]))):
    return success_response(await subject_service.grade_options(user,term_id,on_date))

@router.get('/exams/{exam_id}/subjects')
async def arrangement(exam_id:UUID,user=Depends(require_permissions([VIEW,CONFIG]))):
    return success_response(await subject_service.get_arrangement(user,exam_id))

@router.put('/exams/{exam_id}/subjects')
async def save_arrangement(exam_id:UUID,body:ArrangementWrite,user=Depends(require_permissions([VIEW,CONFIG]))):
    return success_response(await subject_service.save_arrangement(user,exam_id,body))

@router.post('/subjects')
async def subject_create(body:SubjectWrite,user=Depends(require_permissions([CONFIG,VIEW]))):return success_response(await service.save_subject(user,body))

@router.put('/subjects/{subject_id}')
async def subject_update(subject_id:UUID,body:SubjectWrite,user=Depends(require_permissions([CONFIG,VIEW]))):return success_response(await service.save_subject(user,body,subject_id))

@router.get('/exams')
async def exams(term_id:UUID|None=None,user=Depends(require_permissions([VIEW]))):return success_response(await service.exam_list(user,term_id))

@router.post('/exams')
async def exam_create(body:ExamWrite,user=Depends(require_permissions([CONFIG,VIEW]))):return success_response(await service.save_exam(user,body))

@router.put('/exams/{exam_id}')
async def exam_update(exam_id:UUID,body:ExamWrite,user=Depends(require_permissions([CONFIG,VIEW]))):return success_response(await service.save_exam(user,body,exam_id))

@router.post('/exams/{exam_id}/confirm')
async def confirm(exam_id:UUID,user=Depends(require_permissions([CONFIG,VIEW]))):return success_response(await service.confirm_exam(user,exam_id))

@router.get('/exams/{exam_id}')
async def detail(exam_id:UUID,class_id:UUID|None=None,page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100),keyword:str=Query('',max_length=100),grade_level:int|None=Query(None,ge=1,le=3),user=Depends(require_permissions([VIEW]))):
    return success_response(await service.detail(user,exam_id,class_id,page,page_size,keyword,grade_level))

@router.get('/exams/{exam_id}/export')
async def export(exam_id:UUID,class_id:UUID|None=None,grade_level:int|None=Query(None,ge=1,le=3),user=Depends(require_permissions([VIEW,'education:grade:export']))):return xlsx(await service.export_results(user,exam_id,class_id,grade_level),'exam-results')

@router.put('/exams/{exam_id}/classes/{class_id}/subjects/{class_subject_id}')
async def config(exam_id:UUID,class_id:UUID,class_subject_id:UUID,body:ConfigWrite,user=Depends(require_permissions([VIEW,ENTRY]))):
    return success_response(await service.save_config(user,exam_id,class_id,class_subject_id,body))

@router.put('/exams/{exam_id}/classes/{class_id}/marks')
async def save(exam_id:UUID,class_id:UUID,body:MarksWrite,user=Depends(require_permissions([VIEW,ENTRY]))):return success_response(await service.save_marks(user,exam_id,class_id,body))

@router.post('/exams/{exam_id}/classes/{class_id}/submit')
async def submit(exam_id:UUID,class_id:UUID,body:ReasonWrite,user=Depends(require_permissions([VIEW,ENTRY]))):return success_response(await service.transition(user,exam_id,'submit',body,class_id))

@router.post('/exams/{exam_id}/classes/{class_id}/return')
async def return_sheet(exam_id:UUID,class_id:UUID,body:ReasonWrite,user=Depends(require_permissions([VIEW,REVIEW]))):return success_response(await service.transition(user,exam_id,'return',body,class_id))

@router.post('/exams/{exam_id}/publish')
async def publish(exam_id:UUID,body:ReasonWrite,user=Depends(require_permissions([VIEW,REVIEW]))):return success_response(await service.transition(user,exam_id,'publish',body))

@router.post('/exams/{exam_id}/withdraw')
async def withdraw(exam_id:UUID,body:ReasonWrite,user=Depends(require_permissions([VIEW,REVIEW]))):return success_response(await service.transition(user,exam_id,'withdraw',body))

@router.get('/exams/{exam_id}/classes/{class_id}/template')
async def template(exam_id:UUID,class_id:UUID,user=Depends(require_permissions([VIEW,ENTRY]))):return xlsx(await service.workbook(user,exam_id,class_id),'exam-class-template')

@router.post('/exams/{exam_id}/classes/{class_id}/import')
async def import_marks(exam_id:UUID,class_id:UUID,file:UploadFile=File(...),user=Depends(require_permissions([VIEW,ENTRY]))):
    if not (file.filename or '').lower().endswith('.xlsx'):raise AppException('仅支持.xlsx文件',422)
    content=await file.read(10*1024*1024+1)
    if not content or len(content)>10*1024*1024:raise AppException('文件不能为空或超过10MB',422)
    return success_response(await service.workbook(user,exam_id,class_id,content))

@router.post('/exams/{exam_id}/classes/{class_id}/marks/{mark_id}/followups')
async def followup(exam_id:UUID,class_id:UUID,mark_id:UUID,body:FollowupWrite,user=Depends(require_permissions([VIEW,ENTRY]))):return success_response(await service.followup(user,exam_id,class_id,mark_id,body))

@router.get('/mobile')
async def mobile(student_id:UUID|None=None,user=Depends(require_permissions(['education:grade:mobile']))):return success_response(await service.mobile_results(user,student_id))


@router.delete('/exams/{exam_id}')
async def delete_exam(exam_id:UUID,user=Depends(require_permissions([VIEW,CONFIG]))):return success_response(await service.delete_exam(user,exam_id))


@router.get('/exams/{exam_id}/classes/{class_id}/marks/{mark_id}/history')
async def history(exam_id:UUID,class_id:UUID,mark_id:UUID,page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100),user=Depends(require_permissions([VIEW]))):
    return success_response(await service.history(user,exam_id,class_id,mark_id,page,page_size))


@router.get('/mobile/exams')
async def mobile_exams(user=Depends(require_permissions([VIEW,'education:grade:mobile']))):
    return success_response([e for e in await service.exam_list(user) if e['status_code']=='published'])

@router.get('/mobile/exams/{exam_id}')
async def mobile_class_detail(exam_id:UUID,class_id:UUID|None=None,page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100),keyword:str=Query('',max_length=100),user=Depends(require_permissions([VIEW,'education:grade:mobile']))):
    data=await service.detail(user,exam_id,class_id,page,page_size,keyword)
    if data['exam']['status_code']!='published':raise AppException('本次考试成绩尚未发布',403)
    return success_response(data)


@router.post('/exams/{exam_id}/cancel')
async def cancel_arrangement(exam_id:UUID,body:ReasonWrite,user=Depends(require_permissions([VIEW,CONFIG]))):return success_response(await service.cancel_arrangement(user,exam_id,body))
