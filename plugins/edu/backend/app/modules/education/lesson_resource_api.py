from datetime import date
from uuid import UUID
from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse
from app.core.exceptions import AppException
from app.auth.dependencies import require_any_permissions, require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response
from app.framework.db.session import get_session_context
from . import lesson_resource_service as service
from .lesson_resource_schemas import BookingBody, LessonBookingBody, CheckBody, AdjustmentBody, LessonRef, FaultDecisionBody

router = APIRouter(prefix='/lab/resources', tags=['education-lesson-resources'])
reader = require_any_permissions([service.RESERVE, service.CONFIRM])
planner = require_any_permissions([service.RESERVE])
teacher = require_any_permissions([service.CONFIRM])


async def perform(action, *, write=False):
    async with get_session_context() as session:
        try:
            result = await action(session)
            if write:
                await session.commit()
            return success_response(result)
        except AppException as exc:
            if write:
                await session.rollback()
            return JSONResponse(status_code=exc.status_code, content={
                'code': exc.status_code, 'message': exc.message,
                'data': {'reason_key': getattr(exc, 'reason_key', 'lesson_resource_error')},
            })


@router.get('/context')
async def context(user: AuthenticatedUser = Depends(reader)):
    from app.auth.scope_filters import resolve_effective_data_scope
    if service.RESERVE in user.permissions and resolve_effective_data_scope(user, service.RESERVE) in {'all', 'organization'}:
        from .timetable_service import resolve_school_org
        org_id = await resolve_school_org(user, service.RESERVE)
    else:
        from .teacher_lesson_calendar_service import resolve_teaching_actor
        async with get_session_context() as session:
            identity = await resolve_teaching_actor(session, user, service.CONFIRM)
            org_id = identity[0].org_id
    return success_response({'org_id': org_id})


@router.get('/workspace')
async def workspace(org_id: UUID, day: date, user: AuthenticatedUser = Depends(reader)):
    return await perform(lambda s: service.workspace(s, user, org_id, day))


@router.get('/my-faults')
async def my_faults(org_id: UUID, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=50),
                    pending_only: bool = False, order_id: UUID | None = None,
                    user: AuthenticatedUser = Depends(teacher)):
    return await perform(lambda s: service.my_faults(s, user, org_id, page=page, page_size=page_size,
                                                   pending_only=pending_only, order_id=order_id))


@router.get('/entry/{entry_id}')
async def entry(entry_id: UUID, user: AuthenticatedUser = Depends(planner)):
    return await perform(lambda s: service.read_entry(s, user, entry_id))


@router.post('/entry/{entry_id}')
async def save_entry(entry_id: UUID, body: BookingBody, user: AuthenticatedUser = Depends(planner)):
    return await perform(lambda s: service.save_entry(s, user, entry_id, body), write=True)


@router.post('/booking')
async def booking(body: LessonBookingBody, user: AuthenticatedUser = Depends(planner)):
    return await perform(lambda s: service.save_occurrence(s, user, body), write=True)


@router.post('/check')
async def check(body: CheckBody, user: AuthenticatedUser = Depends(teacher)):
    return await perform(lambda s: service.confirm(s, user, body), write=True)


@router.post('/adjust')
async def adjust(body: AdjustmentBody, user: AuthenticatedUser = Depends(planner)):
    return await perform(lambda s: service.submit_adjustment(s, user, body), write=True)


@router.post('/lesson-options')
async def lesson_options(body: LessonRef, user: AuthenticatedUser = Depends(reader)):
    return await perform(lambda s: service.lesson_options(s, user, body))


@router.post('/fault/{fault_id}/progress')
async def fault_progress(fault_id: UUID, body: LessonRef, user: AuthenticatedUser = Depends(reader)):
    return await perform(lambda s: service.fault_progress(s,user,body,fault_id))


@router.post('/fault/{fault_id}/accept', dependencies=[Depends(require_permissions(['repair_order:accept']))])
async def accept_fault(fault_id: UUID, body: FaultDecisionBody, user: AuthenticatedUser = Depends(reader)):
    return success_response(await service.fault_decision(user,body,fault_id,approved=True))


@router.post('/fault/{fault_id}/reject', dependencies=[Depends(require_permissions(['repair_order:accept']))])
async def reject_fault(fault_id: UUID, body: FaultDecisionBody, user: AuthenticatedUser = Depends(reader)):
    return success_response(await service.fault_decision(user,body,fault_id,approved=False))
