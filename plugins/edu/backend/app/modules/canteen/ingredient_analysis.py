"""食材建档后台编排。外部查询只发生在数据库事务之外。"""

import json
import logging
from datetime import timedelta
from hashlib import sha256

from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.education.settings import get_settings
from app.modules.system_setting.repository import repository as system_settings

from . import ingredient_analysis_repository as queue
from .ingredient_evidence import KELP_NAMES, can_apply_related_candidate, conflicting_preparation, missing_nutrients, preparation_codes
from .ingredient_source import IngredientSourceUnavailable, approval_for_url, known_fdc_translation, lookup_source
from .ingredient_web_source import read_label_text
from .nutrition import NUTRIENT_KEYS
from .purchase_units import PACKAGE_UNIT_CODES, stock_unit_weight
from .schemas import (
    IngredientAnalysisConfirmation, IngredientAnalysisContext, IngredientAnalysisResult,
    IngredientAnalysisSettings, IngredientProfileWrite,
)

SETTING_KEY = "canteen_ingredient_analysis"
logger = logging.getLogger(__name__)
_STAGE_ORDER = {"searching": 1, "checking": 2, "summarizing": 3}


async def _configuration(session):
    row = await system_settings.get_by_key(session, SETTING_KEY)
    if row is not None and row.is_active and row.setting_value:
        try:
            return IngredientAnalysisSettings.model_validate_json(row.setting_value)
        except ValidationError:
            pass
    return IngredientAnalysisSettings()


def _input(item):
    return item.item_name, item.specification, item.unit_code, item.unit_weight_kg


def _material_fingerprint(item):
    data = json.dumps(_input(item), ensure_ascii=False, default=str)
    return sha256(data.encode("utf-8")).hexdigest()


def _analysis_version(job):
    data = json.dumps(job.result_json, ensure_ascii=False, sort_keys=True)
    return sha256(data.encode("utf-8")).hexdigest()


def _approval(config, item):
    approval = config.approved_sources.get(item.item_name)
    if approval and (approval.specification or "") == (item.specification or ""):
        return approval
    return None


def _context(job):
    return IngredientAnalysisContext.model_validate(job.result_json.get("analysis_context", {}))


def _resolved_approval(config, item, context):
    saved = context.confirmed_source
    if saved is not None and saved.fingerprint == _material_fingerprint(item):
        return saved.approval
    return _approval(config, item)


def _result_data(result, item, context):
    return {
        **result.model_dump(mode="json"), "material_fingerprint": _material_fingerprint(item),
        "analysis_context": context.model_dump(mode="json"),
    }


def _keep_missing(result, profile):
    for key in NUTRIENT_KEYS:
        if getattr(profile, key) is not None:
            result.nutrients.pop(key, None)
            result.nutrient_evidence.pop(key, None)
            result.nutrient_issues.pop(key, None)
    return result


async def _attach_saved_profile(session, item_id, context):
    if context.requested and context.profile_id is None:
        profile = await queue.profile_for_analysis(session, item_id)
        if profile is not None:
            context.profile_id = profile.id


def _worker_configured(config, settings):
    available = (
        settings.canteen_fooddata_api_key or config.enable_china_food_composition
        or (config.web_nutrition_sources and settings.canteen_nutrition_search_api_key)
    )
    return bool(available) and all((
        settings.canteen_nutrition_llm_base_url, settings.canteen_nutrition_llm_api_key, settings.canteen_nutrition_llm_model,
    ))


def assess_result(result, item, approval):
    result.stock_unit_to_kg = stock_unit_weight(item.unit_code, item.specification, item.unit_weight_kg)
    if approval is not None:
        result.edible_rate = approval.edible_rate
    issues = []
    if result.message:
        issues.append(result.message)
    if not result.nutrients and result.candidates:
        if item.item_name in KELP_NAMES and not preparation_codes(item.specification or ""):
            issues.append("请选择实际采购的海带形态：鲜、干、泡发或盐渍")
        else:
            issues.append("已找到候选来源，请核对部位、规格、加工状态和计量口径")
    if (any(issue.reason == "range" for issue in result.nutrient_issues.values())
            or any(issue.reason == "range" for candidate in result.candidates for issue in candidate.nutrient_issues.values())):
        issues.append("部分项目原文为区间，请查看来源详情")
    if any(issue.reason == "conflict" for issue in result.nutrient_issues.values()):
        issues.append("部分项目来源数值不一致")
    if result.nutrients and missing_nutrients(result):
        issues.append("部分营养值缺失")
    if result.stock_unit_to_kg is None:
        issues.append("请补充每个库存单位的重量")
    if approval is None and result.nutrient_source:
        issues.append("请确认来源条目与实际食材一致")
    if any(evidence.source_url != result.source_url for evidence in result.nutrient_evidence.values()):
        issues.append("部分项目由其他来源补齐，请逐项复核")
    result.message = "；".join(issues)
    return result


