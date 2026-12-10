"""每月15、20日向家长通知仍未缴清的学费、生活费，不另建待办。"""
from collections import defaultdict
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from app.modules.notification_center.service import notify
from app.modules.notification_center.repository import repository as notifications
from . import fee_scheduled_repository as repository

SCENE_KEY = 'education.fee.scheduled_arrears'


async def send_scheduled_arrears():
    today = local_now().date()
    if today.day not in (15, 20):
        return
    async with get_session_context() as session:
        if not await repository.lock_scan(session):
            return
        scene = await notifications.scene_by_key(session, SCENE_KEY)
        if scene is None:
            from app.modules.notification_center.tenant_setup import setup_tenant
            await setup_tenant(session, None)
        elif not scene.is_active:
            return
        students = defaultdict(list)
        for org_id, student_id, name, item_name, amount in await repository.arrears(session, today):
            students[(org_id, student_id, name)].append(f'{item_name} {amount:.2f}元')
        for (org_id, student_id, name), items in students.items():
            parents = await repository.guardians(session, org_id, student_id, today)
            parents = await notifications.active_user_ids(session, parents)
            for parent in sorted(parents, key=str):
                event_key = f'fee_arrears:{today.isoformat()}:{student_id}:{parent}'
                if await notifications.notification_by_event_key(session, event_key):
                    continue
                await notify(session, scene_key=SCENE_KEY, recipients=[parent], recipient_limit=[parent],
                    org_id=org_id, source_module_code='education', event_key=event_key,
                    payload={'title': '学费、生活费缴费提醒',
                        'content': f'{name}家长您好，截至{today}，尚有以下费用未缴清：{"、".join(items)}。请及时缴纳。'})
        await session.commit()
