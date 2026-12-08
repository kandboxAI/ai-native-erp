"""独立演示业务编排；不产生正式会计凭证、库存、人事或资产流水。"""
from collections import defaultdict
from datetime import date, datetime, time
from decimal import Decimal, localcontext
from uuid import UUID

from pydantic import TypeAdapter, ValidationError
from sqlalchemy.exc import IntegrityError

from app.auth.dependencies import require_plugin_enabled
from app.auth.scope_filters import resolve_write_org_id
from app.core.exceptions import AppException
from app.framework.db.ids import uuid7
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.db.tenant import get_tenant_schema

from .models import MODELS
from .repository import repository, READ
from .schemas import values_model
from .specs import SPECS

PREFIX = 'finance_demo'
AUDIT = {'id','org_id','created_at','created_by','updated_at','updated_by','deleted_at','deleted_by','flex_form','parent_id','line_no'}


def capabilities(permissions):
    actions = [a for a in ('list','detail','create','update','delete') if f'{PREFIX}:{a}' in permissions]
    return {key: {'status_code':'ready','permission_prefix':PREFIX,'actions':actions,'can_import':False} for key in SPECS}


async def authorize(user, action):
    await require_plugin_enabled('edu')(user)
    if f'{PREFIX}:{action}' not in user.permissions or get_tenant_schema() != user.tenant_schema:
        raise AppException('无权操作财务演示台账', 403)


def spec_for(entity):
    if entity not in SPECS:
        raise AppException('未知财务演示类型', 422)
    return SPECS[entity]


def clean_values(entity, raw, child=None):
    group = next(c for c in SPECS[entity]['children'] if c['prop']==child) if child else SPECS[entity]
    fields = {f['name']: f for f in group['fields'] if not f.get('virtual')}
    allowed = set(fields) | AUDIT | {c['prop'] for c in SPECS[entity]['children']} | {f['name'] for f in group['fields'] if f.get('virtual')}
    if set(raw)-allowed:
        raise AppException('包含未声明的财务字段：'+ '、'.join(sorted(set(raw)-allowed)), 422)
    values = {k:(None if v=='' and fields[k]['type'] in {'date','time','uuid'} else v)
              for k,v in raw.items() if k in fields}
    try:
        values = values_model(entity, child).model_validate(values).model_dump()
    except ValidationError as exc:
        error = exc.errors()[0]
        field = str(error['loc'][0]) if error['loc'] else ''
        raise AppException(f"{fields.get(field, {}).get('label', field)}填写不完整或格式不正确", 422) from None
    for field in fields.values():
        value = values.get(field['name'])
        if field['enum'] and value not in field['enum']:
            raise AppException(f"{field['label']}不是有效选项", 422)
        if field['required'] and field['type']=='str' and not (value or '').strip():
            raise AppException(f"请填写{field['label']}", 422)
        if field['type']=='decimal' and value is not None and value < 0:
            raise AppException(f"{field['label']}不能为负数", 422)
    return values


async def validate_references(session, entity, group, values, user, org_id, identity=None):
    for f in group['fields']:
        ref_id = values.get(f['name'])
        if not f['ref'] or ref_id is None:
            continue
        target = await repository.get(session, f['ref'], ref_id, user)
        if target is None or target.org_id != org_id or (hasattr(target,'is_active') and not target.is_active):
            raise AppException(f"{f['label']}不存在、已停用或不属于当前组织", 422)
        if f['ref']==entity and f['name']=='parent_id':
            visited = {identity} if identity else set()
            while target is not None:
                if target.id in visited:
                    raise AppException('上级关系不能形成循环', 422)
                visited.add(target.id)
                parent_id = getattr(target,'parent_id',None)
                target = await repository.get(session, entity, parent_id, user) if parent_id else None
        if f['ref']=='supplier' and 'supplier_name_snapshot' in values:
            values['supplier_name_snapshot'] = target.supplier_name
        if f['ref']=='asset' and 'asset_name_snapshot' in values:
            values['asset_name_snapshot'] = target.asset_name