async def run_due_jobs():
    now = utc_now()
    async with get_session_context() as session, session.begin():
        config = await _configuration(session)
        if config.enabled_from is None or config.enabled_from > now:
            return
        await queue.enqueue_new(session, config.enabled_from)
    settings = get_settings()
    if not _worker_configured(config, settings):
        return
    for _ in range(3):
        async with get_session_context() as session, session.begin():
            claimed = await queue.claim(session, utc_now())
            if claimed is None:
                return
            job_id, item_id, attempts, lease_until, context = claimed
            await _attach_saved_profile(session, item_id, context)
            item = await queue.material_for_analysis(session, item_id, config.enabled_from, context=context)
            item = item.model_copy() if item is not None else None
        await _process(
            job_id, item, attempts, config, settings, lease_until, context,
            report_stage=_stage_reporter(job_id, attempts, lease_until),
        )


def _stage_reporter(job_id, attempts, lease_until):
    last_stage = "searching"

    async def report(stage):
        nonlocal last_stage
        if _STAGE_ORDER[stage] <= _STAGE_ORDER[last_stage] or utc_now() >= lease_until:
            return
        try:
            async with get_session_context() as session, session.begin():
                job = await queue.job_for_result(session, job_id, attempts, lease_until)
                if job is not None:
                    job.result_json = {**job.result_json, "analysis_stage": stage}
        except SQLAlchemyError:
            logger.warning("食材建档任务阶段更新失败", exc_info=True)
            return
        last_stage = stage

    return report


async def _process(job_id, item, attempts, config, settings, lease_until, context=None, *, report_stage=None):
    context = context or IngredientAnalysisContext()
    approval = _resolved_approval(config, item, context) if item is not None else None
    result = IngredientAnalysisResult()
    upstream_failed = False
    if item is not None:
        try:
            submitted = approval_for_url(
                context.submitted_url, config, specification=item.specification, food_category=None,
            ) if context.submitted_url else None
            if context.requested_fingerprint and _material_fingerprint(item) != context.requested_fingerprint:
                result.message = "物料信息已变更，请按当前规格重新提交"
            elif context.submitted_url and submitted is None:
                result.message = "提交的网页来源当前不可用"
            else:
                result = await lookup_source(
                    settings, name=item.item_name, specification=item.specification, approval=approval,
                    enable_china_food_composition=config.enable_china_food_composition,
                    web_nutrition_sources=config.web_nutrition_sources, submitted_source=submitted, report_stage=report_stage,
                )
        except IngredientSourceUnavailable as exc:
            upstream_failed = True
            result.message = "营养数据源或分析服务暂不可用"
            result.search_diagnostics = exc.diagnostics

    if item is not None and not upstream_failed and report_stage:
        await report_stage("summarizing")

    async with get_session_context() as session, session.begin():
        job = await queue.job_for_result(session, job_id, attempts, lease_until)
        if job is None:
            return
        now = utc_now()
        current_config = await _configuration(session)
        if current_config.enabled_from is None or current_config.enabled_from > now:
            job.status_code = "pending"
            job.attempt_count -= 1
            job.next_attempt_at = now
            return
        await _attach_saved_profile(session, job.item_id, context)
        current = await queue.material_for_analysis(session, job.item_id, current_config.enabled_from, lock=True, context=context)
        if current is None or item is None:
            job.status_code = "skipped"
            return
        if (_input(current) != _input(item) or _resolved_approval(current_config, current, context) != approval
                or current_config.enable_china_food_composition != config.enable_china_food_composition
                or current_config.web_nutrition_sources != config.web_nutrition_sources):
            job.status_code = "pending"
            job.attempt_count = 0
            job.next_attempt_at = now
            return
        result = assess_result(result, current, None if context.requested else approval)
        if context.profile_id is not None:
            profile = await queue.profile_for_analysis(session, current.id, context.profile_id)
            if profile is None:
                job.status_code = "skipped"
                return
            if not context.review_all:
                _keep_missing(result, profile)
        job.updated_at = now
        job.result_json = _result_data(result, current, context)
        if upstream_failed:
            job.status_code = "failed" if attempts >= queue.MAX_ATTEMPTS else "pending"
            job.next_attempt_at = now + timedelta(minutes=5 * attempts)
        elif not context.requested and approval is not None and result.nutrient_source and not result.message:
            profile = IngredientProfileWrite(
                item_id=current.id, food_category=approval.food_category,
                edible_rate=result.edible_rate, stock_unit_to_kg=result.stock_unit_to_kg,
                nutrient_source=result.nutrient_source, **result.nutrients,
            )
            inserted = await queue.insert_profile_if_missing(session, {
                **profile.model_dump(),
                "is_nutrition_complete": True,
                "is_whole_package_purchase": current.unit_code in PACKAGE_UNIT_CODES,
            })
            job.status_code = "done" if inserted else "skipped"
        else:
            job.status_code = "review"


