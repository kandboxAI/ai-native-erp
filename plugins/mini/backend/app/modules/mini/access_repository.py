"""插件组织访问查询；复用底座权限范围，不改写登录身份。"""
from sqlalchemy import case, func, String, cast
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions
from app.modules.organization.models import SysOrg
from .import_models import FinanceImportRow

async def organizations(session, user, selected=None, permission="mini:access"):
    query = select(SysOrg.id, SysOrg.org_name).where(*scoped_conditions(SysOrg, user, permission), SysOrg.is_active.is_(True))
    if selected is not None:
        query = query.where(SysOrg.id == selected)
    return [{"id": identity, "org_name": name} for identity, name in (await session.exec(query.order_by(SysOrg.org_name))).all()]

async def record_org(session, user, model, identity, selected=None):
    query = select(model.org_id).where(model.id == identity, *scoped_conditions(model, user, "mini:access"))
    if selected is not None:
        query = query.where(model.org_id == selected)
    return (await session.exec(query)).first()

async def history(session, user, selected=None):
    query = select(FinanceImportRow).where(*scoped_conditions(FinanceImportRow, user, "mini:history"), *scoped_conditions(FinanceImportRow, user, "mini:access"))
    if selected is not None:
        query = query.where(FinanceImportRow.org_id == selected)
    return list((await session.exec(query.order_by(FinanceImportRow.org_id, FinanceImportRow.sheet_name, FinanceImportRow.row_no))).all())


def finance_query_filters(model, user):
    """与经营列表一致，仅允许已授权、未删除且启用的付款组织。"""
    orgs = select(SysOrg.id).where(*scoped_conditions(SysOrg, user, "mini:access"), SysOrg.is_active.is_(True))
    from .models import BankDraft, BankLine, SampleCashEntry, SampleContract, SampleReceipt, SampleProjectCost, ProjectSettlement
    if model in (SampleContract, SampleReceipt, SampleProjectCost, ProjectSettlement):
        orgs = orgs.where(*scoped_conditions(SysOrg, user, "mini:project:finance:view"))
    filters = [model.org_id.in_(orgs)]
    if model is BankLine:
        # 仅发布已确认且仍对应有效流水的行，避免重复上传、跳过行及草案参与统计。
        D, E = BankDraft, SampleCashEntry
        filters.append(select(D.id).join(E, E.account_id == D.account_id).where(
            D.id == model.draft_id, D.org_id == model.org_id, D.deleted_at.is_(None),
            E.id == model.entry_id, E.org_id == model.org_id, E.deleted_at.is_(None)).exists())
    return tuple(filters)


# 模型只收到命中的业务词，不截取姓名、号码、附言和任意指令。长词优先于短词。
FINANCE_TERMS = (
    "归还借款", "借款归还", "偿还借款", "股东借款", "借款", "还款", "贷款", "利息", "结息",
    "项目回款", "合同款", "预付款", "尾款", "技术服务费", "软件开发", "软件服务", "外包", "货款",
    "代发工资", "工资", "薪资", "奖金", "社保", "社会保险", "公积金", "个人所得税", "个税",
    "增值税", "企业所得税", "税款", "报销", "差旅", "交通", "餐费", "房租", "租金", "物业",
    "水电", "办公用品", "采购", "云服务器", "服务器", "手续费", "年费", "服务费", "研发费",
    "退款", "退回", "保证金", "押金", "分红", "投资款", "资本金", "转账", "汇款",
)


def finance_term(column):
    return case(*((column.contains(term), term) for term in FINANCE_TERMS))


def match_alias(column):
    # 历史匹配键包含组织、交易方向、对方及规则标签。前缀仅用于提示相似交易。
    return case((func.length(column) == 64, cast(func.substr(column, 1, 16), String)))
