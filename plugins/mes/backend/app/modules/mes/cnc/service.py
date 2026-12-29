"""询价业务动作；文件、身份和权限复用底座公开能力。"""

import asyncio
import hashlib
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
from pydantic import ValidationError

from app.auth.scope_filters import resolve_write_org_id
from app.core.exceptions import AppException
from app.modules.user_profile.public import require_same_department, same_department_ids
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.files.storage import get_storage
from app.modules.file.service import register_file_access, register_file_scene, service as files
from ..archive_service import archive_service
from .artifacts import artifact_path, ocr_artifact_names
from .config import settings
from ..drawing_formats import MAX_DRAWING_BYTES, analysis_kind, content_type, upload_limit, validate_content
from .native_cad import binding_kind, input_kind, validate_pair
from .drafts import analysis_plan, apply_draft
from .pdf_groups import process_pdf
from .models import CncPart, CncDrawingFile, CncQuote, CncAnalysisJob
from .material_ai import select_material
from .observability import event, error_metadata
from .pricing import calculate_quote, IncompleteQuote
from .process_catalog import is_stock_cutting, process_catalog
from .repository import repository as repo, LIST, MANAGE, ANALYZE, APPROVE, RULES
from .rules import ManualFieldsEdit, RuleConfig, archive_rules, apply_rules, apply_stock_rule, preserve_sources, same_value, model_dimensions
from .schemas import Specs, Operation, AnalysisRequest
from .weight import estimate_weight, material_removal
from .quote_review import quote_alerts
from ..process_matching import matching_catalog, analysis_matches,canonical_operations, validate_rule_bindings, archive_category

SCENE = "mes_cnc_drawing"
register_file_scene(
    SCENE,
    kinds={"document", "other"},
    max_bytes=MAX_DRAWING_BYTES,
    max_count=3,
    extra_content_types={"application/step": "step"},
)


def check_version(part, version):
    if part.version_no != version:
        raise AppException("数据已更新，请重新加载后修改", 409)


def linked_review_operation(analysis, key, operations):
    link = analysis.get("process_review_bindings", {}).get(key) or {}
    return next((
        operation for operation in operations
        if operation.process_id and str(operation.id) == link.get("operation_id")
        and str(operation.process_id) == link.get("process_id")
    ), None)


def review_work_content(analysis, key):
    group, index = key.split(":")
    ai = analysis.get("ai", {})
    fields = {"requirement": "uncovered_requirements", "archive": "process_archive_issues"}
    entries = ai.get(fields[group]) or []
    if int(index) >= len(entries):
        raise AppException("待确认工序已变化，请重新加载报价", 409)
    item = entries[int(index)]
    if group == "requirement" and isinstance(item, str):
        return item[:1000]
    if group == "archive" and isinstance(item, dict):
        return (item.get("work_content") or item.get("operation_name") or "")[:1000]
    raise AppException("待确认工序已变化，请重新加载报价", 409)


def specs_data(part):
    return Specs.model_validate({key: getattr(part, key) for key in Specs.model_fields}).model_dump(
        mode="json"
    )


def operation_data(row):
    return Operation.model_validate(
        {
            key: (str(getattr(row, key,None)) if getattr(row, key,None) else None)
            if key in {"id", "source_job_id"}
            else getattr(row, key,None)
            for key in Operation.model_fields
        }
    ).model_dump(mode="json")


def quote_data(quote):
    return {
        "id": str(quote.id),
        "version_no": quote.version_no,
        "result": quote.result_snapshot,
        "approved_by": str(quote.approved_by) if quote.approved_by else None,
        "approved_name_snapshot": quote.approved_name_snapshot,
        "approved_at": quote.approved_at,
        "created_at": quote.created_at,
    }


def artifact_names(analysis):
    names = ocr_artifact_names(analysis)
    for document in analysis.get("documents", []):
        for page in document["pages"]:
            names.add(page["image"])
            names.update(view["image"] for view in page.get("detail_views", []))
    if analysis.get("geometry"):
        names.add(analysis["geometry"]["mesh"])
    return names


