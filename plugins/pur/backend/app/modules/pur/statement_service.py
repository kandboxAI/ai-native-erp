"""供应商对账。按交货日归集，生成和确认时重新核实来源，不接收客户端金额。"""
import base64
import calendar
import hashlib
from cryptography.fernet import Fernet, InvalidToken
from app.core.config import get_settings
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP, localcontext
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, model_validator
from sqlalchemy.exc import IntegrityError
from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.db.ids import uuid7
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.inventory import public as stock
from app.modules.supplier.public import supplier_options, active_supplier_name, statement_supplier
from app.modules.organization.public import list_writable_org_options
from .models import SupplierCycle, Statement, StatementLine, StatementProfile
from .public import active_sources
from . import statement_repository as repo

LOCAL = ZoneInfo("Asia/Shanghai")
VIEW, MANAGE = "pur:order:list", "pur:order:manage"


class Policy(BaseModel):
    org_id: UUID
    supplier_id: UUID
    cutoff_day: int = Field(ge=1, le=31)
    notice_days: int = Field(ge=0, le=365)


class Period(BaseModel):
    org_id: UUID
    supplier_id: UUID
    start_on: date
    end_on: date
    kind: Literal["all", "purchase", "outsource"] = "all"

    @model_validator(mode="after")
    def valid(self):
        if self.start_on > self.end_on or self.end_on == date.max or self.start_on == date.min:
            raise ValueError("对账期限无效")
        return self


PROFILE = "pur:statement:profile"


class Party(BaseModel, str_strip_whitespace=True, str_max_length=256, extra="forbid"):
    name: str = Field(min_length=1, max_length=256)
    tax_no: str = ""
    address: str = ""
    contact: str = ""
    phone: str = ""
    bank: str = ""
    account_name: str = ""
    account_no: str = ""


