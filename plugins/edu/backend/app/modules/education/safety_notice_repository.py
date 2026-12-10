"""放假安排的持久化及最小跨模块读取契约；不写通知中心和人员表。"""
from sqlalchemy import and_, delete, func, or_
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions, org_column_scope_condition
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.models import utc_now
from app.modules.masterdata.models import MdPerson, MdPersonContact
from app.modules.organization.models import SysOrg
from app.modules.notification_center.models import NtfNotification, NtfRecipient

from .models import EduClass, EduClassMember, EduClassHeadTeacher, EduStudent, EduTeacher, EduGuardian, EduStudentGuardian
from .scope import _open, head_teacher_class_ids
from .safety_notice_models import (
    EduHoliday as Holiday, EduHolidayClass as HolidayClass,
    EduSafetyNoticeTemplate as Template, EduSafetyNoticeBatch as Batch,
    EduSafetyNoticeAudience as Audience,
    EduSafetyHomeCheckin as Checkin,
    EduSafetyNoticeTarget as Target,
)

from .safety_notice_content import PERIODIC_MODES
from .collection_repository import repository as collections

MANAGE = "education:safety-notice:manage"
VIEW = "education:safety-notice:view"
PUBLISH = "education:safety-notice:publish"


def can_manage(user):
    return MANAGE in user.permissions


def scope_permission(user):
    return MANAGE if can_manage(user) else PUBLISH if PUBLISH in user.permissions else VIEW


def own_classes(user):
    """查看权限始终限定当前有效班主任任职，不继承角色的全校范围。"""
    conditions = [EduClass.id.in_(head_teacher_class_ids(user)), EduClass.deleted_at.is_(None), EduClass.is_active.is_(True)]
    org_scope = org_column_scope_condition(EduClass.org_id, user, scope_permission(user))
    if org_scope is not None:
        conditions.append(org_scope)
    return select(EduClass.id).where(*conditions)


def read_conditions(user):
    if can_manage(user):
        return scoped_conditions(Holiday, user, MANAGE)
    return [Holiday.deleted_at.is_(None), select(HolidayClass.id).where(
        HolidayClass.holiday_id == Holiday.id, HolidayClass.org_id == Holiday.org_id,
        HolidayClass.class_id.in_(own_classes(user)),
    ).exists()]


def visible_notification_ids(user):
    statement = select(Batch.notification_id).join(Holiday, Holiday.id == Batch.holiday_id).where(
        Batch.org_id == Holiday.org_id, Batch.notification_id.is_not(None), *read_conditions(user))
    if not can_manage(user):
        statement = statement.where(Batch.class_id.in_(own_classes(user)))
    return statement


async def options(session, user):
    if can_manage(user):
        orgs = (await session.exec(select(SysOrg).where(*scoped_conditions(SysOrg, user, MANAGE)))).all()
        statement = select(EduClass).where(*scoped_conditions(EduClass, user, MANAGE),
            EduClass.is_active.is_(True), EduClass.org_id.in_([o.id for o in orgs]))
    else:
        statement = select(EduClass).where(EduClass.id.in_(own_classes(user)))
        org_ids = select(EduClass.org_id).where(EduClass.id.in_(own_classes(user)))
        orgs = (await session.exec(select(SysOrg).where(SysOrg.id.in_(org_ids), SysOrg.deleted_at.is_(None)))).all()
    classes = (await session.exec(statement.order_by(EduClass.class_name))).all()
    return {"default_org_id": user.org_id if user.org_id in {o.id for o in orgs} else (orgs[0].id if orgs else None), "orgs": [{"value": o.id, "label": o.org_name} for o in orgs],
            "classes": [{"value": c.id, "label": c.class_name, "org_id": c.org_id} for c in classes]}


async def template(session, org_id, template_key, user=None):
    conditions = scoped_conditions(Template, user, MANAGE) if user else []
    return (await session.exec(select(Template).where(Template.org_id == org_id, Template.template_key == template_key, *conditions))).first()


async def templates(session, org_id):
    return list((await session.exec(select(Template).where(Template.org_id == org_id).order_by(Template.template_name))).all())


