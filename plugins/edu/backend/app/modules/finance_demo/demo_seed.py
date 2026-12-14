"""显式演示数据；按组织和固定编号补缺，不覆盖已修改的台账。"""
from datetime import date
from types import SimpleNamespace
from app.framework.db.ids import uuid7
from app.framework.datetime_local import local_now
from .service import save_in_session
from .repository import repository


def expense_demo_values(today, centers, expense_type):
    """最近六个月万元级支出演示；每月三项已付款及一项当月待审批。"""
    amounts = [(5200, 6800, 6000), (6500, 7200, 8300), (4200, 5600, 6200),
               (7600, 8400, 10000), (5300, 6400, 7300), (6800, 7900, 9300)]
    purposes = ['教学活动与教研材料', '校园日常维护与耗材', '实训课程材料与交通']
    for index, monthly in enumerate(amounts):
        ordinal = today.year * 12 + today.month - 1 - 5 + index
        year, month = ordinal // 12, ordinal % 12 + 1
        for item, amount in enumerate(monthly):
            day = min(5 + item * 7, today.day) if (year, month) == (today.year, today.month) else 5 + item * 7
            yield f'DEMO-EXP-{year}{month:02d}-{item+1:02d}', dict(
                employee_name=f'演示经办人{item+1}', cost_center_id=str(centers[item].id),
                expense_type_id=str(expense_type.id), posting_date=date(year, month, day),
                total_claimed_amount=amount, total_sanctioned_amount=amount,
                status_code='paid', remark=purposes[item])
    yield f'DEMO-EXP-{today.year}-PENDING', dict(employee_name='演示经办人4',
        cost_center_id=str(centers[0].id), expense_type_id=str(expense_type.id), posting_date=today,
        total_claimed_amount=1860, total_sanctioned_amount=0, status_code='pending', remark='教学活动待审批费用')


async def regenerate_expense_demo(session, user, org_id, today=None):
    """显式重建本组织固定编号费用样本，其他台账和人工单据保持原状；调用方负责事务。"""
    from app.auth.scope_filters import ensure_org_access
    from app.core.exceptions import AppException
    from .service import authorize
    await authorize(user, 'create')
    await authorize(user, 'delete')
    ensure_org_access(user, org_id, 'finance_demo:delete')
    centers = []
    for entity, no in [('costCenter', f'DEMO-CC-{i:02d}') for i in range(1, 4)] + [('expenseClaimType', 'DEMO-ET-01')]:
        rows, _ = await repository.list(session, entity, user, filters={'org_id': org_id, 'document_no': no}, page_size=1)
        if not rows:
            raise AppException('费用演示基础资料未就绪，请先初始化演示成本中心和费用类型', 409)
        centers.append(rows[0])
    retired = await repository.retire_expense_demo(session, user, org_id)
    created = 0
    for no, values in expense_demo_values(today or local_now().date(), centers[:3], centers[3]):
        await save_in_session(session, user, 'expenseClaim', {'document_no': no, 'org_id': str(org_id), **values})
        created += 1
    return {'retired': retired, 'created': created}


async def regenerate_purchase_demo(session, user, org_id, today=None):
    """显式重建目标组织固定采购样本；调用方核对目标、备份并提交事务。"""
    from app.auth.scope_filters import ensure_org_access
    from app.core.exceptions import AppException
    from .service import authorize
    await authorize(user, 'create')
    await authorize(user, 'delete')
    ensure_org_access(user, org_id, 'finance_demo:delete')
    refs = []
    for entity, no in [('costCenter', f'DEMO-CC-{i:02d}') for i in range(1, 5)] + [('supplier', 'DEMO-SUP-01')]:
        rows, _ = await repository.list(session, entity, user, filters={'org_id': org_id, 'document_no': no}, page_size=1)
        if not rows:
            raise AppException('采购演示基础资料未就绪，请先初始化演示成本中心和供应商', 409)
        refs.append(rows[0])
    retired = await repository.retire_purchase_demo(session, user, org_id)
    created = {}
    async def add(entity, no, **values):
        row = await save_in_session(session, user, entity, {'document_no': no, 'org_id': str(org_id), **values})
        created[entity] = created.get(entity, 0) + 1
        return row
    await seed_purchase_demo(add, today or local_now().date(), refs[:4], refs[4])
    return {'retired': retired, 'created': created}


