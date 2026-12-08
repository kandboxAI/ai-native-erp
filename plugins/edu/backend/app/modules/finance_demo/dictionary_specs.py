"""仅本模块使用的稳定字典；与其他业务字典分离。"""
from .specs import SPECS
DICTIONARIES = []
_seen = set()
for spec in SPECS.values():
    for group in [spec, *spec['children']]:
        for field in group['fields']:
            key = field.get('dictionary')
            if key and key not in _seen:
                DICTIONARIES.append({'dict_code':key, 'dict_name':f"财务演示{spec['title']}{field['label']}",
                    'scope':'tenant', 'items':list(field['enum'].items())})
                _seen.add(key)

DICTIONARIES.append({'dict_code': 'fin_reimbursement_status', 'dict_name': '报销审批状态', 'scope': 'tenant',
    'items': [('draft', '草稿'), ('pending', '审批中'), ('approved', '已通过'), ('rejected', '已驳回'), ('cancelled', '已撤回')]})
DICT_ITEMS = {'wf_business_type': [('finance_reimbursement', '费用报销')]}