async def save_template(session, payload, user):
    row = await template(session, payload.org_id, payload.template_key, user)
    if row is None:
        row = Template(org_id=payload.org_id, created_by=user.user_id, **payload.model_dump(exclude={"org_id"}))
    else:
        for key, value in payload.model_dump(exclude={"org_id", "template_key"}).items():
            setattr(row, key, value)
    row.updated_by, row.updated_at = user.user_id, utc_now()
    session.add(row)
    await session.flush()
    return row


async def delete_template(session, row):
    await session.delete(row)
    await session.flush()


async def initialize_templates(session, org_id, definitions):
    org = (await session.exec(select(SysOrg).where(SysOrg.id == org_id, SysOrg.deleted_at.is_(None)))).first()
    if org is None:
        raise AppException("目标学校或校区不存在")
    created = []
    for item in definitions:
        if await template(session, org_id, item["template_key"]) is None:
            session.add(Template(org_id=org_id, **item))
            created.append(item["template_name"])
    await session.flush()
    return created


async def holiday(session, holiday_id, user=None, *, lock=False):
    statement = select(Holiday).where(Holiday.id == holiday_id, Holiday.deleted_at.is_(None))
    if user:
        statement = statement.where(*read_conditions(user))
    if lock:
        statement = statement.with_for_update()
    return (await session.exec(statement)).first()


async def holiday_classes(session, row, user=None):
    statement = select(EduClass).join(HolidayClass, HolidayClass.class_id == EduClass.id).where(
        HolidayClass.holiday_id == row.id, HolidayClass.org_id == row.org_id,
        EduClass.org_id == row.org_id, EduClass.deleted_at.is_(None), EduClass.is_active.is_(True),
    )
    if user and not can_manage(user):
        statement = statement.where(EduClass.id.in_(own_classes(user)))
    return list((await session.exec(statement.order_by(EduClass.id))).all())


async def validate_classes(session, payload, user):
    conditions = scoped_conditions(EduClass, user, MANAGE) if can_manage(user) else [EduClass.id.in_(own_classes(user))]
    ids = (await session.exec(select(EduClass.id).where(
        EduClass.id.in_(payload.class_ids), EduClass.org_id == payload.org_id,
        EduClass.is_active.is_(True), *conditions,
    ))).all()
    if set(ids) != set(payload.class_ids):
        raise AppException("班级不存在、已停用或不在本组织授权范围内", 403)


async def target_students(session, org_id, class_ids, day):
    return (await session.exec(
        select(EduClassMember.class_id, EduStudent.id, MdPerson.full_name, MdPerson.user_id, EduStudent.student_no)
        .select_from(EduStudent).join(MdPerson, MdPerson.party_id == EduStudent.party_id)
        .join(EduClassMember, EduClassMember.student_id == EduStudent.id)
        .where(EduClassMember.class_id.in_(class_ids), EduClassMember.org_id == org_id,
               EduStudent.org_id == org_id, _open(EduClassMember, day),
               EduStudent.deleted_at.is_(None), EduStudent.is_active.is_(True), MdPerson.deleted_at.is_(None))
        .distinct().order_by(MdPerson.full_name, EduStudent.id)
    )).all()


async def targets(session, row):
    rows = (await session.exec(select(Target).where(
        Target.holiday_id == row.id, Target.org_id == row.org_id,
    ).order_by(Target.student_id))).all()
    return (
        [target.student_id for target in rows if target.can_receive_student] or None,
        [target.student_id for target in rows if target.can_receive_guardian] or None,
    )


async def set_targets(session, row, student_ids, guardian_student_ids, actor):
    students, guardians = set(student_ids or ()), set(guardian_student_ids or ())
    await session.execute(delete(Target).where(Target.holiday_id == row.id, Target.org_id == row.org_id))
    session.add_all([
        Target(org_id=row.org_id, holiday_id=row.id, student_id=student_id,
               can_receive_student=student_id in students, can_receive_guardian=student_id in guardians,
               created_by=actor, updated_by=actor)
        for student_id in students | guardians
    ])
    await session.flush()


async def batch_audience_keys(session, batch):
    return set((await session.exec(select(Audience.student_id, Audience.is_guardian).where(
        Audience.batch_id == batch.id, Audience.org_id == batch.org_id,
    ))).all())


