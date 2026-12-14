from app.modules.workflow.design_models import FlowDesignV3, ApprovalNode, AssigneeConfig


def reimbursement_design():
    return FlowDesignV3(process_name='费用报销审批', process_id='finance_reimbursement_process', nodes=[
        ApprovalNode(id='finance_review', name='财务初审', assignee=AssigneeConfig(type='permission', value='finance_reimbursement:review')),
        ApprovalNode(id='finance_final_review', name='财务领导复审', assignee=AssigneeConfig(type='permission', value='finance_reimbursement:final_review')),
    ])


DEFAULT_DESIGNS = {'finance_reimbursement': reimbursement_design}
BUILTIN_DEFINITIONS = [{'definition_no': 'finance_reimbursement', 'definition_name': '费用报销审批',
    'business_type_code': 'finance_reimbursement', 'description': '财务初审、财务领导复审；可在流程定义中追加持有相关领导审批权限的第三节点'}]