def check_totals(entity, values, children):
    zero = Decimal('0')
    if 'items' in children:
        for row in children['items']:
            if row.get('qty', zero) <= 0 or not (row.get('item_no') or '').strip():
                raise AppException('每条明细必须填写物料编号及大于零的数量', 422)
            if 'amount' in row:
                with localcontext() as context:
                    context.prec = 40
                    row['amount'] = (row['qty']*row.get('rate',zero)).quantize(Decimal('0.01'))
        if 'total_qty' in values: values['total_qty'] = sum((r['qty'] for r in children['items']),zero)
        if 'grand_total' in values:
            values['grand_total'] = sum((r['amount'] for r in children['items']),zero)
    if entity in {'materialRequest','purchaseOrder','purchaseReceipt','purchaseInvoice'} and not children.get('items'):
        raise AppException('请至少填写一条采购明细', 422)
    if any(isinstance(v,Decimal) and abs(v)>Decimal('9999999999999999.99') for data in [values,*[r for rows in children.values() for r in rows]] for v in data.values()):
        raise AppException('合计金额超出允许范围',422)
    if entity=='purchaseInvoice' and values['outstanding_amount'] > values['grand_total']:
        raise AppException('未付金额不能超过发票合计',422)
    if entity=='journalEntry' and values['status_code']=='submitted' and values['total_debit']!=values['total_credit']:
        raise AppException('日记账提交时借贷金额须平衡',422)
    if entity=='glEntry' and values['debit']>0 and values['credit']>0:
        raise AppException('同一总账分录不能同时填写借方和贷方金额',422)
    if entity=='expenseClaim' and values['total_sanctioned_amount']>values['total_claimed_amount']:
        raise AppException('核准金额不能超过申报金额',422)
    if entity=='employeeAdvance' and not zero<=values['claimed_amount']<=values['paid_amount']<=values['advance_amount']:
        raise AppException('预支须满足：已冲销金额≤已付金额≤预支金额',422)
    if entity=='asset' and values['value_after_depreciation']>values['net_purchase_amount']:
        raise AppException('折旧后价值不能超过购置净值',422)
    if values.get('fiscal_year') is not None and not 2000<=values['fiscal_year']<=2200:
        raise AppException('请填写2000至2200的会计年度',422)
    for start,end in (('transaction_date','schedule_date'),('posting_date','due_date'),
                      ('failure_date','completion_date'),('purchase_date','available_for_use_date')):
        if values.get(start) and values.get(end) and values[end]<values[start]:
            raise AppException('结束或到期日期不能早于开始日期',422)
    for key in ('per_received','per_billed'):
        if key in values and not 0<=values[key]<=100:
            raise AppException('完成比例须为0至100',422)


def check_version(row, expected):
    if expected:
        try:
            stamp = datetime.fromisoformat(str(expected).replace('Z','+00:00'))
        except ValueError:
            raise AppException('修改时间格式不正确',422) from None
        if stamp.replace(tzinfo=None) != row.updated_at.replace(tzinfo=None):
            raise AppException('记录已由其他操作更新，请刷新后重试',409)


async def save_in_session(session, user, entity, raw):
    spec = spec_for(entity)
    try:
        for key in ('id','org_id'):
            if raw.get(key): UUID(str(raw[key]))
    except (ValueError,TypeError):
        raise AppException('记录或组织标识格式不正确',422) from None
    identity = raw.get('id')
    action = 'update' if identity else 'create'
    await authorize(user, action)
    old = await repository.get(session,entity,UUID(str(identity)),user,permission=f'{PREFIX}:update',lock=True) if identity else None
    if identity and old is None:
        raise AppException('记录不存在或无权访问',404)
    if old:
        check_version(old,raw.get('updated_at'))
    org_id = resolve_write_org_id(user, UUID(str(raw['org_id'])) if raw.get('org_id') else old.org_id if old else None, f'{PREFIX}:{action}')
    if not await repository.org_is_active(session,org_id):
        raise AppException('所属组织不存在或已停用',422)
    if old and old.org_id!=org_id:
        raise AppException('已有演示台账不能直接变更组织，请在目标组织新建',409)
    merged = {**(old.model_dump() if old else {}),**raw}
    if isinstance(merged.get('document_no'),str): merged['document_no'] = merged['document_no'].strip()
    if not merged.get('document_no'):
        merged['document_no'] = 'DEMO-'+spec['table'].removeprefix('fin_demo_').upper()[:12]+'-'+str(uuid7())
    values = clean_values(entity,merged)
    children = {}
    for child in spec['children']:
        raw_lines = merged.get(child['prop'])
        if raw_lines is None and old:
            raw_lines = [r.model_dump() for r in await repository.children(session,entity,child['prop'],[old.id],[org_id])]
        if not isinstance(raw_lines or [],list) or len(raw_lines or [])>500:
            raise AppException('每张单据最多500条明细',422)
        children[child['prop']] = [clean_values(entity,row,child['prop']) for row in raw_lines or []]
        for row in children[child['prop']]:
            await validate_references(session,entity,child,row,user,org_id)
    await validate_references(session,entity,spec,values,user,org_id,old.id if old else None)
    check_totals(entity,values,children)
    if old:
        for key,value in values.items(): setattr(old,key,value)
        old.updated_at=utc_now();old.updated_by=user.user_id
        row=old
    else:
        row=MODELS[entity](org_id=org_id,created_by=user.user_id,updated_by=user.user_id,**values)
    await repository.add(session,row)
    await repository.replace_children(session,entity,row,children,user.user_id)
    return row


