"""按已保存演示台账汇总，范围与列表一致；不推算学费收入。"""
from collections import defaultdict
from decimal import Decimal
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from .repository import repository
from .service import authorize
from .specs import SPECS

ZERO = Decimal('0')
PATHS = {'budget':'budget','journalEntry':'journal-entry',
    'expenseClaim':'expense-claim','purchaseOrder':'purchase-order','purchaseInvoice':'purchase-invoice',
    'asset':'asset','assetRepair':'asset-repair','assetMovement':'asset-movement'}


def summarize(rows, actuals, today, claims=(), payments=()):
    year = today.year
    costs = {r.id:r.cost_center_name for r in rows['costCenter']}
    budgets = defaultdict(lambda:ZERO)
    for row in rows['budget']:
        if row.fiscal_year == year and row.status_code == 'submitted':
            budgets[row.cost_center_id] += row.budget_amount
    bars = [{'name':costs.get(key,'未分配成本中心'),'budget':str(amount),
        'actual':str(actuals.get((key,year),ZERO)),
        'rate':str(round(actuals.get((key,year),ZERO)/amount*100,1)) if amount else '0',
        'path':'/finance/budget'} for key,amount in budgets.items()]
    paid_expenses = [(r.paid_date, r.amount) for r in payments]
    paid_expenses += [(r.posting_date, r.grand_total-r.outstanding_amount) for r in rows['purchaseInvoice']
        if r.currency_code == 'CNY' and not r.is_return
        and r.status_code not in {'draft','cancelled','return','debit_note_issued'}
        and r.posting_date]
    expense = sum((amount for posting_date, amount in paid_expenses if posting_date.year == year), ZERO)
    budget = sum(budgets.values(),ZERO)
    actual = sum((actuals.get((key,year),ZERO) for key in budgets),ZERO)
    asset = sum((r.value_after_depreciation for r in rows['asset'] if r.status_code in
        {'submitted','partially_depreciated','fully_depreciated','in_maintenance','capitalized'}),ZERO)
    months = []
    for offset in range(5,-1,-1):
        ordinal = today.year*12+today.month-1-offset
        months.append((ordinal//12,ordinal%12+1))
    monthly_expenses = defaultdict(lambda:ZERO)
    for posting_date, amount in paid_expenses:
        key = (posting_date.year, posting_date.month)
        monthly_expenses[key] += amount
    alerts = []
    for r in rows['purchaseOrder']:
        if r.status_code in {'to_receive','to_receive_and_bill'}:
            alerts.append({'level':'中','title':'采购订单待收货','detail':r.document_no,'path':'/finance/purchase-order'})
    for r in rows['assetRepair']:
        if r.status_code == 'pending':
            alerts.append({'level':'中','title':'资产维修待处理','detail':r.document_no,'path':'/finance/asset-repair'})
    for r in rows['budget']:
        if r.status_code == 'draft' and r.fiscal_year == year:
            alerts.append({'level':'低','title':'预算草案未提交','detail':r.document_no,'path':'/finance/budget'})
    recent = []
    claim_statuses = {'draft':'草稿', 'pending':'审批中', 'approved':'已通过', 'rejected':'已驳回', 'cancelled':'已撤回'}
    for row in claims:
        recent.append({'doctype':'费用报销', 'name':row.document_no, 'title':row.title,
            'date':row.expense_date.isoformat(), 'status':claim_statuses.get(row.status_code,row.status_code),
            'path':'/finance/expense-claim'})
    for key,path in PATHS.items():
        if key == "expenseClaim": continue
        labels = next((f['enum'] for f in SPECS[key]['fields'] if f['name']=='status_code'),{})
        for r in rows[key]:
            dt = (getattr(r,'posting_date',None) or getattr(r,'transaction_date',None)
                or getattr(r,'failure_date',None) or r.created_at.date())
            recent.append({'doctype':SPECS[key]['title'],'name':r.document_no,'title':SPECS[key]['title'],
                'date':dt.isoformat(),'status':labels.get(r.status_code,r.status_code),'path':'/finance/'+path})
    recent.sort(key=lambda r:(r['date'],r['name']),reverse=True)
    count = lambda key,status:sum(r.status_code in status for r in rows[key])
    stats = [
        {'label':'预算与收支','value':f"预算 {len(rows['budget'])} · 凭证 {len(rows['journalEntry'])}",'icon':'ri:pie-chart-2-line','path':'/finance/budget'},
        {'label':'报销','value':f"待审批 {sum(r.status_code == 'pending' for r in claims)} · 已付款 {len({p.reimbursement_id for p in payments})}",'icon':'ri:wallet-3-line','path':'/finance/expense-claim'},
        {'label':'采购','value':f"在途订单 {count('purchaseOrder',{'to_receive','to_receive_and_bill'})}",'icon':'ri:shopping-cart-2-line','path':'/finance/purchase-order'},
        {'label':'固定资产','value':f"资产 {len(rows['asset'])} · 待维修 {count('assetRepair',{'pending'})}",'icon':'ri:building-4-line','path':'/finance/asset'},
    ]
    return {'fiscal_year':year,'expense_amount':str(expense),
        'budget_rate':str(round(actual/budget*100,1)) if budget else '0','asset_amount':str(asset),
        'expense_trend':{'months':[f'{y}-{m:02d}' for y,m in months],
            'amounts':[str(monthly_expenses[k]/10000) for k in months]},
        'budget_bars':bars,'module_stats':stats,'alerts':alerts[:20],'recent_docs':recent[:10],
        'updated_at':local_now().isoformat()}


async def dashboard(user):
    await authorize(user,'list')
    async with get_session_context() as session:
        rows = await repository.dashboard_rows(session,user)
        actuals = await repository.budget_actuals(session,user)
        from .reimbursement_repository import dashboard_data
        claims, payments = await dashboard_data(session, user)
        result = summarize(rows,actuals,local_now().date(), claims, payments)
    from .ai_snapshot import dashboard_snapshot
    result["ai_snapshot"] = dashboard_snapshot(result, user)
    return result
