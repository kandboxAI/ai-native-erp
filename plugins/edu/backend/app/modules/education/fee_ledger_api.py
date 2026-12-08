"""独立Excel学费台账API，不调用旧收费写入接口。"""
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, File, Form, UploadFile, Response, Query
from pydantic import BaseModel, Field
from app.auth.dependencies import require_permissions
from app.core.response import success_response
from . import fee_ledger_service as s
from .fee_ledger_excel import template
router = APIRouter(prefix='/fee-ledger', tags=['education:fee-ledger'])
Kind = Literal['bill', 'cash', 'finance']

def result(response, data):
    response.headers['Cache-Control'] = 'no-store, private'
    return success_response(data)

class BillBody(BaseModel):
    id: UUID | None = None
    version_no: int = 1
    term_id: UUID
    cutoff_date: date
    name: str = Field(default='', max_length=128)
    identity_no: str = Field(default='', max_length=32)
    class_name: str = Field(default='', max_length=128)
    major: str = Field(default='', max_length=128)
    remark: str = Field(default='', max_length=1000)
    display_paid: str | None = Field(default=None, max_length=1000)
    display_waiver: str | None = Field(default=None, max_length=1000)
    due: Decimal
    paid: Decimal
    arrears: Decimal
    work_study: Decimal

@router.get('/options')
async def options(response: Response, user=Depends(require_permissions([s.VIEW]))):
    return result(response, await s.options(user))

@router.get('/dashboard-summary')
async def dashboard_summary(response: Response, user=Depends(require_permissions([s.VIEW]))):
    return result(response,await s.dashboard_summary(user))

@router.get('/template/{kind}')
async def download(kind: Kind, user=Depends(require_permissions([s.VIEW]))):
    s.organization(user)
    return Response(template(kind), media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', headers={'Content-Disposition': f'attachment; filename="tuition-{kind}.xlsx"', 'Cache-Control': 'no-store'})

@router.post('/preview')
async def preview(response: Response, file: UploadFile=File(...), kind: Kind=Form(...), term_id: UUID | None=Form(None), cutoff_date: date | None=Form(None), user=Depends(require_permissions([s.VIEW, s.MANAGE]))):
    return result(response, await s.preview(user, await file.read(10 * 1024 * 1024 + 1), file.filename or '', kind, term_id, cutoff_date))

@router.post('/import')
async def import_file(response: Response, file: UploadFile=File(...), kind: Kind=Form(...), term_id: UUID | None=Form(None), cutoff_date: date | None=Form(None), confirm_suspected: bool=Form(False), user=Depends(require_permissions([s.VIEW, s.MANAGE]))):
    return result(response, await s.import_file(user, await file.read(10 * 1024 * 1024 + 1), file.filename or '', kind, term_id, cutoff_date, confirm_suspected))

@router.get('/list')
async def listing(response: Response, mode: Literal['bills', 'receipts', 'students']='bills', term_id: UUID | None=None, student_id: UUID | None=None, keyword: str=Query('', max_length=128), class_name: str=Query('', max_length=128), class_id: UUID | None=None, major_id: UUID | None=None, status: str='', page: int=Query(1, ge=1), page_size: int=Query(20, ge=1, le=100), amount_filter: Literal['','paid','arrears','work_study']='', user=Depends(require_permissions([s.VIEW]))):
    return result(response, await s.listing(user, mode, term_id, keyword, class_name, status, page, page_size, student_id, class_id, major_id,amount_filter))

@router.get('/batches')
async def batches(response: Response, user=Depends(require_permissions([s.VIEW]))):
    return result(response, await s.batches(user))

@router.post('/batches/{batch_id}/withdraw')
async def withdraw(batch_id: UUID, response: Response, user=Depends(require_permissions([s.VIEW, s.MANAGE]))):
    await s.withdraw(user, batch_id)
    return result(response, {})

@router.post('/bills')
async def save(body: BillBody, response: Response, user=Depends(require_permissions([s.VIEW, s.MANAGE]))):
    return result(response, await s.save_bill(user, body))

@router.delete('/bills/{bill_id}')
async def delete(bill_id: UUID, response: Response, version_no: int=Query(..., ge=1), user=Depends(require_permissions([s.VIEW, s.MANAGE]))):
    await s.delete_bill(user, bill_id, version_no)
    return result(response, {})


class ReceiptBody(BaseModel):
    id: UUID | None = None
    version_no: int = Field(default=1, ge=1)
    student_id: UUID
    received_date: date
    amount: Decimal
    source_no: str = Field(default='', max_length=128)
    pay_method: str = Field(min_length=1, max_length=64)
    bank_name: str = Field(default='', max_length=128)
    remark: str = Field(default='', max_length=1000)

@router.post('/receipts')
async def save_receipt(body: ReceiptBody, response: Response, user=Depends(require_permissions([s.VIEW, s.MANAGE]))):
    return result(response, await s.save_receipt(user, body))

@router.delete('/receipts/{receipt_id}')
async def delete_receipt(receipt_id: UUID, response: Response, version_no: int=Query(..., ge=1), user=Depends(require_permissions([s.VIEW, s.MANAGE]))):
    await s.delete_receipt(user, receipt_id, version_no)
    return result(response, {})

@router.get('/logs')
async def logs(response: Response, student_id: UUID | None=None, actor: str=Query('', max_length=128), page: int=Query(1, ge=1), page_size: int=Query(20, ge=1, le=100), user=Depends(require_permissions([s.VIEW]))):
    return result(response, await s.operation_logs(user, student_id, actor, page, page_size))


@router.get('/statistics')
async def statistics(response: Response, term_id: UUID | None=None, dimension: Literal['school','grade','class','student']='class',
    grade_key: str=Query('',max_length=32),class_id: UUID | None=None,class_key: str=Query('',max_length=180),
    owing_only: bool=False,keyword: str=Query('',max_length=128),page: int=Query(1,ge=1),page_size: int=Query(20,ge=1,le=100),
    user=Depends(require_permissions([s.VIEW]))):
    return result(response,await s.statistics(user,term_id,dimension,grade_key,class_id,class_key,owing_only,keyword,page,page_size))
