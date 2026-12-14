"""报销申请、通用审批与实际付款的事务编排。"""
from decimal import Decimal
from uuid import UUID
from app.auth.dependencies import require_plugin_enabled
from app.auth.scope_filters import resolve_write_org_id
from app.core.exceptions import AppException
from app.framework.db.ids import uuid7
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.file.service import service as files, register_file_scene, register_file_access
from app.modules.workflow.runtime.service import workflow_runtime_service
from app.modules.workflow.task.service import workflow_task_service
from . import reimbursement_repository as repo
from .reimbursement_models import FinReimbursement, FinReimbursementPayment

BUSINESS = 'finance_reimbursement'
SCENE = 'finance_reimbursement_receipt'
register_file_scene(SCENE, kinds={'image', 'document'}, max_bytes=20*1024*1024, max_count=10)


async def authorize(user, action='list'):
    await require_plugin_enabled('edu')(user)
    if f'finance_reimbursement:{action}' not in user.permissions:
        raise AppException('无权办理此报销业务', 403)


def item(row, paid=Decimal('0')):
    return {**row.model_dump(mode='json'), 'paid_amount': str(paid), 'unpaid_amount': str(row.amount-paid),
            'payment_status': 'paid' if paid >= row.amount else 'partial' if paid > 0 else 'unpaid'}


async def list_rows(user, **query):
    await authorize(user)
    if query.get('status_code') not in {None, '', 'draft', 'pending', 'approved', 'rejected', 'cancelled'}:
        raise AppException('审批状态不正确', 422)
    if query.get('payment_status') not in {None, '', 'unpaid', 'partial', 'paid', 'has_payment', 'outstanding'}:
        raise AppException('付款状态不正确', 422)
    async with get_session_context() as session:
        rows, total = await repo.page(session, user, **query)
        return {'list': [item(row, paid) for row, paid in rows], 'total': total}


async def readable(session, identity, user, lock=False):
    row = await repo.get(session, identity, user, lock)
    if row is None: raise AppException('报销单不存在或无权查看', 404)
    return row


async def detail(identity, user):
    await authorize(user)
    async with get_session_context() as session:
        row = await readable(session, identity, user)
        payments = await repo.payments(session, row.id)
        result = item(row, sum((p.amount for p in payments), Decimal('0')))
        result['payments'] = [p.model_dump(mode='json') for p in payments]
        result['files'] = (await files.items_for_business(session, BUSINESS, [row.id])).get(row.id, [])
        # 已校验报销数据范围；复用工作流公开的时间线构建能力，付款经办人也可查看进度。
        result['timeline'] = [entry.model_dump(mode='json') for entry in await workflow_task_service.build_timeline(
            session, instances=await repo.instances(session, row.id))]
        from app.modules.workflow.runtime.assignee_resolver import can_act_on_task
        result['tasks'] = [{'id': str(t.id), 'name': t.task_name} for t in await repo.reviewable_tasks(session, row, user)
            if can_act_on_task(user.permissions, user.user_id, t.status_code, {user.user_id}, assignee_type_code=t.assignee_type_code, assignee_value=t.assignee_value)
            and row.applicant_user_id != user.user_id]
        result['can_edit'] = row.applicant_user_id == user.user_id and row.status_code in {'draft', 'rejected', 'cancelled'} and 'finance_reimbursement:create' in user.permissions
        result['can_withdraw'] = row.applicant_user_id == user.user_id and row.status_code == 'pending'
        return result


async def save(body, user, identity=None):
    await authorize(user, 'create')
    async with get_session_context() as session:
        if identity:
            row = await readable(session, identity, user, True)
            if row.applicant_user_id != user.user_id or row.status_code not in {'draft', 'rejected', 'cancelled'}:
                raise AppException('仅申请人可以修改草稿、已驳回或已撤回的报销单', 409)
        else:
            person, department = await repo.applicant(session, user.user_id)
            if person is None: raise AppException('当前人员信息不可用', 422)
            row = FinReimbursement(document_no='BX-'+uuid7().hex.upper(), org_id=resolve_write_org_id(user, user.org_id, 'finance_reimbursement:create'),
                applicant_user_id=user.user_id, department_id=person.department_id,
                applicant_name_snapshot=person.display_name or '申请人', department_name_snapshot=department.department_name if department else '',
                created_by=user.user_id, updated_by=user.user_id, title=body.title, expense_date=body.expense_date, amount=body.amount)
        for key, value in body.model_dump(exclude={'file_ids'}).items(): setattr(row, key, value)
        row.updated_at, row.updated_by = utc_now(), user.user_id
        session.add(row)
        await session.flush()
        await files.replace(session, body.file_ids, user=user, org_id=row.org_id, scene_code=SCENE, business_type_code=BUSINESS, business_id=row.id)
        await session.commit()
        return {'id': str(row.id)}


async def submit(identity, user):
    await authorize(user, 'create')
    async with get_session_context() as session:
        row = await readable(session, identity, user, True)
        if row.applicant_user_id != user.user_id or row.status_code not in {'draft', 'rejected', 'cancelled'}:
            raise AppException('当前报销单不能提交，请刷新后查看', 409)
        attached = await files.list_for_business(session, BUSINESS, [row.id])
        if not attached: raise AppException('请先上传纸质单据图片或附件再提交', 422)
        await workflow_runtime_service.start(business_type_code=BUSINESS, business_id=row.id, org_id=row.org_id,
            variables={}, current_user=user, session=session, previous_instance_id=row.wf_instance_id)
        await session.commit()
    return {'id': str(identity)}