async def seed_purchase_demo(add, today, centers, supplier):
    """六个月的小额采购，申请、订单、收货、发票逐笔关联。"""
    company = '财务演示学校'
    for index, (amount, name) in enumerate(zip(
        [6500, 9000, 4800, 12000, 7200, 8500],
        ['教研办公耗材', '实训工具补充', '课堂教学用品', '实训设备配件', '教学资料采购', '校园维护材料'])):
        ordinal = today.year * 12 + today.month - 1 - 5 + index
        year, month = ordinal // 12, ordinal % 12 + 1
        day = date(year, month, min(10, today.day) if (year, month) == (today.year, today.month) else 10)
        suffix = f'{year}{month:02d}-01'
        item = dict(item_no=f'DEMO-PUR-{index+1:02d}', item_name=name, qty=1, rate=amount, uom='批')
        request = await add('materialRequest', f'DEMO-MR-{suffix}', company_name=company,
            transaction_date=day, schedule_date=day, title=name, status_code='ordered', items=[{**item, 'schedule_date':day}])
        order = await add('purchaseOrder', f'DEMO-PO-{suffix}', company_name=company, supplier_id=str(supplier.id),
            transaction_date=day, schedule_date=day, status_code='completed', per_received=100, per_billed=100,
            items=[{**item, 'schedule_date':day, 'material_request_id':str(request.id)}])
        receipt = await add('purchaseReceipt', f'DEMO-PR-{suffix}', company_name=company, supplier_id=str(supplier.id),
            posting_date=day, status_code='completed', per_billed=100,
            items=[{**item, 'schedule_date':day, 'material_request_id':str(request.id), 'purchase_order_id':str(order.id), 'received_qty':1}])
        await add('purchaseInvoice', f'DEMO-PI-{suffix}', company_name=company, supplier_id=str(supplier.id),
            cost_center_id=str(centers[3].id), posting_date=day, due_date=day, credit_to='演示应付账款',
            status_code='paid', outstanding_amount=0,
            items=[{**item, 'material_request_id':str(request.id), 'purchase_order_id':str(order.id), 'purchase_receipt_id':str(receipt.id)}])
    await add('purchaseOrder', f'DEMO-PO-{today.year}-PENDING', company_name=company, supplier_id=str(supplier.id),
        transaction_date=today, schedule_date=today, status_code='to_receive_and_bill',
        items=[dict(item_no='DEMO-PUR-PENDING', item_name='待采购教学耗材', qty=1, rate=3200, uom='批', schedule_date=today)])