async def can_edit(session, row, user):
    if can_manage(user):
        return True
    if PUBLISH not in user.permissions or row.created_by != user.user_id:
        return False
    # 校方的多班安排不能因其中包含本班而被班主任整体修改或下发。
    outside = (await session.exec(select(HolidayClass.id).where(
        HolidayClass.holiday_id == row.id,
        HolidayClass.class_id.not_in(own_classes(user)),
    ))).first()
    return outside is None


async def ensure_editable(session, row, user):
    if not await can_edit(session, row, user):
        raise AppException("只能维护本人创建且全部属于当前所带班级的通知", 403)


async def set_classes(session, row, class_ids, actor):
    await session.exec(delete(HolidayClass).where(HolidayClass.holiday_id == row.id))
    for class_id in class_ids:
        session.add(HolidayClass(org_id=row.org_id, holiday_id=row.id, class_id=class_id, created_by=actor, updated_by=actor))
    await session.flush()


async def save(session, row):
    session.add(row)
    await session.flush()
    return row


async def page(
    session, user, org_id, page, page_size, status="all", *,
    class_id=None, created_after=None, created_before=None,
):
    conditions = [*read_conditions(user), Holiday.org_id == org_id]
    if class_id is not None:
        class_scope = scoped_conditions(EduClass, user, MANAGE) if can_manage(user) else [
            EduClass.id.in_(own_classes(user)),
        ]
        conditions.append(select(HolidayClass.id).join(EduClass, EduClass.id == HolidayClass.class_id).where(
            HolidayClass.holiday_id == Holiday.id, HolidayClass.org_id == Holiday.org_id,
            EduClass.id == class_id, EduClass.org_id == Holiday.org_id,
            EduClass.is_active.is_(True), *class_scope,
        ).exists())
    if created_after is not None:
        conditions.append(Holiday.created_at >= created_after)
    if created_before is not None:
        conditions.append(Holiday.created_at <= created_before)
    batch_scope = [Batch.holiday_id == Holiday.id]
    if not can_manage(user):
        batch_scope.append(Batch.class_id.in_(own_classes(user)))
    current = [*batch_scope, Batch.version_no == Holiday.version_no]
    failed = select(Batch.id).where(*current, Batch.error_note.is_not(None)).exists()
    sent = select(Batch.id).where(*current, Batch.notification_id.is_not(None)).exists()
    periodic_history = and_(Holiday.send_mode_key.in_(PERIODIC_MODES), select(Batch.id).where(*batch_scope).exists())
    filters = {
        "周期计划": and_(Holiday.is_active.is_(True), ~failed, Holiday.send_mode_key.in_(PERIODIC_MODES)),
        "待发送": and_(Holiday.is_active.is_(True), ~failed, ~Holiday.send_mode_key.in_(PERIODIC_MODES)),
        "发送失败": failed,
        "已暂停 / 已结束": and_(Holiday.is_active.is_(False), ~failed, periodic_history),
        "已发送": and_(Holiday.is_active.is_(False), ~failed, ~periodic_history, sent),
        "草稿": and_(Holiday.is_active.is_(False), ~failed, ~periodic_history, ~sent),
    }
    if status in filters:
        conditions.append(filters[status])
    total = (await session.exec(select(func.count()).select_from(Holiday).where(*conditions))).one()
    rows = (await session.exec(select(Holiday).where(*conditions).order_by(Holiday.updated_at.desc(), Holiday.id.desc())
                               .offset((page - 1) * page_size).limit(page_size))).all()
    return rows, total


async def candidates(session, now):
    return list((await session.exec(select(Holiday.id).where(
        Holiday.deleted_at.is_(None), Holiday.is_active.is_(True), Holiday.notify_at <= now,
    ).order_by(Holiday.notify_at))).all())


async def batches(session, holiday_id, user=None):
    statement = select(Batch, NtfNotification.payload["has_home_checkin"].as_boolean()).outerjoin(
        NtfNotification, and_(NtfNotification.id == Batch.notification_id, NtfNotification.org_id == Batch.org_id),
    ).where(Batch.holiday_id == holiday_id)
    if user and not can_manage(user):
        statement = statement.where(Batch.class_id.in_(own_classes(user)))
    return list((await session.exec(statement.order_by(Batch.version_no, Batch.id))).all())


