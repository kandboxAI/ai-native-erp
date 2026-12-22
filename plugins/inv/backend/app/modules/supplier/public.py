"""采购可引用的公共供应商目录，对账收款资料单独授权。"""
from .repository import repository, supplier_names


async def supplier_options(session, keyword=""):
    return [dict(id=s.id, supplier_no=s.supplier_no, supplier_name=s.supplier_name)
            for s in await repository.options(session, keyword=keyword, active_only=True)]


async def active_supplier_name(session, identifier):
    row = await repository.get_alive(session, identifier)
    if row and row.is_active:
        return (await supplier_names(session, {identifier})).get(identifier)


async def statement_supplier(session, user, identifier):
    """仅供已鉴权的制单流程取启用供应商资料。普通账户查看权限只允许脱敏。"""
    from . import repository as queries
    from .crypto import decrypt_account_no
    from app.core.exceptions import AppException

    row = await queries.statement_contact(session, identifier)
    if not row:
        raise AppException("供应商不可用", 409)
    name, tax, contact, phone = row
    result = dict(name=name, tax_no=tax or "", contact=contact or "", phone=phone or "")
    if "supplier_bank_account:export" in user.permissions:
        bank = await queries.primary_account(session, identifier)
        if bank:
            try:
                result.update(bank=bank.bank_name or "", account_name=bank.account_name,
                              account_no=decrypt_account_no(bank.account_no_encrypted))
            except ValueError as exc:
                raise AppException("供应商主收款账户无法解密，请联系管理员") from exc
    return result