async def retry_job(user, job_id):
    now = utc_now()
    async with get_session_context() as session, session.begin():
        config = await _configuration(session)
        if config.enabled_from is None or config.enabled_from > now:
            raise AppException("当前租户尚未启用食材营养建档", status_code=409)
        job = await queue.job_for_retry(session, user, job_id)
        if job is None:
            raise AppException("未找到可重新分析的食材任务", status_code=404)
        if job.status_code not in ("review", "failed"):
            raise AppException("任务状态已变更，请刷新列表", status_code=409)
        job.status_code = "pending"
        job.attempt_count = 0
        job.next_attempt_at = now
        job.updated_at = now
        job.updated_by = user.user_id
        context = _context(job)
        context.requested_fingerprint = None
        context.submitted_url = None
        context.profile_id = None
        job.result_json = {"message": "已提交重新分析"}
        if context.requested or context.confirmed_source is not None:
            job.result_json = {**job.result_json, "analysis_context": context.model_dump(mode="json")}


async def _scoped_target(session, user, item_id, profile_id, *, lock=False):
    permission = "canteen_ingredient:update" if profile_id is not None else "canteen_ingredient:create"
    if permission not in user.permissions:
        raise AppException("没有食材营养档案维护权限", status_code=403)
    item = await queue.analysis_target(session, user, item_id, profile_id, permission, lock=lock)
    if item is None:
        raise AppException("未找到当前数据范围内的食材", status_code=404)
    return item


async def submit_analysis(user, item_id, profile_id, payload):
    async with get_session_context() as session, session.begin():
        item = await _scoped_target(session, user, item_id, profile_id)
        config = await _configuration(session)
        now = utc_now()
        result = None
        if payload.label_text:
            try:
                result = assess_result(read_label_text(payload.label_text), item, None)
            except ValueError as exc:
                raise AppException(str(exc), status_code=422) from None
            if profile_id is not None:
                profile = await queue.profile_for_analysis(session, item.id, profile_id)
                if profile is None:
                    raise AppException("当前食材营养档案已变更", status_code=409)
                _keep_missing(result, profile)
        else:
            if config.enabled_from is None or config.enabled_from > now:
                raise AppException("当前租户尚未启用食材营养建档", status_code=409)
            settings = get_settings()
            if not _worker_configured(config, settings):
                raise AppException("后台营养分析尚未配置可用的模型和来源", status_code=409)
            if payload.source_url:
                source = approval_for_url(payload.source_url, config, specification=item.specification, food_category=None)
                if source is None:
                    raise AppException("请选择已启用的数据源详情页或已配置的公开营养网页", status_code=422)
                if ((source.web_source_url and not settings.canteen_nutrition_search_api_key)
                        or (source.fdc_id and not settings.canteen_fooddata_api_key)):
                    raise AppException("提交的网页来源尚未配置服务凭据", status_code=409)
        job = await queue.job_for_item(session, item.id, create=True, lock=True)
        context = IngredientAnalysisContext(
            requested=True, review_all=payload.review_all, requested_fingerprint=_material_fingerprint(item), profile_id=profile_id,
            submitted_url=payload.source_url, confirmed_source=_context(job).confirmed_source,
        )
        # 用当前请求替换旧任务，租约校验会丢弃已经过时的后台结果。
        job.attempt_count = 0
        job.next_attempt_at = now
        job.updated_at = now
        job.updated_by = user.user_id
        job.status_code = "review" if result is not None else "pending"
        job.result_json = _result_data(result or IngredientAnalysisResult(message="已提交后台分析"), item, context)
        return _job_view(job, item)


async def read_analysis(user, item_id, profile_id):
    async with get_session_context() as session:
        item = await _scoped_target(session, user, item_id, profile_id)
        job = await queue.job_for_item(session, item.id)
        return _job_view(job, item) if job is not None else None


async def confirm_source(user, item_id, profile_id, source_url, food_category):
    async with get_session_context() as session, session.begin():
        job, item = await confirm_analysis_selection(session, user, item_id, profile_id, source_url, food_category)
        return _job_view(job, item)


