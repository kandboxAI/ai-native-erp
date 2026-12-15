"""生产建档与工单共用事务，已有物料不覆盖。"""

from app.core.exceptions import AppException
from app.modules.dictionary.service import service as dictionaries
from app.modules.inventory.public import ensure_active_item


async def resolve_production_items(session, products, user):
    """先按编号顺序建档，返回已解析的工单定义，事务由调用方提交。"""
    drafts = {}
    for product in products:
        draft = product.new_product
        if draft is None:
            continue
        key = draft.item_no.lower()
        if key in drafts and drafts[key] != draft:
            raise AppException(f"货品编码 {draft.item_no} 的名称、规格或单位不一致，请核对", 409)
        drafts[key] = draft
    resolved = {}
    if drafts:
        units = await dictionaries.options_in_session(session, ["md_unit"])
        valid_units = {row["item_code"] for row in units.get("md_unit", [])}
        for key, draft in sorted(drafts.items()):
            if draft.unit_code not in valid_units:
                raise AppException(f"货品 {draft.item_no} 的计量单位不存在或已停用", 422)
            item = await ensure_active_item(session, item_no=draft.item_no, item_name=draft.item_name,
                unit_code=draft.unit_code, specification=draft.specification or None, user=user)
            if item.item_name != draft.item_name or (item.specification or "") != (draft.specification or ""):
                raise AppException(f"货品编码 {draft.item_no} 已存在且名称或规格不同，请选择已有档案，原档案未修改", 409)
            resolved[key] = item.id
    return [product.model_copy(update={"product_item_id": resolved[product.new_product.item_no.lower()], "new_product": None})
        if product.new_product else product for product in products]
