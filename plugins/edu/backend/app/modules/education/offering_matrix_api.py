from uuid import UUID
from urllib.parse import quote
from fastapi import APIRouter,Depends,File,Form,Query,UploadFile,Response
from app.auth.dependencies import require_permissions,require_any_permissions
from app.core.response import success_response
from . import offering_matrix_service as service
from .offering_matrix_schemas import MatrixBody,RoomBody,ReversalBody
from .offering_matrix_excel import MAX_BYTES
router=APIRouter(prefix='/offering-matrix',tags=['education:offering-matrix'])


def result(response,data):
    response.headers['Cache-Control']='no-store, private'
    return success_response(data)

@router.get('/options')
async def options(response:Response,org_id:UUID|None=None,term_id:UUID|None=None,user=Depends(require_permissions([service.IMPORT]))):
    return result(response,await service.options(user,org_id,term_id))

@router.post('/read')
async def read(response:Response,file:UploadFile=File(...),term_id:UUID=Form(...),org_id:UUID|None=Form(None),sheet_name:str=Form(''),user=Depends(require_permissions([service.IMPORT]))):
    return result(response,await service.read(user,await file.read(MAX_BYTES+1),file.filename or '',term_id,org_id,sheet_name))

@router.post('/resolve')
async def resolve(body:MatrixBody,response:Response,user=Depends(require_permissions([service.IMPORT]))):
    return result(response,await service.resolve(user,body))

@router.post('/review')
async def review(body:MatrixBody,response:Response,user=Depends(require_permissions([service.IMPORT]))):
    return result(response,await service.review(user,body))

@router.post('/inherit')
async def inherit(body:MatrixBody,response:Response,user=Depends(require_permissions([service.IMPORT]))):
    return result(response,await service.inherit_assignments(user,body))

@router.post('/commit')
async def commit(body:MatrixBody,response:Response,user=Depends(require_permissions([service.IMPORT]))):
    return result(response,await service.commit(user,body))

@router.get('/existing')
async def existing(response:Response,term_id:UUID,org_id:UUID|None=None,user=Depends(require_permissions([service.IMPORT]))):
    return result(response,await service.existing(user,org_id,term_id))

@router.get('/history')
async def history(response:Response,term_id:UUID|None=None,org_id:UUID|None=None,page:int=Query(1,ge=1),page_size:int=Query(20,ge=1,le=100),user=Depends(require_permissions([service.IMPORT]))):
    return result(response,await service.history(user,org_id,term_id,page,page_size))

@router.get('/template')
async def template(term_id:UUID,org_id:UUID|None=None,user=Depends(require_permissions([service.IMPORT]))):
    content=await service.download_template(user,org_id,term_id)
    return Response(content,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote('学校开课安排表.xlsx'),'Cache-Control':'no-store, private'})

@router.get('/history/{batch_id}/reversal')
async def reversal_preview(batch_id:UUID,response:Response,org_id:UUID|None=None,user=Depends(require_permissions([service.IMPORT]))):
    from .offering_reversal_service import review
    return result(response,await review(user,batch_id,org_id))

@router.post('/history/{batch_id}/reverse')
async def reverse_import(batch_id:UUID,body:ReversalBody,response:Response,user=Depends(require_permissions([service.IMPORT]))):
    from .offering_reversal_service import reverse
    return result(response,await reverse(user,batch_id,body))

@router.get('/course-rooms/{course_id}')
async def course_rooms(course_id:UUID,response:Response,user=Depends(require_any_permissions(['education:import','education:list','education:update']))):
    return result(response,await service.course_rooms(user,course_id))

@router.put('/course-rooms/{course_id}')
async def save_course_rooms(course_id:UUID,body:RoomBody,response:Response,user=Depends(require_permissions(['education:update']))):
    return result(response,await service.save_course_rooms(user,course_id,body))
