"""出账三方消息：学生与家长按学生汇总，班主任按同次出账合并。"""
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256

from app.framework.datetime_local import local_now
from app.modules.notification_center.service import notify, active_notification_user_ids
from . import fee_notification_repository as repository

BILL_ISSUED_SCENE = 'education.fee.bill_issued'
CLASS_FOLLOWUP_SCENE = 'education.fee.class_followup'


def batch_key(bill_ids):
    return sha256(','.join(sorted({str(item) for item in bill_ids})).encode()).hexdigest()


async def notify_issued_fees(session, *, org_id, period_label, bill_ids, issued_by_class, created_by, is_withdrawal=False):
    if not bill_ids:
        return
    rows = await repository.issued_fee_lines(session, org_id, bill_ids, include_voided=True) if is_withdrawal else await repository.issued_fee_lines(session, org_id, bill_ids)
    if not rows:
        return
    from .fee_deferral_repository import bill_deferral_details
    deferrals = {} if is_withdrawal else await bill_deferral_details(session, list({row[3] for row in rows}))
    # class mapping comes from the exact students matched by the issuing service.
    class_for_bill = {bill_id: (class_id, class_name) for (class_id, class_name), ids in issued_by_class.items() for bill_id in ids}
    students = {}
    classes = {}
    for student_id, student_no, name, bill_id, due_date, item_id, item_name, amount in rows:
        student = students.setdefault(student_id, {'name': name or student_no, 'bills': set(), 'items': defaultdict(lambda: Decimal('0')), 'due': set(), 'classes': set()})
        student['bills'].add(bill_id)
        student['items'][item_name] += amount
        if due_date: student['due'].add(due_date)
        if bill_id in class_for_bill:
            class_id, class_name = class_for_bill[bill_id]
            student['classes'].add(class_name)
            classroom = classes.setdefault(class_id, {'name': class_name, 'students': set(), 'items': set(), 'bills': set(), 'due': set()})
            classroom['students'].add(student_id)
            classroom['items'].add(item_name)
            classroom['bills'].add(bill_id)
            if due_date: classroom['due'].add(due_date)
    def deadline(dates):
        return '、'.join(day.isoformat() for day in sorted(dates)) if dates else '请以学校通知为准'
    day = local_now().date()
    student_scene = "education.fee.bill_withdrawn" if is_withdrawal else BILL_ISSUED_SCENE
    teacher_scene = "education.fee.class_withdrawn" if is_withdrawal else CLASS_FOLLOWUP_SCENE
    student_title = "原缴费通知已撤回" if is_withdrawal else "缴费通知"
    teacher_title = "班级收费撤回提醒" if is_withdrawal else "班级缴费提醒"
    event_kind = "withdrawn" if is_withdrawal else "issued"
    teacher_event_kind = "fee.followup.withdrawn" if is_withdrawal else "fee.followup"
    for student_id, student in students.items():
        recipients = await active_notification_user_ids(session, await repository.issued_fee_recipient_ids(session, org_id, student_id, day))
        items = '、'.join(f'{name} {amount:.2f}元' for name, amount in student['items'].items())
        content = f"学生：{student['name']}\n"
        if student['classes']: content += f"班级：{'、'.join(sorted(student['classes']))}\n"
        content += (f"收费期间：{period_label}\n收费项目：{items}\n"
                    f"本次待缴：{sum(student['items'].values(), Decimal('0')):.2f}元\n"
                    f"缴费截止：{deadline(student['due'])}")
        own_deferrals = [row for bill_id in student['bills'] for row in deferrals.get(bill_id, [])]
        if own_deferrals:
            content += '\n缓缴项目：' + '；'.join(f"{row['item_name']} {row['amount']:.2f}元，截止 {row['deferred_until']}" for row in own_deferrals)
        content += '\n请按对应截止日安排缴费，已缴费情况以财务登记为准。'
        if is_withdrawal:
            content = f"学生：{student['name']}\n收费期间：{period_label}\n撤回项目：{items}\n以上原账单已撤回，无需按原通知缴费；后续费用请以新账单为准。"
        await notify(session, scene_key=student_scene, recipients=recipients,
            recipient_limit=recipients, business_type_code='edu_student', business_id=student_id,
            org_id=org_id, payload={'title': f"{student_title} · {student['name']} · {period_label}"[:200], 'content': content},
            event_key=f"fee.{event_kind}:{student_id}:{batch_key(student['bills'])}",
            source_module_code='education', created_by=created_by, record_without_recipients=True)
    by_teacher = defaultdict(set)
    for class_id, user_id in await repository.issued_fee_head_teacher_ids(session, org_id, set(classes), day):
        by_teacher[user_id].add(class_id)
    active_teachers = set(await active_notification_user_ids(session, list(by_teacher)))
    for teacher_id in sorted(active_teachers, key=str):
        own = [classes[class_id] for class_id in sorted(by_teacher[teacher_id], key=str)]
        content = f'收费期间：{period_label}\n' + '\n'.join(
            f"{row['name']}：{len(row['students'])}名学生待缴；项目：{'、'.join(sorted(row['items']))}；截止：{deadline(row['due'])}" for row in own)
        content += '\n请提醒本班学生或家长及时缴费，并通过班级收款登记跟进。'
        if any(bill_id in deferrals for row in own for bill_id in row['bills']):
            content += '\n已核定缓缴的费用按缓缴截止日跟进。'
        if is_withdrawal:
            content = f'收费期间：{period_label}\n' + '\n'.join(f"{row['name']}：{len(row['students'])}名学生的原账单已撤回；项目：{'、'.join(sorted(row['items']))}" for row in own)
            content += '\n原缴费跟进待办不再办理；请以最新账单为准。'
        await notify(session, scene_key=teacher_scene, recipients=[teacher_id], recipient_limit=[teacher_id],
            business_type_code='edu_fee_issue', org_id=org_id,
            payload={'title': f'{teacher_title} · {period_label}'[:200], 'content': content, 'redirect_url': '/students/fee-collections'},
            event_key=f"{teacher_event_kind}:{teacher_id}:{batch_key(bill_id for row in own for bill_id in row['bills'])}",
            source_module_code='education', created_by=created_by)
