"""供招生核算使用的公开只读能力；调用方先按操作权限校验招生身份范围。

返回招生自主登记台账全部结清且核算日期落在所选月份的申请，不读取学生档案。
兼容返回键paid_on表示核算归月日期，初始已缴使用截至日，不回写申请付款日期。
"""
from .admission_source_repository import recruitment_sources
from app.modules.admission.ledger_payment_service import payment_statuses


async def get_recruitment_sources(session, *, authorized_teacher, period_start, period_end, lock=False):
    rows = await recruitment_sources(session, authorized_teacher)
    payments = await payment_statuses(session, [row for row, _ in rows], lock=lock, settlement=True)
    results = []
    for application, name in rows:
        payment = payments[application.id]
        day = payment.get("settlement_on")
        if not payment["confirmed"] or day is None or not period_start <= day < period_end:
            continue
        results.append({
            "application_id": application.id, "application_no": application.application_no,
            "applicant_name": name, "student_no": application.application_no, "student_name": name,
            "paid_on": day, "has_bill": True, "is_paid": True,
            "tuition_reduction": application.requested_tuition_reduction,
        })
    return results
