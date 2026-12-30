"""销售询价动作；数据库查询只在 Repository，原件和核价复用所属模块。"""
import hashlib
import logging
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from .drawing_formats import quotation_kind, quotation_role, MAX_DRAWING_BYTES, analysis_kind, content_type, upload_limit, validate_content
from uuid import UUID

from pydantic import TypeAdapter, ValidationError

from app.auth.scope_filters import resolve_write_org_id, ensure_org_access
from app.core.exceptions import AppException
from app.modules.user_profile.public import current_contact, require_same_department
from app.framework.db.models import utc_now, uuid7
from app.framework.db.session import get_session_context
from app.modules.dictionary.service import service as dictionaries
from app.modules.dictionary.import_aliases import register_import_aliases
from app.modules.file.service import service as files, register_file_scene, register_file_access
from .dictionary_specs import QUOTATION_ADDITIONAL_ITEM_DICT
from .quotation_models import MesQuotationAdditionalItem, MesQuotation, MesQuotationLine, MesQuotationCnc, MesQuotationEvent, MesQuotationRecognition
from .quotation_repository import repository as repo
from .quotation_drawing_review import confirm_review, drawing_hash, review_info
from .quotation_alerts import alert_snapshot, publish_quote_alert
from .quotation_schemas import ProcessCost, Weight
from .manual_fields import active_snapshot, default_fields, saved_fields
from .quotation_exchange_rates import exchange_rates, reference_note
from .quotation_production import production_operations
from .quotation_lead import estimate_lead, lead_rates
from .process_matching import bind_production_operations, matching_catalog
from .sales_order_repository import repository as orders
from .cnc.repository import repository as cnc_repo, LIST, MANAGE, ANALYZE
from .cnc.models import CncPart, CncDrawingFile, CncAnalysisJob
from .cnc.service import SCENE as CNC_SCENE
from .cnc.config import paddle_available, settings as cnc_settings
from .cnc.drafts import analysis_plan
from .cnc.native_cad import input_kind
from .cnc.schemas import AnalysisRequest
from .cnc.rules import MaterialRule

SCENE = "mes_quotation_drawing"
register_import_aliases(QUOTATION_ADDITIONAL_ITEM_DICT, {
    "tooling": ("模具价格", "模具价", "开模费", "Tooling Cost"),
    "fixture": ("工装费", "夹具费"),
})
NET_WEIGHT = TypeAdapter(Weight)
register_file_scene(SCENE, kinds={"document", "other"}, max_bytes=MAX_DRAWING_BYTES, max_count=20, extra_content_types={"application/step": "step"})


def require(user, permission):
    if permission not in user.permissions:
        raise AppException("缺少询价操作权限", 403)


def version(quote, value):
    if quote.version_no != value:
        raise AppException("询价已由其他人员修改，请重新加载，保留本地修改后核对", 409)


def assign_file_roles(entries):
    """旧请求按文件名推断用途，优先 PDF；新请求校验主文件和实际类型。"""
    selected = set()
    for file, name in entries:
        if file.kind != quotation_kind(name):
            raise AppException("附件类型与原件不符", 422)
        if file.role_key in {"drawing", "model"}:
            if file.role_key != quotation_role(name) or file.role_key in selected:
                raise AppException("主文件类型不符或重复", 422)
            selected.add(file.role_key)
    for file, name in sorted(entries, key=lambda pair: pair[0].kind != "pdf"):
        if file.role_key is None:
            role = quotation_role(name)
            file.role_key = "extra" if role in selected else role
            selected.add(file.role_key)
    if entries and not any(f.role_key in {"drawing", "model"} for f, _ in entries):
        if any(quotation_role(name) != "extra" for _, name in entries):
            raise AppException("请指定主图纸或主模型", 422)


def tooling_in_unit_price(line):
    params = line.manual_cost or {}
    return params.get("mode") in {"process", "casting"} and (
        params.get("tooling_amount") is not None or
        any(r.get("tooling_amount") is not None for r in params.get("rows", [])))


def _stock_weight(cost):
    area = (cost.width_mm * cost.height_mm if cost.shape == "block"
            else Decimal("3.141592653589793238462643383") * cost.diameter_mm ** 2 / 4)
    weight = area * cost.length_mm * cost.density / 1000000
    if weight > 1000000:
        raise AppException("毛坯重量超出范围，请核对尺寸和密度", 422)
    return weight


def _component_amounts(component, pricing, tiers):
    """单件变动成本乘用量，开模和其他整批费用只按成品数量分摊一次。"""
    params = component.parameters
    material = None
    cent = Decimal("0.01")
    if params.has_stock:
        material = (_stock_weight(params) * params.price_per_kg).quantize(cent, rounding=ROUND_HALF_UP)
    values = []
    for index, tier in enumerate(tiers):
        row = component.rows[0 if len(component.rows) == 1 else index]
        if row.costs.keys() - pricing.keys():
            raise AppException("组件费用列未启用，请重新打开工作台", 422)
        unit = [] if material is None else [material]
        if params.surface_rate_per_m2 is not None and "surface" not in row.costs:
            if pricing.get("surface") != "unit":
                raise AppException("组件按面积计价需要启用表面处理列", 422)
            unit.append((params.surface_area_mm2 * params.surface_rate_per_m2 / 1000000).quantize(
                cent, rounding=ROUND_HALF_UP))
        tooling = row.tooling_amount if row.tooling_amount is not None else component.rows[0].tooling_amount
        spread = [tooling] if tooling is not None else []
        for key, amount in row.costs.items():
            if pricing[key] == "spread":
                spread.append(amount)
            elif pricing[key] == "unit":
                unit.append(amount)
        if not unit and not spread:
            raise AppException(f"组件「{component.name}」数量档 {row.quantity} 缺少计价费用，免费填 0", 422)
        amount = (sum(unit, Decimal(0)) * component.usage).quantize(cent, rounding=ROUND_HALF_UP)
        amount += sum((v / tier.quantity).quantize(cent, rounding=ROUND_HALF_UP) for v in spread)
        values.append(amount)
    return values


