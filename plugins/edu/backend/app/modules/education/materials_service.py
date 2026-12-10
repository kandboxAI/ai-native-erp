"""教材书目扩展；仓储与申领统一由 inv 负责，旧库存动作返回 410。"""

from __future__ import annotations

import csv
import io
from typing import Any
from uuid import UUID
from fastapi import status
from sqlmodel.ext.asyncio.session import AsyncSession
from app.auth.scope_filters import resolve_write_org_id
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime
from app.framework.db.session import get_session_context
from app.modules.inventory.public import save_catalog_item, toggle_catalog_item
from app.modules.inventory.models import MdItem
from . import materials_repository as repository
from .models import EduResTextbook
from .materials_schemas import MaterialSavePayload, MaterialTogglePayload

PERM_VIEW = "education:materials:view"
PERM_MANAGE = "education:materials:manage"
PERM_REQUEST = "education:materials:request"
PERM_APPROVE = "education:materials:approve"
PERM_ISSUE = "education:materials:issue"
PERM_EXPORT = "education:materials:export"


STATUS_LABELS = {
    "submitted": "待审核",
    "approved": "待发放",
    "rejected": "已驳回",
    "issued": "已发放",
    "pending_receipt": "待签收",
    "receipt_exception": "收货异常",
    "received": "已签收",
    "withdrawn": "已撤回",
}
STATUS_OPTIONS = [{"value": value, "label": label} for value, label in STATUS_LABELS.items()]

EXPORT_KINDS = ("items", "requests", "movements", "inbounds")