def cipher():
    key = hashlib.sha256(f"pur_statement_profile:v1:{get_settings().jwt_secret}".encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def unpack(row):
    try:
        return Party.model_validate_json(cipher().decrypt(row.details_encrypted.encode()))
    except (InvalidToken, ValueError) as exc:
        raise AppException("对账抬头解密失败，请联系管理员核对密钥", 409) from exc


def check_profile(user, org_id):
    if PROFILE not in user.permissions:
        raise AppException("无对账抬头权限", 403)
    ensure_org_access(user, org_id, PROFILE)


async def party_options(user, org_id, supplier_id):
    check(user, org_id, True)
    check_profile(user, org_id)
    async with get_session_context() as session:
        master = Party(**await statement_supplier(session, user, supplier_id))
        saved = await repo.seller_profiles(session, user, org_id, supplier_id)
        if saved and not saved[0].is_active:
            raise AppException("供货商抬头已停用，请先在对账抬头管理中启用", 409)
        seller = unpack(saved[0]) if saved and saved[0].name == master.name else master
        buyers = await repo.buyer_profiles(session, user, org_id)
        return dict(seller=seller, seller_profile_id=saved[0].id if saved else None, master=master, buyers=[buyer_item(row) for row in buyers if row.is_active])


class SellerInput(BaseModel, extra="forbid"):
    id: UUID | None = None
    supplier_id: UUID
    party: Party
    is_active: bool = True


class BuyerInput(BaseModel, extra="forbid"):
    org_id: UUID
    id: UUID | None = None
    party: Party
    is_default: bool = False
    is_active: bool = True


def buyer_item(row):
    return dict(id=row.id, party=unpack(row), is_default=row.is_default, is_active=row.is_active)


async def buyers(user, org_id):
    check(user, org_id)
    check_profile(user, org_id)
    async with get_session_context() as session:
        rows = await repo.buyer_profiles(session, user, org_id, manage=False)
        return [buyer_item(row) for row in rows]


class ProfileInput(BaseModel, extra="forbid"):
    org_id: UUID
    seller: SellerInput
    buyer: BuyerInput | None = None


async def sellers(user, org_id):
    check(user, org_id)
    check_profile(user, org_id)
    async with get_session_context() as session:
        rows = await repo.seller_profiles(session, user, org_id, manage=False)
        return [dict(buyer_item(row), supplier_id=row.supplier_id) for row in rows]


async def supplier_party(user, org_id, supplier_id):
    check(user, org_id, True)
    check_profile(user, org_id)
    async with get_session_context() as session:
        return Party(**await statement_supplier(session, user, supplier_id))


async def store_profile(session, user, org_id, body):
    customer = isinstance(body, BuyerInput)
    if customer:
        if body.org_id != org_id:
            raise AppException("双方抬头必须属于同一购货组织", 409)
        if body.is_default and not body.is_active:
            raise AppException("停用的抬头不能设为默认购货商")
        rows = await repo.buyer_profiles(session, user, org_id, lock=True)
        if any(r.name == body.party.name and r.id != body.id for r in rows):
            raise AppException("该组织已有同名购货商，请编辑原抬头", 409)
    else:
        if await active_supplier_name(session, body.supplier_id) != body.party.name:
            raise AppException("供货商名称与启用的供应商档案不一致，请重新选择", 409)
        rows = await repo.seller_profiles(session, user, org_id, body.supplier_id, lock=True)
        if rows and not body.id:
            raise AppException("该供应商已有抬头，请重新查询后编辑", 409)
    old = next((row for row in rows if row.id == body.id), None)
    if body.id and not old:
        raise AppException("抬头已更新或无权访问，请重新查询", 409)
    default = customer and body.is_default
    now = utc_now()
    for row in rows:
        if row is old or (default and row.is_default):
            row.is_default = False
            row.updated_at, row.updated_by = now, user.user_id
    if old:
        old.is_current = False
    await session.flush()
    row = StatementProfile(org_id=org_id, name=body.party.name, is_current=True,
        supplier_id=None if customer else body.supplier_id, is_default=default, is_active=body.is_active,
        created_by=user.user_id, updated_by=user.user_id,
        details_encrypted=cipher().encrypt(body.party.model_dump_json().encode()).decode())
    session.add(row)
    await session.flush()
    return row


async def update_profiles(user, body: ProfileInput | BuyerInput):
    check(user, body.org_id, True)
    check_profile(user, body.org_id)
    buyer = body if isinstance(body, BuyerInput) else body.buyer
    async with get_session_context() as session:
        try:
            result = {}
            if buyer:
                result["buyer"] = buyer_item(await store_profile(session, user, body.org_id, buyer))
            if isinstance(body, ProfileInput):
                row = await store_profile(session, user, body.org_id, body.seller)
                result["seller"] = dict(buyer_item(row), supplier_id=row.supplier_id)
            await session.commit()
        except IntegrityError as exc:
            raise AppException("对账抬头已变化，请重新查询后保存", 409) from exc
        return result


async def update_buyer(user, body):
    return (await update_profiles(user, body))["buyer"]


async def seller_snapshot(session, user, audit, body):
    rows = await repo.seller_profiles(session, user, body.org_id, body.supplier_id, lock=True)
    if rows and not rows[0].is_active:
        raise AppException("供货商抬头已停用，请先在对账抬头管理中启用", 409)
    if "seller_profile_id" in body.model_fields_set and body.seller_profile_id != (rows[0].id if rows else None):
        raise AppException("供货商抬头已更新，请重新打开制单窗口", 409)
    if rows and unpack(rows[0]) == body.seller:
        return rows[0].id
    # 在制单弹窗临时修改的资料仅随单保存，不能覆盖已维护的抬头。
    row = StatementProfile(**audit, supplier_id=body.supplier_id, name=body.seller.name,
        is_current=False if rows and rows[0].is_current else None,
        details_encrypted=cipher().encrypt(body.seller.model_dump_json().encode()).decode())
    session.add(row)
    await session.flush()
    return row.id


class Create(Period):
    seller: Party
    seller_profile_id: UUID | None = None
    buyer_profile_id: UUID
    statement_on: date
    selections: list[str] = Field(min_length=1)
    expected_total: Decimal = Field(ge=0, max_digits=18, decimal_places=2)


def today():
    return utc_now().astimezone(LOCAL).date()


def day(stamp):
    return (stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)).astimezone(LOCAL).date()