def calculate_manual_cost(cost):
    """各档共用按原料重量计算的材料费，历史手填值只允许原样保留。"""
    if isinstance(cost, ProcessCost):
        params = cost.parameters
        weight = _stock_weight(params) if params and params.has_stock else None
        material = Decimal(0)
        if weight is not None and params.price_per_kg is not None:
            material = (weight * params.price_per_kg).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        pricing = {field.id: field.pricing for field in cost.fields_snapshot or default_fields()
                   if field.id != "tooling"}
        pricing.update(finishing="unit", other="unit")
        surface = None
        if params and params.surface_rate_per_m2 is not None:
            surface = (params.surface_area_mm2 * params.surface_rate_per_m2 / Decimal(1000000)).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP)
        components = [_component_amounts(item, pricing, cost.rows) for item in cost.components]
        totals = []
        for index, row in enumerate(cost.rows):
            tooling = row.tooling_amount if row.tooling_amount is not None else cost.tooling_amount
            share = ((tooling or Decimal(0)) / row.quantity).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP)
            if "material" in row.costs:
                raise AppException("材料费用由系统自动计算，不能手动填写", 422)
            if row.costs.keys() - pricing.keys():
                raise AppException("费用列未启用或不属于该询价，请重新打开工作台", 422)
            charges = [amounts[index] for amounts in components]
            if surface is not None and "surface" not in row.costs:
                charges.append(surface)
            for key, value in row.costs.items():
                if pricing[key] == "spread":
                    charges.append((value / row.quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
                elif pricing[key] == "unit":
                    charges.append(value)
            for item in cost.additional_materials:
                price = next((p.unit_price for p in item.tier_prices if p.quantity == row.quantity), item.unit_price)
                charges.append((item.usage * price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
            if not charges and not (weight is not None and params.price_per_kg is not None):
                raise AppException("请填写计价费用，免费填 0，参考项不计价", 422)
            total = sum(charges, share) + material
            if total > 100000000:
                raise AppException(f"数量 {row.quantity} 的单件成本超出范围，请核对工序费用", 422)
            totals.append(dict(quantity=str(row.quantity), tooling_share=str(share), unit_price=f"{total:.2f}"))
        return dict(unit_price=totals[0]["unit_price"], rows=totals)
    # 旧版独立毛坯核价没有分项费用，仅保留原始快照的试算口径。
    weight = _stock_weight(cost)
    material = (weight * cost.price_per_kg).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    processing = (cost.minutes * cost.hourly_rate / 60).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if material + processing > 100000000:
        raise AppException("工程原价超出范围，请核对核价参数", 422)
    return dict(blank_kg=str(weight.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)),
                material=str(material), processing=str(processing), unit_price=str(material + processing))


def source_hash(line, bindings, *, legacy=False):
    # 保留摘要中的原重量位置，使此前未填重量的核价链接仍可直接使用。
    weight = str(Decimal(line.weight_kg).normalize()) if legacy and line.weight_kg is not None else None
    values = [line.drawing_no, line.drawing_revision, str(Decimal(line.quantity).normalize()), line.unit_name,
        line.customer_material, line.surface_treatment, weight,
        sorted(str(row.attachment_id) for row in bindings)]
    if any(getattr(row, "role_key", None) == "extra" for row in bindings):
        values.append(sorted((str(row.attachment_id), row.role_key) for row in bindings))
    if line.heat_treatment:
        values.append(line.heat_treatment)
    if getattr(line, "customer_dimensions", ""):
        values.append({"customer_dimensions": line.customer_dimensions})
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def recognition_hash(line, bindings):
    return source_hash(line, [row for row in bindings if row.role_key != "extra"])


def matches_source(link, line, bindings):
    # 保留旧来源单中含业务重量的核价链接，采用成功时更新为不依赖重量的摘要。
    return link.source_hash == source_hash(line, bindings) or link.source_hash == source_hash(line, bindings, legacy=True)


def snapshot_net_weight(snapshot):
    estimate = snapshot.result_snapshot.get("weight_estimate") or {}
    if estimate.get("method_key") != "cad_volume":
        return None
    try:
        return NET_WEIGHT.validate_python(estimate.get("net_weight_kg"))
    except ValidationError:
        return None


def check_status(quote, allowed):
    if quote.status_code not in allowed:
        raise AppException("当前询价状态不允许此操作", 409)


def check_requirements(lines):
    if not lines:
        raise AppException("请至少录入一项货品", 422)
    for index, line in enumerate(lines, 1):
        missing = [label for field, label in (("drawing_no", "图号"), ("description", "描述"),
                   ("customer_material", "客户材料")) if not getattr(line, field, "").strip()]
        if missing:
            raise AppException(f"{line.drawing_no or f'第 {index} 项货品'}：请填写{'、'.join(missing)}", 422)


LINE_EDITABLE = {"pending", "returned"}


def line_status(line):
    return line.status_code or "pending"


def editable_line(line):
    return line_status(line) in LINE_EDITABLE


def check_engineering(lines):
    lines = tuple(lines)
    if not lines:
        raise AppException("请至少录入一项货品", 422)
    for line in lines:
        missing = []
        if not line.quoted_material.strip():
            missing.append("报价采用材料")
        if line.unit_price is None:
            missing.append("单价")
        if not valid_net_weight(line):
            missing.append("大于 0 的单件净重（kg）")
        if missing:
            raise AppException(f"{line.drawing_no}：请填写{'、'.join(missing)}", 422)


def valid_net_weight(line):
    return line.weight_kg is None or line.weight_kg > 0


def line_ready(line, tiers):
    return valid_net_weight(line) and bool(line.quoted_material.strip()) and line.unit_price is not None and all(
        tier.unit_price is not None for tier in tiers)


MAX_MONEY = Decimal("100000000")


def as_decimal(value):
    return None if value is None else Decimal(str(value))


def effective_rate(line, *, use_final=True):
    if use_final and line.final_review_rate is not None:
        return as_decimal(line.final_review_rate)
    if line.first_review_rate is not None:
        return as_decimal(line.first_review_rate)
    return Decimal("1")


def customer_price(base, rate):
    if base is None:
        return None
    price = (as_decimal(base) * as_decimal(rate)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if price < 0 or price > MAX_MONEY:
        raise AppException("对客单价超出允许范围", 422)
    return price


def engineering_base(target):
    return target.engineering_unit_price if target.engineering_unit_price is not None else target.unit_price


def derive_header_status(quote, lines):
    if quote.status_code in {"draft", "voided"}:
        return quote.status_code
    statuses = [line_status(line) for line in lines]
    if "sales_adjustment" in statuses:
        return "sales_adjustment"
    if any(status in LINE_EDITABLE for status in statuses):
        return "pending" if quote.status_code == "pending" else "pricing"
    if any(status == "review" for status in statuses):
        return "review"
    if any(status == "final_review" for status in statuses):
        return "final_review"
    if statuses and all(status == "quoted" for status in statuses):
        return "quoted"
    return quote.status_code


def check_engineering_open(quote, lines):
    if quote.status_code in {"draft", "quoted", "voided"} or not any(editable_line(line) for line in lines):
        raise AppException("当前询价状态不允许此操作", 409)


def historical_route_operations(route, line, catalogue):
    snapshot = route["inputs_snapshot"]["operations"]
    operations = production_operations(snapshot, line.drawing_no)
    bind_production_operations(operations, snapshot, catalogue)
    if not operations or any(op.process_id is None for op in operations):
        raise AppException(f"{line.drawing_no}：历史工艺包含已停用或无法匹配的工序，请核对工艺档案", 409)
    return operations


class QuotationService:
    async def check_tier_prices(self, session, lines):
        for line in lines:
            if any(tier.unit_price is None for tier in await repo.tiers(session, line.id)):
                raise AppException(f"{line.drawing_no}：请完成所有数量档的报价", 422)

    async def fee_options(self, session):
        return (await dictionaries.options_in_session(session, [QUOTATION_ADDITIONAL_ITEM_DICT]))[QUOTATION_ADDITIONAL_ITEM_DICT]

    async def ready_editable_lines(self, session, lines, user, *, strict=True):
        lines = list(lines)
        fees = await repo.line_additional_items(session, [line.id for line in lines])
        missing = []
        ready, incomplete = [], []
        for line in lines:
            if not editable_line(line):
                continue
            if any(f.is_requested and f.item_code != "tooling" and f.engineering_amount is None for f in fees.get(line.id, [])):
                missing.append(line.drawing_no)
                continue
            if line_ready(line, await repo.tiers(session, line.id)):
                ready.append(line)
            else:
                incomplete.append(line)
        if ready or not strict:
            return ready
        if missing:
            raise AppException(f"{missing[0]}：请填写附加项目工程报价", 422)
        if incomplete:
            check_engineering(incomplete)
            await self.check_tier_prices(session, incomplete)
        raise AppException("请至少完成一项货品的材料、工程原价和数量档后再提交初审", 422)

    async def snapshot_engineering_prices(self, session, line, user):
        line.engineering_unit_price = line.unit_price
        line.first_review_rate = None
        line.final_review_rate = None
        line.updated_by, line.updated_at = user.user_id, utc_now()
        for tier in await repo.tiers(session, line.id):
            tier.engineering_unit_price = tier.unit_price
            tier.updated_by, tier.updated_at = user.user_id, utc_now()

    async def ensure_engineering_prices(self, session, line):
        if line.engineering_unit_price is None:
            line.engineering_unit_price = line.unit_price
        for tier in await repo.tiers(session, line.id):
            if tier.engineering_unit_price is None:
                tier.engineering_unit_price = tier.unit_price

    async def apply_customer_prices(self, session, line, user, *, use_final=True):
        rate = effective_rate(line, use_final=use_final)
        for fee in (await repo.line_additional_items(session, [line.id])).get(line.id, []):
            if fee.item_code == "tooling" and tooling_in_unit_price(line):
                fee.amount = None
                continue
            if fee.is_requested and not fee.is_fixed_price:
                fee.amount = customer_price(fee.engineering_amount, rate)
                fee.updated_at, fee.updated_by = utc_now(), user.user_id
        line.unit_price = customer_price(engineering_base(line), rate)
        line.updated_by, line.updated_at = user.user_id, utc_now()
        for tier in await repo.tiers(session, line.id):
            tier.unit_price = customer_price(engineering_base(tier), rate)
            tier.updated_by, tier.updated_at = user.user_id, utc_now()
        return rate

    async def record_price_adjustments(self, session, quote, line, user, reason, before):
        rate = effective_rate(line)
        rows = [(line, f"主数量{line.quantity}{line.unit_name}")]
        rows.extend((tier, f"数量档{tier.quantity}{line.unit_name}") for tier in await repo.tiers(session, line.id))
        changed = False
        for target, label in rows:
            old_price = before.get(target.id, target.unit_price)
            if old_price == target.unit_price:
                continue
            changed = True
            repo.add(session, MesQuotationEvent(org_id=quote.org_id, quotation_id=quote.id,
                action_key="approval_price", version_no_snapshot=quote.version_no + 1,
                note=f"图号{line.drawing_no} / 版本{line.drawing_revision} / {label}：工程原价{engineering_base(target):.2f} {quote.currency} × 系数{rate} → 对客单价{target.unit_price:.2f} {quote.currency}；原因：{reason}",
                created_by=user.user_id))
        return changed

    async def lead_settings(self, session, quote, user, permission):
        try:
            _, config = await cnc_repo.rules(session, user, permission, org_id=quote.org_id, initialize=False)
            return lead_rates(config), config.fixed_lead_days
        except (AppException, ValidationError):
            return {}, None

    async def generate_leads(self, session, quote, lines, user, *, ready=False):
        candidates = [line for line in lines if editable_line(line)]
        if not candidates:
            return
        if not ready:
            for line in candidates:
                line.lead_days = None
            candidates = await self.ready_editable_lines(session, candidates, user, strict=False)
        if not candidates:
            return
        rates, periods = await self.lead_settings(session, quote, user, "mes:quotation:price")
        for line in candidates:
            estimates = estimate_lead(line, quote.currency, quote.manual_exchange_rate, rates, periods)
            days = next((e["suggested_days"] for e in estimates if Decimal(e["quantity"]) == line.quantity), None)
            line.lead_days = days if days and days <= 3650 else None

    async def submit_ready_lines(self, session, quote, lines, user):
        ready = await self.ready_editable_lines(session, lines, user)
        await self.generate_leads(session, quote, ready, user, ready=True)
        for line in ready:
            await self.snapshot_engineering_prices(session, line, user)
            line.status_code = "review"
        quote.return_reason = ""
        quote.status_code = derive_header_status(quote, lines)
        return ready

    async def manual_materials(self, identifier, user, body=None, *, convert=True, include_fields=False):
        currency, items, fields, frozen = await self._manual_materials(identifier, user, body, include_fields)
        # 材料规则只维护人民币参考价。先释放数据库会话，再换算为询价币种。
        if convert and currency != "CNY" and any(item["price_per_kg"] for item in items):
            try:
                reference = await exchange_rates.get(currency, "CNY")
            except AppException:
                reference = None
            if reference:
                for item in items:
                    if item["price_per_kg"]:
                        price = (item["price_per_kg"] / Decimal(reference["rate"])).quantize(
                            Decimal("0.01"), rounding=ROUND_HALF_UP)
                        if 0 < price <= 100000000:
                            item.update(converted_price=price, currency=currency,
                                        rate=reference["rate"], rate_date=reference["rate_date"])
        if include_fields:
            return dict(materials=items, fields_snapshot=fields, is_frozen=frozen)
        return items[0] if body is not None else items

    async def _manual_materials(self, identifier, user, body=None, include_fields=False):
        permission = "mes:quotation:price"
        require(user, "mes:quotation:list")
        require(user, permission)
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, permission)
            currency = quote.currency
            row, config = await cnc_repo.rules(session, user, permission, org_id=quote.org_id,
                                               lock=body is not None, initialize=body is not None)
            def option(item):
                return dict(name=item.name, aliases=item.aliases, density=item.density,
                            price_per_kg=item.material_price if item.price_unit_code == "kg" else None,
                            price_unit=item.price_unit_code, condition=item.condition)
            if body is None:
                frozen, fields = False, None
                if include_fields:
                    frozen, fields = saved_fields(await repo.lines(session, quote))
                    if not frozen:
                        fields = active_snapshot(config.manual_fields)
                return currency, [option(item) for item in config.materials if item.is_active], fields, frozen
            if len(config.materials) >= 1000:
                raise AppException("材料数量已达上限，请联系报价规则管理员", 422)
            if any(body.name.casefold() in {v.casefold() for v in [item.name, *item.aliases]}
                   for item in config.materials):
                raise AppException("材料名称或别名已存在，请重新选择或检查停用规则", 409)
            item = MaterialRule(id=str(uuid7()), name=body.name, aliases=[body.name],
                                density=body.density, material_price=body.price_per_kg)
            cnc_repo.append_rule(session, row, "materials", item, len(config.materials), user)
            row.version_no += 1
            await session.commit()
            return currency, [option(item)], None, False

    async def manual_history(self, identifier, line_id, user):
        require(user, "mes:quotation:list")
        require(user, "mes:quotation:price")
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, "mes:quotation:price")
            match = await repo.manual_history(session, quote, line_id, user)
            if not match:
                return None
            source, line = match
            return dict(quote_no=source.quote_no, revision=source.revision, drawing_revision=line.drawing_revision,
                        currency=source.currency, unit_name=line.unit_name, quoted_material=line.quoted_material,
                        manual_cost=line.manual_cost)

    async def historical_prices(self, user, drawing_no, customer_id=None, page=1, size=20):
        require(user, "mes:quotation:list")
        require(user, "mes:quotation:price")
        async with get_session_context() as session:
            rows, total = await repo.historical_prices(session, user, drawing_no, customer_id, page, size)
            items = []
            for quote, line in rows:
                items.append(dict(quotation_id=str(quote.id), quotation_line_id=str(line.id),
                    quote_no=quote.quote_no, revision=quote.revision, quoted_at=quote.updated_at,
                    customer_id=str(quote.customer_id), customer_name_snapshot=quote.customer_name_snapshot,
                    currency=quote.currency, drawing_no=line.drawing_no, drawing_revision=line.drawing_revision,
                    customer_material=line.customer_material, quoted_material=line.quoted_material,
                    quantity=str(line.quantity), unit_name=line.unit_name, unit_price=str(line.unit_price),
                    weight_kg=str(line.weight_kg) if line.weight_kg is not None else None,
                    lead_days=line.lead_days, quantity_tiers=[dict(id=str(t.id), quantity=str(t.quantity),
                    unit_price=str(t.unit_price)) for t in await repo.tiers(session, line.id)]))
            return dict(items=items, total=total, page=page, page_size=size)

    async def exchange_rate(self, identifier, quote_currency, user):
        for permission in ("mes:quotation:list", "mes:quotation:price"):
            require(user, permission)
        if quote_currency != "CNY":
            require(user, LIST)
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, "mes:quotation:price")
            base = quote.currency
        # 不在公开网络请求期间保持数据库会话及事务。
        return await exchange_rates.get(base, quote_currency)

    async def recognition_rows(self, session, quote, lines, user, *, mode=None, automatic=False,
                               drawing_review=False, sales_only=False, retry_id=None, supplement=False):
        bindings, latest = await repo.recognition_sources(session, quote, lines)
        result = []
        for line in lines:
            sources = bindings.get(line.id, [])
            task = latest.get(line.id)
            digest = drawing_hash(line, sources) if task and task.is_drawing_review else recognition_hash(line, sources)
            same = task and task.source_hash == digest
            allowed = {"failed", "cancelled", "completed"} if supplement else {"failed", "cancelled"}
            if retry_id is not None and (not sources or not same or task.id != retry_id or task.status_code not in allowed):
                raise AppException("图纸或识别任务已变化，请刷新后重试", 409)
            if supplement:
                if mode != "cloud" or not paddle_available(cnc_settings()):
                    raise AppException("请先启用云识别并配置 PaddleOCR 和配套 AI 服务", 409)
                if not any(f.role_key == "drawing" or (not f.role_key and f.kind == "pdf") for f in sources):
                    raise AppException("补充识别需要二维主图", 422)
            # 匹配其他图纸时不重发已失败的原件。提交后工程识别仍可独立排队。
            reuse = same and (task.status_code in {"queued", "running"} or
                              (drawing_review and retry_id is None and task.status_code in {"failed", "cancelled"}) or
                              (drawing_review and task.status_code == "completed" and task.is_drawing_review) or
                              (automatic and (not task.is_drawing_review or task.status_code == "completed")))
            if mode and sources and (supplement or not reuse):
                digest = drawing_hash(line, sources) if drawing_review else recognition_hash(line, sources)
                # 仅保留已校验的同源建议。后台任务可跨重启，补识别不覆盖原值。
                initial = {"_paddle_base": task.quick_data.get("_paddle_base", task.quick_data)} if supplement else {}
                task = MesQuotationRecognition(org_id=quote.org_id, line_id=line.id, source_hash=digest,
                    quick_data=initial, stage="等待 PaddleOCR 补充识别" if supplement else "等待识别",
                    auth_user_id=user.auth_user_id, created_by=user.user_id, updated_by=user.user_id,
                    is_automatic=automatic, is_drawing_review=drawing_review, is_cloud_allowed=mode == "cloud")
                repo.add(session, task)
                same = True
            if task and same:
                result.append(dict(id=str(line.id), recognition=review_info(task, line, sources, sales_only=sales_only)))
        return result

    async def drawing_reviews(self, identifier, user, *, retry=None):
        for key in ("mes:quotation:list", "mes:quotation:manage"):
            require(user, key)
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, "mes:quotation:manage", lock=retry is not None)
            check_status(quote, {"draft"})
            lines = await repo.lines(session, quote)
            if retry:
                version(quote, retry.version_no)
                lines = [line for line in lines if line.id == retry.line_id]
                if not lines:
                    raise AppException("货品不属于当前询价", 422)
                mode = cnc_settings().quotation_auto_recognition
                if mode == "off":
                    raise AppException("图纸识别已关闭，可直接提交工程报价", 409)
                rows = await self.recognition_rows(session, quote, lines, user, mode=mode,
                    drawing_review=True, sales_only=True, retry_id=retry.recognition_id, supplement=retry.supplement_paddle)
                await session.commit()
            else:
                rows = await self.recognition_rows(session, quote, lines, user, sales_only=True)
            return dict(lines=rows)

    async def confirm_drawings(self, session, quote, lines, confirmations, user, *, previous=None):
        selected = [line for line in lines if line.id in confirmations]
        bindings, latest = await repo.recognition_sources(session, quote, selected)
        if len(selected) != len(confirmations):
            raise AppException("请核对本询价的货品", 409)
        for line in selected:
            task = latest.get(line.id)
            sources = bindings.get(line.id, [])
            if not task or task.id != confirmations[line.id] or not sources:
                raise AppException("原件或识别结果已变化，请重新审核", 409)
            original = drawing_hash(line, sources)
            if task.is_drawing_review:
                if task.source_hash != original:
                    raise AppException("原件已变化，请重新审核", 409)
            elif task.source_hash != recognition_hash(line, sources):
                # 工程退回的旧识别记录包含旧客户要求。核实原件未变后复用结果，不改写工程记录。
                if not previous or previous.get(line.id) != (original, task.source_hash) or task.status_code != "completed":
                    raise AppException("原件或识别结果已变化，请重新审核", 409)
                task = MesQuotationRecognition(org_id=quote.org_id, line_id=line.id, source_hash=original,
                    auth_user_id=user.auth_user_id, created_by=user.user_id, updated_by=user.user_id,
                    is_automatic=False, is_drawing_review=True, is_cloud_allowed=False,
                    status_code="completed", stage="已复用同一原件的识别结果", quick_data=task.quick_data)
                repo.add(session, task)
            confirm_review(task, line, sources, user)

    async def attach_recognition(self, session, quote, result, user, sales_only):
        try:
            async with session.begin_nested():
                rows = await self.recognition_rows(session, quote, await repo.lines(session, quote), user,
                                                   sales_only=sales_only)
                records = {row["id"]: row["recognition"] for row in rows}
                for line in result["lines"]:
                    if line["id"] in records:
                        line["recognition"] = records[line["id"]]
        except Exception as error:
            logging.getLogger(__name__).warning("快速识别进度不可用 %s %s", quote.id, type(error).__name__)

    async def schedule_recognition(self, session, quote, lines, user):
        # 不读原件、不访问解析器。提交事务成功后任务才可见，队列未升级/异常只回滚保存点。
        try:
            mode = cnc_settings().quotation_auto_recognition
            if mode != "off":
                async with session.begin_nested():
                    await self.recognition_rows(session, quote, lines, user, mode=mode, automatic=True)
                    await session.flush()
        except Exception as error:
            logging.getLogger(__name__).warning("询价自动识别入队失败 %s %s", quote.id, type(error).__name__)

    async def recognition_progress(self, identifier, user, body=None):
        for permission in ("mes:quotation:list", "mes:quotation:price"):
            require(user, permission)
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, "mes:quotation:price")
            lines = await repo.lines(session, quote)
            mode = None
            if body:
                for permission in (LIST, MANAGE, ANALYZE):
                    require(user, permission)
                    ensure_org_access(user, quote.org_id, permission)
                version(quote, body.version_no)
                check_engineering_open(quote, lines)
                ids = set(body.line_ids)
                lines = [line for line in lines if line.id in ids and editable_line(line)]
                if len(lines) != len(ids):
                    raise AppException("请只选择本询价中仍可报价的货品", 409)
                mode = "cloud" if body.cloud_allowed else "local"
            supplement_id = body.paddle_recognition_id if body else None
            if supplement_id and (len(lines) != 1 or mode != "cloud"):
                raise AppException("每次请选择一项货品并确认云端补充识别", 422)
            rows = await self.recognition_rows(session, quote, lines, user, mode=mode,
                                               retry_id=supplement_id, supplement=bool(supplement_id))
            if body:
                await session.commit()
            return dict(lines=rows)

    async def cnc_records(self, session, line, user):
        records = []
        links = await repo.cnc_links(session, line.id)
        if not links:
            return records
        bindings = await repo.files(session, line.id)
        for link in links:
            try:
                part = await cnc_repo.part(session, link.part_id, user, LIST)
            except AppException as error:
                if error.status_code == 404:
                    continue
                raise
            job = await cnc_repo.jobs(session, link.part_id)
            stale = not matches_source(link, line, bindings)
            analysis = getattr(part, "analysis", None) or {}
            quick = analysis.get("mode") == "quick"
            ready = (quick and not records and not stale and job and job.status_code == "completed"
                     and analysis.get("artifact_job") == str(job.id) and part.org_id == line.org_id)
            records.append(dict(id=str(link.id), part_id=str(link.part_id),
                status_code=job.status_code if job else "idle", stage=job.stage if job else "尚未解析",
                is_stale=stale, created_at=link.created_at, is_quick=quick,
                quick_data=analysis.get("quick_data") if ready else None))
        return records

    async def cnc_progress(self, identifier, user):
        for permission in ("mes:quotation:list", "mes:quotation:price", LIST):
            require(user, permission)
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, "mes:quotation:price")
            return dict(lines=[dict(id=str(line.id), cnc_records=await self.cnc_records(session, line, user))
                for line in await repo.lines(session, quote)])

    def touch(self, session, quote, user, action, note=""):
        quote.version_no += 1
        quote.updated_by, quote.updated_at = user.user_id, utc_now()
        repo.add(session, quote)
        repo.add(session, MesQuotationEvent(org_id=quote.org_id, quotation_id=quote.id,
            action_key=action, version_no_snapshot=quote.version_no, note=note, created_by=user.user_id))

    async def ensure_business_submitter(self, session, quote):
        if quote.submitted_by is None:
            quote.submitted_by = await repo.last_submitter(session, quote) or quote.owner_user_id or quote.created_by
        if quote.submitted_by is None:
            raise AppException("缺少业务发起人，无法交回补充报价", 409)

    async def export_contact(self, session, quote, user):
        if (quote.owner_user_id or quote.created_by) == user.user_id:
            return await current_contact(session, user)
        return {"contact_name": "", "contact_phone": ""}

    async def data(self, session, quote, user, *, detail=True, approvable=None, adjustable=None,
                   final_approvable=None, progress_by_id=None, saved_ids=None):
        result = quote.model_dump(mode="json", exclude={
            "flex_form", "deleted_at", "deleted_by", "discount_quantity", "discount_unit_price",
            "submitted_by", "initial_approved_by", "manual_exchange_rate",
        })
        if progress_by_id is None:
            progress_by_id = await repo.line_progress(session, [quote.id])
        progress = progress_by_id.get(quote.id, dict(
            pending=0, review=0, sales_adjustment=0, final_review=0, quoted=0, returned=0, total=0))
        result["line_progress"] = progress
        if approvable is None:
            approvable = await repo.approvable_ids(session, [quote], user)
        result["can_approve"] = quote.id in approvable
        if final_approvable is None:
            final_approvable = await repo.approvable_ids(session, [quote], user, stage="final_review")
        result["can_final_approve"] = quote.id in final_approvable
        if quote.status_code == "sales_adjustment":
            if adjustable is None:
                adjustable = await repo.adjustable_ids(session, [quote], user)
            result["can_submit_final_review"] = quote.id in adjustable
        if "mes:sales_order:list" in user.permissions:
            result["customer_order_count"] = await repo.customer_order_count(session, quote.id, user)
        if not detail:
            return result
        items = await repo.additional_items(session, quote)
        requests = {}
        for item in items:
            if item.is_requested:
                requests.setdefault(item.line_id, []).append(dict(item_code=item.item_code,
                    item_name_snapshot=item.item_name_snapshot, is_requested=True, is_fixed_price=item.is_fixed_price,
                    engineering_amount=str(item.engineering_amount) if item.engineering_amount is not None else None,
                    amount=str(item.amount) if item.amount is not None else None))
        if quote.status_code in {"sales_adjustment", "final_review", "quoted", "voided"} or progress["final_review"] or progress["quoted"]:
            discount = None
            amount = quote.discount_amount
            if amount is not None:
                discount = dict(quantity=f"{quote.discount_quantity:.3f}", unit_price=f"{quote.discount_unit_price:.2f}",
                                amount=f"{amount:.2f}")
            if quote.status_code != "voided" or items or discount:
                result["adjustments"] = dict(discount=discount, additional_items=[
                    dict(item_code=item.item_code, item_name_snapshot=item.item_name_snapshot, amount=f"{item.amount:.2f}",
                         **({"line_id": str(item.line_id)} if item.line_id is not None else {}))
                    for item in items if item.amount is not None
                ])
            if result.get("can_submit_final_review"):
                options = await dictionaries.options_in_session(session, [QUOTATION_ADDITIONAL_ITEM_DICT])
                result["additional_item_options"] = options[QUOTATION_ADDITIONAL_ITEM_DICT]
        result["lines"] = []
        can_price = "mes:quotation:price" in user.permissions and await repo.visible(session, quote.id, user, "mes:quotation:price")
        if can_price and quote.manual_exchange_rate is not None:
            result["manual_exchange_rate"] = str(quote.manual_exchange_rate)
        references = await repo.historical_references(session, quote.id, user) if can_price else {}
        routes = await repo.historical_routes(session, quote.id, user) if can_price and (
            progress["pending"] or progress["returned"] or quote.status_code in {"pending", "pricing"}) else {}
        catalogue = await matching_catalog(session, quote.org_id, user, "mes:quotation:price") if routes else []
        by_id = {str(line.id): line for line in await repo.lines(session, quote)}
        rates = {}
        periods = None
        if (can_price or result["can_approve"]) and any(line.unit_price is not None for line in by_id.values()):
            rates, periods = await self.lead_settings(
                session, quote, user, "mes:quotation:price" if can_price else "mes:quotation:approve")
        for line in by_id.values():
            if saved_ids is not None and line.id not in saved_ids:
                continue
            value = line.model_dump(mode="json", exclude={"flex_form", "deleted_at", "deleted_by"})
            value["requested_items"] = requests.get(line.id, [])
            value["tooling_in_unit_price"] = tooling_in_unit_price(line)
            if route := routes.get(line.id):
                try:
                    operations = historical_route_operations(route, line, catalogue)
                except AppException:
                    operations = []
                if operations:
                    value["historical_route"] = dict(quotation_line_id=str(route["quotation_line_id"]),
                        quote_no=route["quote_no"], revision=route["revision"], quoted_material=route["quoted_material"],
                        operation_names=[op.operation_name for op in operations])
            if line.id in references:
                reference = references[line.id]
                value["historical_reference"] = {key: (str(item) if key in {"quotation_line_id", "unit_price", "quantity", "weight_kg"} and item is not None else item)
                    for key, item in reference.items() if key not in {"line_id", "rank"}}
            if line.unit_price is not None and (can_price or (result["can_approve"] and line.status_code == "review")):
                value["lead_estimates"] = estimate_lead(line, quote.currency, quote.manual_exchange_rate, rates, periods)
            if not can_price:
                value.pop("engineering_note", None)
                value.pop("manual_cost", None)
            value["quantity_tiers"] = [dict(id=str(t.id), quantity=str(t.quantity),
                unit_price=str(t.unit_price) if t.unit_price is not None else None,
                engineering_unit_price=str(t.engineering_unit_price) if t.engineering_unit_price is not None else None,
                **({"calculation_note": t.calculation_note} if can_price else {})) for t in await repo.tiers(session, line.id)]
            value["files"] = []
            for binding in await repo.files(session, line.id):
                # URL remains protected by L1's registered quotation access checker.
                item = await files.download_url(binding.attachment_id, user)
                value["files"].append(dict(attachment_id=str(binding.attachment_id), kind=binding.kind, role_key=binding.role_key, name=item["name"], size=item["file_size"]))
            value["cnc_records"] = []
            result["lines"].append(value)
        if can_price and LIST in user.permissions:
            try:
                async with session.begin_nested():
                    for value in result["lines"]:
                        value["cnc_records"] = await self.cnc_records(session, by_id[value["id"]], user)
            except Exception as error:
                logging.getLogger(__name__).warning("核价记录暂不可用 %s %s", quote.id, type(error).__name__)
        result["events"] = [row.model_dump(mode="json", exclude={"flex_form"}) for row in await repo.history(session, quote)]
        return result

    async def page(self, user, keyword="", status="", page=1, size=50):
        async with get_session_context() as session:
            rows, total = await repo.page(session, user, keyword, status, page, size)
            approvable = await repo.approvable_ids(session, rows, user)
            adjustable = await repo.adjustable_ids(session, rows, user)
            final_approvable = await repo.approvable_ids(session, rows, user, stage="final_review")
            progress_by_id = await repo.line_progress(session, [row.id for row in rows])
            return dict(items=[await self.data(session, row, user, detail=False, approvable=approvable,
                adjustable=adjustable, final_approvable=final_approvable, progress_by_id=progress_by_id)
                for row in rows], total=total, page=page, page_size=size)

    async def detail(self, identifier, user):
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, "mes:quotation:list")
            result = await self.data(session, quote, user)
            result.update(await repo.detail_actions(session, quote, user))
            if result["can_price"] or (result["can_manage"] and quote.status_code == "draft"):
                await self.attach_recognition(session, quote, result, user, not result["can_price"])
            return result

    async def customers(self, org_id, user):
        org_id = resolve_write_org_id(user, org_id, "mes:quotation:manage")
        async with get_session_context() as session:
            return dict(org_id=str(org_id), additional_item_options=await self.fee_options(session), customers=[dict(id=str(row.id), name=f"{row.customer_no} · {row.customer_name}") for row in await repo.customers(session, org_id, user)])

    async def drawing_content(self, identifier, line_id, attachment_id, user):
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, "mes:quotation:list")
            bindings = await repo.line_files(session, quote, line_id)
            if not any(b.attachment_id == attachment_id and b.kind == "pdf" for b in bindings):
                raise AppException("未找到可预览的 PDF 图纸", 404)
            _, content = await files.read_content(session, attachment_id, user=user)
            return content

    async def upload(self, upload, user):
        require(user, "mes:quotation:manage")
        name = Path((upload.filename or "").replace("\\", "/")).name
        content = await upload.read(upload_limit(name) + 1)
        validate_content(name, content)
        kind = quotation_kind(name)
        ticket = await files.upload_bytes(scene_code=SCENE, file_name=name,
            content_type=content_type(name), content=content, user=user)
        return dict(attachment_id=ticket["id"], name=name, size=len(content), kind=kind)

    async def save(self, identifier, body, user, *, submit=False):
        if not submit and (body.review_drawings or any(v.confirm_recognition_id for v in body.lines)):
            require(user, "mes:quotation:list")
            require(user, "mes:quotation:manage")
        require(user, "mes:quotation:manage")
        check_requirements(body.lines)
        if submit:
            for line in body.lines:
                if not any(f.kind != "other" for f in line.files):
                    raise AppException(f"{line.drawing_no}：请上传图纸或模型", 422)
        async with get_session_context() as session:
            if identifier:
                quote = await repo.get(session, identifier, user, "mes:quotation:manage", lock=True)
                version(quote, body.version_no)
                check_status(quote, {"draft"})
                if body.org_id and body.org_id != quote.org_id:
                    raise AppException("询价不能切换组织", 422)
                org_id = quote.org_id
            else:
                org_id = resolve_write_org_id(user, body.org_id, "mes:quotation:manage")
            customer = await repo.customer(session, body.customer_id, org_id, user)
            if not identifier:
                quote = MesQuotation(org_id=org_id, quote_no=f"BJ-{utc_now():%Y%m%d}-{str(uuid7()).replace('-', '')[-16:]}",
                    title=body.title, customer_id=customer.id, customer_name_snapshot=customer.customer_name,
                    currency=body.currency, owner_user_id=user.user_id, created_by=user.user_id, updated_by=user.user_id)
                repo.add(session, quote)
                await session.flush()
            pricing_context_changed = quote.currency != body.currency or quote.customer_id != customer.id
            if pricing_context_changed:
                quote.manual_exchange_rate = None
            quote.title, quote.customer_id, quote.customer_name_snapshot = body.title, customer.id, customer.customer_name
            quote.currency, quote.deadline, quote.note = body.currency, body.deadline, body.note
            current = {line.id: line for line in await repo.lines(session, quote)}
            # Temporarily move sequence values to avoid swaps violating the unique index.
            for line in current.values():
                line.sequence_no = -line.sequence_no
            await session.flush()
            retained = set()
            previous_reviews = {}
            existing_fees = await repo.line_additional_items(session, current.keys())
            names = {o["item_code"]: o["item_name"] for o in await self.fee_options(session)} if any(v.requested_item_codes for v in body.lines) else {}
            removed = current.keys() - {v.id for v in body.lines}
            transferable = {(f.attachment_id, f.kind): old for old in removed for f in await repo.files(session, old)}
            for index, value in enumerate(body.lines, 1):
                line = current.get(value.id) if value.id else None
                if value.id and line is None:
                    raise AppException("明细不属于本询价", 422)
                if line is None:
                    line = MesQuotationLine(org_id=quote.org_id, quotation_id=quote.id, sequence_no=index,
                        drawing_no=value.drawing_no, quantity=value.quantity, created_by=user.user_id, updated_by=user.user_id)
                    repo.add(session, line)
                    await session.flush()
                previous_bindings = await repo.files(session, line.id)
                if not submit and value.confirm_recognition_id:
                    previous_reviews[line.id] = (drawing_hash(line, previous_bindings), recognition_hash(line, previous_bindings))
                previous_source = source_hash(line, previous_bindings)
                old_files = {row.attachment_id for row in previous_bindings}
                entries = []
                for item in value.files:
                    if (item.attachment_id, item.kind) in transferable:
                        source_id = transferable.pop((item.attachment_id, item.kind))
                        await files.transfer_bound_reference(session, item.attachment_id, user=user,
                            org_id=quote.org_id, scene_code=SCENE, business_type_code=SCENE,
                            source_id=source_id, target_id=line.id)
                        info = await files.download_url(item.attachment_id, user)
                        entries.append((item, info["name"]))
                        continue
                    if item.attachment_id in old_files:
                        info = await files.download_url(item.attachment_id, user)
                        entries.append((item, info["name"]))
                    else:
                        attachment, data = await files.read_pending_for_ingest(session, item.attachment_id, user=user, org_id=user.org_id, scene_code=SCENE)
                        validate_content(attachment.original_file_name, data)
                        expected = quotation_kind(attachment.original_file_name)
                        entries.append((item, attachment.original_file_name))
                        if expected != item.kind or attachment.content_type != content_type(attachment.original_file_name):
                            raise AppException("附件类型不匹配", 422)
                        await files.bind(session, [item.attachment_id], user=user, org_id=quote.org_id,
                            scene_code=SCENE, business_type_code=SCENE, business_id=line.id)
                assign_file_roles(entries)
                for key in ("drawing_no", "drawing_revision", "description", "quantity", "unit_name", "customer_material", "heat_treatment", "surface_treatment", "note"):
                    setattr(line, key, getattr(value, key))
                if "customer_dimensions" in value.model_fields_set:
                    line.customer_dimensions = value.customer_dimensions
                line.sequence_no, line.updated_by, line.updated_at = index, user.user_id, utc_now()
                line.adopted_cnc_quote_id = None
                await repo.replace_files(session, line, value.files, user)
                # 数量档变化时，旧工序费用已不能覆盖当前报价，避免沿用失效单价。
                tiers_changed = (
                    (line.manual_cost or {}).get("mode") in {"process", "casting"} and
                    {Decimal(r["quantity"]) for r in line.manual_cost["rows"]} != {line.quantity, *value.quantity_tiers}
                )
                reset_prices = pricing_context_changed or tiers_changed or previous_source != source_hash(line, value.files)
                if reset_prices:
                    line.lead_days = None
                    line.manual_cost = None
                    line.unit_price = None
                    line.engineering_unit_price = None
                    line.first_review_rate = None
                    line.final_review_rate = None
                await repo.replace_tiers(session, line, value.quantity_tiers, user,
                    clear_prices=reset_prices)
                codes = value.requested_item_codes
                previous = {f.item_code: f for f in existing_fees.get(line.id, []) if f.is_requested}
                if codes is None:
                    codes = list(previous)
                if len(set(codes)) != len(codes) or set(codes) - names.keys() - previous.keys():
                    raise AppException(f"{line.drawing_no}：附加项目重复或已停用", 422)
                for code in codes:
                    fee = previous.pop(code, None)
                    if fee is None:
                        fee = MesQuotationAdditionalItem(org_id=line.org_id, quotation_id=quote.id, line_id=line.id,
                            item_code=code, item_name_snapshot=names[code], is_requested=True, created_by=user.user_id)
                        repo.add(session, fee)
                    if pricing_context_changed or previous_source != source_hash(line, value.files):
                        fee.amount = fee.engineering_amount = None
                        fee.is_fixed_price = False
                    fee.updated_by, fee.updated_at = user.user_id, utc_now()
                for fee in previous.values():
                    fee.deleted_by, fee.deleted_at = user.user_id, utc_now()
                retained.add(line.id)
            for line in current.values():
                if line.id not in retained:
                    for fee in existing_fees.get(line.id, []):
                        fee.deleted_by, fee.deleted_at = user.user_id, utc_now()
                    line.deleted_at, line.deleted_by = utc_now(), user.user_id
            if submit:
                quote.status_code, quote.return_reason = "pending", ""
                quote.submitted_by = user.user_id

                submitted_lines = await repo.lines(session, quote)
                for line in submitted_lines:
                    line.status_code = "pending"
            self.touch(session, quote, user, "submit" if submit else "save")
            await session.flush()
            confirmations = {v.id: v.confirm_recognition_id for v in body.lines if v.confirm_recognition_id}
            if not submit and confirmations:
                await self.confirm_drawings(session, quote, await repo.lines(session, quote), confirmations, user,
                                            previous=previous_reviews)
                await session.flush()
            review_message = ""
            if submit:
                await self.schedule_recognition(session, quote, submitted_lines, user)
            elif body.review_drawings:
                try:
                    mode = cnc_settings().quotation_auto_recognition
                    if mode == "off":
                        review_message = "图纸识别已关闭，可人工核对"
                    else:
                        async with session.begin_nested():
                            await self.recognition_rows(session, quote, await repo.lines(session, quote), user,
                                                        mode=mode, drawing_review=True)
                            await session.flush()
                except Exception as error:
                    logging.getLogger(__name__).warning("图纸审核入队失败 %s %s", quote.id, type(error).__name__)
                    review_message = "图纸审核暂不可用，草稿已保存，可稍后重试"
            result = await self.data(session, quote, user)
            if not submit:
                await self.attach_recognition(session, quote, result, user, sales_only=True)
                if review_message:
                    result["review_message"] = review_message
            alert = alert_snapshot(quote, user, "engineering") if submit else None
            if alert:
                await publish_quote_alert(session, user, alert)
            await session.commit()
            return result

    async def engineering(self, identifier, body, user, *, submit=False):
        require(user, "mes:quotation:price")
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, "mes:quotation:price", lock=True)
            version(quote, body.version_no)
            current_lines = await repo.lines(session, quote)
            check_engineering_open(quote, current_lines)
            rate_changed = body.manual_exchange_rate is not None and body.manual_exchange_rate != quote.manual_exchange_rate
            if body.manual_exchange_rate is not None:
                if quote.currency == "CNY":
                    raise AppException("人民币询价无需设置汇率", 422)
                quote.manual_exchange_rate = body.manual_exchange_rate
            lines = {row.id: row for row in current_lines}
            submitted_ids = {row.id for row in body.lines}
            if body.is_workstation_save and submit:
                raise AppException("工作台保存不能代替整单提交初审", 422)
            if (len(submitted_ids) != len(body.lines) or not submitted_ids.issubset(lines)
                    or (not body.is_workstation_save and set(lines) != submitted_ids)):
                raise AppException("请提交本询价完整且不重复的工程明细", 422)
            selections = {row.id: row.historical_route_line_id for row in body.lines if row.historical_route_line_id}
            routes = await repo.historical_routes(session, quote.id, user, selections) if selections else {}
            catalogue = await matching_catalog(session, quote.org_id, user, "mes:quotation:price", lock=True) if routes else []
            fee_map = await repo.line_additional_items(session, submitted_ids)
            # 整单同一套列。以数据库中的已存报价或当前组织规则为准，禁止客户端自行指定算法。
            frozen, fields = saved_fields(current_lines)
            if not frozen and any(isinstance(v.manual_cost, ProcessCost) for v in body.lines):
                _, config = await cnc_repo.rules(session, user, "mes:quotation:price", org_id=quote.org_id,
                                                 initialize=False, lock=True)
                fields = active_snapshot(config.manual_fields)
            for value in body.lines:
                line = lines[value.id]
                if not editable_line(line):
                    continue
                requested = {f.item_code: f for f in fee_map.get(line.id, []) if f.is_requested}
                if value.fees is not None:
                    if len(value.fees) != len(requested) or {f.item_code for f in value.fees} != requested.keys():
                        raise AppException(f"{line.drawing_no}：附加项目与询价不符", 422)
                    for entry in value.fees:
                        fee = requested[entry.item_code]
                        fee.amount = fee.engineering_amount = entry.amount
                        fee.is_fixed_price = False
                        fee.updated_by, fee.updated_at = user.user_id, utc_now()
                tooling = requested.get("tooling")
                if tooling and isinstance(value.manual_cost, ProcessCost):
                    # 询价已要求开模时以工程填写的总额为准，不能再形成一次性对客费用。
                    value.manual_cost.tooling_amount = tooling.engineering_amount
                    tooling.amount = None
                elif tooling and tooling_in_unit_price(line):
                    tooling.amount = tooling.engineering_amount
                keep_price = False
                if value.manual_cost:
                    if not value.quoted_material or value.historical_route_line_id:
                        raise AppException("人工核价需填写采用材料，工序在生产工单中配置", 422)
                    # 整单保存或送审会回传其他货品的历史快照。只信任数据库中相同的原始参数和工程价。
                    cost = value.manual_cost
                    if isinstance(cost, ProcessCost) and cost.fields_snapshot != fields:
                        raise AppException("人工核价字段配置已变化，请重新打开工作台核对计价方式", 409)
                    manual_material = isinstance(cost, ProcessCost) and any("material" in r.costs for r in cost.rows)
                    if manual_material or (isinstance(cost, ProcessCost) and cost.parameters and cost.parameters.minutes is not None):
                        original = line.manual_cost or {}
                        if (original.get("mode") not in {"process", "casting"}
                                or ProcessCost.model_validate(original) != cost
                                or line.quoted_material.strip() != value.quoted_material.strip()):
                            if manual_material:
                                raise AppException("材料费用由系统自动计算，请重新打开工作台核价", 422)
                            raise AppException("工时计价已停用，请刷新工作台并按工序填写费用", 422)
                        keep_price = True
                        value.unit_price = line.engineering_unit_price if line.engineering_unit_price is not None else line.unit_price
                    else:
                        price = calculate_manual_cost(cost)
                        value.unit_price = Decimal(price["unit_price"])
                        line.manual_cost = cost.model_dump(mode="json", exclude_none=True)
                    line.adopted_cnc_quote_id = None
                    for entry in value.quantity_tiers:
                        if entry.unit_price is None:
                            entry.unit_price = value.unit_price
                else:
                    line.manual_cost = None
                if value.historical_route_line_id:
                    route = routes.get(line.id)
                    if not route or route["quoted_material"].strip().casefold() != value.quoted_material.strip().casefold():
                        raise AppException(f"{line.drawing_no}：历史工艺来源已失效、无权使用或材料有差异，请重新选择", 409)
                    historical_route_operations(route, line, catalogue)
                    if line.adopted_cnc_quote_id != route["snapshot_id"]:
                        line.adopted_cnc_quote_id = route["snapshot_id"]
                        repo.add(session, MesQuotationEvent(org_id=quote.org_id, quotation_id=quote.id,
                            action_key="reuse_route", version_no_snapshot=quote.version_no + 1,
                            note=f"图号 {line.drawing_no}；沿用历史报价 {route['quote_no']} R{route['revision']} 的工艺路线",
                            created_by=user.user_id))
                elif line.quoted_material.strip().casefold() != value.quoted_material.strip().casefold():
                    line.adopted_cnc_quote_id = None
                tiers = {t.id: t for t in await repo.tiers(session, line.id)}
                if len({t.id for t in value.quantity_tiers}) != len(value.quantity_tiers) or set(tiers) != {t.id for t in value.quantity_tiers}:
                    raise AppException(f"{line.drawing_no}：请提交完整且不重复的数量档", 422)
                if isinstance(value.manual_cost, ProcessCost):
                    if (value.manual_cost.rows[0].quantity != line.quantity or
                            {row.quantity for row in value.manual_cost.rows} != {line.quantity, *(t.quantity for t in tiers.values())}):
                        raise AppException(f"{line.drawing_no}：工序核价数量档与询价不符，请刷新后重试", 422)
                    if keep_price:
                        for entry in value.quantity_tiers:
                            tier = tiers[entry.id]
                            entry.unit_price = tier.engineering_unit_price if tier.engineering_unit_price is not None else tier.unit_price
                    else:
                        prices = {Decimal(r["quantity"]): Decimal(r["unit_price"]) for r in price["rows"]}
                        for entry in value.quantity_tiers:
                            entry.unit_price = prices[tiers[entry.id].quantity]
                for entry in value.quantity_tiers:
                    tier = tiers[entry.id]
                    tier.unit_price, tier.calculation_note = entry.unit_price, entry.calculation_note
                    tier.engineering_unit_price = entry.unit_price
                    tier.updated_at, tier.updated_by = utc_now(), user.user_id
                for key in ("quoted_material", "weight_kg", "unit_price", "engineering_note"):
                    setattr(line, key, getattr(value, key))
                line.engineering_unit_price = line.unit_price
                line.first_review_rate = None
                line.final_review_rate = None
                line.updated_at, line.updated_by = utc_now(), user.user_id
            quote.status_code, quote.engineer_user_id = ("sales_adjustment" if quote.status_code == "sales_adjustment" else "pricing"), user.user_id
            if submit:
                for line in current_lines:
                    if editable_line(line):
                        line.lead_days = None
                await self.submit_ready_lines(session, quote, lines.values(), user)
            else:
                if rate_changed:
                    submitted_ids.update(line.id for line in current_lines if editable_line(line) and line.manual_cost)
                await self.generate_leads(session, quote, [lines[key] for key in submitted_ids], user)
                quote.status_code = derive_header_status(quote, lines.values())
            self.touch(session, quote, user, "finish" if submit else "engineering")
            await session.flush()
            result = await self.data(session, quote, user, saved_ids=submitted_ids if body.is_workstation_save else None)
            alert = alert_snapshot(quote, user, "review") if submit else None
            if alert:
                await publish_quote_alert(session, user, alert)
            await session.commit()
            return result

    async def check_quotation_reviewer(self, session, quote, user):
        await require_same_department(session, quote.engineer_user_id, user.user_id)
        if quote.engineer_user_id != user.user_id:
            return False
        if "mes:quotation:approve_self" not in user.permissions:
            raise AppException("工程报价不能由本人审核，请分配其他审核人员", 403)
        # 特殊自审授权也受自己的数据范围约束，不扩大普通审核的可见范围。
        await repo.get(session, quote.id, user, "mes:quotation:approve_self")
        return True

    async def approve(self, identifier, body, user):
        require(user, "mes:quotation:approve")
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, "mes:quotation:approve", lock=True)
            version(quote, body.version_no)
            current_lines = await repo.lines(session, quote)
            review_lines = {row.id: row for row in current_lines if line_status(row) == "review"}
            if quote.status_code in {"draft", "voided", "quoted"} or not review_lines:
                raise AppException("当前询价状态不允许此操作", 409)
            is_self_review = await self.check_quotation_reviewer(session, quote, user)
            await self.ensure_business_submitter(session, quote)
            lines = {row.id: row for row in current_lines}
            submitted = {row.id for row in body.lines}
            if len(submitted) != len(body.lines) or submitted != set(review_lines):
                raise AppException("请确认本次待初审货品的最终交期，明细不得遗漏或重复", 422)
            check_engineering(review_lines.values())
            await self.check_tier_prices(session, review_lines.values())
            pending = []
            for value in body.lines:
                line = lines[value.id]
                await self.ensure_engineering_prices(session, line)
                before = {line.id: line.unit_price}
                for tier in await repo.tiers(session, line.id):
                    before[tier.id] = tier.unit_price
                line.first_review_rate = value.first_review_rate
                line.final_review_rate = None
                await self.apply_customer_prices(session, line, user, use_final=False)
                pending.append((line, before))
            changed = False
            for line, _ in pending:
                if line.unit_price != engineering_base(line):
                    changed = True
                    break
                if any(tier.unit_price != engineering_base(tier) for tier in await repo.tiers(session, line.id)):
                    changed = True
                    break
            if changed and not body.price_adjustment_reason:
                raise AppException("调整报价时请填写改价说明", 422)
            for line, before in pending:
                await self.record_price_adjustments(session, quote, line, user, body.price_adjustment_reason, before)
            for value in body.lines:
                line = lines[value.id]
                line.lead_days = value.lead_days
                line.status_code = "sales_adjustment"
                line.updated_by, line.updated_at = user.user_id, utc_now()
            quote.initial_approved_by = user.user_id
            quote.status_code, quote.return_reason = derive_header_status(quote, current_lines), ""
            note = "；".join(filter(None, [body.note, "经授权审核本人提交的报价" if is_self_review else ""]))
            self.touch(session, quote, user, "approve", note)
            await session.flush()
            result = await self.data(session, quote, user)
            alert = alert_snapshot(quote, user, "sales_adjustment")
            await publish_quote_alert(session, user, alert)
            await session.commit()
            return result

    async def check_final_reviewer(self, session, quote, user):
        if not quote.engineer_user_id:
            raise AppException("缺少报价人或初审人，无法复审", 409)
        if user.user_id in (quote.engineer_user_id, quote.initial_approved_by) or any(
            event.action_key in {"approve", "submit_final_review"} and event.created_by == user.user_id
            for event in await repo.history(session, quote)
        ):
            raise AppException("报价人、初审人和业务补充提交人不能复审同一份报价", 403)

    def completion_alert(self, quote, user):
        # 分批复审时只在最后一批通过、整单可交付时通知业务。
        return alert_snapshot(quote, user, "quoted") if quote.status_code == "quoted" else None

    async def final_approve(self, identifier, body, user):
        require(user, "mes:quotation:final_approve")
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, "mes:quotation:final_approve", lock=True)
            version(quote, body.version_no)
            current_lines = await repo.lines(session, quote)
            final_lines = {row.id: row for row in current_lines if line_status(row) == "final_review"}
            if quote.status_code in {"draft", "voided", "quoted"} or not final_lines:
                raise AppException("当前询价状态不允许此操作", 409)
            await self.check_final_reviewer(session, quote, user)
            submitted = {row.id for row in body.lines}
            if len(submitted) != len(body.lines) or submitted != set(final_lines):
                raise AppException("请确认本次待复审货品的价格系数，明细不得遗漏或重复", 422)
            check_engineering(final_lines.values())
            await self.check_tier_prices(session, final_lines.values())
            pending = []
            for value in body.lines:
                line = final_lines[value.id]
                if line.lead_days is None or not 1 <= line.lead_days <= 3650:
                    raise AppException(f"{line.drawing_no}：请退回初审补齐最终交期", 422)
                await self.ensure_engineering_prices(session, line)
                before = {line.id: line.unit_price}
                for tier in await repo.tiers(session, line.id):
                    before[tier.id] = tier.unit_price
                line.final_review_rate = value.final_review_rate
                await self.apply_customer_prices(session, line, user, use_final=True)
                pending.append((line, before))
            changed = False
            for line, before in pending:
                if before.get(line.id) != line.unit_price:
                    changed = True
                    break
                if any(before.get(tier.id) != tier.unit_price for tier in await repo.tiers(session, line.id)):
                    changed = True
                    break
            if changed and not body.price_adjustment_reason:
                raise AppException("调整报价时请填写改价说明", 422)
            for line, before in pending:
                await self.record_price_adjustments(session, quote, line, user, body.price_adjustment_reason, before)
                line.status_code = "quoted"
                line.updated_by, line.updated_at = user.user_id, utc_now()
            quote.status_code, quote.return_reason = derive_header_status(quote, current_lines), ""
            self.touch(session, quote, user, "final_approve", body.note)
            await session.flush()
            result = await self.data(session, quote, user)
            alert = self.completion_alert(quote, user)
            if alert:
                await publish_quote_alert(session, user, alert)
            await session.commit()
            return result

    async def delete_draft(self, identifier, version_no, user):
        require(user, "mes:quotation:manage")
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, "mes:quotation:manage", lock=True)
            version(quote, version_no)
            if quote.status_code != "draft":
                raise AppException("仅业务录入状态的询价可以删除", 409)
            quote.deleted_at, quote.deleted_by = utc_now(), user.user_id
            self.touch(session, quote, user, "delete")
            await session.commit()
            return {"id": str(quote.id)}

    async def revise(self, identifier, body, user):
        require(user, "mes:quotation:manage")
        async with get_session_context() as session:
            original = await repo.get(session, identifier, user, "mes:quotation:manage", lock=True)
            version(original, body.version_no)
            check_status(original, {"quoted"})
            if await repo.revisions_in_progress(session, original):
                raise AppException("该报价已有未完成修订", 409)
            quote = MesQuotation(org_id=original.org_id, quote_no=original.quote_no,
                revision=await repo.next_revision(session, original), title=original.title,
                customer_id=original.customer_id, customer_name_snapshot=original.customer_name_snapshot,
                currency=original.currency, deadline=original.deadline, note=original.note,
                manual_exchange_rate=original.manual_exchange_rate,
                owner_user_id=user.user_id, created_by=user.user_id, updated_by=user.user_id)
            repo.add(session, quote)
            await session.flush()
            original_lines = await repo.lines(session, original)
            original_items = await repo.line_additional_items(session, [row.id for row in original_lines])
            for source in original_lines:
                values = source.model_dump(exclude={"id", "quotation_id", "created_at", "created_by", "updated_at", "updated_by", "deleted_at", "deleted_by", "adopted_cnc_quote_id", "lead_days", "status_code", "first_review_rate", "final_review_rate"})
                if values.get("engineering_unit_price") is not None:
                    values["unit_price"] = values["engineering_unit_price"]
                line = MesQuotationLine(**values, quotation_id=quote.id, status_code="pending", created_by=user.user_id, updated_by=user.user_id)
                repo.add(session, line)
                await session.flush()
                for fee in original_items.get(source.id, []):
                    if fee.is_requested:
                        repo.add(session, MesQuotationAdditionalItem(org_id=line.org_id, quotation_id=quote.id, line_id=line.id,
                            item_code=fee.item_code, item_name_snapshot=fee.item_name_snapshot, is_requested=True,
                            engineering_amount=fee.engineering_amount,
                            amount=None if fee.item_code == "tooling" and tooling_in_unit_price(line) else fee.engineering_amount,
                            created_by=user.user_id))
                await repo.replace_files(session, line, await repo.files(session, source.id), user)
                await repo.replace_tiers(session, line, [t.quantity for t in await repo.tiers(session, source.id)], user)
                old_tiers = {t.quantity: t for t in await repo.tiers(session, source.id)}
                await session.flush()
                for tier in await repo.tiers(session, line.id):
                    source_tier = old_tiers[tier.quantity]
                    base = source_tier.engineering_unit_price if source_tier.engineering_unit_price is not None else source_tier.unit_price
                    tier.unit_price = base
                    tier.engineering_unit_price = base
                    tier.calculation_note = source_tier.calculation_note
            self.touch(session, quote, user, "revise", body.note)
            await session.flush()
            result = await self.data(session, quote, user)
            await session.commit()
            return result

    async def submit_final_review(self, identifier, body, user):
        require(user, "mes:quotation:manage")
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, "mes:quotation:manage", lock=True)
            version(quote, body.version_no)
            check_status(quote, {"sales_adjustment"})
            if quote.submitted_by != user.user_id:
                raise AppException("仅原业务发起人可补充报价并提交复审", 403)
            lines = await repo.lines(session, quote)
            eligible = {line.id for line in lines if line_status(line) == "sales_adjustment"}
            items = body.additional_items
            line_ids = {item.line_id for item in items}
            if len({(i.line_id, i.item_code) for i in items}) != len(items):
                raise AppException("同一询价货品的增加项目不能重复", 422)
            names = {}
            if items:
                if line_ids - eligible:
                    raise AppException("增加项目必须属于本版询价的有效货品", 422)
                options = await dictionaries.options_in_session(session, [QUOTATION_ADDITIONAL_ITEM_DICT])
                names = {option["item_code"]: option["item_name"] for option in options[QUOTATION_ADDITIONAL_ITEM_DICT]}
                if any(item.item_code not in names for item in items):
                    raise AppException("询价增加项目不存在或已停用，请刷新后重新选择", 422)
            submitted = {(item.line_id, item.item_code): item for item in items}
            allocated = {(line.id, "tooling") for line in lines if tooling_in_unit_price(line)}
            if allocated.intersection(submitted):
                raise AppException("开模费已分摊至各档单价，不能重复添加", 422)
            for fee in await repo.additional_items(session, quote):
                if (fee.line_id, fee.item_code) in allocated:
                    continue
                if not fee.is_requested or fee.line_id not in eligible:
                    continue
                value = submitted.get((fee.line_id, fee.item_code))
                if fee.item_code == "tooling" and fee.engineering_amount is None:
                    if not value:
                        # 保留询价原始要求，不生成对客费用。
                        allocated.add((fee.line_id, fee.item_code))
                        fee.amount = None
                        fee.is_fixed_price = False
                        continue
                    if value.is_fixed_price:
                        continue
                if not value or fee.engineering_amount is None:
                    raise AppException(f"请保留并完成询价附加项目：{fee.item_name_snapshot}", 422)
                if not value.is_fixed_price and value.amount != fee.amount:
                    raise AppException("手动调整附加费用时请选择固定金额", 422)
            await repo.replace_additional_items(session, quote, items, names, user, eligible, allocated)
            quote.discount_quantity = body.discount.quantity if body.discount else None
            quote.discount_unit_price = body.discount.unit_price if body.discount else None
            for line in lines:
                if line_status(line) == "sales_adjustment":
                    line.status_code = "final_review"
                    line.updated_by, line.updated_at = user.user_id, utc_now()
            quote.status_code, quote.return_reason = derive_header_status(quote, lines), ""
            self.touch(session, quote, user, "submit_final_review", body.note)
            await session.flush()
            result = await self.data(session, quote, user)
            alert = alert_snapshot(quote, user, "final_review")
            await publish_quote_alert(session, user, alert)
            await session.commit()
            return result

    async def command(self, identifier, action, body, user):
        permission = {
            "submit": "manage", "finish": "price", "return": "price",
            "approve": "approve", "reject": "approve",
            "final_approve": "final_approve", "final_reject": "final_approve",
            "final_return_to_sales": "final_approve", "void": "manage",
        }.get(action)
        if permission is None:
            raise AppException("不支持的询价动作", 422)
        permission = f"mes:quotation:{permission}"
        require(user, permission)
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, permission, lock=True)
            version(quote, body.version_no)
            note = body.note
            if action == "submit":
                check_status(quote, {"draft"})
                lines = await repo.lines(session, quote)
                check_requirements(lines)
                for line in lines:
                    if not any(f.kind != "other" for f in await repo.files(session, line.id)):
                        raise AppException(f"{line.drawing_no}：请上传图纸或模型", 422)
                quote.status_code, quote.return_reason = "pending", ""
                quote.submitted_by = user.user_id

                for line in lines:
                    line.status_code = "pending"
            elif action == "finish":
                lines = await repo.lines(session, quote)
                check_engineering_open(quote, lines)
                await self.submit_ready_lines(session, quote, lines, user)
                quote.engineer_user_id = user.user_id
            elif action in {"return", "reject"}:
                lines = await repo.lines(session, quote)
                if action == "reject":
                    review_lines = [line for line in lines if line_status(line) == "review"]
                    if quote.status_code in {"draft", "voided", "quoted"} or not review_lines:
                        raise AppException("当前询价状态不允许此操作", 409)
                    await self.check_quotation_reviewer(session, quote, user)
                else:
                    check_status(quote, {"pending", "pricing"})
                    if any(line_status(line) in {"review", "sales_adjustment", "final_review", "quoted"} for line in lines):
                        raise AppException("已有货品进入审核，不能整单退回业务", 409)
                if not body.note:
                    raise AppException("请填写退回原因", 422)
                if action == "reject":
                    for line in lines:
                        if line_status(line) == "review":
                            line.status_code = "returned"
                            line.updated_by, line.updated_at = user.user_id, utc_now()
                    quote.status_code = derive_header_status(quote, lines)
                else:
                    quote.status_code = "draft"
                    for line in lines:
                        line.status_code = "pending"
                quote.return_reason = body.note
            elif action in {"final_approve", "final_reject", "final_return_to_sales"}:
                lines = await repo.lines(session, quote)
                final_lines = [line for line in lines if line_status(line) == "final_review"]
                if quote.status_code in {"draft", "voided", "quoted"} or not final_lines:
                    raise AppException("当前询价状态不允许此操作", 409)
                # 初审通过时 touch 记录当前版本的初审人，复审中不允许编辑。
                await self.check_final_reviewer(session, quote, user)
                if action == "final_approve":
                    check_engineering(final_lines)
                    await self.check_tier_prices(session, final_lines)
                    for line in final_lines:
                        if line.lead_days is None or not 1 <= line.lead_days <= 3650:
                            raise AppException(f"{line.drawing_no}：请退回初审补齐最终交期", 422)
                        await self.ensure_engineering_prices(session, line)
                        await self.apply_customer_prices(session, line, user, use_final=True)
                        line.status_code = "quoted"
                        line.updated_by, line.updated_at = user.user_id, utc_now()
                    quote.status_code, quote.return_reason = derive_header_status(quote, lines), ""
                elif action == "final_return_to_sales":
                    if not note:
                        raise AppException("请填写退回业务补充的原因", 422)
                    await self.ensure_business_submitter(session, quote)
                    # 历史单据的初审人由最后修改人推断，退回前保留该身份。
                    quote.initial_approved_by = quote.initial_approved_by or quote.updated_by
                    for line in final_lines:
                        line.status_code = "sales_adjustment"
                        line.updated_by, line.updated_at = user.user_id, utc_now()
                    quote.status_code, quote.return_reason = "sales_adjustment", note
                else:
                    if not body.note:
                        raise AppException("请填写退回初审的原因", 422)
                    for line in final_lines:
                        line.final_review_rate = None
                        await self.apply_customer_prices(session, line, user, use_final=False)
                        line.status_code = "review"
                        line.updated_by, line.updated_at = user.user_id, utc_now()
                    quote.status_code, quote.return_reason = derive_header_status(quote, lines), body.note
            elif action == "void":
                check_status(quote, {"pending", "pricing", "review", "sales_adjustment", "final_review", "quoted"})
                if not note:
                    raise AppException("请填写作废原因", 422)
                # 订单创建也先锁定来源报价，避免检查后又生成订单。
                if await orders.has_quotation_reference(session, quote.id, quote.org_id):
                    raise AppException("本版报价已关联客户订单，不能作废", 409)
                quote.status_code, quote.return_reason = "voided", ""
            else:
                check_status(quote, {"review"})
                await self.check_quotation_reviewer(session, quote, user)
                raise AppException("请填写每项货品的最终交期后审核通过", 422)
            self.touch(session, quote, user, action, note)
            await session.flush()
            if action == "submit":
                await self.schedule_recognition(session, quote, lines, user)
            result = await self.data(session, quote, user)
            scene = {
                "submit": "engineering", "finish": "review", "return": "sales_return",
                "reject": "engineering_return", "final_return_to_sales": "sales_adjustment", "final_reject": "review_return",
            }.get(action)
            alert = alert_snapshot(quote, user, scene) if scene else None
            if action == "final_approve":
                alert = self.completion_alert(quote, user)
            if alert:
                await publish_quote_alert(session, user, alert)
            await session.commit()
            return result

    async def prepare_cnc(self, identifier, line_id, body, user):
        for permission in ("mes:quotation:price", LIST, MANAGE, ANALYZE):
            require(user, permission)
        tickets = []
        try:
            async with get_session_context() as session:
                quote = await repo.get(session, identifier, user, "mes:quotation:price", lock=True)
                version(quote, body.version_no)
                current_lines = await repo.lines(session, quote)
                check_engineering_open(quote, current_lines)
                ensure_org_access(user, quote.org_id, MANAGE)
                ensure_org_access(user, quote.org_id, ANALYZE)
                line = next((row for row in current_lines if row.id == line_id), None)
                if not line:
                    raise AppException("货品不属于本询价", 404)
                if not editable_line(line):
                    raise AppException("该货品已提交审核，不能再做加工核价", 409)
                if line.quantity != int(line.quantity) or line.unit_name.lower() not in {"件", "pcs", "piece", "pieces"}:
                    raise AppException("加工核价目前仅支持整数件数；请人工报价或核对单位", 422)
                bindings = await repo.files(session, line.id)
                if not bindings:
                    raise AppException("请先添加图纸或模型", 422)
                digest = source_hash(line, bindings)
                links = await repo.cnc_links(session, line.id)
                if links and matches_source(links[0], line, bindings):
                    previous = await cnc_repo.part(session, links[0].part_id, user, LIST)
                    previous_job = await cnc_repo.jobs(session, previous.id)
                    if previous_job and (previous_job.status_code in {"queued", "running"} or (
                        not body.is_retry and previous_job.status_code == "completed"
                        and previous.analysis.get("mode") == "quick" and previous.analysis.get("quick_data")
                        and previous.analysis.get("artifact_job") == str(previous_job.id)
                        and previous.analysis.get("ai", {}).get("status") not in {"failed", "partial"}
                        and not previous.analysis.get("geometry_fallback")
                    )):
                        return dict(part_id=str(previous.id), reused=True)
                if any(b.role_key is None for b in bindings):
                    # 历史 PDF 与图片可能属于同一用途，识别时不修改历史记录。
                    entries = []
                    for b in bindings:
                        info = await files.download_url(b.attachment_id, user)
                        entries.append((b.model_copy(), info["name"]))
                    assign_file_roles(entries)
                    bindings = [b for b, _ in entries]
                bindings = [b for b in bindings if b.role_key != "extra"]
                if not bindings:
                    raise AppException("没有可用于 AI 报价的主图纸或主模型", 422)
                kinds = set()
                for binding in bindings:
                    if binding.kind == "pdf":
                        kinds.add("pdf")
                    else:
                        info = await files.download_url(binding.attachment_id, user)
                        kinds.add(input_kind(analysis_kind(info["name"]), info["name"]))
                try:
                    has_drawing = bool(kinds & {"pdf", "drawing", "dwg"})
                    request = (AnalysisRequest(cloud_allowed=body.cloud_allowed) if has_drawing
                               else AnalysisRequest(mode="local", cloud_allowed=False))
                    plan = analysis_plan(kinds, request, cnc_settings(), quick=True)
                except ValueError as error:
                    raise AppException(str(error), 422) from error
                originals = []
                for binding in bindings:
                    original, content = await files.read_content(session, binding.attachment_id, user=user)
                    validate_content(original.original_file_name, content)
                    originals.append((original, content))
                    ticket = await files.upload_bytes(scene_code=CNC_SCENE, file_name=original.original_file_name,
                        content_type=original.content_type, content=content, user=user)
                    tickets.append(ticket)
                part = CncPart(org_id=quote.org_id, name=line.drawing_no, quantity=int(line.quantity),
                    material=line.customer_material, treatment=line.surface_treatment, created_by=user.user_id, updated_by=user.user_id)
                cnc_repo.add(session, part)
                await session.flush()
                await files.bind(session, [UUID(ticket["id"]) for ticket in tickets], user=user, org_id=quote.org_id,
                    scene_code=CNC_SCENE, business_type_code=CNC_SCENE, business_id=part.id)
                for ticket, (original, content) in zip(tickets, originals, strict=True):
                    cnc_repo.add(session, CncDrawingFile(org_id=quote.org_id, part_id=part.id, attachment_id=UUID(ticket["id"]),
                        kind_code=analysis_kind(original.original_file_name), sha256=hashlib.sha256(content).hexdigest(), created_by=user.user_id, updated_by=user.user_id))
                job = CncAnalysisJob(org_id=quote.org_id, part_id=part.id, auth_user_id=user.auth_user_id,
                    is_use_ai=plan["use_ai"], is_use_ocr=plan["use_ocr"], created_by=user.user_id, updated_by=user.user_id)
                cnc_repo.add(session, job)
                await session.flush()
                part.analysis = {"mode": "quick", "quick_job": str(job.id)}
                repo.add(session, MesQuotationCnc(org_id=quote.org_id, line_id=line.id, part_id=part.id, source_hash=digest,
                    created_by=user.user_id, updated_by=user.user_id))
                await session.commit()
                return dict(part_id=str(part.id), reused=False)
        except Exception:
            for ticket in tickets:
                await files.discard(UUID(ticket["id"]), user)
            raise

    async def adoption_basis(self, session, quote, line, user, *, cnc_quote_id=None, lock=False):
        if line is None:
            raise AppException("货品不属于本询价", 404)
        links = await repo.cnc_links(session, line.id)
        bindings = await repo.files(session, line.id)
        if not links or not matches_source(links[0], line, bindings):
            raise AppException("核价来源已变化，请重新分析", 409)
        part = await cnc_repo.part(session, links[0].part_id, user, LIST, lock=lock)
        if part.quantity != line.quantity or (line.surface_treatment and part.treatment != line.surface_treatment):
            raise AppException("加工核价数量或表面处理已偏离询价要求，请核对后重新核价", 409)
        history = await cnc_repo.quotes(session, part.id)
        if not history:
            raise AppException("尚未完成工程核算", 409)
        if history[0].version_no != part.version_no:
            raise AppException("核价依据已更新，请重新核算后确认采用", 409)
        if cnc_quote_id is not None and history[0].id != cnc_quote_id:
            raise AppException("核价快照已变化，请重新确认", 409)
        if part.org_id != quote.org_id:
            raise AppException("核价零件不属于当前询价组织", 409)
        if await cnc_repo.active(session, part.id):
            raise AppException("核价任务仍在执行，请稍后重试", 409)
        job = await cnc_repo.jobs(session, part.id)
        if job is not None and job.status_code != "completed":
            raise AppException("核价任务尚未成功完成，请完成分析后再采用", 409)
        operations = history[0].inputs_snapshot.get("operations", [])
        if any(not row.get("process_id") for row in operations):
            raise AppException("核价工序未全部选择正式工艺，请重新分析并核算后再确认采用",422)
        if operations:
            from .process_matching import matching_catalog, canonical_operations
            catalogue = await matching_catalog(session, part.org_id, user, LIST, lock=lock)
            canonical_operations(operations, catalogue, require_selected=True)
        return part, history[0], links[0], source_hash(line, bindings)

    def apply_adoption(self, line, part, snapshot, link, digest, unit_price, user):
        line.manual_cost = None
        line.quoted_material, line.unit_price = part.material, unit_price
        weight = snapshot_net_weight(snapshot)
        if weight is not None:
            line.weight_kg = weight
        if link.source_hash != digest:
            link.source_hash = digest
            link.updated_by, link.updated_at = user.user_id, utc_now()
        line.adopted_cnc_quote_id = snapshot.id
        line.updated_by, line.updated_at = user.user_id, utc_now()

    def cnc_price(self, snapshot):
        currency = snapshot.result_snapshot.get("currency", "CNY")
        try:
            price = Decimal(str(snapshot.unit_price))
        except (InvalidOperation, ValueError):
            raise AppException("核价金额无效，请重新核算", 422)
        if not price.is_finite() or price < 0 or currency not in {"CNY", "EUR", "USD"}:
            raise AppException("核价金额或币种无效，请重新核算", 422)
        return price, currency

    def suggested_price(self, quote, snapshot, exchange_rate):
        price, currency = self.cnc_price(snapshot)
        if currency != quote.currency:
            if exchange_rate is None:
                raise AppException(f"请填写汇率（1 {quote.currency} 折合多少 {currency}）后自动回填", 422)
            price /= exchange_rate
        price = price.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if price > Decimal("100000000"):
            raise AppException("换算后的单价超过允许范围，请核对汇率或手动填写", 422)
        return price

    def adoption_note(self, note, quote, exchange_rate, automatic_count, source_currencies, reference=None):
        notes = [note] if note else []
        if automatic_count:
            notes.append(f"AI 核价自动回填 {automatic_count} 项")
            if exchange_rate is not None:
                notes.extend(f"汇率：1 {quote.currency} = {exchange_rate} {currency}"
                    for currency in sorted(source_currencies) if currency != quote.currency)
                provenance = reference_note(reference, quote.currency, source_currencies, exchange_rate) if source_currencies - {quote.currency} else ""
                if provenance:
                    notes.append(provenance)
        return "；".join(notes)

    async def adoption_preview(self, identifier, body, user):
        for permission in ("mes:quotation:list", "mes:quotation:price", LIST):
            require(user, permission)
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, "mes:quotation:price")
            version(quote, body.version_no)
            current_lines = await repo.lines(session, quote)
            check_engineering_open(quote, current_lines)
            lines = {line.id: line for line in current_lines}
            results = []
            for identifier in body.line_ids:
                try:
                    part, snapshot, _, _ = await self.adoption_basis(session, quote, lines.get(identifier), user)
                    weight = snapshot_net_weight(snapshot)
                    raw_price, currency = self.cnc_price(snapshot)
                    suggested, price_message = None, ""
                    try:
                        suggested = str(self.suggested_price(quote, snapshot, body.exchange_rate))
                    except AppException as error:
                        price_message = error.message
                    results.append(dict(line_id=str(identifier), can_adopt=True, cnc_quote_id=str(snapshot.id),
                        quoted_material=part.material, net_weight_kg=str(weight) if weight is not None else None,
                        cnc_unit_price=str(raw_price), cnc_currency=currency,
                        suggested_unit_price=suggested, price_message=price_message, message="可采用"))
                except AppException as error:
                    results.append(dict(line_id=str(identifier), can_adopt=False, message=error.message))
            return dict(items=results)

    async def adopt_batch(self, identifier, body, user):
        for permission in ("mes:quotation:list", "mes:quotation:price", LIST):
            require(user, permission)
        if not body.is_confirmed:
            raise AppException("请确认已逐项核对核价依据和对客单价", 422)
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, "mes:quotation:price", lock=True)
            version(quote, body.version_no)
            current_lines = await repo.lines(session, quote)
            check_engineering_open(quote, current_lines)
            lines = {line.id: line for line in current_lines}
            results = []
            adopted = []
            automatic_count, source_currencies = 0, set()
            for value in body.lines:
                line = lines.get(value.line_id)
                try:
                    if line is not None and not editable_line(line):
                        raise AppException("该货品已提交审核，不能再采用核价", 409)
                    part, snapshot, link, digest = await self.adoption_basis(session, quote, line, user,
                        cnc_quote_id=value.cnc_quote_id, lock=True)
                    unit_price = self.suggested_price(quote, snapshot, body.exchange_rate)
                except AppException as error:
                    results.append(dict(line_id=str(value.line_id), is_success=False,
                        code=error.status_code, message=error.message))
                    continue
                self.apply_adoption(line, part, snapshot, link, digest, unit_price, user)
                adopted.append(line)
                automatic_count += 1
                source_currencies.add(self.cnc_price(snapshot)[1])
                results.append(dict(line_id=str(value.line_id), is_success=True, code=0, message="已采用核价"))
            count = sum(row["is_success"] for row in results)
            if count:
                await self.generate_leads(session, quote, adopted, user)
                quote.status_code, quote.engineer_user_id = ("sales_adjustment" if quote.status_code == "sales_adjustment" else "pricing"), user.user_id
                self.touch(session, quote, user, "adopt", self.adoption_note(
                    body.note or f"批量采用 {count} 项核价", quote, body.exchange_rate, automatic_count,
                    source_currencies, body.exchange_rate_reference))
                await session.flush()
            result = dict(quotation=await self.data(session, quote, user), items=results)
            await session.commit()
            return result

    async def adopt(self, identifier, line_id, body, user):
        require(user, "mes:quotation:price")
        require(user, LIST)
        if not body.is_confirmed:
            raise AppException("请确认已复核核价依据及最终单价", 422)
        async with get_session_context() as session:
            quote = await repo.get(session, identifier, user, "mes:quotation:price", lock=True)
            version(quote, body.version_no)
            current_lines = await repo.lines(session, quote)
            check_engineering_open(quote, current_lines)
            line = next((row for row in current_lines if row.id == line_id), None)
            if line is not None and not editable_line(line):
                raise AppException("该货品已提交审核，不能再采用核价", 409)
            part, snapshot, link, digest = await self.adoption_basis(session, quote, line, user,
                cnc_quote_id=body.cnc_quote_id, lock=True)
            unit_price = self.suggested_price(quote, snapshot, body.exchange_rate)
            self.apply_adoption(line, part, snapshot, link, digest, unit_price, user)
            await self.generate_leads(session, quote, [line], user)
            quote.status_code, quote.engineer_user_id = ("sales_adjustment" if quote.status_code == "sales_adjustment" else "pricing"), user.user_id
            self.touch(session, quote, user, "adopt", self.adoption_note(body.note, quote,
                body.exchange_rate, 1, {self.cnc_price(snapshot)[1]}, body.exchange_rate_reference))
            await session.flush()
            result = await self.data(session, quote, user)
            await session.commit()
            return result


service = QuotationService()


async def file_access(session, user, line_id):
    if "mes" not in getattr(user, "enabled_plugin_keys", []):
        return False
    if "mes:quotation:list" in user.permissions and await repo.file_access(session, user, line_id):
        return True
    if "mes:sales_order:list" in user.permissions:
        return await orders.file_access(session, line_id, user)
    return False


register_file_access(SCENE, file_access)
