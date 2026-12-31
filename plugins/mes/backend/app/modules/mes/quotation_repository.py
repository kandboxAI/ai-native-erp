from sqlalchemy import select, func, or_, and_, delete, case, tuple_, update
from sqlalchemy.orm import aliased
from uuid import UUID
from app.auth.scope_filters import scoped_conditions
from app.modules.user_profile.models import SysUser
from app.modules.user_profile.public import same_department_condition
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from .quotation_models import MesQuotation as Quote, MesQuotationLine as Line, MesQuotationFile as File, MesQuotationCnc as Cnc, MesQuotationEvent as Event
from .archive_models import MesCustomer
from .archive_repository import customer_document_conditions, customer_scope_conditions
from .quotation_models import MesQuotationPriceTier as Tier
from .quotation_models import MesQuotationAdditionalItem as AdditionalItem
from .quotation_models import MesQuotationRecognition as Recognition
from .cnc.models import CncQuote


def quotation_read_conditions(user):
    return [*scoped_conditions(Quote, user, "mes:quotation:list"), *customer_document_conditions(Quote, user)]


def same_route_requirements(source, target):
    return and_(
        source.org_id == target.org_id,
        *(func.lower(func.trim(getattr(source, key))) == func.lower(func.trim(getattr(target, key)))
          for key in ("drawing_no", "customer_material", "unit_name")),
        func.trim(source.drawing_revision) == func.trim(target.drawing_revision),
        func.trim(source.customer_dimensions) == func.trim(target.customer_dimensions),
        func.trim(source.heat_treatment) == func.trim(target.heat_treatment),
        func.trim(source.surface_treatment) == func.trim(target.surface_treatment),
    )


def has_cnc_source(line, snapshot):
    return select(Cnc.id).where(Cnc.line_id == line.id, Cnc.part_id == snapshot.part_id,
        Cnc.org_id == line.org_id, Cnc.deleted_at.is_(None)).correlate(line, snapshot).exists()


