"""教育批量退费申请及原收款退款关联，不拥有AR资金流水。"""
from datetime import datetime
from typing import Any
from uuid import UUID
from sqlalchemy import Index
from sqlmodel import SQLModel,Field
from app.framework.db.models import id_field,org_field,created_at_field,updated_at_field,audit_user_field,flex_form_field

class RefundBatchAudit(SQLModel):
    id: UUID = id_field()
    org_id: UUID = org_field(index=False,ondelete='RESTRICT')
    created_at: datetime = created_at_field()
    created_by: UUID | None = audit_user_field('创建人；引用sys_user',ondelete='RESTRICT')
    updated_at: datetime = updated_at_field()
    updated_by: UUID | None = audit_user_field('修改人；引用sys_user',ondelete='RESTRICT')
    flex_form: dict[str,Any] = flex_form_field()

class EduFeeRefundBatch(RefundBatchAudit,table=True):
    __tablename__='edu_fee_refund_batch'
    __table_args__=(Index('uk_edu_fee_refund_batch_request_key','request_key',unique=True),{'comment':'批量退费申请：一行为同一学生一次原子退费申请的幂等动作；资金及处理状态以关联AR退费记录为准，不删除历史。'})
    student_id: UUID = Field(foreign_key='edu_student.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'申请学生；个人信息'})
    request_key: str = Field(max_length=64,sa_column_kwargs={'comment':'客户端UUID动作标识，重试复用'})
    request_hash: str = Field(max_length=64,sa_column_kwargs={'comment':'申请内容摘要；防止同一动作标识更改金额或项目'})

class EduFeeRefundBatchLine(RefundBatchAudit,table=True):
    __tablename__='edu_fee_refund_batch_line'
    __table_args__=(Index('idx_edu_fee_refund_batch_line_batch_id','batch_id'),Index('uk_edu_fee_refund_batch_line_refund_id','refund_id',unique=True),{'comment':'批量退费关联：一行为批量申请关联的一张AR原收款退费单；保持逐原收款追溯，不删除历史。'})
    batch_id: UUID = Field(foreign_key='edu_fee_refund_batch.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'所属教育退费批量申请'})
    refund_id: UUID = Field(foreign_key='ar_refund.id',ondelete='RESTRICT',sa_column_kwargs={'comment':'AR退费单；原收款、原费用、金额及状态由AR维护'})
