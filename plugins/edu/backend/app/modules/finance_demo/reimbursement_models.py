"""正式报销单与付款流水；不复用可手工维护状态的演示台账。"""
from datetime import date
from decimal import Decimal
from uuid import UUID
from sqlalchemy import Index, Numeric, CheckConstraint, text
from sqlmodel import Field
from .models import DemoBase


class FinReimbursement(DemoBase, table=True):
    __tablename__ = 'fin_reimbursement'
    __table_args__ = (
        Index('uk_fin_reimbursement_org_id_document_no', 'org_id', 'document_no', unique=True, postgresql_where=text('deleted_at is null')),
        Index('idx_fin_reimbursement_applicant_user_id', 'applicant_user_id'),
        Index('idx_fin_reimbursement_department_id', 'department_id'),
        Index('idx_fin_reimbursement_status_code', 'status_code'),
        CheckConstraint('amount > 0', name='amount_positive'),
        {'comment': '正式报销申请：一行为一名人员提交的一笔报销事项，审批与付款分别管理。'},
    )
    document_no: str = Field(max_length=64, sa_column_kwargs={'comment': '报销单号；组织内唯一'})
    applicant_user_id: UUID = Field(foreign_key='sys_user.id', ondelete='RESTRICT', sa_column_kwargs={'comment': '申请人；引用租户用户；个人信息'})
    department_id: UUID | None = Field(default=None, foreign_key='sys_department.id', ondelete='RESTRICT', sa_column_kwargs={'comment': '提交时所属部门；引用部门'})
    applicant_name_snapshot: str = Field(max_length=128, sa_column_kwargs={'comment': '申请人姓名快照；个人信息'})
    department_name_snapshot: str = Field(default='', max_length=128, sa_column_kwargs={'comment': '提交时所属科室名称快照'})
    title: str = Field(max_length=200, sa_column_kwargs={'comment': '报销事项；申请人填写的摘要'})
    description: str = Field(default='', max_length=2000, sa_column_kwargs={'comment': '报销说明；自由文本，个人信息，不进入AI'})
    expense_date: date = Field(sa_column_kwargs={'comment': '费用发生日期'})
    amount: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={'comment': '申请报销金额；人民币元'})
    status_code: str = Field(default='draft', max_length=64, sa_column_kwargs={'comment': '审批状态；字典 fin_reimbursement_status'})
    wf_instance_id: UUID | None = Field(default=None, foreign_key='wf_instance.id', ondelete='RESTRICT', sa_column_kwargs={'comment': '当前审批实例；引用工作流实例'})


class FinReimbursementPayment(DemoBase, table=True):
    __tablename__ = 'fin_reimbursement_payment'
    __table_args__ = (
        Index('idx_fin_reimbursement_payment_reimbursement_id', 'reimbursement_id'),
        Index('uk_fin_reimbursement_payment_request_no', 'request_no', unique=True),
        CheckConstraint('amount > 0', name='amount_positive'),
        {'comment': '报销付款流水：一行为一笔实际付款登记；只追加，保留经办人与时间，不执行银行转账。'},
    )
    reimbursement_id: UUID = Field(foreign_key='fin_reimbursement.id', ondelete='RESTRICT', sa_column_kwargs={'comment': '所属报销单；引用正式报销申请'})
    request_no: str = Field(max_length=64, sa_column_kwargs={'comment': '客户端付款请求编号；防止重复登记'})
    paid_date: date = Field(sa_column_kwargs={'comment': '实际付款日期；看板支出的统计日期'})
    amount: Decimal = Field(sa_type=Numeric(18, 2), sa_column_kwargs={'comment': '本笔实际付款金额；人民币元'})
    remark: str = Field(default='', max_length=500, sa_column_kwargs={'comment': '付款备注或银行流水参考；自由文本，不进入AI'})
