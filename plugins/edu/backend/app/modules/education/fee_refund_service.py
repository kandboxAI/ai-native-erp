"""批量退费事务编排：按费用填写，逐原收款退费，整批成功或回滚。"""
import json
from hashlib import sha256
from uuid import UUID
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.modules.ar.service import service as ar
from app.modules.ar.repository import repository as ar_repo
from .fee_management_service import service as fees,require,money,ZERO
from .fee_management_repository import repository as management
from .fee_refund_repository import repository
from .fee_refund_models import EduFeeRefundBatch as Batch,EduFeeRefundBatchLine as Link

class RefundBatchService:
    async def create(self,body,user):
        async with get_session_context() as s,s.begin():
            student,_=await fees._student(s,body.student_id,user,'ar_refund:manage')
            require(user,'ar_refund:manage',student.org_id)
            accounts=await management.accounts(s,[student.id])
            if len(accounts)!=1:raise AppException('学生收费账户不存在或不唯一，请先核对',409)
            account=accounts[0][1]
            await ar_repo.account(s,account.id,lock=True)
            if body.payment_id:
                payment=await ar_repo.authorized_payment(s,body.payment_id,user,'ar_refund:manage')
                if payment is None or payment.account_id!=account.id or payment.org_id!=student.org_id:
                    raise AppException('原收款不属于当前学生或不在退费范围',403)
            content=body.model_dump(exclude={'request_id'})
            if body.payment_id is None:content.pop('payment_id',None)
            content['items']=sorted(content['items'],key=lambda row:str(row['bill_line_id']))
            for item in content['items']:item['amount']=str(money(item['amount']))
            digest=sha256(json.dumps(content,sort_keys=True,default=str,ensure_ascii=False).encode()).hexdigest()
            old=await repository.by_request(s,str(body.request_id))
            if old:
                if old.student_id!=student.id or old.request_hash!=digest:raise AppException('该退费操作已提交，请刷新记录后重试',409)
                rows=await repository.refunds(s,old.id)
                for row in rows:
                    if await ar_repo.authorized_refund(s,row.id,user,'ar_refund:manage') is None:raise AppException('该退费记录不在当前操作范围',403)
                return self.result(old,rows)
            facts=await management.facts(s,[student.id],user,'ar_refund:manage')
            allowed_lines={line.id for _,_,line,_,_ in facts}
            allowed_payments={p.id for p in await management.prepaid(s,[account.id],user,'ar_refund:manage')}
            sources=await ar.refundable_sources(s,account_id=account.id,org_id=student.org_id)
            sources=[row for row in sources if UUID(row['payment_id']) in allowed_payments and (row['bill_line_id'] is None or UUID(row['bill_line_id']) in allowed_lines)]
            if body.payment_id:sources=[row for row in sources if row['payment_id']==str(body.payment_id)]
            allocations=[]
            for item in sorted(body.items,key=lambda row:str(row.bill_line_id)):
                if item.bill_line_id and item.bill_line_id not in allowed_lines:raise AppException('部分费用不属于当前学生或不在退费范围，本次未提交',403)
                if item.is_receivable_reduced:
                    require(user,'ar_adjustment:manage',student.org_id)
                    if await ar_repo.authorized_bill_line(s,item.bill_line_id,user,'ar_adjustment:manage') is None:raise AppException('部分费用不在减免权限范围，本次未提交',403)
                available=sorted([r for r in sources if r['bill_line_id']==(str(item.bill_line_id) if item.bill_line_id else None)],key=lambda row:row['payment_id'])
                left=money(item.amount)
                if left>sum((money(r['refundable_amount']) for r in available),ZERO):raise AppException('部分项目可退金额已变化或金额超出范围，请重新核对，本次未提交',409)
                for source in available:
                    take=min(left,money(source['refundable_amount']))
                    if take:allocations.append((UUID(source['payment_id']),item.bill_line_id,take,item.is_receivable_reduced));left-=take
                    if left==0:break
            batch=await repository.add(s,Batch(org_id=student.org_id,student_id=student.id,request_key=str(body.request_id),request_hash=digest,created_by=user.user_id))
            refunds=[]
            for payment_id,line_id,amount,reduce in allocations:
                row=await ar.request_refund(s,org_id=student.org_id,account_id=account.id,payment_id=payment_id,bill_line_id=line_id,amount=amount,
                    refund_method_code=body.refund_method_code,reason=body.reason,is_receivable_reduced=reduce,created_by=user.user_id)
                await repository.add(s,Link(org_id=student.org_id,batch_id=batch.id,refund_id=row.id,created_by=user.user_id))
                refunds.append(row)
            return self.result(batch,refunds)

    def result(self,batch,rows):
        return dict(batch_id=str(batch.id),refund_ids=[str(r.id) for r in rows],amount=sum((money(r.amount) for r in rows),ZERO),count=len(rows))

    async def finish(self,ident,user,cancel=False):
        async with get_session_context() as s,s.begin():
            batch=await repository.batch(s,ident)
            if batch is None:raise AppException('批量退费记录不存在',404)
            student,_=await fees._student(s,batch.student_id,user,'ar_refund:manage');require(user,'ar_refund:manage',student.org_id)
            accounts=await management.accounts(s,[student.id])
            if len(accounts)!=1:raise AppException('学生收费账户异常',409)
            await ar_repo.account(s,accounts[0][1].id,lock=True)
            batch=await repository.batch(s,ident,lock=True)
            rows=await repository.refunds(s,batch.id)
            if not rows:raise AppException('批量退费关联记录缺失，本次未处理',409)
            for row in rows:
                if row.org_id!=student.org_id or row.account_id!=accounts[0][1].id or await ar_repo.authorized_refund(s,row.id,user,'ar_refund:manage') is None:raise AppException('部分退费不在操作范围，本次未处理',403)
                if cancel and row.status_code=='refunded':raise AppException('本批已有实际退款，不能整批作废',409)
                if not cancel and row.status_code=='rejected':raise AppException('本批包含已作废退费，请先核对，本次未处理',409)
            for row in rows:
                if row.status_code==('rejected' if cancel else 'refunded'):continue
                await (ar.void_refund if cancel else ar.complete_refund)(s,row.id,current_user=user)
            return self.result(batch,rows)
service=RefundBatchService()