def period(current, cutoff):
    def closing(d):
        return d.replace(day=min(cutoff, calendar.monthrange(d.year, d.month)[1]))
    end = closing(current)
    if end >= current:
        end = closing(current.replace(day=1) - timedelta(days=1))
    return closing(end.replace(day=1) - timedelta(days=1)) + timedelta(days=1), end


def check(user, org, manage=False):
    ensure_org_access(user, org, VIEW)
    if manage:
        ensure_org_access(user, org, MANAGE)


async def options(user):
    async with get_session_context() as session:
        return dict(orgs=await list_writable_org_options(session, user, VIEW, limit=50),
            suppliers=await supplier_options(session), today=today(), org_id=user.org_id)


async def policy(user, org_id, supplier_id, body=None):
    check(user, org_id, body is not None)
    async with get_session_context() as session:
        rows = await repo.cycles(session, org_id, supplier_id, lock=body is not None)
        cutoff, notice = (rows[0].cutoff_day, rows[0].notice_days) if rows else (31, 3)
        if body:
            if not await active_supplier_name(session, supplier_id):
                raise AppException("供应商不存在或已停用", 409)
            cutoff, notice = body.cutoff_day, body.notice_days
            row = rows[0] if rows else SupplierCycle(org_id=org_id, supplier_id=supplier_id, created_by=user.user_id)
            row.cutoff_day, row.notice_days = cutoff, notice
            row.updated_at, row.updated_by = utc_now(), user.user_id
            session.add(row)
            try:
                await session.commit()
            except IntegrityError as exc:
                raise AppException("供应商设置已更新，请重新查询", 409) from exc
        start, end = period(today(), cutoff)
        return dict(start_on=start, end_on=end, cutoff_day=cutoff, notice_days=notice)


async def progress(session, user, **filters):
    result = []
    for provider in active_sources(user):
        if hasattr(provider, "supplier_progress"):
            result.extend(await provider.supplier_progress(session, user, **filters))
    return result


async def tracking(user, org_id, supplier_id, start, end):
    check(user, org_id)
    if start and end and start > end:
        raise AppException("回厂日期区间不正确")
    async with get_session_context() as session:
        rows = await progress(session, user, org_id=org_id, supplier_id=supplier_id, start=start, end=end)
        settings = {c.supplier_id:c.notice_days for c in await repo.cycles(session, org_id)}
        now = today()
        for row in rows:
            days = (row["expected_on"] - now).days
            row["days"] = days
            row["alert"] = ("returned" if not row["outstanding"] else "late" if days < 0 else
                            "soon" if days <= settings.get(row["supplier_id"], 3) else "normal")
            sent = row["sent_at"]
            row["elapsed"] = ((day(row["returned_at"]) if row["returned_at"] else now) - day(sent)).days if sent else None
        return rows


