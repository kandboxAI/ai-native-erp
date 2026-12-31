"""仅传递生产用料，报价金额和内部说明不进入工单。"""
from app.core.exceptions import AppException
from app.modules.dictionary.service import service as dictionary_service


def stock_size(params):
    params = params or {}
    is_round = params.get("shape") == "round"
    keys = ("diameter_mm", "length_mm") if is_round else ("length_mm", "width_mm", "height_mm")
    if not all(params.get(key) for key in keys):
        return None
    return ("Φ" if is_round else "") + " × ".join(str(params[key]) for key in keys) + " mm"


def manual_reference(cost, weight):
    params = cost.get("parameters") or cost
    materials = []
    for group, rows in (("component", cost.get("components")), ("additional", cost.get("additional_materials"))):
        for i, row in enumerate(rows or [], 1):
            component = group == "component"
            materials.append(dict(source_key=f"{group}:{i}", name=row["name"],
                drawing_no=row.get("drawing_no") or "", usage=str(row["usage"]),
                unit_name="件" if component else row["unit_name"],
                material=row.get("material") or "" if component else row["name"],
                specification=stock_size(row.get("parameters"))))
    return dict(specification=stock_size(params), minutes=params.get("minutes"), weight_kg=weight, materials=materials)


def save_cutting_lines(session, task, operation, user):
    from .models import MesCuttingLine
    from .repository import repository
    for index, row in enumerate(operation.purchase_lines, 1):
        repository.add(session, MesCuttingLine(org_id=task.org_id, operation_id=task.id, sequence_no=index,
            **row.model_dump(), created_by=user.user_id, updated_by=user.user_id))


def line_values(rows):
    return [dict(source_key=r.source_key, material=r.material, specification=r.specification,
                 usage=r.usage, unit_code=r.unit_code, is_quality_required=r.is_quality_required) for r in rows]


async def prepare_cutting(body, product_unit, materials):
    units = None
    sources = {m["source_key"]: m for m in materials or []}
    if sum(bool(op.purchase_kind_key) for op in body.operations) > 1:
        raise AppException("每个货品只能配置一道采购下料工序，请在该工序内添加材料", 422)
    for op in body.operations:
        if op.purchase_lines:
            seen = set()
            for line in op.purchase_lines:
                if not line.material.strip():
                    raise AppException("请补全下料材料名称", 422)
                if line.source_key:
                    if line.source_key not in sources or line.source_key in seen:
                        raise AppException("下料材料来源无效或重复，请核对清单", 422)
                    seen.add(line.source_key)
                if line.unit_code != product_unit:
                    if units is None:
                        options = await dictionary_service.options(["md_unit"])
                        units = {item["item_code"] for item in options.get("md_unit", [])}
                    if line.unit_code not in units:
                        raise AppException("下料单位不存在或已停用", 422)
            if seen != set(sources):
                raise AppException("请在同一道下料工序中包含全部报价用料", 422)
            continue
        if not op.purchase_kind_key:
            continue
        if len(sources) > 1:
            raise AppException("请在下料工序中补齐全部报价材料", 422)
        if op.purchase_source_key:
            source = sources.get(op.purchase_source_key)
            if not source:
                raise AppException("下料来源已失效，请重新选择报价用料", 422)
            if op.purchase_usage is None:
                raise AppException("请填写下料单件用量", 422)
            if not op.purchase_material and op.purchase_source_key != "main":
                raise AppException("请填写组件或附加材料的下料材料", 422)
            if not op.purchase_unit_code:
                raise AppException("请选择下料单位", 422)
        if op.purchase_unit_code and op.purchase_unit_code != product_unit:
            if units is None:
                options = await dictionary_service.options(["md_unit"])
                units = {item["item_code"] for item in options.get("md_unit", [])}
            if op.purchase_unit_code not in units:
                raise AppException("下料单位不存在或已停用", 422)
