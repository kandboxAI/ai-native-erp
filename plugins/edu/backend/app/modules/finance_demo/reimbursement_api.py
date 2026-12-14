from uuid import UUID
from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from app.auth.dependencies import require_permissions
from app.core.response import success_response
from . import reimbursement_service as service
from .reimbursement_schemas import ClaimBody, PaymentBody, ReviewBody

router = APIRouter(prefix='/api/finance/reimbursements', tags=['finance_reimbursement'])
reader = require_permissions(['finance_reimbursement:list'])


@router.get('')
async def list_rows(keyword: str = '', status_code: str | None = None, payment_status: str | None = None,
                    only_mine: bool = False, only_pending_review: bool = False,
                    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                    year: int | None = Query(None, ge=2000, le=2200), user=Depends(reader)):
    return success_response(await service.list_rows(user, keyword=keyword, status_code=status_code, payment_status=payment_status, page=page, page_size=page_size, year=year, only_mine=only_mine, only_pending_review=only_pending_review))


@router.get('/export')
async def export_rows(keyword: str = '', status_code: str | None = None, payment_status: str | None = None,
                      only_mine: bool = False, only_pending_review: bool = False,
                      year: int | None = Query(None, ge=2000, le=2200), user=Depends(reader)):
    content=await service.export_rows(user,keyword=keyword,status_code=status_code,payment_status=payment_status,
        only_mine=only_mine,only_pending_review=only_pending_review,year=year)
    return Response(content,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition':'attachment; filename="reimbursements.xlsx"','Cache-Control':'no-store, private'})


@router.get('/{identity}')
async def detail(identity: UUID, user=Depends(reader)):
    return success_response(await service.detail(identity, user))


@router.post('')
async def create(body: ClaimBody, user=Depends(require_permissions(['finance_reimbursement:create']))):
    return success_response(await service.save(body, user))


@router.put('/{identity}')
async def update(identity: UUID, body: ClaimBody, user=Depends(require_permissions(['finance_reimbursement:create']))):
    return success_response(await service.save(body, user, identity))


@router.post('/{identity}/submit')
async def submit(identity: UUID, user=Depends(require_permissions(['finance_reimbursement:create']))):
    return success_response(await service.submit(identity, user))


@router.post('/{identity}/withdraw')
async def withdraw(identity: UUID, user=Depends(require_permissions(['finance_reimbursement:create']))):
    return success_response(await service.withdraw(identity, user))


@router.post('/{identity}/review/{task_id}')
async def review(identity: UUID, task_id: UUID, body: ReviewBody, user=Depends(reader)):
    return success_response(await service.review(identity, task_id, body, user))


@router.post('/{identity}/payments')
async def pay(identity: UUID, body: PaymentBody, user=Depends(require_permissions(['finance_reimbursement:pay']))):
    return success_response(await service.pay(identity, body, user))