class MaterialsService:
    # ───────────────────── 工具 ─────────────────────
    @staticmethod
    def _name(user: AuthenticatedUser) -> str:
        return (user.display_name or user.email or str(user.user_id)).strip()

    @staticmethod
    def _require(user: AuthenticatedUser, permission: str) -> None:
        """服务层是权限的唯一判定点：路由层的 `require_permissions` 只做入口拦截，
        服务被直接调用（脚本 / 其他模块）时同样要挡住，避免绕开 HTTP 越权。"""
        if permission not in user.permissions:
            raise AppException("无权执行该操作", status_code=status.HTTP_403_FORBIDDEN)

    @staticmethod
    def _display(value: Any) -> str | None:
        return format_display_datetime(value) if value is not None else None

    async def _resolve_unit(self, session: AsyncSession, value: str) -> str:
        """单位允许传字典 code（`book`）或中文名（`本`），统一落 `md_item.unit_code`。"""
        units = await repository.dictionaries(session, "md_unit")
        codes = {item["value"] for item in units}
        if value in codes:
            return value
        for item in units:
            if item["label"] == value:
                return item["value"]
        raise AppException(
            f"计量单位「{value}」不在字典 md_unit 中，请先在字典里登记", status_code=status.HTTP_400_BAD_REQUEST
        )

    @staticmethod
    def _status_of(value: str) -> bool:
        return value == "enabled"

    # ───────────────────── 选项 / 汇总 ─────────────────────
    async def options(self, user: AuthenticatedUser) -> dict[str, Any]:
        self._require(user, PERM_VIEW)
        async with get_session_context() as session:
            categories = await repository.categories(session)
            units = await repository.dictionaries(session, "md_unit")
            classes = await repository.classes(session, user)
            courses = await repository.courses(session, user)
            terms = await repository.terms(session, user)
            majors = await repository.majors(session, user)
        return {
            "categories": [{"value": name, "label": name} for _id, name in categories],
            "category_map": {name: str(cid) for cid, name in categories},
            "units": units,
            "classes": [{"value": str(cid), "label": name} for cid, name in classes],
            "courses": [{"value": str(cid), "label": name} for cid, name in courses],
            "terms": [{"value": str(tid), "label": name} for tid, name in terms],
            "majors": [{"value": str(mid), "label": name} for mid, name in majors],
            "statuses": STATUS_OPTIONS,
        }

    # ───────────────────── 教材台账 ─────────────────────
    async def items(self, user: AuthenticatedUser, query: dict[str, Any], *, permission=PERM_VIEW) -> dict[str, Any]:
        self._require(user, permission)
        page = max(1, int(query.get("page") or 1))
        page_size = min(200, max(1, int(query.get("page_size") or 20)))
        category_id = None
        category_name = (query.get("category") or "").strip()
        async with get_session_context() as session:
            if category_name:
                category_id = await repository.category_id_of_name(session, category_name)
                if category_id is None:
                    return {"items": [], "total": 0, "page": page, "page_size": page_size}
            status_value = (query.get("status") or "").strip()
            is_active = None if status_value == "" else self._status_of(status_value)
            total, rows = await repository.item_rows(
                session,
                user,
                keyword=query.get("keyword"),
                category_id=UUID(str(category_id)) if category_id else None,
                is_active=is_active,
                limit=page_size,
                offset=(page - 1) * page_size,
                permission=permission,
            )
            major_ids = {UUID(str(row[2].applicable_major_id)) for row in rows if row[2].applicable_major_id}
            major_names = await repository.major_names(session, major_ids)
            units = await repository.label_map(session, "md_unit")
        return {
            "items": [
                self._item_row(item, category_label, textbook, major_names, units)
                for item, category_label, textbook in rows
            ],
            "total": total,
            "page": page,
            "page_size": page_size,
        }

    @staticmethod
    def _item_row(
        item: MdItem,
        category_label: str | None,
        textbook: EduResTextbook | None,
        major_names: dict[UUID, str],
        units: dict[str, str],
    ) -> dict[str, Any]:
        item_id = UUID(str(item.id))
        return {
            "id": str(item_id),
            "code": item.item_no,
            "name": item.item_name,
            "category": category_label or "其他",
            "specification": item.specification or "",
            "identifier": (textbook.isbn if textbook and textbook.isbn else "") or "",
            "unit": units.get(item.unit_code, item.unit_code),
            "unit_code": item.unit_code,
            "location": textbook.storage_location or "",
            "status": "enabled" if item.is_active else "disabled",
            "publisher": (textbook.publisher if textbook else "") or "",
            "edition": (textbook.edition if textbook else "") or "",
            "pub_year": (textbook.pub_year if textbook else None),
            "cohort": (textbook.cohort if textbook else "") or "",
            "major_id": (str(textbook.applicable_major_id) if textbook and textbook.applicable_major_id else ""),
            "major_name": (
                major_names.get(UUID(str(textbook.applicable_major_id)), "")
                if textbook and textbook.applicable_major_id
                else ""
            ),
            "is_textbook": bool(textbook.is_textbook) if textbook else False,
            "remark": (textbook.remark if textbook and textbook.remark else item.remark) or "",
            "created_at": format_display_datetime(item.created_at),
            "updated_at": format_display_datetime(item.updated_at),
        }

    async def save_material(self, payload: MaterialSavePayload, user: AuthenticatedUser) -> dict[str, Any]:
        self._require(user, PERM_MANAGE)
        org_id = resolve_write_org_id(user, None, PERM_MANAGE)
        async with get_session_context() as session:
            textbook = None
            if payload.id:
                textbook = await repository.scoped_textbook(session, payload.id, user, PERM_MANAGE)
                if textbook is None:
                    raise AppException("教材不存在或无权修改", status_code=404)
            unit_code = await self._resolve_unit(session, payload.unit)
            await repository.validate_textbook_references(session, payload, user, PERM_MANAGE)
            item = await save_catalog_item(session, {
                "item_no": payload.code.strip(), "item_name": payload.name.strip(),
                "category_name": payload.category, "specification": payload.specification,
                "unit_code": unit_code, "is_active": payload.status == "enabled", "remark": payload.remark,
            }, payload.id, user, permission_key=PERM_MANAGE)
            textbook = textbook or EduResTextbook(org_id=org_id, item_id=item.id, created_by=user.user_id)
            for key, value in {
                "isbn": payload.identifier, "publisher": payload.publisher, "edition": payload.edition,
                "pub_year": payload.pub_year, "applicable_major_id": payload.applicable_major_id,
                "applicable_course_id": payload.applicable_course_id, "cohort": payload.cohort,
                "storage_location": payload.location, "is_textbook": payload.category in {"教材", "教辅"},
                "remark": payload.remark, "updated_by": user.user_id,
            }.items():
                if key == "applicable_course_id" and key not in payload.model_fields_set:
                    continue
                setattr(textbook, key, value)
            await repository.save_textbook(session, textbook)
            await session.commit()
            return {"id": str(item.id), "code": item.item_no, "name": item.item_name, "message": "教材档案已保存"}

    async def toggle_material(self, payload: MaterialTogglePayload, user: AuthenticatedUser) -> dict[str, Any]:
        self._require(user, PERM_MANAGE)
        async with get_session_context() as session:
            textbook = await repository.scoped_textbook(session, payload.id, user, PERM_MANAGE)
            if textbook is None:
                raise AppException("教材不存在或无权修改", status_code=404)
            await toggle_catalog_item(session, payload.id, payload.status == "enabled", user, permission_key=PERM_MANAGE)
            await session.commit()
            return {"id": str(payload.id), "status": payload.status, "message": "教材启停状态已更新"}

    async def export(self, user, kind):
        self._require(user, PERM_EXPORT)
        if kind != "items":
            self._retired()
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["物品编码", "名称", "分类", "规格", "ISBN", "出版社", "版次", "单位", "适用专业", "适用届别", "状态"])
        page = 1
        while True:
            data = await self.items(user, {"page": page, "page_size": 200}, permission=PERM_EXPORT)
            for row in data["items"]:
                values = [row[key] for key in ("code", "name", "category", "specification", "identifier", "publisher", "edition", "unit", "major_name", "cohort", "status")]
                writer.writerow(["'" + str(value) if str(value).startswith(("=", "+", "-", "@")) else value for value in values])
            if page * 200 >= data["total"]:
                break
            page += 1
        return "textbook-catalog.csv", ("\ufeff" + output.getvalue()).encode("utf-8")

    @staticmethod
    def _retired(*args, **kwargs):
        raise AppException("教材库存操作已统一，请使用物资资产中的库存、入库及申领与发放入口", status_code=410)

    async def retired(self, *args, **kwargs):
        self._retired()

    summary = available = inbounds = create_inbound = requests = create_request = review_request = movements = retired


service = MaterialsService()
