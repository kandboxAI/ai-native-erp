"""收费标准导入：复用教务模板解析及收费标准公开业务服务。"""
from decimal import Decimal, InvalidOperation
import re
from pydantic import ValidationError
from app.auth.scope_filters import resolve_write_org_id
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from .fee_repository import fee_repository as repository
from .fee_service import service, PERM_FEE_STANDARD_WRITE
from .fee_schemas import FeeStandardWithScopeCreate, FeeStandardWithScopeUpdate
from .import_excel import parse_import_workbook
from .import_models import EducationImportError, EducationImportResult


async def import_standards(content, filename, user, allow_update_existing=False):
    if PERM_FEE_STANDARD_WRITE not in user.permissions:
        raise AppException("缺少收费标准维护权限", 403)
    org_id = resolve_write_org_id(user, None, PERM_FEE_STANDARD_WRITE)
    rows, errors = parse_import_workbook("feeStructure", content, filename)
    result = EducationImportResult(entity="feeStructure", rows=len(rows), errors=errors)
    invalid = {error.row for error in errors}
    seen = set()
    for row_no, values in rows:
        if row_no in invalid:
            continue
        try:
            values = dict(values)
            name = str(values.get("standard_name") or "").strip()
            if name in seen:
                raise AppException("文件中标准名称重复，请每个标准只保留一行")
            seen.add(name)
            price = Decimal(str(values.get("unit_price")))
            if not price.is_finite() or price < 0 or price != price.quantize(Decimal("0.01")):
                raise AppException("单价必须为非负金额，最多两位小数")
            values["unit_price"] = price
            major_text = str(values.pop("major_names", "") or "").strip()
            major_ids = []
            async with get_session_context() as session:
                majors = await repository.import_major_options(session, org_id) if major_text else []
                for token in filter(None, re.split(r"[、,，;；]", major_text)):
                    token = token.strip()
                    found = [row.id for row in majors if token in {row.major_no, row.major_name}]
                    if len(found) != 1:
                        raise AppException(f"专业“{token}”不存在、重名或不属于当前机构，请使用专业编号")
                    major_ids.append(found[0])
                matches = await repository.import_standard_match(session, org_id, name)
                prior_scope = await repository.standard_scope(session, matches[0].id) if len(matches) == 1 and allow_update_existing else None
            if len(matches) > 1:
                raise AppException("已有多个同名标准，请先在页面修正名称后再导入")
            if matches and not allow_update_existing:
                raise AppException("同名收费标准已存在；本次为仅新增模式")
            values["major_ids"] = major_ids
            values["org_id"] = org_id
            from .fee_standard_scope import target_ids
            values["class_ids"] = list(target_ids(prior_scope, "class_id"))
            values["student_ids"] = list(target_ids(prior_scope, "student_id"))
            values["treatment_group_id"] = getattr(prior_scope, "treatment_group_id", None)
            for field in ("grade_level", "cohort", "priority"):
                if values.get(field) is None:
                    values[field] = getattr(prior_scope, field, None) if prior_scope else None
            values["priority"] = values["priority"] or 0
            body = FeeStandardWithScopeCreate.model_validate(values)
            if matches:
                await service.fee_standard_update(matches[0].id, FeeStandardWithScopeUpdate.model_validate(body.model_dump()), user)
                result.updated += 1
            else:
                await service.fee_standard_create(body, user)
                result.created += 1
        except (AppException, ValidationError, InvalidOperation) as exc:
            message = exc.message if isinstance(exc, AppException) else (
                "；".join(error["msg"] for error in exc.errors(include_input=False)) if isinstance(exc, ValidationError)
                else "单价格式无效")
            result.errors.append(EducationImportError(row=row_no, message=message))
    result.failed = len({error.row for error in result.errors})
    result.rows = len({row_no for row_no, _ in rows} | {error.row for error in result.errors if error.row > 1})
    return result