class CncService:
    async def process_options(self,identifier,user):
        async with get_session_context() as session:
            part=await repo.part(session,identifier,user,LIST)
            processes = await matching_catalog(session, part.org_id, user, LIST)
            return [dict(row, process_type_code=archive_category(row["process_name"])) for row in processes]

    async def part_data(self, session, part, user=None, *, detail=True):
        job = await repo.jobs(session, part.id)
        data = {
            "id": str(part.id),
            "org_id": str(part.org_id),
            "name": part.name,
            "quantity": part.quantity,
            "version_no": part.version_no,
            "created_at": part.created_at,
            "deleted_at": part.deleted_at,
            "job": {
                "id": str(job.id),
                "status_code": job.status_code,
                "stage": job.stage,
                "error": job.error,
                "updated_at": job.updated_at,
            }
            if job
            else None,
        }
        if detail:
            operations = [operation_data(row) for row in await repo.operations(session, part.id)]
            bindings = await repo.files(session, part.id)
            originals = {row.id: row for row in await files.list_for_business(session, SCENE, [part.id])}
            history = await repo.quotes(session, part.id)
            current = history[0] if history and history[0].version_no == part.version_no else None
            specs = Specs.model_validate(specs_data(part))
            data.update(
                from_sales=await repo.from_sales(session, part),
                specs=specs_data(part),
                operations=operations,
                analysis=part.analysis,
                model_dimensions=model_dimensions(part.analysis),
                weight_estimate=estimate_weight(specs, part.quantity, part.analysis.get("geometry")),
                material_removal=material_removal(specs, part.analysis.get("geometry")),
                quote_alerts=quote_alerts(specs, [Operation.model_validate(op) for op in operations], part.analysis),
                files=[
                    {
                        "id": str(row.id),
                        "name": originals[row.attachment_id].original_file_name,
                        "kind": row.kind_code,
                        "size": originals[row.attachment_id].file_size,
                        "sha256": row.sha256,
                    }
                    for row in bindings
                    if row.attachment_id in originals
                ],
                quote=dict(quote_data(current), can_approve=user is not None and not current.approved_by and APPROVE in user.permissions
                           and bool(await same_department_ids(session, user.user_id, [current.created_by]))) if current else None,
                quote_history=[quote_data(row) for row in history],
            )
        return data

    async def listing(self, user, deleted=False, search="", page=1, page_size=200):
        async with get_session_context() as session:
            return [
                await self.part_data(session, row, user, detail=False)
                for row in await repo.parts(session, user, deleted, search, page, page_size)
            ]

    async def detail(self, identifier, user, *, status_only=False):
        async with get_session_context() as session:
            part = await repo.part(session, identifier, user)
            return await self.part_data(session, part, user, detail=not status_only)

    async def prepare_uploads(self, uploads):
        if not 1 <= len(uploads) <= 3:
            raise AppException("请选择 1 至 3 份文件", 422)
        prepared, kinds = [], set()
        for upload in uploads:
            filename = Path(upload.filename or "").name[:200]
            kind = binding_kind(analysis_kind(filename), filename)
            if kind in kinds:
                raise AppException("每种原件只允许一份", 422)
            content = await upload.read(upload_limit(filename) + 1)
            validate_content(filename, content)
            kinds.add(kind)
            prepared.append((filename, kind, content))
        return prepared

    async def upload_tickets(self, prepared, tickets, user):
        for filename, kind, content in prepared:
            tickets.append(
                await files.upload_bytes(
                    scene_code=SCENE,
                    file_name=filename,
                    content_type=content_type(filename),
                    content=content,
                    user=user,
                )
            )

    async def bind_uploads(self, session, part, prepared, tickets, user, start_sort=0):
        await files.bind(
            session,
            [UUID(ticket["id"]) for ticket in tickets],
            user=user,
            org_id=part.org_id,
            scene_code=SCENE,
            business_type_code=SCENE,
            business_id=part.id,
            start_sort=start_sort,
        )
        for ticket, (_, kind, content) in zip(tickets, prepared, strict=True):
            repo.add(
                session,
                CncDrawingFile(
                    part_id=part.id,
                    org_id=part.org_id,
                    attachment_id=UUID(ticket["id"]),
                    kind_code=kind,
                    sha256=hashlib.sha256(content).hexdigest(),
                    created_by=user.user_id,
                    updated_by=user.user_id,
                ),
            )
        await session.flush()

    def add_job(self, session, part, kinds, body, user):
        try:
            plan = analysis_plan(kinds, body, settings())
        except ValueError as error:
            raise AppException(str(error), 422) from error
        job = CncAnalysisJob(
            part_id=part.id,
            org_id=part.org_id,
            auth_user_id=user.auth_user_id,
            is_use_ai=plan["use_ai"],
            is_use_ocr=plan["use_ocr"],
            created_by=user.user_id,
            updated_by=user.user_id,
        )
        repo.add(session, job)
        return job

    async def revise_files(self, identifier, version, uploads, remove_ids, cloud_allowed, user):
        prepared = await self.prepare_uploads(uploads)
        tickets, retired = [], []
        try:
            async with get_session_context() as session:
                part = await repo.part(session, identifier, user, MANAGE, lock=True)
                check_version(part, version)
                await repo.part(session, identifier, user, LIST)
                await repo.part(session, identifier, user, ANALYZE)
                if await repo.active(session, identifier):
                    raise AppException("解析中，请等当前任务结束后再更新图纸", 409)
                if await repo.from_sales(session, part):
                    raise AppException("请在来源销售询价中修改图纸，避免核价依据不一致", 409)
                history = await repo.quotes(session, identifier)
                if history and history[0].version_no == version and history[0].approved_by:
                    raise AppException("当前报价已审核，不能直接更新图纸", 409)
                bindings = await repo.files(session, identifier)
                originals = {row.id: row for row in await files.list_for_business(
                    session, SCENE, [identifier], scene_code=SCENE
                )}
                removed = [row for row in bindings if row.id in remove_ids]
                if len(removed) != len(remove_ids):
                    raise AppException("原件已变化，请重新加载", 409)
                combined = list(prepared)
                for row in bindings:
                    if row.id in remove_ids:
                        continue
                    original = originals.get(row.attachment_id)
                    if not original:
                        raise AppException("保留的原件不可用，请重新选择", 409)
                    normalized = binding_kind(row.kind_code, original.original_file_name)
                    if normalized != row.kind_code:
                        row.kind_code, row.updated_by = normalized, user.user_id
                    combined.append((original.original_file_name, normalized, None))
                if len(combined) > 3:
                    raise AppException("最多保留三份原件，请先选择要替换的文件", 422)
                if len({kind for _, kind, _ in combined}) != len(combined):
                    raise AppException("同类文件重复，请先选择要替换的原件", 422)
                validate_pair(combined)
                kinds = {input_kind(kind, name) for name, kind, _ in combined}
                self.add_job(session, part, kinds, AnalysisRequest(cloud_allowed=cloud_allowed), user)
                await self.upload_tickets(prepared, tickets, user)
                await repo.remove_files(session, removed)
                for row in removed:
                    retired.append(await files.remove_bound_reference(
                        session, row.attachment_id, org_id=part.org_id, scene_code=SCENE,
                        business_type_code=SCENE, business_id=part.id,
                    ))
                await self.bind_uploads(session, part, prepared, tickets, user, len(combined) - len(prepared))
                # 首次解析失败后单纯补件时，保留用户已保存的人工输入。
                if removed or part.analysis:
                    await repo.save_inputs(session, part, Specs().model_dump(), [], user)
                part.is_requirements_confirmed = False
                part.updated_by = user.user_id
                part.analysis = {}
                part.version_no += 1
                await session.flush()
                data = await self.part_data(session, part, user)
                await session.commit()
        except Exception:
            for ticket in tickets:
                await files.discard(UUID(ticket["id"]), user)
            raise
        for row in retired:
            try:
                await files.delete_storage_object(row)
            except Exception as error:
                event("drawing.cleanup_failed", level="ERROR", **error_metadata(error))
        return data

    async def pdf_groups(self, upload, user):
        resolve_write_org_id(user, None, MANAGE)
        (filename, kind, content), = await self.prepare_uploads([upload])
        if kind != "pdf":
            raise AppException("请选择 PDF 图纸", 422)
        return await asyncio.to_thread(process_pdf, content)

    async def create(self, uploads, name, quantity, user, *, pdf_pages=None):
        org_id = resolve_write_org_id(user, None, MANAGE)
        if not 1 <= quantity <= 1000000 or not 1 <= len(uploads) <= 3:
            raise AppException("数量须为正整数；可上传 PDF、模型和配套 STEP", 422)
        prepared = await self.prepare_uploads(uploads)
        validate_pair(prepared)
        if pdf_pages is not None:
            index = next((i for i, row in enumerate(prepared) if row[1] == "pdf"), None)
            if index is None:
                raise AppException("拆分时须上传 PDF 原件", 422)
            original, _, content = prepared[index]
            selected = await asyncio.to_thread(process_pdf, content, pdf_pages)
            model = next((Path(row[0]).stem for row in prepared if row[1] != "pdf"), None)
            filename = (model or Path(original).stem)[:196] + ".pdf"
            validate_content(filename, selected)
            prepared[index] = (filename, "pdf", selected)
        tickets = []
        try:
            await self.upload_tickets(prepared, tickets, user)
            async with get_session_context() as session:
                part = CncPart(
                    org_id=org_id,
                    name=(name.strip() or Path(prepared[0][0]).stem)[:200],
                    quantity=quantity,
                    created_by=user.user_id,
                    updated_by=user.user_id,
                )
                repo.add(session, part)
                await session.flush()
                await self.bind_uploads(session, part, prepared, tickets, user)
                data = await self.part_data(session, part, user)
                await session.commit()
                return data
        except Exception:
            for ticket in tickets:
                await files.discard(UUID(ticket["id"]), user)
            raise

    async def edit(self, identifier, body, user):
        async with get_session_context() as session:
            part = await repo.part(session, identifier, user, MANAGE, lock=True)
            check_version(part, body.version_no)
            await self._save_part_inputs(session, part, body, user)
            await session.commit()
            return await self.part_data(session, part, user)

    async def _save_part_inputs(self, session, part, body, user):
        old = specs_data(part)
        edited = body.specs.model_dump(mode="json")
        if edited["material"] != old["material"] and edited.get("material_rule_no") == old.get(
            "material_rule_no"
        ):
            edited["material_rule_no"] = None
            for key in ("density", "material_price"):
                if key in old.get("parameter_sources", {}) and same_value(edited.get(key), old.get(key)):
                    edited[key] = None
            if edited["material_price"] is None:
                edited["material_price_unit_code"] = "kg"
        specs = preserve_sources(
            old, edited, basis_fields=("material", "material_rule_no", "material_price_unit_code")
        )
        previous = {str(row.id): operation_data(row) for row in await repo.operations(session, part.id)}
        operations = [
            preserve_sources(
                previous.get(item.id, {}),
                item.model_dump(mode="json"),
                basis_fields=(
                    "name",
                    "process_id",
                    "machine",
                    "process_type_code",
                    "pricing_mode_code",
                    "quote_rule_no",
                ),
            )
            for item in body.operations
        ]
        operations=canonical_operations(operations,await matching_catalog(session,part.org_id,user,MANAGE,lock=True),strict=True)
        part.name, part.quantity = body.name.strip(), body.quantity
        if not part.name:
            raise AppException("零件名称不能为空", 422)
        saved_ids = await repo.save_inputs(session, part, specs, operations, user)
        part.version_no += 1
        return saved_ids

    async def create_process_and_bind(self, identifier, body, user):
        async with get_session_context() as session:
            part = await repo.part(session, identifier, user, MANAGE, lock=True)
            check_version(part, body.part.version_no)
            if await repo.active(session, part.id):
                raise AppException("请等待当前解析完成后再建档", 409)

            operations = list(body.part.operations)
            if body.review_key:
                if linked_review_operation(part.analysis, body.review_key, operations):
                    raise AppException("此加工要求已绑定工艺，请刷新后查看", 409)
                note = review_work_content(part.analysis, body.review_key)
                if len(operations) >= 100:
                    raise AppException("报价工序已达上限，请先整理当前工序", 422)
                existing_index = None
            else:
                existing_index = next((i for i, row in enumerate(operations) if row.id == body.operation_id), None)
                if existing_index is None:
                    raise AppException("待绑定工序已变化，请重新加载报价", 409)
                note = operations[existing_index].note

            rule_set, config = await repo.rules(session, user, RULES, lock=True, org_id=part.org_id)
            catalogue = await matching_catalog(session, part.org_id, user, MANAGE, lock=True)
            if existing_index is not None and any(
                item["id"] == operations[existing_index].process_id for item in catalogue
            ):
                raise AppException("该工序已绑定可用档案，请直接编辑工序", 409)

            external = body.pricing.mode == "external"
            process = await archive_service.save_in_session(session, "processes", dict(
                org_id=part.org_id,
                record_no=body.record_no,
                record_name=body.record_name,
                description=body.description,
                processing_type_code="outsourced" if external else "in_house",
                execution_kind_code=body.execution_kind_code,
                is_equipment_required=body.execution_kind_code in {"machine", "machine_inspection"},
                is_quality_required=body.is_quality_required,
            ), user)

            catalogue = await matching_catalog(session, part.org_id, user, RULES)
            archive = next((item for item in catalogue if item["id"] == process.id), None)
            if archive is None:
                raise AppException("新工艺不在当前账号的报价规则维护范围内", 403)
            initial = archive_rules([archive])
            entry = dict(id=body.operation_id or str(uuid4()), name=process.process_name,
                process_id=process.id, process_no_snapshot=process.process_no, note=note,
                pricing_mode_code=body.pricing.mode)
            if external:
                category = "external_processes"
                pricing = body.pricing
                by_area = pricing.price_unit_code == "m2"
                rule = initial.external_processes[0].model_copy(update=dict(
                    price_unit_code=pricing.price_unit_code, minimum_unit=pricing.minimum_unit,
                    weight_basis_code=pricing.weight_basis_code,
                    rate_per_m2=pricing.rate if by_area else None,
                    rate_per_kg=None if by_area else pricing.rate,
                ))
                entry.update(external_rate=pricing.rate, external_price_unit_code=pricing.price_unit_code,
                    external_minimum_unit=pricing.minimum_unit, external_weight_basis_code=pricing.weight_basis_code)
            else:
                category = "processes"
                pricing = body.pricing
                rule = initial.processes[0].model_copy(update=dict(
                    hourly_rate=pricing.hourly_rate, unit_hours=pricing.unit_hours
                ))
                entry.update(process_type_code=rule.process_type_code,
                    hourly_rate=rule.hourly_rate, unit_hours=rule.unit_hours)

            current_rules = getattr(config, category)
            try:
                RuleConfig.model_validate({
                    **config.model_dump(), category: [*current_rules, rule],
                })
            except ValidationError as error:
                raise AppException("报价规则无法追加，请检查规则数量或工艺绑定", 422) from error
            repo.append_rule(session, rule_set, category, rule, len(current_rules), user)
            rule_set.version_no += 1

            operation = Operation(**entry, quote_rule_no=rule.id)
            if existing_index is None:
                if is_stock_cutting(operation.name, operation.process_type_code):
                    operations.insert(0, operation)
                else:
                    operations.append(operation)
            else:
                operations[existing_index] = operation
            part_edit = body.part.model_copy(update=dict(
                operations=operations,
                specs=body.part.specs.model_copy(update={"is_requirements_confirmed": False}),
            ))
            saved_ids = await self._save_part_inputs(session, part, part_edit, user)
            operation_id = saved_ids[operation.id]
            links = dict(part.analysis.get("process_review_bindings", {}))
            link = {"operation_id": operation_id, "process_id": str(process.id)}
            if body.review_key:
                links[body.review_key] = link
            elif body.operation_id:
                for key, previous in links.items():
                    if previous["operation_id"] == body.operation_id:
                        links[key] = link
            if links:
                part.analysis = {**part.analysis, "process_review_bindings": links}
            await session.commit()
            return {"part": await self.part_data(session, part, user), "operation_id": operation_id}

    async def delete_or_restore(self, identifier, user, *, version=None, restore=False):
        async with get_session_context() as session:
            part = await repo.part(session, identifier, user, MANAGE, lock=True, deleted=restore)
            if restore:
                if part.deleted_at is None:
                    raise AppException("零件已经恢复", 409)
                part.deleted_at = part.deleted_by = None
                part.is_requirements_confirmed = False
            else:
                check_version(part, version)
                if await repo.active(session, part.id):
                    raise AppException("解析任务结束后才能删除零件", 409)
                part.deleted_at, part.deleted_by = utc_now(), user.user_id
            part.version_no += 1
            part.updated_by = user.user_id
            await session.commit()
            return await self.part_data(session, part, user, detail=False)

    async def rules(self, user, body=None, org_id=None):
        async with get_session_context() as session:
            row, config = await repo.rules(
                session, user, RULES if body else LIST, lock=body is not None, org_id=org_id
            )
            catalogue = await matching_catalog(session, row.org_id, user, RULES if body else LIST, lock=body is not None)
            if body:
                check_version(row, body.version_no)
                manual_only = isinstance(body, ManualFieldsEdit)
                incoming = body if manual_only else body.config
                if "fixed_lead_days" not in incoming.model_fields_set:
                    incoming.fixed_lead_days = config.fixed_lead_days
                fields = incoming.manual_fields
                if not manual_only and "manual_fields" not in body.config.model_fields_set:
                    body.config.manual_fields = config.manual_fields
                elif {f.id for f in config.manual_fields} - {f.id for f in fields}:
                    raise AppException("已保存的人工核价字段不能删除，请改为停用", 422)
                if manual_only:
                    config.fixed_lead_days = body.fixed_lead_days
                    config.manual_fields = fields
                    await repo.save_rules(session, row, config, user, manual_only=True)
                else:
                    validate_rule_bindings(body.config, catalogue)
                    archives = {str(p["id"]): p for p in catalogue}
                    for group in (body.config.processes, body.config.external_processes):
                        for rule in group:
                            rule.name = archives[str(rule.process_id)]["process_name"]
                    for rule in body.config.processes:
                        rule.process_type_code = archive_category(rule.name)
                    await repo.save_rules(session, row, body.config, user)
                    config = body.config
                row.version_no += 1
            await session.commit()
            return {
                "version_no": row.version_no,
                "config": config.model_dump(mode="json"),
                "process_catalog": process_catalog(),
                "manufacturing_processes": [dict(id=str(p["id"]), process_no=p["process_no"],
                    process_name=p["process_name"], processing_type_code=p["processing_type_code"],
                    process_type_code=archive_category(p["process_name"])) for p in catalogue],
            }

    async def fill_rules(self, identifier, body, user, *, adopt=False):
        async with get_session_context() as session:
            part = await repo.part(session, identifier, user, MANAGE, lock=True)
            check_version(part, body.version_no)
            record, config = await repo.rules(session, user, MANAGE, org_id=part.org_id)
            operations = [operation_data(row) for row in await repo.operations(session, part.id)]
            specs = specs_data(part)
            if adopt:
                if await repo.active(session, part.id):
                    raise AppException("请等待解析完成后再采用工艺", 409)
                ai = part.analysis.get("ai", {})
                if (
                    ai.get("planning_status") not in ("completed", "partial")
                    or not ai.get("operations")
                    or ai.get("estimate_quantity") != part.quantity
                ):
                    raise AppException("尚无可用工艺建议或数量已变化，请重新解析", 422)
                if any(not item.get("process_id") for item in ai["operations"]):
                    raise AppException("旧工艺建议未从正式工艺档案选择，请重新分析后采用",422)
                specs, operations, draft = apply_draft(
                    specs, [], part.analysis, part.analysis["artifact_job"], part.quantity
                )
            else:
                check_version(record, body.rules_version_no)
            catalogue=await matching_catalog(session,part.org_id,user,MANAGE,lock=True)
            operations=canonical_operations(operations,catalogue,strict=True,require_selected=adopt)
            if not adopt and body.is_stock_only:
                specs, summary = apply_stock_rule(specs, part.analysis, record.version_no)
                summary.update(unmatched_operations=[], material_match={"status": "not_requested"})
            else:
                validate_rule_bindings(config, catalogue)
                specs, operations, summary = apply_rules(
                    specs, operations, part.analysis, config, record.version_no
                )
            if adopt or summary["filled"]:
                specs["is_requirements_confirmed"] = False
                await repo.save_inputs(session, part, specs, operations, user)
                part.version_no += 1
            if adopt:
                matches = analysis_matches(operations, catalogue)
                part.analysis = {**part.analysis, "draft": draft, "rules": summary, "process_archive_matches": matches}
                try:
                    await session.flush()
                    quote = await self.make_quote(session, part, user)
                    pricing = {
                        "status": "completed",
                        "quote_id": str(quote.id),
                        "version_no": part.version_no,
                    }
                except IncompleteQuote as error:
                    pricing = {
                        "status": "incomplete",
                        "missing": error.missing,
                        "version_no": part.version_no,
                    }
                part.analysis = {**part.analysis, "pricing": pricing}
            await session.commit()
            data = await self.part_data(session, part, user)
            return data if adopt else {"part": data, "summary": summary}

    async def select_material(self, identifier, body, user):
        if not body.cloud_allowed:
            raise AppException("请确认允许发送本零件牌号、状态、毛坯尺寸及当前组织材料规则用于 AI 选材", 422)
        async with get_session_context() as session:
            part = await repo.part(session, identifier, user, ANALYZE)
            await repo.part(session, identifier, user, MANAGE)
            check_version(part, body.version_no)
            if await repo.active(session, part.id):
                raise AppException("请等待解析完成后再进行 AI 选材", 409)
            if part.material_rule_no:
                raise AppException("当前已手动指定材料规则，请先清除手选绑定再进行 AI 选材", 422)
            record, rules = await repo.rules(session, user, ANALYZE, org_id=part.org_id)
            rule_version = record.version_no
            analysis = dict(part.analysis)
            specs, stock_summary = apply_stock_rule(specs_data(part), analysis, rule_version)
            await session.commit()
        # 模型调用不占用数据库事务；返回后沿用输入版本校验，避免覆盖期间修改的参数。
        try:
            selection = await asyncio.to_thread(select_material, specs, rules, rule_version)
        except (ValueError, KeyError, httpx.HTTPError) as error:
            event("ai.material_failed", level="ERROR", **error_metadata(error))
            raise AppException("AI 选材未完成，请检查模型配置后重试，或手动选择材料规则", 502) from error
        async with get_session_context() as session:
            part = await repo.part(session, identifier, user, ANALYZE, lock=True)
            await repo.part(session, identifier, user, MANAGE)
            check_version(part, body.version_no)
            if await repo.active(session, part.id):
                raise AppException("已有解析任务开始，请等待完成后再选材", 409)
            record, rules = await repo.rules(session, user, ANALYZE, org_id=part.org_id)
            if record.version_no != rule_version:
                raise AppException("材料规则已更新，请重新 AI 选材", 409)
            analysis = {**part.analysis, "material_selection": selection}
            # 单独选材不补工序费率，也不改变已有工艺。
            specs, _, summary = apply_rules(specs, [], analysis, rules, rule_version)
            summary["filled"] = stock_summary["filled"] + summary["filled"]
            summary["skipped"] = stock_summary["skipped"] + summary["skipped"]
            operations = [operation_data(row) for row in await repo.operations(session, part.id)]
            if summary["filled"]:
                specs["is_requirements_confirmed"] = False
                await repo.save_inputs(session, part, specs, operations, user)
            part.analysis = {**analysis, "material_rule_result": summary}
            part.version_no += 1
            part.updated_by = user.user_id
            await session.commit()
            return {"part": await self.part_data(session, part, user), "selection": selection, "summary": summary}

    async def make_quote(self, session, part, user):
        specs = Specs.model_validate(specs_data(part))
        operations = [
            Operation.model_validate(operation_data(row)) for row in await repo.operations(session, part.id)
        ]
        missing = [f"{op.name}：请从现有正式工艺档案选择" for op in operations if not op.process_id]
        if missing:
            raise IncompleteQuote(missing)
        catalogue = await matching_catalog(session, part.org_id, user, MANAGE, lock=True)
        canonical_operations([op.model_dump(mode="json") for op in operations], catalogue, require_selected=True)
        geometry = part.analysis.get("geometry") or {}
        preview_only = geometry.get("preview_only") is True
        verified_geometry = {} if preview_only else geometry
        net_volume = verified_geometry.get("volume_mm3")
        result = calculate_quote(
            specs,
            operations,
            part.quantity,
            net_volume_mm3=net_volume,
            surface_area_mm2=verified_geometry.get("area_mm2"),
        )
        result["weight_estimate"] = estimate_weight(specs, part.quantity, geometry)
        result["material_removal"] = material_removal(specs, geometry)
        uncovered = [
            item for index, item in enumerate(part.analysis.get("ai", {}).get("uncovered_requirements", []))
            if not linked_review_operation(part.analysis, f"requirement:{index}", operations)
        ]
        if uncovered:
            result.update(
                is_reference=True,
                uncovered_requirements=uncovered,
                warnings=[f"{item}；该要求未自动计入，请报价人员核对并调整。" for item in uncovered],
            )
        alerts = quote_alerts(specs, operations, part.analysis)
        if alerts:
            result["is_reference"] = True
            result.setdefault("warnings", []).extend(alerts)
        if preview_only:
            result["is_reference"] = True
            result.setdefault("warnings", []).append(
                "三维模型仅供预览。本参考报价依据图纸及填写的毛坯、材料和工序参数，未使用模型净体积或表面积。"
            )
        if part.analysis.get("geometry_fallback"):
            result["is_reference"] = True
            result.setdefault("warnings", []).append(part.analysis["geometry_fallback"])
        if net_volume is not None and specs.stock_length * specs.stock_width * specs.stock_height < net_volume:
            raise IncompleteQuote(["毛坯体积小于 CAD 净体积，请核实毛坯尺寸"])
        originals = {row.id: row for row in await files.list_for_business(session, SCENE, [part.id])}
        bindings = await repo.files(session, part.id)
        row = CncQuote(
            part_id=part.id,
            org_id=part.org_id,
            version_no=part.version_no,
            inputs_snapshot={
                "name": part.name,
                "specs": specs_data(part),
                "operations": [item.model_dump(mode="json") for item in operations],
                "analysis_job": part.analysis.get("artifact_job"),
                "uncovered_requirements": uncovered,
                "model_dimensions": model_dimensions(part.analysis),
                "files": [
                    {"name": originals[item.attachment_id].original_file_name, "sha256": item.sha256}
                    for item in bindings
                    if item.attachment_id in originals
                ],
            },
            result_snapshot=result,
            unit_price=result["unit_price"],
            total_price=result["total_price"],
            created_by=user.user_id,
            updated_by=user.user_id,
        )
        repo.add(session, row)
        return row

    async def evaluate(self, identifier, user):
        async with get_session_context() as session:
            part = await repo.part(session, identifier, user, MANAGE, lock=True)
            quote = await self.make_quote(session, part, user)
            await session.commit()
            return quote_data(quote)

    async def approve(self, identifier, user):
        async with get_session_context() as session:
            quote = await repo.quote(session, identifier)
            # 所有写动作统一先锁零件，避免与核价及异步解析形成反向锁序。
            part = await repo.part(session, quote.part_id, user, APPROVE, lock=True)
            history = await repo.quotes(session, part.id)
            if not history or history[0].id != quote.id or quote.version_no != part.version_no:
                raise AppException("报价已过期，请重新核算", 409)
            if await repo.active(session, part.id):
                raise AppException("解析结束并复核后才能审核报价", 409)
            if not part.is_requirements_confirmed:
                raise AppException("请先确认制造要求、工艺和核价参数，再保存并核算", 422)
            if quote.approved_by:
                raise AppException("该报价已经审核", 409)
            await require_same_department(session, quote.created_by, user.user_id)
            quote.approved_by, quote.approved_at, quote.updated_by = user.user_id, utc_now(), user.user_id
            quote.approved_name_snapshot = user.display_name or str(user.user_id)
            await session.commit()
            return quote_data(quote)

    async def queue(self, identifier, body, user):
        async with get_session_context() as session:
            part = await repo.part(session, identifier, user, ANALYZE, lock=True)
            if await repo.active(session, part.id):
                raise AppException("该零件已有解析任务", 409)
            bindings = await repo.files(session, part.id)
            kinds = {item.kind_code for item in bindings}
            if kinds.intersection({"source", "drawing"}):
                originals = await files.list_for_business(session, SCENE, [part.id])
                ids = {item.attachment_id for item in bindings if item.kind_code in {"source", "drawing"}}
                kinds.update(input_kind("source", row.original_file_name) for row in originals if row.id in ids)
            job = self.add_job(session, part, kinds, body, user)
            await session.commit()
            return {"job_id": str(job.id)}

    async def reconcile(self, identifier, user):
        async with get_session_context() as session:
            job = await repo.job(session, identifier)
            if job is None:
                raise AppException("任务不存在", 404)
            await repo.part(session, job.part_id, user, ANALYZE, lock=True)
            job = await repo.job(session, identifier, lock=True)
            if job.status_code == "running" and job.lease_expires_at and job.lease_expires_at < utc_now():
                job.status_code, job.stage = "failed", "解析已中断，可重试"
                job.error, job.updated_at = "处理进程中断；已有结果保留", utc_now()
                await session.commit()
            if job.status_code in {"queued", "running"}:
                raise AppException("任务仍在等待或处理中，请稍后查看", 409)
            return {"status_code": job.status_code}

    async def cancel(self, identifier, user):
        async with get_session_context() as session:
            job = await repo.job(session, identifier)
            if job is None:
                raise AppException("任务不存在", 404)
            # 与报价写回保持相同的加锁顺序。
            await repo.part(session, job.part_id, user, ANALYZE, lock=True)
            await repo.part(session, job.part_id, user, MANAGE)
            job = await repo.job(session, identifier, lock=True)
            if job.status_code in {"queued", "running"}:
                job.status_code, job.stage = "cancelled", "报价已终止，可重新生成"
                job.error, job.lease_expires_at = None, None
                job.updated_at, job.updated_by = utc_now(), user.user_id
                await session.commit()
            return {"status_code": job.status_code}

    async def ocr_export(self, identifier, user):
        from .artifacts import ocr_zip

        async with get_session_context() as session:
            part = await repo.part(session, identifier, user)
            if not ocr_artifact_names(part.analysis):
                raise AppException("尚未生成文档解析产物", 404)
            output = settings().storage / str(part.id) / str(UUID(part.analysis["artifact_job"]))
            return ocr_zip(part.analysis, output)

    async def file_content(self, identifier, user):
        # 文件 ID 本身不是权限凭证；先定位父零件，再通过 L1 读取已绑定原件。
        async with get_session_context() as session:
            from .file_repository import drawing_file

            binding = await drawing_file(session, identifier)
            part = await repo.part(session, binding.part_id, user)
            originals = await files.list_for_business(session, SCENE, [part.id])
            original = next((row for row in originals if row.id == binding.attachment_id), None)
            if original is None:
                raise AppException("图纸原件不存在", 404)
            content = await get_storage(original.storage_backend).read(
                original.storage_key, max_bytes=MAX_DRAWING_BYTES
            )
            if hashlib.sha256(content).hexdigest() != binding.sha256:
                raise AppException("原件内容已变化，请重新上传", 409)
            return content, original.content_type, original.original_file_name

    async def artifact(self, identifier, filename, user):
        async with get_session_context() as session:
            part = await repo.part(session, identifier, user)
            if filename not in artifact_names(part.analysis):
                raise AppException("解析产物不存在", 404)
            output = settings().storage / str(part.id) / str(UUID(part.analysis["artifact_job"]))
            path = artifact_path(output, filename)
            if not path.is_file():
                raise AppException("解析产物已不可用", 404)
            documents = part.analysis.get("documents", [])
        if filename.endswith(".png"):
            from .artifacts import legacy_pdf_preview
            return await asyncio.to_thread(legacy_pdf_preview, path, documents)
        return path

    async def export_context(self, identifier, user):
        async with get_session_context() as session:
            quote = await repo.quote(session, identifier)
            await repo.part(session, quote.part_id, user)
            return SimpleNamespace(
                id=str(quote.id),
                version_no=quote.version_no,
                inputs=quote.inputs_snapshot,
                result=quote.result_snapshot,
                approved_by=quote.approved_name_snapshot if quote.approved_by else None,
            )

    async def file_access(self, session, user, identifier):
        if LIST not in user.permissions:
            return False
        try:
            await repo.part(session, identifier, user)
        except AppException:
            return False
        return True


service = CncService()
register_file_access(SCENE, service.file_access)
