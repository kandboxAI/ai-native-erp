from uuid import UUID
from typing import Literal
from datetime import date
from fastapi import APIRouter, Depends, Query, File, UploadFile
from fastapi.responses import Response
from urllib.parse import quote
from app.core.exceptions import AppException
from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from .dormitory_schemas import RoomCreate, CheckIn, Transfer, Checkout, StaySave, CheckSave, DormQuery
from .dormitory_service import dormitory_service as service
from .dormitory_import_service import import_assignments, import_rooms
from .import_excel import MAX_IMPORT_BYTES, XLSX_MEDIA_TYPE, build_import_template

router = APIRouter(prefix='/dormitory', tags=['住宿管理'])
Reader = Depends(require_permissions(['dormitory:list']))
def writer(permission):
    return Depends(require_permissions(['dormitory:list', permission]))


@router.get('/import/template')
async def import_template(user: AuthenticatedUser = writer('dormitory:room:manage')):
    filename = quote('宿舍导入模板.xlsx')
    return Response(build_import_template('dormRoom'), media_type=XLSX_MEDIA_TYPE,
        headers={'Content-Disposition': f"attachment; filename*=UTF-8''{filename}"})


@router.post('/import')
async def import_file(file: UploadFile = File(...), user: AuthenticatedUser = writer('dormitory:room:manage')):
    if not file.filename:
        raise AppException('请选择导入文件')
    result = await import_rooms(await file.read(MAX_IMPORT_BYTES + 1), file.filename, user)
    return success_response(result.model_dump())

@router.get('/options')
async def options(purpose: Literal['stay'] | None = None, user: AuthenticatedUser = Reader):
    return success_response(await service.call('options', user, purpose))

@router.get('/students')
async def students(keyword: str = Query('', max_length=128), for_checkin: bool = Query(False), purpose: Literal['stay'] | None = None, user: AuthenticatedUser = Reader):
    return success_response(await service.call('students', user, keyword, for_checkin, purpose))

@router.post('/rooms')
async def room_create(body: RoomCreate, user: AuthenticatedUser = writer('dormitory:room:manage')):
    return success_response(await service.call('room_create', user, body, write=True))

@router.put('/rooms/{id}')
async def room_update(id: UUID, body: RoomCreate, user: AuthenticatedUser = writer('dormitory:room:manage')):
    return success_response(await service.call('room_update', user, id, body, write=True))

@router.delete('/rooms/{id}')
async def room_delete(id: UUID, user: AuthenticatedUser = writer('dormitory:room:manage')):
    return success_response(await service.call('room_delete', user, id, write=True))

@router.get('/assignments/import/template')
async def assignment_import_template(user: AuthenticatedUser = writer('dormitory:checkin')):
    filename = quote('入住导入模板.xlsx')
    return Response(build_import_template('dormCheckIn'), media_type=XLSX_MEDIA_TYPE,
        headers={'Content-Disposition': f"attachment; filename*=UTF-8''{filename}"})


@router.post('/assignments/import')
async def assignment_import_file(file: UploadFile = File(...), user: AuthenticatedUser = writer('dormitory:checkin')):
    if not file.filename:
        raise AppException('请选择导入文件')
    result = await import_assignments(await file.read(MAX_IMPORT_BYTES + 1), file.filename, user)
    return success_response(result.model_dump())


@router.post('/assignments')
async def check_in(body: CheckIn, user: AuthenticatedUser = writer('dormitory:checkin')):
    return success_response(await service.call('check_in', user, body, write=True))

@router.post('/assignments/{id}/transfer')
async def transfer(id: UUID, body: Transfer, user: AuthenticatedUser = writer('dormitory:transfer')):
    return success_response(await service.call('change', user, id, body, True, write=True))

@router.post('/assignments/{id}/checkout')
async def checkout(id: UUID, body: Checkout, user: AuthenticatedUser = writer('dormitory:checkout')):
    return success_response(await service.call('change', user, id, body, False, write=True))

@router.get('/rooms/{id}/roster')
async def roster(id: UUID, date: date, user: AuthenticatedUser = Reader):
    return success_response(await service.call('roster', user, id, date))

@router.post('/stays')
async def stay(body: StaySave, user: AuthenticatedUser = writer('dormitory:stay:manage')):
    return success_response(await service.call('save_stay', user, body, write=True))

@router.delete('/stays/{id}')
async def cancel(id: UUID, user: AuthenticatedUser = writer('dormitory:stay:manage')):
    return success_response(await service.call('cancel_stay', user, id, write=True))

@router.post('/checks')
async def save_check(body: CheckSave, user: AuthenticatedUser = writer('dormitory:check:manage')):
    return success_response(await service.call('save_check', user, body, write=True))

@router.get('/checks/{id}')
async def detail(id: UUID, user: AuthenticatedUser = Reader):
    return success_response(await service.call('check_detail', user, id))

@router.get('/{kind}')
async def listing(kind: Literal['rooms','assignments','adjustments','stays','checks','absences'], params: DormQuery = Depends(), user: AuthenticatedUser = Reader):
    return success_response(await service.call('list_data', user, kind, params))
