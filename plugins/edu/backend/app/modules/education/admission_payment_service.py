"""历史导入路径兼容；招生缴清判定已改由招生自主登记，不访问财务。"""

async def payment_statuses(session, applications, *, lock=False, settlement=False):
    from app.modules.admission.ledger_payment_service import payment_statuses as registered_statuses
    return await registered_statuses(session, applications, lock=lock, settlement=settlement)