async def confirm_analysis_selection(session, user, item_id, profile_id, source_url, food_category, *, version=None):
    await _scoped_target(session, user, item_id, profile_id)
    job = await queue.job_for_item(session, item_id, lock=True)
    item = await _scoped_target(session, user, item_id, profile_id, lock=True)
    fingerprint = _material_fingerprint(item)
    if (job is None or job.status_code not in ("review", "done")
            or job.result_json.get("material_fingerprint") != fingerprint
            or (version is not None and version != _analysis_version(job))):
        raise AppException("候选来源已变更，请刷新分析结果后确认", status_code=409)
    material = {"name": item.item_name, "specification": item.specification}
    candidate = next((value for value in job.result_json.get("candidates", []) if value["source_url"] == source_url), None)
    if candidate is None and job.result_json.get("source_url") != source_url:
        raise AppException("候选来源已变更，请刷新分析结果后确认", status_code=409)
    if candidate is not None:
        verified = candidate["can_apply"] and not conflicting_preparation(material, candidate["source_description"])
    else:
        verified = bool(job.result_json.get("nutrients")) and not conflicting_preparation(
            material, job.result_json.get("source_description") or "",
        )
    manually_selected = version is not None and candidate is not None and can_apply_related_candidate(material, candidate)
    if not verified and not manually_selected:
        raise AppException("该来源尚不能确认，请核对品牌、规格和计量口径", status_code=409)
    config = await _configuration(session)
    approval = approval_for_url(source_url, config, specification=item.specification, food_category=food_category)
    if approval is None:
        raise AppException("该来源当前不可用", status_code=422)
    context = _context(job)
    if verified or context.confirmed_source is not None:
        context.confirmed_source = IngredientAnalysisConfirmation(fingerprint=fingerprint, approval=approval) if verified else None
        job.result_json = {**job.result_json, "analysis_context": context.model_dump(mode="json")}
        job.updated_by = user.user_id
        job.updated_at = utc_now()
    return job, item


def _job_view(job, item):
    material_view = {
        "item_id": str(item.id), "item_no": item.item_no, "item_name": item.item_name, "unit_code": item.unit_code,
    }
    if job is None:
        return {**material_view, "id": None, "status_code": "not_started", "result": {}}
    result = job.result_json.copy()
    context = _context(job)
    material = {"name": item.item_name, "specification": item.specification}
    result.pop("analysis_context", None)
    stage = result.pop("analysis_stage", None)
    fingerprint = result.pop("material_fingerprint", None)
    if fingerprint is not None and fingerprint != _material_fingerprint(item):
        result = {"message": "物料信息已变更，请按当前名称和规格核对营养数据"}
    elif result.get("source_description") and conflicting_preparation(material, result["source_description"]):
        result = {
            "message": "原候选的加工状态与物料不符，请重新分析或手工维护",
            **({"candidates": result["candidates"]} if result.get("candidates") else {}),
        }
    if not result.get("source_description_zh") and (result.get("source_url") or "").startswith(
        "https://fdc.nal.usda.gov/food-details/"
    ):
        translation = known_fdc_translation(result.get("source_description"))
        if translation:
            result["source_description_zh"] = translation
    # 历史候选也按当前物料信息生成操作权限，无需重新分析。
    if result.get("candidates"):
        result["candidates"] = [
            {**value, "can_apply_manually": can_apply_related_candidate(material, value)}
            for value in result["candidates"]
        ]
    confirmed = context.confirmed_source
    if confirmed and confirmed.fingerprint == _material_fingerprint(item):
        approval = confirmed.approval
        urls = (
            approval.web_source_url, f"https://nlc.chinanutri.cn/fq/foodinfo/{approval.china_food_id}.html",
            f"https://fdc.nal.usda.gov/food-details/{approval.fdc_id}/nutrients",
        )
        if result.get("source_url"):
            result["source_confirmed"] = result["source_url"] in urls
        if result.get("candidates"):
            result["candidates"] = [
                {**value, "source_confirmed": bool(value.get("source_url") and value["source_url"] in urls)}
                for value in result["candidates"]
            ]
    retry_at = None
    if job.status_code == "pending" and job.attempt_count and job.next_attempt_at > utc_now():
        retry_at = job.next_attempt_at.isoformat()
    return {
        **material_view, "id": str(job.id), "status_code": job.status_code, "result": result,
        "analysis_version": _analysis_version(job) if job.status_code in ("review", "done") else None,
        "stage": stage if job.status_code == "processing" else None, "retry_at": retry_at,
    }


async def visible_jobs(user, *, page, page_size):
    async with get_session_context() as session:
        rows, total = await queue.list_jobs(session, user, page=page, page_size=page_size, now=utc_now())
        return [_job_view(job, item) for job, item in rows], total


async def job_progress(user, job_ids):
    async with get_session_context() as session:
        rows = await queue.jobs_by_ids(session, user, job_ids, now=utc_now())
        return [_job_view(job, item) for job, item in rows]