class QuotationRepository:
    async def historical_references(self, session, quote_id, user):
        """一次查询取得每个当前图号最匹配的已审核历史，不扩大组织/客户/权限范围。"""
        previous, item, tier = aliased(Quote), aliased(Line), aliased(Tier)
        price = case((item.quantity == Line.quantity, item.unit_price), else_=tier.unit_price)
        comparable = and_(previous.currency == Quote.currency,
            item.drawing_revision == Line.drawing_revision,
            item.customer_dimensions == Line.customer_dimensions,
            func.lower(func.trim(item.customer_material)) == func.lower(func.trim(Line.customer_material)),
            item.heat_treatment == Line.heat_treatment,
            item.surface_treatment == Line.surface_treatment,
            func.lower(func.trim(item.unit_name)) == func.lower(func.trim(Line.unit_name)), price.is_not(None))
        statement = select(Line.id.label("line_id"), item.id.label("quotation_line_id"),
            previous.quote_no, previous.revision, previous.updated_at.label("quoted_at"), previous.currency,
            item.drawing_revision, item.quoted_material, item.weight_kg, item.unit_name,
            case((price.is_not(None), Line.quantity), else_=item.quantity).label("quantity"),
            case((price.is_not(None), price), else_=item.unit_price).label("unit_price"),
            comparable.label("is_compatible"),
            func.row_number().over(partition_by=Line.id,
                order_by=(comparable.desc(), previous.updated_at.desc(), previous.id.desc(), item.sequence_no)).label("rank")
            ).select_from(Quote).join(Line, Line.quotation_id == Quote.id)
        statement = statement.join(previous, and_(previous.org_id == Quote.org_id,
            previous.customer_id == Quote.customer_id, previous.id != Quote.id))
        statement = statement.join(item, and_(item.quotation_id == previous.id, item.org_id == previous.org_id,
            func.lower(func.trim(item.drawing_no)) == func.lower(func.trim(Line.drawing_no))))
        statement = statement.outerjoin(tier, and_(tier.line_id == item.id, tier.org_id == previous.org_id,
            tier.quantity == Line.quantity, tier.deleted_at.is_(None)))
        ranked = statement.where(Quote.id == quote_id, Line.org_id == Quote.org_id, Line.deleted_at.is_(None),
            previous.status_code == "quoted", item.deleted_at.is_(None), item.unit_price.is_not(None),
            *quotation_read_conditions(user), *scoped_conditions(Quote, user, "mes:quotation:price"),
            *scoped_conditions(previous, user, "mes:quotation:list"), *scoped_conditions(previous, user, "mes:quotation:price")
            ).subquery()
        rows = (await session.execute(select(ranked).where(ranked.c.rank == 1))).mappings().all()
        return {row["line_id"]: dict(row) for row in rows}

    async def historical_routes(self, session, quote_id, user, selections=None):
        previous, item = aliased(Quote), aliased(Line)
        statement = select(Line.id.label("line_id"), item.id.label("quotation_line_id"),
            previous.quote_no, previous.revision, item.quoted_material,
            CncQuote.id.label("snapshot_id"), CncQuote.inputs_snapshot,
            func.row_number().over(partition_by=Line.id,
                order_by=(previous.updated_at.desc(), previous.id.desc(), item.sequence_no)).label("rank")
            ).select_from(Quote).join(Line, Line.quotation_id == Quote.id)
        statement = statement.join(previous, and_(previous.org_id == Quote.org_id,
            previous.customer_id == Quote.customer_id, previous.id != Quote.id))
        statement = statement.join(item, and_(item.quotation_id == previous.id, same_route_requirements(item, Line)))
        statement = statement.join(CncQuote, and_(CncQuote.id == item.adopted_cnc_quote_id,
            CncQuote.org_id == item.org_id, has_cnc_source(item, CncQuote)))
        statement = statement.where(Quote.id == quote_id, Line.org_id == Quote.org_id, Line.deleted_at.is_(None),
            func.trim(Line.drawing_revision) != "",
            previous.status_code == "quoted", item.deleted_at.is_(None), func.trim(item.quoted_material) != "",
            CncQuote.inputs_snapshot["operations"][0]["name"].as_string().is_not(None),
            *quotation_read_conditions(user), *scoped_conditions(Quote, user, "mes:quotation:price"),
            *scoped_conditions(previous, user, "mes:quotation:list"), *scoped_conditions(previous, user, "mes:quotation:price"))
        if selections is not None:
            statement = statement.where(tuple_(Line.id, item.id).in_(list(selections.items())))
        else:
            current = func.lower(func.trim(Line.quoted_material))
            statement = statement.where(Line.adopted_cnc_quote_id.is_(None),
                or_(current == "", current == func.lower(func.trim(item.quoted_material))))
        ranked = statement.subquery()
        rows = (await session.execute(select(ranked).where(ranked.c.rank == 1))).mappings().all()
        return {row["line_id"]: row for row in rows}

    async def customer_order_count(self, session, quote_id, user):
        from .sales_order_models import MesSalesOrder as Order, MesSalesOrderLine as OrderLine
        return (await session.execute(select(func.count(func.distinct(Order.id))).join(OrderLine, OrderLine.order_id == Order.id)
            .join(Line, Line.id == OrderLine.quotation_line_id).where(Line.quotation_id == quote_id,
                OrderLine.org_id == Order.org_id, Line.org_id == Order.org_id, OrderLine.deleted_at.is_(None),
                *scoped_conditions(Order, user, "mes:sales_order:list"), *customer_document_conditions(Order, user)))).scalar_one()

    async def tiers(self, session, line_id):
        return (await session.execute(select(Tier).where(Tier.line_id == line_id, Tier.deleted_at.is_(None)).order_by(Tier.quantity))).scalars().all()

    async def replace_tiers(self, session, line, quantities, user, *, clear_prices=False):
        current = {row.quantity: row for row in await self.tiers(session, line.id)}
        # 已审核报价不可编辑；有订单引用的旧档仅软删除，不删除历史外键。
        for quantity, row in current.items():
            if quantity not in quantities:
                row.deleted_at, row.deleted_by = utc_now(), user.user_id
        for quantity in quantities:
            row = current.get(quantity)
            if row is None:
                # 取回曾移除的同数量档以满足唯一约束；不恢复其旧价格。
                row = (await session.execute(select(Tier).where(Tier.line_id == line.id, Tier.quantity == quantity))).scalar_one_or_none()
                if row is None:
                    row = Tier(org_id=line.org_id, line_id=line.id, quantity=quantity, created_by=user.user_id)
                    session.add(row)
                row.deleted_at = row.deleted_by = None
                row.unit_price, row.engineering_unit_price, row.calculation_note = None, None, ""
            elif clear_prices:
                row.unit_price, row.engineering_unit_price, row.calculation_note = None, None, ""
            row.updated_at, row.updated_by = utc_now(), user.user_id

    async def manual_history(self, session, quote, line_id, user):
        # 历史参数独立按需查询，允许数量档变化，但要求客户、图纸、材料与处理要求一致。
        target = aliased(Line)
        statement = (select(Quote, Line)
            .join(Line, Line.quotation_id == Quote.id)
            .join(target, and_(target.id == line_id, target.quotation_id == quote.id,
                               target.deleted_at.is_(None), same_route_requirements(Line, target)))
            .where(*quotation_read_conditions(user), *scoped_conditions(Quote, user, "mes:quotation:price"),
                   Quote.id != quote.id, Quote.org_id == quote.org_id, Quote.customer_id == quote.customer_id,
                   Quote.currency == quote.currency, Quote.status_code == "quoted",
                   Line.deleted_at.is_(None), Line.org_id == Quote.org_id, Line.manual_cost.is_not(None))
            .order_by(Quote.updated_at.desc(), Quote.id.desc(), Line.sequence_no).limit(1))
        return (await session.execute(statement)).first()

    async def historical_prices(self, session, user, drawing_no, customer_id, page, size):
        statement = select(Quote, Line).join(Line, Line.quotation_id == Quote.id).where(
            *quotation_read_conditions(user),
            *scoped_conditions(Quote, user, "mes:quotation:price"),
            Line.deleted_at.is_(None), Line.org_id == Quote.org_id, Quote.status_code == "quoted",
            func.lower(Line.drawing_no) == drawing_no.strip().lower())
        if customer_id:
            statement = statement.where(Quote.customer_id == customer_id)
        total = (await session.execute(select(func.count()).select_from(statement.subquery()))).scalar_one()
        rows = (await session.execute(statement.order_by(Quote.updated_at.desc(), Quote.id.desc(), Line.sequence_no).offset((page-1)*size).limit(size))).all()
        return rows, total
    def line_exists(self, status_codes):
        return select(Line.id).where(Quote.status_code.not_in(("draft", "voided", "quoted")),
            Line.quotation_id == Quote.id, Line.org_id == Quote.org_id,
            Line.deleted_at.is_(None), Line.status_code.in_(tuple(status_codes))).correlate(Quote).exists()

    def review_stages(self, user):
        stages = []
        if "mes:quotation:approve" in user.permissions:
            reviewers = [or_(Quote.engineer_user_id.is_(None), Quote.engineer_user_id != user.user_id)]
            if "mes:quotation:approve_self" in user.permissions:
                reviewers.append(and_(Quote.engineer_user_id == user.user_id,
                    *scoped_conditions(Quote, user, "mes:quotation:approve_self")))
            stages.append(("review", and_(self.line_exists(("review",)),
                same_department_condition(Quote.engineer_user_id, user.user_id),
                or_(*reviewers),
                *scoped_conditions(Quote, user, "mes:quotation:approve"))))
        if "mes:quotation:final_approve" in user.permissions:
            approved_by_user = select(Event.id).where(Event.quotation_id == Quote.id, Event.org_id == Quote.org_id,
                Event.action_key.in_(("approve", "submit_final_review")), Event.created_by == user.user_id).correlate(Quote).exists()
            stages.append(("final_review", and_(self.line_exists(("final_review",)),
                Quote.engineer_user_id != user.user_id, ~approved_by_user,
                or_(Quote.initial_approved_by.is_(None), Quote.initial_approved_by != user.user_id),
                *scoped_conditions(Quote, user, "mes:quotation:final_approve"))))
        return stages

    async def approvable_ids(self, session, rows, user, *, stage="review"):
        ids = [row.id for row in rows]
        if not ids:
            return set()
        stages = [condition for key, condition in self.review_stages(user) if key == stage]
        if not stages:
            return set()
        query = select(Quote.id).where(Quote.id.in_(ids),
            *quotation_read_conditions(user), or_(*stages))
        return set((await session.execute(query)).scalars())

    def sales_adjustment_stage(self, user):
        return and_(Quote.status_code == "sales_adjustment", Quote.submitted_by == user.user_id,
            *scoped_conditions(Quote, user, "mes:quotation:manage"))

    async def adjustable_ids(self, session, rows, user):
        ids = [row.id for row in rows if row.status_code == "sales_adjustment" and row.submitted_by == user.user_id]
        if not ids or "mes:quotation:manage" not in user.permissions:
            return set()
        query = select(Quote.id).where(Quote.id.in_(ids), self.sales_adjustment_stage(user),
            *quotation_read_conditions(user))
        return set((await session.execute(query)).scalars())

    async def line_progress(self, session, quote_ids):
        if not quote_ids:
            return {}
        rows = (await session.execute(select(Line.quotation_id, Line.status_code, func.count()).where(
            Line.quotation_id.in_(quote_ids), Line.deleted_at.is_(None)
            ).group_by(Line.quotation_id, Line.status_code))).all()
        progress = {quote_id: dict(pending=0, review=0, sales_adjustment=0, final_review=0, quoted=0, returned=0, total=0) for quote_id in quote_ids}
        for quote_id, status_code, count in rows:
            item = progress[quote_id]
            item["total"] += count
            if status_code in item:
                item[status_code] += count
            else:
                item["pending"] += count
        return progress

    async def todos(self, session, user, limit, *, keyword=""):
        stages = [condition for _, condition in self.review_stages(user)]
        if "mes:quotation:price" in user.permissions:
            # 工程是共享待办池；保存不完成交接。仍有待报价或退回货品时，工程待办保留。
            stages.append(and_(Quote.status_code.in_(("pending", "pricing", "review", "sales_adjustment", "final_review")),
                self.line_exists(("pending", "returned")),
                *scoped_conditions(Quote, user, "mes:quotation:price")))
        if "mes:quotation:manage" in user.permissions:
            stages.append(self.sales_adjustment_stage(user))
            stages.append(and_(Quote.status_code == "draft", Quote.return_reason != "",
                or_(Quote.owner_user_id == user.user_id,
                    and_(Quote.owner_user_id.is_(None), Quote.created_by == user.user_id)),
                *scoped_conditions(Quote, user, "mes:quotation:manage")))
        if not stages:
            return [], 0
        statement = select(Quote).where(*quotation_read_conditions(user), or_(*stages))
        if keyword.strip():
            statement = statement.where(or_(Quote.quote_no.icontains(keyword.strip(), autoescape=True),
                                            Quote.title.icontains(keyword.strip(), autoescape=True)))
        total = (await session.execute(select(func.count()).select_from(statement.subquery()))).scalar_one()
        rows = (await session.execute(statement.order_by(Quote.updated_at.desc(), Quote.id.desc()).limit(limit))).scalars().all()
        return rows, total

    async def backfill_line_status(self, session):
        mapping = {"sales_adjustment": "sales_adjustment", "review": "review", "final_review": "final_review", "quoted": "quoted"}
        quotes = (await session.execute(select(Quote).where(Quote.deleted_at.is_(None),
            Quote.status_code.in_(tuple(mapping))))).scalars().all()
        for quote in quotes:
            lines = await self.lines(session, quote)
            if lines and all(line.status_code == "pending" for line in lines):
                for line in lines:
                    line.status_code = mapping[quote.status_code]

    async def backfill_engineering_prices(self, session):
        lines = (await session.execute(select(Line).where(Line.deleted_at.is_(None),
            Line.engineering_unit_price.is_(None), Line.unit_price.is_not(None)))).scalars().all()
        for line in lines:
            line.engineering_unit_price = line.unit_price
        tiers = (await session.execute(select(Tier).where(Tier.deleted_at.is_(None),
            Tier.engineering_unit_price.is_(None), Tier.unit_price.is_not(None)))).scalars().all()
        for tier in tiers:
            tier.engineering_unit_price = tier.unit_price

    def add(self, session, row):
        session.add(row)

    async def detail_actions(self, session, quote, user):
        """详情页按单据范围判断可办理动作，与操作接口同时要求列表范围。"""
        flags = {"can_manage": "mes:quotation:manage", "can_price": "mes:quotation:price",
                 "can_export": "mes:quotation:export"}
        columns = [and_(*scoped_conditions(Quote, user, key)).label(name)
                   for name, key in flags.items() if key in user.permissions]
        allowed = {}
        if columns:
            statement = select(*columns).where(Quote.id == quote.id, *scoped_conditions(Quote, user, "mes:quotation:list"))
            allowed = (await session.execute(statement)).mappings().one_or_none() or {}
        return {name: bool(allowed.get(name)) for name in flags}

    async def get(self, session, identifier, user, permission, *, lock=False):
        identifier = UUID(str(identifier))
        statement = select(Quote).where(Quote.id == identifier, *quotation_read_conditions(user)).execution_options(populate_existing=True)
        if permission != "mes:quotation:list":
            statement = statement.where(*scoped_conditions(Quote, user, permission))
        if lock:
            statement = statement.with_for_update()
        row = (await session.execute(statement)).scalar_one_or_none()
        if row is None:
            raise AppException("询价不存在或无权访问", 404)
        return row

    async def visible(self, session, identifier, user, permission):
        return (await session.execute(select(Quote.id).where(Quote.id == identifier,
            *scoped_conditions(Quote, user, permission), *customer_document_conditions(Quote, user)))).first() is not None

    async def page(self, session, user, keyword, status, page, size):
        statement = select(Quote).where(*quotation_read_conditions(user))
        if keyword:
            statement = statement.where(or_(Quote.quote_no.icontains(keyword, autoescape=True), Quote.title.icontains(keyword, autoescape=True), Quote.customer_name_snapshot.icontains(keyword, autoescape=True)))
        if status == "review":
            statement = statement.where(or_(Quote.status_code == "review", self.line_exists(("review",))))
        elif status == "final_review":
            statement = statement.where(or_(Quote.status_code == "final_review", self.line_exists(("final_review",))))
        elif status == "pricing":
            statement = statement.where(or_(Quote.status_code == "pricing",
                and_(Quote.status_code.in_(("review", "sales_adjustment", "final_review")), self.line_exists(("pending", "returned")))))
        elif status:
            statement = statement.where(Quote.status_code == status)
        total = (await session.execute(select(func.count()).select_from(statement.subquery()))).scalar_one()
        rows = (await session.execute(statement.order_by(Quote.created_at.desc(), Quote.id.desc()).offset((page-1)*size).limit(size))).scalars().all()
        return rows, total

    @staticmethod
    def customers_statement(org_id, user):
        return select(MesCustomer).where(MesCustomer.org_id == org_id, MesCustomer.is_active.is_(True),
            *customer_scope_conditions(user, "mes:quotation:manage"))

    async def customer(self, session, identifier, org_id, user):
        statement = self.customers_statement(org_id, user).where(MesCustomer.id == identifier)
        row = (await session.execute(statement)).scalar_one_or_none()
        if row is None:
            raise AppException("客户不存在、已停用或无权选用", 422)
        return row

    async def customers(self, session, org_id, user):
        statement = self.customers_statement(org_id, user).order_by(MesCustomer.customer_no).limit(500)
        return (await session.execute(statement)).scalars().all()

    async def lines(self, session, quote):
        return (await session.execute(select(Line).where(Line.quotation_id == quote.id, Line.org_id == quote.org_id, Line.deleted_at.is_(None)).order_by(Line.sequence_no))).scalars().all()

    async def line_counts(self, session, quotation_ids):
        if not quotation_ids:
            return {}
        statement = (select(Line.quotation_id, func.count()).join(Quote, Quote.id == Line.quotation_id)
            .where(Line.quotation_id.in_(quotation_ids), Line.org_id == Quote.org_id, Line.deleted_at.is_(None))
            .group_by(Line.quotation_id))
        return {quote_id: count for quote_id, count in (await session.execute(statement)).all()}

    async def line_additional_items(self, session, line_ids):
        if not line_ids:
            return {}
        statement = (select(AdditionalItem).join(Line, Line.id == AdditionalItem.line_id)
            .where(Line.id.in_(line_ids), Line.deleted_at.is_(None), AdditionalItem.deleted_at.is_(None),
                AdditionalItem.quotation_id == Line.quotation_id, AdditionalItem.org_id == Line.org_id))
        grouped = {}
        for item in (await session.execute(statement.order_by(AdditionalItem.id))).scalars():
            grouped.setdefault(item.line_id, []).append(item)
        return grouped

    async def additional_items(self, session, quote):
        statement = select(AdditionalItem).where(
            AdditionalItem.quotation_id == quote.id,
            AdditionalItem.org_id == quote.org_id,
            AdditionalItem.deleted_at.is_(None),
        ).order_by(AdditionalItem.id)
        return (await session.execute(statement)).scalars().all()

    async def replace_additional_items(self, session, quote, items, names, user, eligible, allocated):
        current = {(row.line_id, row.item_code): row for row in await self.additional_items(session, quote)
                   if row.line_id in eligible and (row.line_id, row.item_code) not in allocated}
        now = utc_now()
        for item in items:
            row = current.pop((item.line_id, item.item_code), None)
            if row is None:
                row = AdditionalItem(quotation_id=quote.id, org_id=quote.org_id, line_id=item.line_id,
                    created_by=user.user_id)
                session.add(row)
            row.item_code, row.item_name_snapshot, row.amount = item.item_code, names[item.item_code], item.amount
            row.is_fixed_price = not row.is_requested or item.is_fixed_price
            row.updated_at, row.updated_by = now, user.user_id
        for row in current.values():
            row.deleted_at, row.deleted_by = now, user.user_id
            row.updated_at, row.updated_by = now, user.user_id

    async def line_files(self, session, quote, line_id):
        line = (await session.execute(select(Line).where(
            Line.id == line_id, Line.quotation_id == quote.id, Line.org_id == quote.org_id,
            Line.deleted_at.is_(None)))).scalar_one_or_none()
        if not line:
            raise AppException("询价货品不存在或无权查看", 404)
        return await self.files(session, line.id)

    async def model_candidates(self, session, line_ids):
        if not line_ids:
            return []
        statement = (select(File).join(Line, Line.id == File.line_id)
            .where(Line.id.in_(line_ids), Line.deleted_at.is_(None), File.org_id == Line.org_id,
                   File.deleted_at.is_(None), File.kind == "model"))
        return (await session.execute(statement)).scalars().all()

    async def recognition_sources(self, session, quote, lines):
        """调用方已按操作权限取得询价及货品，按组织再次约束附件和任务。"""
        ids = [line.id for line in lines if line.org_id == quote.org_id and line.quotation_id == quote.id]
        if not ids:
            return {}, {}
        bindings, latest = {}, {}
        for row in (await session.execute(select(File).where(
            File.org_id == quote.org_id, File.line_id.in_(ids), File.deleted_at.is_(None),
            or_(File.role_key.is_(None), File.role_key != "extra")).order_by(File.id))).scalars():
            bindings.setdefault(row.line_id, []).append(row)
        for task in (await session.execute(select(Recognition).where(
            Recognition.org_id == quote.org_id, Recognition.line_id.in_(ids), Recognition.deleted_at.is_(None)
        ).order_by(Recognition.created_at.desc(), Recognition.id.desc()))).scalars():
            latest.setdefault(task.line_id, task)
        return bindings, latest

    async def recognition_line(self, session, job):
        return (await session.execute(select(Line).where(Line.id == job.line_id,
            Line.org_id == job.org_id, Line.deleted_at.is_(None)))).scalar_one_or_none()

    async def recognition_job(self, session, identifier, *, lock=False):
        statement = select(Recognition).where(Recognition.id == identifier, Recognition.deleted_at.is_(None))
        if lock:
            statement = statement.with_for_update()
        return (await session.execute(statement)).scalar_one_or_none()

    async def claim_recognition(self, session):
        # 只在当前租户领取。升级前跳过，租约中断不得自动再次产生云服务费用。
        if not (await session.execute(select(func.to_regclass(Recognition.__tablename__)))).scalar_one():
            return None
        await session.execute(update(Recognition).where(Recognition.deleted_at.is_(None),
            Recognition.status_code == "running", Recognition.lease_expires_at < utc_now()
        ).values(status_code="failed", stage="识别超时，可重试", updated_at=utc_now()))
        return (await session.execute(select(Recognition).where(Recognition.status_code == "queued",
            Recognition.deleted_at.is_(None)).order_by(Recognition.created_at, Recognition.id)
            .with_for_update(skip_locked=True).limit(1))).scalar_one_or_none()

    async def files(self, session, line_id):
        return (await session.execute(select(File).where(File.line_id == line_id, File.deleted_at.is_(None)).order_by(File.role_key == "extra", File.id))).scalars().all()

    async def file_access(self, session, user, line_id):
        return (await session.execute(select(Line.id).join(Quote, Line.quotation_id == Quote.id).where(
            Line.id == line_id, Line.org_id == Quote.org_id, Line.deleted_at.is_(None),
            *quotation_read_conditions(user)))).first() is not None

    async def replace_files(self, session, line, values, user):
        await session.execute(delete(File).where(File.line_id == line.id))
        for value in values:
            session.add(File(line_id=line.id, org_id=line.org_id, attachment_id=value.attachment_id, kind=value.kind, role_key=value.role_key, created_by=user.user_id, updated_by=user.user_id))

    async def cnc_links(self, session, line_id):
        return (await session.execute(select(Cnc).where(Cnc.line_id == line_id, Cnc.deleted_at.is_(None)).order_by(Cnc.created_at.desc(), Cnc.id.desc()))).scalars().all()

    async def history(self, session, quote):
        return (await session.execute(select(Event).where(Event.quotation_id == quote.id, Event.org_id == quote.org_id).order_by(Event.created_at, Event.id))).scalars().all()

    async def last_submitter(self, session, quote):
        statement = select(Event.created_by).where(
            Event.quotation_id == quote.id, Event.org_id == quote.org_id, Event.action_key == "submit",
        ).order_by(Event.version_no_snapshot.desc()).limit(1)
        return (await session.execute(statement)).scalar_one_or_none()

    async def first_reviewer_ids(self, session, quote):
        return {row.created_by for row in await self.history(session, quote) if row.action_key == "approve" and row.created_by}

    async def family(self, session, quote):
        return (await session.execute(select(Quote).where(Quote.org_id == quote.org_id, Quote.quote_no == quote.quote_no, Quote.deleted_at.is_(None)).order_by(Quote.revision))).scalars().all()

    async def next_revision(self, session, quote):
        # 草稿软删除后仍保留原修订号及审计，修订序号继续递增。
        result = await session.execute(select(func.max(Quote.revision)).where(
            Quote.org_id == quote.org_id, Quote.quote_no == quote.quote_no))
        return result.scalar_one() + 1

    async def revisions_in_progress(self, session, quote):
        return any(row.status_code not in {"quoted", "voided"} for row in await self.family(session, quote))

    async def active_user_ids(self, session, user_ids):
        if not user_ids:
            return []
        statement = select(SysUser.id).where(
            SysUser.id.in_(user_ids), SysUser.deleted_at.is_(None), SysUser.is_active.is_(True),
        )
        return list((await session.execute(statement)).scalars())


repository = QuotationRepository()
