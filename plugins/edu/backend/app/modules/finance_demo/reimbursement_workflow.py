"""正式报销接入通用审批、消息与待办。"""
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.modules.workflow.integration.registry import WorkflowBusinessAdapter, register_business_adapter, register_business_hooks
from app.modules.file.service import service as files
from . import reimbursement_repository as repo

BUSINESS = 'finance_reimbursement'


def hook(event):
    async def handle(ctx):
        row = await repo.get(ctx.session, ctx.business_id, lock=True)
        if row is None: raise AppException('报销单不存在', 404)
        if ctx.org_id != row.org_id:
            raise AppException('审批组织与报销单不一致', 403)
        if event in {'started', 'before_action'} and (ctx.current_user is None):
            raise AppException('缺少报销操作人', 403)
        if event == 'started':
            if row.applicant_user_id != ctx.current_user.user_id or row.status_code not in {'draft', 'rejected', 'cancelled'}:
                raise AppException('当前报销单不允许发起审批', 409)
            if not await files.list_for_business(ctx.session, BUSINESS, [row.id]):
                raise AppException('请先上传纸质单据再提交', 422)
            row.wf_instance_id = ctx.instance_id
        elif event == 'before_action':
            if row.applicant_user_id == ctx.current_user.user_id:
                raise AppException('申请人不能审批自己的报销单', 403)
            if row.status_code != 'pending' or row.wf_instance_id != ctx.instance_id:
                raise AppException('报销审批状态已变化，请刷新', 409)
            if not await repo.reviewable_tasks(ctx.session, row, ctx.current_user):
                raise AppException('当前账号不在此报销审批节点的数据范围内', 403)
            return
        elif row.wf_instance_id != ctx.instance_id:
            raise AppException('报销单当前审批实例已变化', 409)
        row.status_code = {'started': 'pending', 'task_completed': 'pending', 'completed': 'approved', 'rejected': 'rejected', 'cancelled': 'cancelled'}[event]
        row.updated_at, row.updated_by = utc_now(), ctx.current_user.user_id if ctx.current_user else None
        ctx.session.add(row)
        if event == 'completed':
            from .todo_types import sync_payment_todo
            await sync_payment_todo(ctx.session, row, row.updated_by)
    return handle


async def summary(session, identity):
    row = await repo.get(session, identity)
    return f'{row.applicant_name_snapshot} · {row.title} · ¥{row.amount:.2f}' if row else None


async def detail(session, identity):
    row = await repo.get(session, identity)
    if not row: return {'fields': [], 'tables': []}
    attachments = (await files.items_for_business(session, BUSINESS, [row.id])).get(row.id, [])
    return {'fields': [{'label': k, 'value': v} for k, v in [
        ('申请人', row.applicant_name_snapshot), ('科室', row.department_name_snapshot), ('报销事项', row.title),
        ('发生日期', row.expense_date.isoformat()), ('申请金额', str(row.amount)+'元'), ('说明', row.description)]] +
        [{'label': f['file_name'], 'value': f['url'], 'file_id': str(f['id']), 'type': 'image' if f['file_kind'] == 'image' else 'text'} for f in attachments], 'tables': []}


async def access(session, identity, user):
    return 'finance_reimbursement:list' in user.permissions and await repo.get(session, identity, user) is not None


register_business_hooks(BUSINESS, {e: hook(e) for e in ('started', 'before_action', 'task_completed', 'completed', 'rejected', 'cancelled')})
register_business_adapter(WorkflowBusinessAdapter(business_type_code=BUSINESS, label='费用报销',
    approval_web_path='/finance/expense-claim',
    approval_miniapp_path='/pages/reimbursement-detail/index',
    start_permission='finance_reimbursement:create', summary=summary, todo_summary=summary, detail=detail, detail_access=access,
    record_model=repo.Claim))
