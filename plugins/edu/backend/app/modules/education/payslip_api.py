"""月度已核算工资导入和本人薪资；响应禁止缓存，原始工资不进入通用AI查询。"""
from uuid import UUID
from fastapi import APIRouter, Depends, UploadFile, File, Form, Query, Response
from pydantic import BaseModel
from app.auth.dependencies import require_permissions
from app.core.exceptions import AppException
from app.core.response import success_response
from . import payslip_service as s
router = APIRouter(prefix='/payroll', tags=['education:payroll'])

def result(data, response):
    response.headers['Cache-Control'] = 'no-store, private'
    response.headers['Pragma'] = 'no-cache'
    return success_response(data)

class Action(BaseModel):
    version_no: int

class Binding(Action):
    user_id: UUID | None = None

@router.post('/imports/preview')
async def preview(response: Response, file: UploadFile=File(...), month: str | None=Form(None), user=Depends(require_permissions([s.VIEW, s.IMPORT]))):
    content = await file.read(10 * 1024 * 1024 + 1)
    return result(await s.preview(user, content, file.filename or '', month), response)

@router.post('/imports')
async def import_file(response: Response, file: UploadFile=File(...), month: str | None=Form(None), replace: bool=Form(False), user=Depends(require_permissions([s.VIEW, s.IMPORT]))):
    content = await file.read(10 * 1024 * 1024 + 1)
    return result(await s.import_file(user, content, file.filename or '', month, replace), response)

@router.get('/imports')
async def batches(response: Response, month: str | None=None, user=Depends(require_permissions([s.VIEW]))):
    return result(await s.list_batches(user, month), response)

@router.get('/imports/{batch_id}')
async def detail(batch_id: UUID, response: Response, page: int=Query(1, ge=1), page_size: int=Query(20, ge=1, le=100), keyword: str=Query('', max_length=128), personnel_type: str='', match_status: str='', user=Depends(require_permissions([s.VIEW]))):
    return result(await s.detail(user, batch_id, page, page_size, keyword, personnel_type, match_status), response)

@router.patch('/imports/{batch_id}/slips/{slip_id}/account')
async def bind(batch_id: UUID, slip_id: UUID, body: Binding, response: Response, user=Depends(require_permissions([s.VIEW, s.IMPORT]))):
    await s.bind(user, batch_id, slip_id, body.version_no, body.user_id)
    return result({}, response)

@router.post('/imports/{batch_id}/{action}')
async def action(batch_id: UUID, action: str, body: Action, response: Response, user=Depends(require_permissions([s.VIEW]))):
    if action == 'refresh':
        await s.refresh(user, batch_id, body.version_no)
        data = {}
    elif action in {'publish', 'withdraw'}:
        data = await s.publish(user, batch_id, body.version_no, action == 'withdraw')
    else:
        raise AppException('不支持的工资操作', 422)
    return result(data, response)

@router.get('/my-slips')
async def mine(response: Response, month: str | None=None, batch_id: UUID | None=None, page: int=Query(1, ge=1), page_size: int=Query(10, ge=1, le=100), user=Depends(require_permissions([s.MINE]))):
    return result(await s.mine(user, month, batch_id, page, page_size), response)

@router.get('/my-slips/{slip_id}')
async def my_detail(slip_id: UUID, response: Response, user=Depends(require_permissions([s.MINE]))):
    return result(await s.my_detail(user, slip_id), response)


@router.get('/teacher-workload')
async def teacher_workload(response: Response, month: str, keyword: str=Query('',max_length=128), is_labor_dispatch: bool | None=None,
    page: int=Query(1,ge=1),page_size: int=Query(20,ge=1,le=100),user=Depends(require_permissions([s.VIEW]))):
    from .payroll_workload_service import monthly
    return result(await monthly(user,month,keyword,is_labor_dispatch,page,page_size),response)


@router.get('/template')
async def template(month: str,user=Depends(require_permissions([s.VIEW,s.IMPORT]))):
    from .payslip_template import build
    await s.organization(user,s.IMPORT);s.month_date(month)
    return Response(build(month),media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename=payroll-template.xlsx','Cache-Control':'no-store, private'})