async def seed_for_org(session, user, org_id, today=None, *, preview=False):
    today = today or local_now().date()
    company = '财务演示学校'
    created = {}

    async def add(entity, no, **values):
        rows, _ = await repository.list(session, entity, user,
            filters={'org_id':org_id,'document_no':no}, page_size=1)
        if rows:
            return rows[0]
        if preview:
            created[entity] = created.get(entity,0)+1
            return SimpleNamespace(id=uuid7(), document_no=no)
        row = await save_in_session(session,user,entity,{'document_no':no,'org_id':str(org_id),**values})
        created[entity] = created.get(entity,0)+1
        return row

    centers = []
    for i,(name,budget) in enumerate([('教务处',120000),('后勤处',200000),('信息工程系',500000),('实训基地',1510000)],1):
        center = await add('costCenter',f'DEMO-CC-{i:02d}',cost_center_name=name,company_name=company)
        centers.append(center)
        await add('budget',f'DEMO-BUD-{today.year}-{i:02d}',cost_center_id=str(center.id),
            fiscal_year=today.year,budget_amount=budget,status_code='submitted',account_name='日常运营费用')
    await add('budget',f'DEMO-BUD-{today.year}-DRAFT',cost_center_id=str(centers[0].id),
        fiscal_year=today.year,budget_amount=30000,status_code='draft',account_name='备用教学设备')
    expense_type = await add('expenseClaimType','DEMO-ET-01',type_name='差旅及教学活动',expense_account='演示管理费用')
    for no, values in expense_demo_values(today, centers, expense_type):
        await add('expenseClaim', no, **values)
    await add('employeeAdvance',f'DEMO-ADV-{today.year}-01',employee_name='演示职员丁',purpose='教学活动预支',
        posting_date=today,advance_amount=5000,paid_amount=5000,claimed_amount=1860,status_code='paid')
    journal = await add('journalEntry',f'DEMO-JE-{today.year}-01',posting_date=today,
        total_debit=10000,total_credit=10000,status_code='submitted',user_remark='演示借贷平衡凭证')
    for suffix,debit,credit,account in [('D',10000,0,'演示银行存款'),('C',0,10000,'演示其他收入')]:
        await add('glEntry',f'DEMO-GL-{today.year}-{suffix}',posting_date=today,account_name=account,
            cost_center_id=str(centers[0].id),debit=debit,credit=credit,
            voucher_type_name='演示日记账',voucher_no=journal.document_no,status_code='submitted')
    for i,(incoming,outgoing) in enumerate(zip([426000,512000,384000,298000,865000,1268000],
                                               [312000,368000,341000,286000,412000,524000])):
        ordinal = today.year*12+today.month-1-5+i
        month = date(ordinal//12,ordinal%12+1,1)
        for kind,amount in [('receive',incoming),('pay',outgoing)]:
            await add('paymentEntry',f'DEMO-PAY-{month:%Y%m}-{kind}',posting_date=month,payment_type_code=kind,
                party_name='演示往来单位（非学费）',paid_amount=amount,payment_method='银行转账',status_code='submitted')
    supplier = await add('supplier','DEMO-SUP-01',supplier_name='演示教学设备供应商',country_name='中国',supplier_group_name='设备类')

    await seed_purchase_demo(add, today, centers, supplier)
    book = {'finance_book_name':'演示账簿','total_number_of_depreciations':60,'frequency_of_depreciation':1,
            'depreciation_start_date':today}
    category = await add('assetCategory','DEMO-AC-01',asset_category_name='演示教学设备',
        accounts=[{'company_name':company,'fixed_asset_account':'演示固定资产',
                   'accumulated_depreciation_account':'演示累计折旧','depreciation_expense_account':'演示折旧费用'}],finance_books=[book])
    location = await add('location','DEMO-LOC-01',location_name='演示实训中心')
    second = await add('location','DEMO-LOC-02',location_name='演示教学楼')
    assets = []
    for i,(name,purchase,net) in enumerate([('数控实训设备',1500000,1200000),('计算机教学设备',1000000,800000),('多媒体教学设备',600000,428000)],1):
        assets.append(await add('asset',f'DEMO-AST-{i:02d}',asset_name=name,item_no=f'DEMO-AST-ITEM-{i:02d}',
            company_name=company,asset_category_id=str(category.id),location_id=str(location.id),
            cost_center_id=str(centers[3].id),purchase_date=today,available_for_use_date=today,
            net_purchase_amount=purchase,value_after_depreciation=net,can_depreciate=True,status_code='partially_depreciated',
            opening_accumulated_depreciation=purchase-net,finance_books=[{**book,'value_after_depreciation':net}]))
    await add('assetMovement',f'DEMO-AM-{today.year}-01',company_name=company,transaction_date=today,purpose_code='transfer',
        status_code='submitted',assets=[{'asset_id':str(assets[2].id),'source_location_id':str(location.id),
            'target_location_id':str(second.id),'from_employee_name':'演示保管员甲','to_employee_name':'演示保管员乙'}])
    await add('assetDepreciationSchedule',f'DEMO-ADS-{today.year}-01',asset_id=str(assets[0].id),company_name=company,
        finance_book_name='演示账簿',total_number_of_depreciations=60,frequency_of_depreciation=1,
        value_after_depreciation=1200000,opening_accumulated_depreciation=300000,status_code='active',
        depreciation_schedule=[{'schedule_date':today,'depreciation_amount':25000,'accumulated_depreciation_amount':325000,
                                'journal_entry_id':str(journal.id)}])
    await add('assetRepair',f'DEMO-AR-{today.year}-01',asset_id=str(assets[0].id),company_name=company,
        cost_center_id=str(centers[3].id),failure_date=today,status_code='pending')
    return created


async def seed_demo(session, ctx):
    """仅由显式 --with-demo 的受信初始化流程调用；默认使用该流程指定的根组织。"""
    from app.auth.schemas import AuthenticatedUser
    from .catalog import PERMISSIONS
    auth_id = await repository.bootstrap_auth_id(session,ctx.admin_user_id)
    actor = AuthenticatedUser(auth_user_id=auth_id,user_id=ctx.admin_user_id,
        tenant_id=ctx.tenant.id,tenant_no=ctx.tenant.tenant_no,tenant_schema=ctx.schema,
        org_id=ctx.root_org_id,permissions=[p.key for p in PERMISSIONS],
        enabled_plugin_keys=['edu'],data_scope_code='all',permission_scopes={p.key:'all' for p in PERMISSIONS})
    await seed_for_org(session,actor,ctx.root_org_id)


async def seed_local(schema, org_name):
    """本地定向演示入口：校验新表结构，只同步本模块字典和授权，不修改插件版本。"""
    from sqlalchemy import inspect
    from app.auth.service import build_authenticated_user
    from app.framework.db.session import (get_session_context,startup_sqlmodel_database,shutdown_sqlmodel_database)
    from app.framework.db.tenant import use_tenant_schema, validate_tenant_schema
    from app.framework.tenant_plugins import _tenant_operation
    from app.modules.system.tenant_template import sync_existing_tenant
    from .models import MODELS, CHILD_MODELS
    schema = validate_tenant_schema(schema)
    await startup_sqlmodel_database()
    try:
        with use_tenant_schema(schema):
            async with get_session_context() as session:
                connection = await session.connection()
                expected = {m.__tablename__ for m in [*MODELS.values(),*CHILD_MODELS.values()]}
                actual = await connection.run_sync(lambda conn:set(inspect(conn).get_table_names(schema=schema)))
                if expected-actual:
                    raise ValueError('财务演示表尚未完成迁移，停止加载数据')
                tenant,org_id,auth_id = await repository.seed_context(session,schema,org_name)
            async with _tenant_operation(tenant.id):
                await sync_existing_tenant(tenant,upgrade_schema=False,modules={'finance_demo'},
                    mark_plugins_ready=False,retire_missing_dict_items=False)
                actor = await build_authenticated_user({'sub':str(auth_id),'tenant_id':str(tenant.id)})
                async with get_session_context() as session:
                    created = await seed_for_org(session,actor,org_id)
                    await session.commit()
                    return created
    finally:
        await shutdown_sqlmodel_database()


def main():
    import argparse
    import asyncio
    from sqlalchemy.engine import make_url
    from app.core.config import get_settings
    from app.framework.development_sync import require_development
    parser = argparse.ArgumentParser(description='只补缺失财务演示台账，不改既有记录')
    parser.add_argument('--schema',required=True)
    parser.add_argument('--org-name',required=True)
    parser.add_argument('--database',required=True)
    parser.add_argument('--yes',action='store_true')
    args = parser.parse_args()
    require_development()
    url = make_url(get_settings().database_url)
    if not args.yes or url.database != args.database:
        parser.error('须核对本地开发库，并同时提供 --yes --database 实际库名')
    print({'host':url.host,'port':url.port,'database':url.database,'schema':args.schema,'org_name':args.org_name})
    print('本次新增：',asyncio.run(seed_local(args.schema,args.org_name)))


if __name__ == '__main__':
    main()
