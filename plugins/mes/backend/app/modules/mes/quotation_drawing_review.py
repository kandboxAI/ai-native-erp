"""询价图纸审核。原件识别结果和业务确认分别判断有效期。"""
import hashlib
import json

from app.core.exceptions import AppException
from app.framework.db.models import utc_now


def _digest(values):
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def drawing_hash(line, sources):
    # 草稿纠正材料或处理要求不需要重新发送同一份图纸。识别器只接收原件。
    return _digest([line.drawing_no, line.drawing_revision,
                    sorted((str(row.attachment_id), row.role_key) for row in sources if row.role_key != "extra")])


def review_hash(line, sources):
    return _digest([drawing_hash(line, sources), line.customer_material, line.customer_dimensions,
                    line.surface_treatment, line.heat_treatment, line.description, line.note])


def confirm_review(task, line, sources, user):
    if not task or task.status_code != "completed" or not task.quick_data:
        raise AppException("图纸尚未识别完成，请刷新后再确认", 409)
    task.review_hash = review_hash(line, sources)
    task.reviewed_by = task.updated_by = user.user_id
    task.reviewed_at = task.updated_at = utc_now()


def review_info(task, line, sources, *, sales_only=False):
    data = task.quick_data if task.status_code == "completed" else None
    retained = task.status_code in {"failed", "cancelled"} and bool(task.quick_data.get("_paddle_base"))
    if retained:
        data = task.quick_data["_paddle_base"]
    if sales_only and data:
        data = {key: data[key] for key in (
            "material", "model_material", "bounds", "drawing_bounds", "diameter_mm",
            "treatment", "heat_treatment", "hardness", "warnings",
        ) if key in data}
    confirmed = task.reviewed_at if data and task.review_hash == review_hash(line, sources) else None
    return dict(id=str(task.id), stage=task.stage, status_code=task.status_code, has_retained_data=retained,
                created_at=task.created_at, quick_data=data, reviewed_at=confirmed)
