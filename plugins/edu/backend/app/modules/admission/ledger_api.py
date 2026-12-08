from urllib.parse import quote
from fastapi import APIRouter, Depends, Response
from starlette.concurrency import run_in_threadpool
from app.auth.dependencies import require_permissions
from app.core.response import success_response
from app.framework.db.session import get_session_context
from . import ledger_repository as repo
from . import ledger_service as service
from .ledger_schemas import LedgerQuery, LedgerSave

router = APIRouter(prefix='/api/admission_settlement/ledger', tags=['招生年度核算'])


@router.get('/options')
async def options(user=Depends(require_permissions([repo.LIST]))):
    return success_response(await service.run('options', user))


@router.get('')
async def listing(query: LedgerQuery = Depends(), user=Depends(require_permissions([repo.LIST]))):
    return success_response(await service.run('listing', user, query))


@router.put('')
async def save(body: LedgerSave, user=Depends(require_permissions([repo.LIST, repo.SAVE]))):
    return success_response(await service.run('save', user, body, write=True))


@router.get('/export')
async def export(query: LedgerQuery = Depends(), user=Depends(require_permissions([repo.LIST, repo.EXPORT]))):
    from .ledger_export import build_workbook
    async with get_session_context() as session:
        data = await service.listing(session, user, query, export=True)
        options = await service.display_dictionaries(session)
    labels = {key:{str(item['value']):item['label'] for item in values} for key,values in options.items()}
    content = await run_in_threadpool(build_workbook, data, labels)
    name = quote(f"招生核算-{data['academic_year_name']}.xlsx")
    return Response(content, media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
        headers={'Content-Disposition':f"attachment; filename=admission-ledger.xlsx; filename*=UTF-8''{name}", 'Cache-Control':'no-store'})


from app.modules.operation_log.policy import register_sensitive_router
register_sensitive_router(router, module_code='admission', target_type_code='admission_student_ledger', label='招生年度核算',
    query_id_labels={'academic_year_id':'学年ID','teacher_id':'招生老师ID','class_id':'班级ID'})