def charge(common, key, description, qty, unit, price):
    with localcontext() as ctx:
        ctx.prec = 40
        amount = (qty * price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if amount >= Decimal("1e16"):
        raise AppException("单行金额超出可对账范围")
    return dict(common, charge_key=key, description_snapshot=description,
                quantity=qty, unit_snapshot=unit, unit_price=price, amount=amount)


async def eligible(session, user, query, manage=False, exclude_used=True):
    org, supplier = query.org_id, query.supplier_id
    check(user, org, manage)
    lines = []
    if query.kind != "outsource":
        start = datetime.combine(query.start_on, time.min, LOCAL).astimezone(timezone.utc)
        stop = datetime.combine(query.end_on + timedelta(days=1), time.min, LOCAL).astimezone(timezone.utc)
        batches = await repo.receipts(session, user, supplier, org, start, stop, manage)
        states = await stock.get_stock_order_states(session, [r.stock_order_id for _, _, r in batches]) if batches else {}
        for order, line, receipt in batches:
            state = states.get(receipt.stock_order_id)
            if not state or state["status_code"] != "confirmed" or state["is_reversed"]:
                continue
            common = dict(source_key="receipt", source_id=receipt.id, delivery_on=day(receipt.created_at),
                delivery_no_snapshot=receipt.delivery_no, order_no_snapshot=order.order_no,
                work_order_no_snapshot=line.source_no_snapshot, drawing_snapshot=line.drawing_snapshot)
            lines.append(charge(common, "purchase", " ".join(filter(None, [line.item_name_snapshot, line.specification_snapshot])),
                                receipt.accepted_quantity, line.unit_code, line.unit_price))
    if query.kind != "purchase":
        for row in await progress(session, user, org_id=org, supplier_id=supplier, settlement=True, manage=manage):
            delivered = day(row["returned_at"])
            if not query.start_on <= delivered <= query.end_on:
                continue
            common = dict(source_key="outsource", source_id=row["id"], delivery_on=delivered,
                delivery_no_snapshot=None, order_no_snapshot=row["order_no"],
                work_order_no_snapshot=row["work_order_no"], drawing_snapshot=row["drawing"])
            if row["supply"] == "agency":
                lines.append(charge(common, "material", "代购材料 "+row["material"], row["material_quantity"],
                                    row["material_unit"], row["material_price"]))
            label = "包工包料" if row["supply"] == "supplier" else "加工费"
            lines.append(charge(common, "processing", row["operation"]+" "+label, row["quantity"], row["unit"], row["unit_price"]))
    used = await repo.used(session, org, {r["source_id"] for r in lines}) if exclude_used else set()
    return sorted([r for r in lines if (r["source_key"], r["source_id"]) not in used],
                  key=lambda r: (r["delivery_on"], r["order_no_snapshot"], r["source_id"], r["charge_key"]))


def key(row):
    return f"{row['source_key']}:{row['source_id']}"


def line_data(row):
    return dict(row, selection=key(row), quantity=format(row["quantity"].normalize(), "f"),
                unit_price=f"{row['unit_price']:.2f}", amount=f"{row['amount']:.2f}")


def header(head):
    return dict(id=head.id, statement_no=head.statement_no, supplier=head.supplier_name_snapshot,
        buyer=head.buyer_name_snapshot, maker=head.maker_name_snapshot, statement_on=head.statement_on,
        start_on=head.start_on, end_on=head.end_on, total=f"{head.total_amount:.2f}",
        status="已作废" if head.voided_at else "已对账" if head.confirmed_at else "待供应商确认")


async def listing(user, query):
    async with get_session_context() as session:
        lines = await eligible(session, user, query)
        records = await repo.history(session, user, query.org_id, query.supplier_id, query.start_on, query.end_on)
        return dict(items=[line_data(r) for r in lines], records=[header(h) for h in records])


async def create(user, body):
    check_profile(user, body.org_id)
    async with get_session_context() as session:
        selected = set(body.selections)
        lines = [r for r in await eligible(session, user, body, manage=True) if key(r) in selected]
        if not lines or {key(r) for r in lines} != selected:
            raise AppException("明细已对账、未验收或超出权限范围，请重新查询", 409)
        supplier = await active_supplier_name(session, body.supplier_id)
        orgs = await list_writable_org_options(session, user, MANAGE, limit=50)
        buyer = next((o["org_name"] for o in orgs if o["id"] == body.org_id), None)
        if not supplier or not buyer:
            raise AppException("供应商或购货组织不可用", 409)
        if supplier != body.seller.name:
            raise AppException("供货方与所选供应商不一致，请重新选择", 409)
        total = sum(r["amount"] for r in lines)
        if total != body.expected_total:
            raise AppException("对账金额已变化，请重新查询并核对", 409)
        if total >= Decimal("1e16"):
            raise AppException("合计金额超出范围，请拆分对账")
        audit = dict(org_id=body.org_id, created_by=user.user_id, updated_by=user.user_id)
        profiles = await repo.buyer_profiles(session, user, body.org_id, lock=True, identifier=body.buyer_profile_id)
        if not profiles:
            raise AppException("购货商抬头已更新、停用或无权访问，请重新选择", 409)
        selected_buyer = profiles[0]
        buyer_party = unpack(selected_buyer)
        head = Statement(**audit, statement_no="DZ"+uuid7().hex.upper(), supplier_id=body.supplier_id,
            supplier_name_snapshot=supplier, maker_name_snapshot=user.display_name or "", buyer_name_snapshot=buyer_party.name,
            buyer_profile_id=selected_buyer.id,
            seller_profile_id=await seller_snapshot(session, user, audit, body),
            statement_on=body.statement_on, start_on=body.start_on, end_on=body.end_on, total_amount=total)
        session.add(head)
        await session.flush()
        for row in lines:
            session.add(StatementLine(**audit, statement_id=head.id, **row))
        result = dict(header(head), seller_profile=body.seller, buyer_profile=buyer_party, lines=[line_data(row) for row in lines])
        try:
            await session.commit()
        except IntegrityError as exc:
            raise AppException("来源已被其他对账单占用，请重新查询", 409) from exc
        return result


async def document(user, identifier, action=None):
    async with get_session_context() as session:
        head, lines = await repo.document(session, user, identifier, bool(action))
        if not head:
            raise AppException("对账单不存在或无权访问", 404)
        fields = {"source_key","source_id","charge_key","delivery_on","delivery_no_snapshot","order_no_snapshot",
                  "work_order_no_snapshot","drawing_snapshot","description_snapshot","quantity","unit_snapshot","unit_price","amount"}
        items = [line_data(row.model_dump(include=fields)) for row in lines]
        if action:
            if head.confirmed_at or head.voided_at:
                raise AppException("仅待供应商确认的对账单可以操作", 409)
            now = utc_now()
            if action == "confirm":
                query = Period(org_id=head.org_id, supplier_id=head.supplier_id, start_on=head.start_on, end_on=head.end_on)
                current = [line_data(r) for r in await eligible(session, user, query, True, False)]
                actual = {(r["selection"], r["charge_key"]):r for r in current}
                if not items or any(actual.get((row["selection"], row["charge_key"])) != row for row in items):
                    raise AppException("来源已变化，不能确认，请核对后作废重开", 409)
                head.confirmed_at, head.confirmed_by = now, user.user_id
            elif action == "void":
                head.voided_at, head.voided_by = now, user.user_id
                for row in lines:
                    row.is_active, row.updated_at, row.updated_by = False, now, user.user_id
            else:
                raise AppException("对账操作无效")
            head.updated_at, head.updated_by = now, user.user_id
            await session.flush()
        result = dict(header(head), lines=items)
        if head.buyer_profile_id and PROFILE in user.permissions:
            profiles = {row.id: row for row in await repo.profiles(
                session, user, head.org_id, ids=[head.buyer_profile_id, head.seller_profile_id])}
            seller, buyer = profiles.get(head.seller_profile_id), profiles.get(head.buyer_profile_id)
            if seller and buyer and seller.supplier_id == head.supplier_id and buyer.supplier_id is None:
                result.update(seller_profile=unpack(seller), buyer_profile=unpack(buyer))
        result["legacy"] = not head.buyer_profile_id
        if action:
            await session.commit()
        return result
