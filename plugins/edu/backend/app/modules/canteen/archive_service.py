"""档案Excel预览、带签名确认和整批事务写入。"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from datetime import timedelta
from decimal import Decimal, InvalidOperation

import jwt
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context

from .archive_excel import INGREDIENT_COLUMNS, MAX_ROWS, SHEETS, build_archive, error, parse_archive
from .archive_repository import archive_repository as store
from .models import CanIngredientProfile, CanRecipe, CanRecipeIngredient
from .ingredient_materials import ingredient_material_items
from .nutrition import NUTRIENT_KEYS, recipe_nutrients
from .repository import repository
from .schemas import IngredientProfileImport, RecipeIngredientWrite, RecipeWrite
from .purchase_units import PACKAGE_UNIT_CODES

AUDIENCE = "canteen-archive-confirm"
RECIPE_ARCHIVE_VERSION = 2


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()


def formula(lines):
    return sorted((str(line.item_id), Decimal(str(line.net_quantity_g)), line.is_seasoning) for line in lines)


def validate_precision(data, kind):
    """在预览阶段拒绝数据库无法精确保存的数值，避免确认时溢出或隐式舍入。"""
    for key, value in data.items():
        if not isinstance(value, Decimal):
            continue
        scale, total = (3, 12)
        if key in {"edible_rate", "loss_rate"}:
            scale, total = 5, 8
        elif key == "stock_unit_to_kg":
            scale, total = 6, 12
        elif key == "purchase_rounding_jin":
            scale, total = 3, 10
        elif key == "manual_purchase_price":
            scale, total = 2, 18
        if abs(value) >= Decimal(10) ** (total - scale) or value != value.quantize(Decimal(10) ** -scale):
            labels = dict(INGREDIENT_COLUMNS) if kind == "ingredient" else {"net_quantity_g": "每人净用量"}
            raise ValueError(f"{labels.get(key, key)}：超出存储范围或超过{scale}位小数")


class ArchiveService:
    @staticmethod
    def can_import(kind, user):
        required = {f"canteen_{kind}:{action}" for action in ("list", "create", "update")}
        return required.issubset(user.permissions)

    def require_import(self, kind, user):
        if not self.can_import(kind, user):
            raise AppException("导入需同时拥有该档案的查看、新增和修改权限", status_code=403)

    @staticmethod
    async def recipe_material_choices(session):
        # 沿用菜谱编辑页的租户共享食材目录，只提供启用食材的编号和名称。
        rows = await repository.all_ingredient_rows(session, limit=MAX_ROWS)
        return [(item.item_no, item.item_name) for _, item in rows]

    async def recipe_template(self, user):
        self.require_import("recipe", user)
        async with get_session_context() as session:
            materials = await self.recipe_material_choices(session)
        return build_archive("recipe", recipe_materials=materials)

    async def prepare(self, session, kind, content, user, *, lock=False):
        self.require_import(kind, user)
        tables, errors = parse_archive(kind, content)
        title = SHEETS[kind][0][0]
        rows = tables[title]
        key = "recipe_name" if kind == "recipe" else "item_no"
        names = {row[key] for row in rows}
        numbers = {row["item_no"] for row in (tables.get("配方明细", []) if kind == "recipe" else rows)}
        materials = await store.materials(session, numbers, lock=lock)
        targets = await store.records(session, kind, user, action="update", names=names, lock=lock)
        occupied = await store.occupied(session, kind, names)
        item_numbers = {item.id: number for number, item in materials.items()}
        existing = {
            (row.recipe_name if kind == "recipe" else item_numbers.get(row.item_id)): row
            for row in targets
        }
        new_ingredient_ids = {
            materials[row["item_no"]].id for row in rows
            if kind == "ingredient" and row["item_no"] in materials and row["item_no"] not in occupied
        }
        eligible_ingredient_ids = set()
        if new_ingredient_ids:
            eligible_ingredient_ids = {
                item.id for item in await ingredient_material_items(session, user, item_ids=new_ingredient_ids)
            }
        old_lines = await store.recipe_lines(session, {row.id for row in targets}) if kind == "recipe" else []
        previous_lines = defaultdict(list)
        for line in old_lines:
            previous_lines[line.recipe_id].append(line)
        profiles = (
            await store.ingredient_rows(session, {item.id for item in materials.values()}, lock=lock)
            if kind == "recipe" else {}
        )
        operations, changes = [], []
        line_groups = {}
        for line in tables.get("配方明细", []):
            if line["recipe_name"] not in names:
                errors.append(error("配方明细", line["_row"], "菜谱名称未在菜谱基本信息中声明"))
            line_groups.setdefault(line["recipe_name"], []).append(line)
        for row in rows:
            name, row_no = row[key], row["_row"]
            target = existing.get(name)
            if name in occupied and target is None:
                errors.append(error(title, row_no, "存在同名记录，但不在当前可查看和修改范围内"))
                continue
            try:
                if kind == "ingredient":
                    item = materials.get(name)
                    if item is None:
                        raise ValueError(f"物料编号“{name}”不存在，请先维护库存物料")
                    if target is None and item.id not in eligible_ingredient_ids:
                        raise ValueError(f"物料编号“{name}”须为数据范围内分类为“食堂食材”的启用物料")
                    data = {k: v for k, v in row.items() if k not in {"_row", "item_no"}}
                    data["item_id"] = item.id
                    if data.get("manual_purchase_price") is not None:
                        if data["manual_purchase_price"] < 0:
                            raise ValueError("参考采购价不能小于0")
                        if data["stock_unit_to_kg"] <= 0:
                            raise ValueError("库存单位折合千克必须大于0")
                        data["manual_purchase_price"] = (
                            data["manual_purchase_price"] * data["stock_unit_to_kg"]
                        ).quantize(Decimal("0.01"))
                    validate_precision(data, kind)
                    data["is_whole_package_purchase"] = (
                        getattr(target, "is_whole_package_purchase", False) if target is not None
                        else getattr(item, "unit_code", None) in PACKAGE_UNIT_CODES
                    )
                    payload = IngredientProfileImport.model_validate(data)
                else:
                    details = []
                    for sort_no, line in enumerate(line_groups.get(name, []), 1):
                        item = materials.get(line["item_no"])
                        if item is None:
                            errors.append(error("配方明细", line["_row"], f"物料编号“{line['item_no']}”不存在，请先维护库存物料"))
                            continue
                        if item.id not in profiles:
                            errors.append(error("配方明细", line["_row"], f"物料编号“{line['item_no']}”尚未维护食材营养档案"))
                            continue
                        detail = {k: v for k, v in line.items() if k not in {"_row", "item_no", "recipe_name"}}
                        detail.update(item_id=item.id, sort_no=sort_no)
                        try:
                            validate_precision(detail, kind)
                            # 单行校验提供准确的工作表和行号。
                            details.append(RecipeIngredientWrite.model_validate(detail))
                        except (ValueError, ValidationError) as exc:
                            errors.append(error("配方明细", line["_row"], self.validation_message(exc)))
                    data = {k: v for k, v in row.items() if k != "_row"}
                    payload = RecipeWrite.model_validate({
                        **data, "target_group": "both", "sort_no": target.sort_no if target else 0,
                        "ingredients": details,
                    })
                    previous = previous_lines[target.id] if target else []
                    changed_formula = bool(details) and formula(previous) != formula(details)
                    payload.is_formula_confirmed = bool(target and target.is_formula_confirmed and not changed_formula)
                operations.append((target, payload))
                change = {
                    "sheet": title,
                    "row": row_no,
                    "name": name,
                    "action": "更新" if target else "新增",
                    "formula_status": (
                        "已确认" if payload.is_formula_confirmed else "待校准"
                    ) if kind == "recipe" else "",
                }
                if kind == "recipe":
                    change["formula_line_count"] = len(details) if details or target is None else None
                changes.append(change)
            except (ValueError, InvalidOperation) as exc:
                errors.append(error(title, row_no, self.validation_message(exc)))
        snapshot = {
            "targets": [row.model_dump(mode="json") for row in targets],
            "materials": [
                {"id": str(row.id), "item_no": row.item_no,
                 "is_active": row.is_active, "updated_at": str(row.updated_at)}
                for row in materials.values()
            ],
            "lines": [row.model_dump(mode="json") for row in old_lines],
            "profiles": [row.model_dump(mode="json") for row in profiles.values()],
        }
        if kind == "recipe":
            snapshot["recipe_archive_version"] = RECIPE_ARCHIVE_VERSION
        result = {
            "changes": changes,
            "errors": errors,
            "created": sum(c["action"] == "新增" for c in changes),
            "updated": sum(c["action"] == "更新" for c in changes),
        }
        return operations, result, digest(snapshot)

    @staticmethod
    def validation_message(exc):
        if isinstance(exc, InvalidOperation):
            return "数值超出范围或精度，请按模板填写"
        if isinstance(exc, ValidationError):
            from .archive_excel import LINE_COLUMNS, RECIPE_COLUMNS
            labels = dict(INGREDIENT_COLUMNS + LINE_COLUMNS + RECIPE_COLUMNS)
            messages = []
            for entry in exc.errors():
                field = str(entry["loc"][-1]) if entry["loc"] else "内容"
                messages.append(f"{labels.get(field, field)}：格式、长度或取值范围不正确")
            return "；".join(messages)
        return str(exc)

    def claims(self, kind, content, user, state):
        return {
            "kind": kind,
            "file": hashlib.sha256(content).hexdigest(),
            "user": str(user.user_id),
            "tenant": user.tenant_schema,
            "state": state,
        }

    async def preview(self, kind, content, user):
        async with get_session_context() as session:
            _, result, state = await self.prepare(session, kind, content, user)
        result["token"] = ""
        if not result["errors"]:
            result["token"] = jwt.encode(
                {**self.claims(kind, content, user, state),
                 "aud": AUDIENCE, "exp": utc_now() + timedelta(minutes=15)},
                get_settings().jwt_secret, algorithm="HS256",
            )
        return result

    async def confirm(self, kind, content, token, user):
        try:
            claims = jwt.decode(
                token, get_settings().jwt_secret, algorithms=["HS256"],
                audience=AUDIENCE, options={"require": ["exp", "aud"]},
            )
        except jwt.InvalidTokenError as exc:
            raise AppException("导入预览已失效，请重新上传预览", status_code=409) from exc
        async with get_session_context() as session:
            try:
                await store.lock_import(session, user.tenant_schema)
                operations, result, state = await self.prepare(session, kind, content, user, lock=True)
                if result["errors"] or any(claims.get(k) != v for k, v in self.claims(kind, content, user, state).items()):
                    raise AppException("文件或目标数据已变化，请重新预览后确认", status_code=409)
                for target, payload in operations:
                    is_new = target is None
                    data = payload.model_dump(exclude={"ingredients"} if kind == "recipe" else set())
                    if kind == "ingredient":
                        data["is_nutrition_complete"] = all(data.get(k) is not None for k in NUTRIENT_KEYS)
                    if target is None:
                        model = CanRecipe if kind == "recipe" else CanIngredientProfile
                        target = model(**data, created_by=user.user_id, updated_by=user.user_id)
                    else:
                        for key, value in data.items():
                            setattr(target, key, value)
                        target.updated_at = utc_now()
                        target.updated_by = user.user_id
                    if kind == "recipe":
                        if (is_new or payload.ingredients) and not payload.is_formula_confirmed:
                            target.formula_source = "manual"
                        lines = [
                            CanRecipeIngredient(
                                **line.model_dump(), recipe_id=target.id,
                                created_by=user.user_id, updated_by=user.user_id,
                            )
                            for line in payload.ingredients
                        ] or None
                        await repository.save_recipe(session, target, lines)
                    else:
                        await repository.save_ingredient(session, target)
                await session.commit()
            except IntegrityError as exc:
                await session.rollback()
                raise AppException("档案发生并发变更，本批次未写入，请重新预览", status_code=409) from exc
            except Exception:
                await session.rollback()
                raise
        return {"created": result["created"], "updated": result["updated"]}

    async def export(self, kind, query, user):
        async with get_session_context() as session:
            rows = await store.records(session, kind, user, action="export", query=query)
            if len(rows) > MAX_ROWS:
                raise AppException(f"导出超过{MAX_ROWS}条，请缩小筛选范围")
            if kind == "ingredient":
                items = await repository.items_by_ids(session, {row.item_id for row in rows})
                data = []
                for row in rows:
                    value = row.model_dump()
                    value.update(item_no=items[row.item_id].item_no, item_name=items[row.item_id].item_name)
                    if row.manual_purchase_price is not None:
                        if row.stock_unit_to_kg <= 0:
                            raise AppException("存在无效的库存单位换算系数，请先维护食材档案")
                        value["manual_purchase_price"] = row.manual_purchase_price / row.stock_unit_to_kg
                    data.append(value)
                return build_archive(kind, {"食材营养档案": data})
            lines = await store.recipe_lines(session, {row.id for row in rows})
            if len(lines) > MAX_ROWS:
                raise AppException(f"配方明细超过{MAX_ROWS}条，请缩小筛选范围")
            items = await repository.items_by_ids(session, {line.item_id for line in lines})
            if any(line.item_id not in items for line in lines):
                raise AppException("配方引用了已删除物料，请先修正配方后导出")
            profiles = await store.ingredient_rows(session, set(items))
            names = {row.id: row.recipe_name for row in rows}
            grouped_lines = defaultdict(list)
            for line in lines:
                grouped_lines[line.recipe_id].append(line)
            main = []
            for row in rows:
                nutrients, _ = recipe_nutrients([
                    {"net_quantity_g": line.net_quantity_g,
                     "profile": profiles[line.item_id].model_dump() if line.item_id in profiles else None}
                    for line in grouped_lines[row.id]
                ])
                main.append({**row.model_dump(), "energy_kcal": nutrients.get("energy_kcal")})
            details = [
                {**line.model_dump(), "recipe_name": names[line.recipe_id],
                 "item_no": items[line.item_id].item_no, "item_name": items[line.item_id].item_name}
                for line in lines
            ]
            materials = await self.recipe_material_choices(session) if self.can_import(kind, user) else None
            return build_archive(kind, {"菜谱基本信息": main, "配方明细": details}, recipe_materials=materials)


archive_service = ArchiveService()
