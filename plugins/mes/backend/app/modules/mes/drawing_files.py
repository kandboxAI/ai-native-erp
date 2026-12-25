"""产品新建时绑定图纸，复用 L1 文件生命周期及现有工单下载鉴权。"""
from .drawing_formats import MAX_DRAWING_BYTES, analysis_kind, quotation_kind, content_type, upload_limit

from app.core.exceptions import AppException
from app.modules.file.service import register_file_scene, service as files
from .drawing_models import MesWorkOrderDrawingRevision, MesWorkOrderDrawingFile
from .drawing_repository import drawing_repository

DRAWING_TYPE = "mes_work_order_drawing"
DRAWING_SCENE = "mes_work_order_drawing"
register_file_scene(
    DRAWING_SCENE, kinds={"image", "document", "other"}, max_bytes=MAX_DRAWING_BYTES, max_count=20,
    file_limit=upload_limit,
    extra_content_types={
        "image/vnd.dwg": "dwg", "image/vnd.dxf": "dxf", "application/dxf": "dxf", "application/step": "step",
    },
)


def validate_product_files(rows):
    if len(rows) > 20:
        raise AppException("每项货品最多 20 份附件", 422)
    for row in rows:
        kind = quotation_kind(row.original_file_name)
        allowed = {"application/pdf"} if kind == "pdf" else {"application/step", "application/octet-stream"}
        if kind == "model" and analysis_kind(row.original_file_name) != "step":
            allowed = {"application/octet-stream", "image/vnd.dwg", "image/vnd.dxf", "application/dxf", "image/jpeg", "image/png"}
        if kind == "other":
            allowed = {content_type(row.original_file_name)}
        if kind is None or row.content_type not in allowed:
            raise AppException("图纸或模型格式不支持，或文件类型不匹配", 422)



async def append_revision(session, order, ids, number, label, note, user):
    revision = MesWorkOrderDrawingRevision(org_id=order.org_id, work_order_id=order.id,
        revision_no=number, revision_label=label, change_note=note, created_by=user.user_id)
    drawing_repository.add(session, revision)
    await session.flush()
    for index, identifier in enumerate(ids):
        drawing_repository.add(session, MesWorkOrderDrawingFile(org_id=order.org_id, revision_id=revision.id,
            attachment_id=identifier, sort_no=index, created_by=user.user_id))
    return revision


async def bind_product_drawings(session, order, body, user):
    ids = body.drawing_attachment_ids
    if not ids:
        return
    # Bind uses the caller's transaction and checks upload ownership, scene and expiry.
    rows = await files.bind(
        session, ids, user=user, org_id=order.org_id, scene_code=DRAWING_SCENE,
        business_type_code=DRAWING_TYPE, business_id=order.id,
    )
    validate_product_files(rows)
    order.drawing_revision_label = (body.drawing_revision_label or "").strip() or None
    await append_revision(session, order, ids, 1, order.drawing_revision_label, "创建货品时上传图纸", user)