async def checkin_batch(session, notification_id, user):
    statement = select(Batch).join(
        NtfNotification, and_(NtfNotification.id == Batch.notification_id, NtfNotification.org_id == Batch.org_id),
    ).where(
        Batch.notification_id == notification_id, NtfNotification.payload["has_home_checkin"].as_boolean().is_(True),
        Batch.notification_id.in_(visible_notification_ids(user)),
    )
    return (await session.exec(statement)).first()


async def checkin_roster(session, batch):
    return (await session.exec(select(Checkin).where(
        Checkin.batch_id == batch.id, Checkin.org_id == batch.org_id,
    ).order_by(Checkin.student_name_snapshot, Checkin.id))).all()


async def record_checkin_roster(session, batch, audience):
    people = {}
    student_accounts = {}
    guardian_accounts = set()
    for person in audience:
        people[person["student_id"]] = person["student_name_snapshot"]
        if not person["is_guardian"]:
            student_accounts[person["student_id"]] = person["user_id"]
        elif person["user_id"]:
            guardian_accounts.add(person["student_id"])
    rows = [
        Checkin(org_id=batch.org_id, batch_id=batch.id, student_id=student_id,
                student_user_id=student_accounts.get(student_id), student_name_snapshot=name,
                has_guardian_account=student_id in guardian_accounts)
        for student_id, name in people.items()
    ]
    session.add_all(rows)
    await session.flush()
    return rows


def authorized_checkins(user_id, *columns):
    owned_students = collections.student_sources(user_id).where(EduStudent.org_id == Checkin.org_id)
    # 同时匹配当期收件账号和当前监护关系，避免原家长账号继续办理。
    guardian = (
        select(Audience.id).select_from(Audience)
        .join(EduStudent, EduStudent.id == Audience.student_id)
        .join(EduStudentGuardian, and_(EduStudentGuardian.student_party_id == EduStudent.party_id,
                                      EduStudentGuardian.guardian_id == Audience.guardian_id))
        .join(EduGuardian, EduGuardian.id == Audience.guardian_id)
        .join(MdPerson, MdPerson.party_id == EduGuardian.party_id)
        .where(Audience.batch_id == Checkin.batch_id, Audience.org_id == Checkin.org_id,
               Audience.student_id == Checkin.student_id, Audience.is_guardian.is_(True),
               Audience.user_id == user_id, MdPerson.user_id == user_id,
               EduStudent.org_id == Checkin.org_id, EduStudentGuardian.org_id == Checkin.org_id,
               _open(EduStudentGuardian, local_now().date()),
               EduStudent.deleted_at.is_(None), EduStudent.is_active.is_(True),
               EduGuardian.deleted_at.is_(None), MdPerson.deleted_at.is_(None))
        .exists()
    )
    return select(*columns).select_from(Checkin).where(or_(
        and_(Checkin.student_user_id == user_id, Checkin.student_id.in_(owned_students)), guardian,
    ))


async def authorized_checkin(session, user_id, source_id, org_id):
    statement = authorized_checkins(user_id, Checkin, NtfNotification.title).join(Batch, and_(
        Batch.id == Checkin.batch_id, Batch.org_id == Checkin.org_id,
    )).outerjoin(
        NtfNotification, and_(NtfNotification.id == Batch.notification_id, NtfNotification.org_id == Batch.org_id),
    ).where(
        Checkin.id == source_id, Checkin.org_id == org_id,
    )
    return (await session.exec(statement)).first()


async def head_contacts(session, klass, day):
    # 只向本班家庭公开当前班主任的主要手机号，不读取登录账号凭据。
    rows = (await session.exec(select(MdPerson.full_name, MdPersonContact.contact_value)
        .select_from(EduClassHeadTeacher)
        .join(EduTeacher, EduTeacher.id == EduClassHeadTeacher.teacher_id)
        .join(MdPerson, MdPerson.party_id == EduTeacher.party_id)
        .join(MdPersonContact, MdPersonContact.party_id == MdPerson.party_id)
        .where(EduClassHeadTeacher.class_id == klass.id, EduClassHeadTeacher.org_id == klass.org_id,
               _open(EduClassHeadTeacher, day),
               EduTeacher.deleted_at.is_(None), EduTeacher.is_active.is_(True), MdPerson.deleted_at.is_(None),
               MdPersonContact.deleted_at.is_(None), MdPersonContact.is_primary.is_(True),
               MdPersonContact.contact_type_code == "mobile")
        .order_by(EduClassHeadTeacher.id, MdPersonContact.id))).all()
    return list(dict.fromkeys((name, phone.strip()) for name, phone in rows if phone and phone.strip()))