async def serialize_rows(session, user, entity, rows):
    result=[row.model_dump(mode='json') for row in rows]
    for child in SPECS[entity]['children']:
        by_parent=defaultdict(list)
        for line in await repository.children(session,entity,child['prop'],[r.id for r in rows],list({r.org_id for r in rows})):
            by_parent[str(line.parent_id)].append(line.model_dump(mode='json'))
        for row in result: row[child['prop']]=by_parent[row['id']]
    if entity=='budget':
        actuals=await repository.budget_actuals(session,user)
        for row in result:
            row['actual_amount']=str(actuals.get((UUID(row['cost_center_id']),row['fiscal_year']),Decimal('0'))) if row.get('cost_center_id') else '0'
    return result


async def list_rows(query,user,*,export=False):
    await authorize(user,'list')
    if export: await authorize(user,'export')
    spec=spec_for(query.entity)
    fields={f['name']:f for f in spec['fields'] if not f.get('virtual')}
    filters={}
    for key,value in query.filters.items():
        if key not in fields and key!='org_id':raise AppException('不支持的筛选字段',422)
        if value in ('',None):continue
        try:
            typ=UUID if key=='org_id' else values_model(query.entity).model_fields[key].annotation
            filters[key]=TypeAdapter(typ).validate_python(value)
        except (ValueError,ValidationError):raise AppException('筛选字段格式不正确',422) from None
    async with get_session_context() as session:
        drilldown = dict(dashboard_metric_key=query.dashboard_metric_key, dashboard_year=query.dashboard_year) if query.dashboard_metric_key else {}
        rows,total=await repository.list(session,query.entity,user,filters=filters,keyword=query.keyword, **drilldown,
            page=1 if export else query.page,page_size=10001 if export else query.page_size)
        if export and total>10000:raise AppException('导出最多10000条，请缩小筛选范围',422)
        return {'list':await serialize_rows(session,user,query.entity,rows),'total':total,
                'page':query.page,'page_size':query.page_size}


async def save(request,user):
    if request.entity == 'expenseClaim':
        raise AppException('费用报销已改为线上申请审批，请从费用报销页面办理', 409)
    async with get_session_context() as session:
        try:
            row=await save_in_session(session,user,request.entity,request.values)
            result=(await serialize_rows(session,user,request.entity,[row]))[0]
            await session.commit()
            return result
        except IntegrityError:
            await session.rollback()
            raise AppException('编号重复或关联数据已变化，请刷新核对',409) from None


async def remove(request,user):
    if request.entity == 'expenseClaim':
        raise AppException('旧报销台账仅保留历史记录，不能继续修改', 409)
    await authorize(user,'delete');spec_for(request.entity)
    async with get_session_context() as session:
        row=await repository.get(session,request.entity,request.id,user,permission=f'{PREFIX}:delete',lock=True)
        if row is None:raise AppException('记录不存在或无权删除',404)
        check_version(row,request.expected_updated_at)
        if await repository.has_references(session,request.entity,row):
            raise AppException('该记录已被其他演示台账引用，请先处理关联记录',409)
        row.deleted_at=utc_now();row.deleted_by=user.user_id;row.updated_at=utc_now();row.updated_by=user.user_id
        await repository.add(session,row);await session.commit()
    return {'deleted':True}


async def options(entity,user):
    await authorize(user,'list');spec=spec_for(entity)
    refs={f['ref'] for group in [spec,*spec['children']] for f in group['fields'] if f['ref']}
    async with get_session_context() as session:
        orgs=await repository.organizations(session,user)
        result={'org':[{'value':str(o.id),'label':o.org_name} for o in orgs]}
        org_names={o.id:o.org_name for o in orgs}
        for key in refs:
            rows,total=await repository.list(session,key,user,page_size=5001)
            if total>5000:raise AppException('演示候选项超过5000条，请整理台账',422)
            label=next((f['name'] for f in SPECS[key]['fields'] if f['name'] in
                {'cost_center_name','supplier_name','type_name','asset_name','asset_category_name','location_name','title'}),'document_no')
            result[key]=[{'value':str(r.id),'label':f'{getattr(r,label) or r.document_no}（{org_names.get(r.org_id,"所属组织")}）',
                          'org_id':str(r.org_id)} for r in rows if getattr(r,'is_active',True)]
        return result
