from sqlmodel import select
from .fee_refund_models import EduFeeRefundBatch as Batch,EduFeeRefundBatchLine as Line
from app.modules.ar.models import ArRefund

class RefundBatchRepository:
    async def by_request(self,s,key):
        return (await s.exec(select(Batch).where(Batch.request_key==key))).first()
    async def batch(self,s,ident,lock=False):
        q=select(Batch).where(Batch.id==ident)
        return (await s.exec(q.with_for_update() if lock else q)).first()
    async def refunds(self,s,batch_id):
        return list((await s.exec(select(ArRefund).join(Line,Line.refund_id==ArRefund.id).where(Line.batch_id==batch_id).order_by(ArRefund.id))).all())
    async def links(self,s,refund_ids):
        return list((await s.exec(select(Line.refund_id,Line.batch_id).where(Line.refund_id.in_(refund_ids)))).all())
    async def add(self,s,row):
        s.add(row);await s.flush();return row
repository=RefundBatchRepository()