async def current_audience(session, klass, day):
    students = await target_students(session, klass.org_id, [klass.id], day)
    if not students:
        return []
    parents = (await session.exec(select(EduStudent.id, EduGuardian.id, MdPerson.full_name, MdPerson.user_id).select_from(EduStudent)
        .join(EduStudentGuardian, EduStudentGuardian.student_party_id == EduStudent.party_id)
        .join(EduGuardian, EduGuardian.id == EduStudentGuardian.guardian_id)
        .join(MdPerson, MdPerson.party_id == EduGuardian.party_id)
        .where(EduStudent.id.in_([s[1] for s in students]), EduStudentGuardian.org_id == klass.org_id,
               EduGuardian.deleted_at.is_(None), MdPerson.deleted_at.is_(None), _open(EduStudentGuardian, day)))).all()
    from app.modules.notification_center.service import active_notification_user_ids
    active = set(await active_notification_user_ids(session, [r[3] for r in students if r[3]] + [r[3] for r in parents if r[3]]))
    result = []
    for _, sid, name, uid, _ in students:
        result.append(dict(student_id=sid, guardian_id=None, is_guardian=False,
            user_id=uid if uid in active else None, student_name_snapshot=name, recipient_name_snapshot=name))
        linked = [p for p in parents if p[0] == sid]
        for _, gid, parent_name, parent_uid in linked:
            result.append(dict(student_id=sid, guardian_id=gid, is_guardian=True,
                user_id=parent_uid if parent_uid in active else None,
                student_name_snapshot=name, recipient_name_snapshot=parent_name))
        if not linked:
            result.append(dict(student_id=sid, guardian_id=None, is_guardian=True, user_id=None,
                student_name_snapshot=name, recipient_name_snapshot="未绑定家长"))
    return result


async def record_audience(session, batch, audience, actor=None):
    existing = list((await session.exec(select(Audience).where(Audience.batch_id == batch.id))).all())
    for item in audience:
        row = next((a for a in existing if (a.student_id, a.guardian_id, a.is_guardian) ==
                    (item["student_id"], item["guardian_id"], item["is_guardian"]) and
                    (a.user_id == item["user_id"] or a.user_id is None or item["user_id"] is None)), None)
        if row is None:
            row = Audience(org_id=batch.org_id, batch_id=batch.id, created_by=actor, **item)
            existing.append(row)
            session.add(row)
        elif row.user_id is None and item["user_id"] is not None:
            row.user_id, row.updated_by, row.updated_at = item["user_id"], actor, utc_now()
            session.add(row)
    # 后续新绑定家长补发时，移除“未绑定”的占位行；真实历史接收关系仍保留。
    for row in existing:
        if row.is_guardian and row.guardian_id is None and any(
            a.student_id == row.student_id and a.guardian_id is not None for a in existing
        ):
            await session.delete(row)
    await session.flush()


async def receipt_rows(session, notification_id):
    return (await session.exec(select(Audience, NtfRecipient.read_at, NtfRecipient.id)
        .join(Batch, Batch.id == Audience.batch_id)
        .outerjoin(NtfRecipient, (NtfRecipient.notification_id == Batch.notification_id) &
                   (NtfRecipient.user_id == Audience.user_id))
        .where(Batch.notification_id == notification_id, Audience.org_id == Batch.org_id)
        .order_by(Audience.student_name_snapshot, Audience.is_guardian, Audience.id))).all()


async def batch_for_notification(session, notification_id):
    return (await session.exec(select(Batch).where(Batch.notification_id == notification_id).with_for_update())).first()


async def klass(session, batch):
    return (await session.exec(select(EduClass).where(EduClass.id == batch.class_id,
        EduClass.org_id == batch.org_id, EduClass.deleted_at.is_(None), EduClass.is_active.is_(True)))).first()
