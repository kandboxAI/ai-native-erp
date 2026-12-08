from uuid import UUID
from decimal import Decimal
from pydantic import BaseModel,Field,model_validator

class BatchRefundItem(BaseModel):
    bill_line_id: UUID | None = None
    amount: Decimal = Field(gt=0,max_digits=18,decimal_places=2)
    is_receivable_reduced: bool = False

class BatchRefundCreate(BaseModel):
    student_id: UUID
    request_id: UUID
    payment_id: UUID | None = Field(default=None,description='限定原收款；从收款记录办理时必填')
    refund_method_code: str | None = Field(default='wechat',min_length=1,max_length=64)
    reason: str = Field(min_length=1,max_length=1000)
    items: list[BatchRefundItem] = Field(min_length=1,max_length=500)

    @model_validator(mode='after')
    def validate_items(self):
        self.reason=self.reason.strip()
        if not self.reason:raise ValueError('请填写退费原因')
        ids=[row.bill_line_id for row in self.items]
        if len(ids)!=len(set(ids)):raise ValueError('同一费用不能重复选择')
        if None in ids and len(ids)>1:raise ValueError('预收余额请单独退还，不与已缴费用混合')
        if any(row.bill_line_id is None and row.is_receivable_reduced for row in self.items):raise ValueError('退回预收不减少应收')
        return self