async def withdraw(identity, user):
    await authorize(user, 'create')
    async with get_session_context() as session:
        # 撤回与审批保持一致：先由工作流锁实例，再由状态回调锁报销单。
        row = await readable(session, identity, user)
        if row.applicant_user_id != user.user_id or row.status_code != 'pending':
            raise AppException('仅申请人可以撤回审批中的报销单', 409)
        cancelled = await workflow_runtime_service.cancel_by_business(business_type_code=BUSINESS, business_id=row.id, current_user=user, session=session)
        if not cancelled:
            raise AppException('审批状态已变化，请刷新后查看', 409)
        await session.commit()
    return {'id': str(identity)}


async def review(identity, task_id, body, user):
    await authorize(user)
    async with get_session_context() as session:
        row = await readable(session, identity, user)
        if row.applicant_user_id == user.user_id: raise AppException('申请人不能审批自己的报销单', 403)
        if task_id not in {t.id for t in await repo.reviewable_tasks(session, row, user)}:
            raise AppException('当前没有可办理的报销审批任务', 403)
    if not body.approve and not body.comment.strip(): raise AppException('请填写驳回原因', 422)
    if body.approve: await workflow_task_service.complete(task_id, body.comment, user)
    else: await workflow_task_service.reject(task_id, body.comment, user)
    return {'id': str(identity)}


async def pay(identity, body, user):
    await authorize(user, 'pay')
    from app.framework.datetime_local import local_now
    if body.paid_date > local_now().date():
        raise AppException('实际付款日期不能晚于今天', 422)
    async with get_session_context() as session:
        row = await readable(session, identity, user, True)
        # 付款权的数据范围单独核验，查看权限不能扩大付款范围。
        allowed = await repo.payable(session, identity, user)
        if not allowed: raise AppException('无权登记此报销单的付款', 403)
        existing = await repo.request_payment(session, body.request_no)
        if existing:
            if (existing.reimbursement_id, existing.amount, existing.paid_date, existing.remark) != (row.id, body.amount, body.paid_date, body.remark):
                raise AppException('付款请求编号已使用，请刷新后重试', 409)
            return {'id': str(existing.id)}
        if row.status_code != 'approved': raise AppException('审批通过后才能登记付款', 409)
        paid = sum((p.amount for p in await repo.payments(session, row.id)), Decimal('0'))
        if body.amount > row.amount-paid: raise AppException('本次付款金额不能超过待付款金额', 422)
        payment = FinReimbursementPayment(reimbursement_id=row.id, request_no=str(body.request_no), org_id=row.org_id,
            paid_date=body.paid_date, amount=body.amount, remark=body.remark, created_by=user.user_id, updated_by=user.user_id)
        session.add(payment)
        from .todo_types import sync_payment_todo
        await sync_payment_todo(session, row, user.user_id)
        await session.commit()
        return {'id': str(payment.id)}


async def file_access(session, user, identity):
    return 'finance_reimbursement:list' in user.permissions and await repo.get(session, identity, user) is not None


register_file_access(BUSINESS, file_access)

# Explicit registration as part of the business API import.
from . import reimbursement_workflow  # noqa: E402,F401


async def export_rows(user, **query):
    """沿用列表授权和筛选；导出全部匹配行，不导出附件、审批意见等详情。"""
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    result = await list_rows(user, **query, page=1, page_size=20001)
    if result['total'] > 20000:
        raise AppException('导出最多支持20000条，请先缩小查询范围', 422)
    statuses = {'draft':'草稿','pending':'审批中','approved':'已通过','rejected':'已驳回','cancelled':'已撤回'}
    payments = {'unpaid':'未付款','partial':'部分付款','paid':'已付款'}
    workbook=Workbook(); sheet=workbook.active; sheet.title='费用报销'
    sheet.append(['报销事项','申请人','发生日期','报销金额','审批状态','付款状态','已付款','待付款'])
    for row in result['list']:
        approved=row['status_code']=='approved'
        sheet.append([row['title'],row['applicant_name_snapshot'],row['expense_date'],Decimal(row['amount']),
            statuses.get(row['status_code'],row['status_code']),payments[row['payment_status']] if approved else '—',
            Decimal(row['paid_amount']),Decimal(row['unpaid_amount']) if approved else '—'])
    for cells in sheet:
        for cell in cells:
            if isinstance(cell.value,str): cell.data_type='s'
            cell.alignment=Alignment(vertical='center',wrap_text=True)
    for cell in sheet[1]:
        cell.font=Font(bold=True,color='FFFFFF');cell.fill=PatternFill('solid',fgColor='2563EB')
    for col,width in [('A',36),('B',18),('C',16),('D',18),('E',16),('F',16),('G',18),('H',18)]: sheet.column_dimensions[col].width=width
    for row in sheet.iter_rows(min_row=2):
        for index in (3,6,7):
            if not isinstance(row[index].value,str): row[index].number_format='#,##0.00'
    sheet.freeze_panes='A2';sheet.auto_filter.ref=sheet.dimensions
    output=BytesIO();workbook.save(output);return output.getvalue()
