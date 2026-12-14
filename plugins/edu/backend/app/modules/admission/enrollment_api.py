from fastapi import APIRouter, Depends

from app.auth.dependencies import require_permissions
from app.auth.schemas import AuthenticatedUser
from app.core.response import success_response

from .enrollment_schemas import BatchEnrollmentBody, BatchEnrollmentConfirm
from .enrollment_service import call

router = APIRouter(tags=["招生批量入学"])


@router.post("/api/admission_enrollment/preview")
async def preview_enrollment(
    body: BatchEnrollmentBody,
    user: AuthenticatedUser = Depends(require_permissions(["admission_enrollment:create"])),
):
    return success_response(await call("preview_enrollment", body, user))


@router.post("/api/admission_enrollment/batch")
async def batch_enroll(
    body: BatchEnrollmentConfirm,
    user: AuthenticatedUser = Depends(require_permissions(["admission_enrollment:create"])),
):
    return success_response(await call("batch_enroll", body, user, write=True))


from app.modules.operation_log.policy import SensitiveAuditRule, register_sensitive_rule
for _route in router.routes:
    register_sensitive_rule(SensitiveAuditRule(_route.path, frozenset(_route.methods),
        "admission", "admission_enrollment", "入学分配及家长账号", id_keys=("application_ids",)))
