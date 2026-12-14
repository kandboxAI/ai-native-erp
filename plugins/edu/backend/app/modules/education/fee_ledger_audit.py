"""财务台账业务操作日志，复用公共实体变更契约，不记录证件或HTTP访问细节。"""
from datetime import date,datetime
from decimal import Decimal
from app.modules.operation_log.service import append_entity_change,query_entity_changes
from .fee_ledger_repository import Student

def plain(value):
    if isinstance(value,(Decimal,date,datetime)):return str(value)
    return value

def snapshot(state,student_ids):
    from .fee_ledger_service import bill_row
    values={sid:{} for sid in student_ids}
    for b in state['bills']:
        if b.student_id not in student_ids:continue
        row=bill_row(b,state);prefix=f'bill:{b.term_id}'
        fields={'initial_due':'初始应缴','initial_paid':'初始已缴','initial_arrears':'初始欠费','initial_work_study':'初始勤工俭学缓缴','paid':'当前已缴','arrears':'当前欠费','work_study':'当前勤工俭学缓缴','cutoff_date':'已缴金额统计日期','class_name':'现班级'}
        for k,label in fields.items():values[b.student_id][f'{prefix}:{k}']=(f"{row['term_name']} · {label}",plain(row.get(k)))
        for label in ('已交学费金额','减免金额'):
            values[b.student_id][prefix+':source:'+label]=(f"{row['term_name']} · 原表{label}",b.source_snapshot.get(label))
        values[b.student_id][prefix+':major']=(f"{row['term_name']} · 专业",b.source_snapshot.get('专业'))
        values[b.student_id][prefix+':remark']=(f"{row['term_name']} · 账单备注",b.source_snapshot.get('备注1'))
    for r in state['receipts']:
        if r.student_id not in student_ids:continue
        prefix=f'receipt:{r.id}';name=r.source_no or str(r.id)[-8:]
        fields={'amount':'收款金额','unallocated_amount':'未分配余额','received_date':'收款日期','source_no':'收款单据','pay_method_name_snapshot':'收款方式','bank_name_snapshot':'银行','remark':'收款备注'}
        for k,label in fields.items():values[r.student_id][f'{prefix}:{k}']=(f'{name} · {label}',plain(getattr(r,k)))
    terms={t.id:t.term_name for t in state['terms']};bills={b.id:b for b in state['bills']}
    for a in state['allocations']:
        b=bills.get(a.bill_id)
        if not b or b.student_id not in student_ids:continue
        key=f'allocation:{a.receipt_id}:{b.term_id}:{a.trigger_key}'
        for k,label in [('ordinary_amount','普通欠费抵扣'),('work_study_amount','勤工俭学缓缴抵扣')]:
            value=a.ordinary_amount if k=='ordinary_amount' else a.work_study_amount
            field=f'{key}:{k}';existing=values[b.student_id].get(field)
            total=Decimal(existing[1]) if existing else Decimal(0)
            values[b.student_id][field]=(f'{terms.get(b.term_id, "学期")} · {label}',str(total+value))
    return values

def append(session,user,org,before,after,state,student_ids,action,operation):
    for sid in student_ids:
        old=before.get(sid,{});new=after.get(sid,{})
        changes=[]
        for key in sorted(set(old)|set(new)):
            prior=old.get(key,(None,None));current=new.get(key,(None,None))
            if prior[1]!=current[1]:changes.append(dict(field=key,label=current[0] or prior[0],before=prior[1],after=current[1]))
        if not changes:continue
        changes.insert(0,dict(field='operation',label='操作事项',before=None,after=operation))
        person=next(p for p in state['students'] if p.id==sid)
        append_entity_change(session,module_code='education',entity_key='fee_ledger_operation',target_id=sid,org_id=org,user=user,action=action,target_label=person.name_snapshot,changes=changes,is_sensitive=True)

async def query(session,user,org,student_id=None,actor=None,page=1,page_size=20):
    return await query_entity_changes(session,module_code='education',entity_key='fee_ledger_operation',target_table=Student,scope=[Student.org_id==org,Student.deleted_at.is_(None)],user=user,permission='education:fee-ledger:view',item_id=student_id,actor=actor,page=page,page_size=page_size,include_removed=False)
