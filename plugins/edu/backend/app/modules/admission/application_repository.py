"""招生登记与计划仓储。

跨模块读取契约：仅查询已授权组织的学校、学年、专业、学期，以及已授权
申请关联的人员姓名/性别/联系方式。身份证写入复用主数据公开能力；缴费仅
调用招生自主收费登记契约，返回脱敏证件与结清结果，不读取财务。
名额聚合覆盖计划内全部有效申请，不受申请列表的本人范围裁剪，否则会超招；
只返回计数，不返回其他申请人的信息。所有占额写入先锁计划，按 UUID 排序锁定。
"""
from uuid import UUID
from sqlalchemy import and_, case, func, or_
from sqlmodel import select

from app.auth.scope_filters import scoped_conditions, org_column_scope_condition, resolve_write_org_id, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.ids import uuid7
from decimal import Decimal

from app.framework.datetime_local import local_now, to_local_datetime
from app.modules.organization.models import SysOrg
from app.modules.education.models import EduAcademicYear, EduMajor, EduStudent, EduTerm
from app.modules.education.organization_rules import is_school_or_campus, organization_tree
from app.modules.masterdata.models import MdPerson, MdParty
from app.modules.masterdata.repository import repository as people
from app.modules.masterdata.service import create_person, update_person_contact
from app.modules.dictionary.models import SysDict
from app.modules.dictionary_item.models import SysDictItem
from .models import AdmApplication, AdmCampaign, AdmCampaignQuota, AdmTeacher, AdmOffer
from .activity_repository import check_version
from .catalog import MANAGE_TEACHERS
from .repository import manages_teacher_accounts, own_teacher_condition
from .ledger_payment_service import payment_statuses

OCCUPIED = ("interested", "submitted", "reviewing", "approved")


async def authorized(session, model, ident, user, permission, *, lock=False):
    query = select(model).where(model.id == ident, *scoped_conditions(model, user, permission))
    if lock:
        query = query.with_for_update()
    row = (await session.exec(query)).first()
    if row is None:
        raise AppException("记录不存在或无权访问", 404)
    return row


async def write_org(session, org_id, user, permission):
    if resolve_effective_data_scope(user, permission) == "related":
        raise AppException("招生申请及计划尚未配置关联关系范围，请配置本组织或本人范围", 403)
    ident = resolve_write_org_id(user, org_id, permission)
    org = await session.get(SysOrg, ident)
    if not org or org.deleted_at or not org.is_active or not is_school_or_campus(org):
        raise AppException("请选择学校或校区")
    return ident


async def reference(session, model, ident, org_id, label):
    row = await session.get(model, ident)
    if not row or row.org_id != org_id or getattr(row, "deleted_at", None) or not getattr(row, "is_active", True):
        raise AppException(f"{label}不存在、已停用或不属于所选学校/校区")
    return row


async def validate_codes(session, body):
    for field, code in (("md_gender", body.gender_code), ("edu_adm_residence_type", body.residence_type_code), ("edu_adm_category", body.category_code)):
        if code is None:
            continue
        found = (await session.exec(select(SysDictItem.id).join(SysDict, SysDict.id == SysDictItem.dict_id).where(
            SysDict.dict_code == field, SysDict.deleted_at.is_(None), SysDict.is_active.is_(True),
            SysDictItem.item_code == code, SysDictItem.is_active.is_(True), SysDictItem.deleted_at.is_(None)))).first()
        if found is None:
            raise AppException(f"字典 {field} 的选项无效或已停用")


async def used_counts(session, campaign_ids, *, exclude_id=None):
    if not campaign_ids:
        return {}
    query = select(AdmApplication.campaign_id, AdmApplication.major_id, func.count()).where(
        AdmApplication.campaign_id.in_(campaign_ids), AdmApplication.status_code.in_(OCCUPIED))
    if exclude_id:
        query = query.where(AdmApplication.id != exclude_id)
    rows = (await session.exec(query.group_by(AdmApplication.campaign_id, AdmApplication.major_id))).all()
    return {(campaign_id, major_id): count for campaign_id, major_id, count in rows}


async def campaign_items(session, rows):
    ids = [r.id for r in rows]
    used = await used_counts(session, ids)
    quotas = (await session.exec(select(AdmCampaignQuota).where(AdmCampaignQuota.campaign_id.in_(ids)))).all() if ids else []
    grouped = {ident: [] for ident in ids}
    for q in quotas:
        count = used.get((q.campaign_id, q.major_id), 0)
        grouped[q.campaign_id].append({"major_id": str(q.major_id), "quota": q.quota, "used_count": count, "remaining_count": max(0, q.quota-count)})
    return [{**r.model_dump(mode="json", exclude={"flex_form", "deleted_at", "deleted_by"}), "quotas": grouped[r.id],
             "total_quota": sum(q["quota"] for q in grouped[r.id]), "used_count": sum(q["used_count"] for q in grouped[r.id]),
             "remaining_count": sum(q["remaining_count"] for q in grouped[r.id])} for r in rows]


async def list_campaigns(session, params, user):
    conditions = scoped_conditions(AdmCampaign, user, "admission_campaign:list")
    for key in ("org_id", "academic_year_id", "status_code"):
        value = getattr(params, key)
        if value is not None:
            conditions.append(getattr(AdmCampaign, key) == value)
    if params.keyword:
        conditions.append(AdmCampaign.campaign_name.ilike(f"%{params.keyword}%"))
    total = (await session.exec(select(func.count()).select_from(AdmCampaign).where(*conditions))).one()
    rows = (await session.exec(select(AdmCampaign).where(*conditions).order_by(AdmCampaign.updated_at.desc(), AdmCampaign.id.desc())
        .offset((params.page-1)*params.page_size).limit(params.page_size))).all()
    return {"items": await campaign_items(session, rows), "total": total, "page": params.page, "page_size": params.page_size}


async def campaign_detail(session, ident, user):
    row = await authorized(session, AdmCampaign, ident, user, "admission_campaign:detail")
    return (await campaign_items(session, [row]))[0]


async def save_campaign(session, ident, body, user):
    permission = "admission_campaign:update" if ident else "admission_campaign:create"
    row = await authorized(session, AdmCampaign, ident, user, permission, lock=True) if ident else None
    org_id = await write_org(session, body.org_id or (row.org_id if row else None), user, permission)
    if row:
        if body.expected_updated_at is None:
            raise AppException("请刷新招生简章后再修改", 409)
        check_version(row, body.expected_updated_at)
        if row.org_id != org_id or row.academic_year_id != body.academic_year_id:
            raise AppException("已建计划的所属组织与学年不能修改，请另建对应年度计划", 409)
    await reference(session, EduAcademicYear, body.academic_year_id, org_id, "学年")
    for quota in body.quotas:
        await reference(session, EduMajor, quota.major_id, org_id, "专业")
    if not row:
        row = AdmCampaign(org_id=org_id, academic_year_id=body.academic_year_id, created_by=user.user_id)
    counts = await used_counts(session, [row.id])
    proposed = {q.major_id: q.quota for q in body.quotas}
    for (_, major_id), used in counts.items():
        if proposed.get(major_id, -1) < used:
            raise AppException("专业名额不能低于已占用人数，也不能删除已有有效申请的专业", 409)
    for key in ("campaign_name", "start_date", "end_date", "introduction", "status_code"):
        setattr(row, key, getattr(body, key))
    row.updated_by, row.updated_at = user.user_id, utc_now()
    session.add(row)
    await session.flush()
    old = (await session.exec(select(AdmCampaignQuota).where(AdmCampaignQuota.campaign_id == row.id))).all()
    existing = {q.major_id: q for q in old}
    for major_id, quota in existing.items():
        if major_id not in proposed:
            await session.delete(quota)
    for major_id, amount in proposed.items():
        quota = existing.get(major_id) or AdmCampaignQuota(campaign_id=row.id, org_id=org_id, major_id=major_id, created_by=user.user_id)
        quota.quota, quota.updated_by, quota.updated_at = amount, user.user_id, utc_now()
        session.add(quota)
    await session.flush()
    return (await campaign_items(session, [row]))[0]


async def delete_campaign(session, ident, version, user):
    row = await authorized(session, AdmCampaign, ident, user, "admission_campaign:delete", lock=True)
    check_version(row, version)
    count = (await session.exec(select(func.count()).select_from(AdmApplication).where(AdmApplication.campaign_id == row.id))).one()
    if count:
        raise AppException("已有申请的招生简章不能删除，请关闭招生计划", 409)
    row.deleted_at, row.deleted_by = utc_now(), user.user_id
    row.updated_at, row.updated_by = utc_now(), user.user_id
    session.add(row)
    return {"deleted": True}


def enrollment_progress(ready_ids=(), started_ids=()):
    """缴清优先于有意向。已有本学年核算但未缴清的，显示待缴费，不再停在有意向。"""
    enrolled = select(AdmOffer.id).where(
        AdmOffer.application_id == AdmApplication.id,
        AdmOffer.org_id == AdmApplication.org_id,
        AdmOffer.student_id.is_not(None),
    ).exists()
    return case(
        (AdmApplication.status_code == "cancelled", "cancelled"),
        (enrolled, "enrolled"),
        (AdmApplication.id.in_(ready_ids), "awaiting_enrollment"),
        (and_(AdmApplication.status_code == "interested", ~AdmApplication.id.in_(started_ids)), "interested"),
        else_="awaiting_payment",
    )


def progress_ids(payments):
    ready = [ident for ident, result in payments.items() if result["confirmed"]]
    started = [ident for ident, result in payments.items() if result["registered"]]
    return ready, started


async def application_items(session, rows, payments=None):
    if not rows:
        return []
    ids = [r.party_id for r in rows]
    payments = await payment_statuses(session, rows) if payments is None else payments
    ready_ids, started_ids = progress_ids(payments)
    progress = dict((await session.exec(
        select(AdmApplication.id, enrollment_progress(ready_ids, started_ids)).where(AdmApplication.id.in_([row.id for row in rows]))
    )).all())
    persons = {r.party_id: r for r in (await session.exec(select(MdPerson).where(MdPerson.party_id.in_(ids), MdPerson.deleted_at.is_(None)))).all()}
    mobile, email = await people.map_primary_contacts(session, ids, "mobile"), await people.map_primary_contacts(session, ids, "email")
    result = []
    for row in rows:
        person = persons.get(row.party_id)
        result.append({**row.model_dump(mode="json", exclude={"flex_form"}), "full_name": person.full_name if person else "人员档案不可用",
            "is_payment_confirmed": payments[row.id]["confirmed"], "fee_registered": payments[row.id]["registered"], "paid_on": None,
            "identity_no_masked": payments[row.id]["identity_no_masked"], "payment_problem": payments[row.id]["problem"],
            "enrollment_progress_code": progress[row.id],
            "can_edit_progress": row.status_code in {"interested", "submitted"} and progress[row.id] in {"interested", "awaiting_payment"},
            "gender_code": person.gender_code if person else None, "mobile": mobile.get(row.party_id), "email": email.get(row.party_id)})
    return result


async def list_applications(session, params, user):
    conditions = scoped_conditions(AdmApplication, user, "admission_application:list")
    for key in ("org_id", "major_id", "teacher_id", "campaign_id", "status_code"):
        value = getattr(params, key)
        if value is not None:
            conditions.append(getattr(AdmApplication, key) == value)
    if params.enrollment_candidates_only:
        enrollment_permission = "admission_enrollment:create"
        if enrollment_permission not in user.permissions:
            raise AppException("没有办理批量入学的权限", 403)
        conditions.extend(scoped_conditions(AdmApplication, user, enrollment_permission))
        existing_student = select(EduStudent.id).where(
            EduStudent.party_id == AdmApplication.party_id,
            EduStudent.org_id == AdmApplication.org_id,
            EduStudent.deleted_at.is_(None),
        ).exists()
        conditions.append(~existing_student)
    if params.keyword or params.full_name:
        key = f"%{params.full_name or params.keyword}%"
        name = select(MdPerson.party_id).where(MdPerson.party_id == AdmApplication.party_id, MdPerson.deleted_at.is_(None), MdPerson.full_name.ilike(key)).exists()
        conditions.append(name if params.full_name else or_(name, AdmApplication.application_no.ilike(key)))
    # 先收窄到当前申请授权范围，再核验；状态筛选在分页前执行，不能只筛当前页。
    scoped_apps = (await session.exec(select(AdmApplication).where(*conditions))).all()
    payments = await payment_statuses(session, scoped_apps)
    ready_ids, started_ids = progress_ids(payments)
    if params.enrollment_progress_code:
        conditions.append(enrollment_progress(ready_ids, started_ids) == params.enrollment_progress_code)
    if params.enrollment_candidates_only:
        conditions.append(enrollment_progress(ready_ids, started_ids) == "awaiting_enrollment")
    total = (await session.exec(select(func.count()).select_from(AdmApplication).where(*conditions))).one()
    rows = (await session.exec(select(AdmApplication).where(*conditions).order_by(AdmApplication.updated_at.desc(), AdmApplication.id.desc())
        .offset((params.page-1)*params.page_size).limit(params.page_size))).all()
    return {"items": await application_items(session, rows, payments), "total": total, "page": params.page, "page_size": params.page_size}


async def application_detail(session, ident, user):
    return (await application_items(session, [await authorized(session, AdmApplication, ident, user, "admission_application:detail")]))[0]


async def lock_plans(session, ids):
    # 申请权限授权选择同组织计划，不要求申请录入员同时有计划维护权限。
    return {r.id: r for r in (await session.exec(select(AdmCampaign).where(AdmCampaign.id.in_(ids)).order_by(AdmCampaign.id).with_for_update())).all()}


def application_teacher_conditions(user, permission):
    conditions = [org_column_scope_condition(AdmTeacher.org_id, user, permission)]
    if manages_teacher_accounts(user) and resolve_effective_data_scope(user, permission) in {"organization", "all"}:
        scope = org_column_scope_condition(AdmTeacher.org_id, user, MANAGE_TEACHERS)
        if scope is not None:
            conditions.append(scope)
    else:
        conditions.append(own_teacher_condition(user))
    return [AdmTeacher.deleted_at.is_(None), AdmTeacher.is_active.is_(True),
            *(condition for condition in conditions if condition is not None)]


async def save_application(session, ident, body, user):
    permission = "admission_application:update" if ident else "admission_application:create"
    row = await authorized(session, AdmApplication, ident, user, permission, lock=True) if ident else None
    if row:
        if body.expected_updated_at is None:
            raise AppException("请刷新申请后再修改", 409)
        check_version(row, body.expected_updated_at)
        if row.status_code not in {"interested", "submitted"}:
            raise AppException("仅已报名且尚未进入后续流程的申请可编辑", 409)
        payments = await payment_statuses(session, [row], lock=True)
        ready_ids, started_ids = progress_ids(payments)
        progress = (await session.exec(select(enrollment_progress(ready_ids, started_ids)).where(AdmApplication.id == row.id))).one()
        if progress == "enrolled":
            raise AppException("已入学的申请不能编辑", 409)
        if body.enrollment_progress_code is not None and progress not in {"interested", "awaiting_payment"}:
            raise AppException("待入学的申请不能修改入学进度", 409)
    elif body.enrollment_progress_code not in {None, "interested"}:
        raise AppException("新增申请初始为有意向，请保存后在编辑中调整进度", 422)
    target = body.enrollment_progress_code or ("interested" if not row or row.status_code == "interested" else "awaiting_payment")
    if target == "awaiting_payment" and body.identity_no is None:
        from app.modules.masterdata.identity import active_id_cards, normalize_id_card
        cards = await active_id_cards(session, [row.party_id]) if row else []
        if len(cards) != 1 or not normalize_id_card(cards[0][1]):
            raise AppException("请填写身份证号", 422)
    org_id = await write_org(session, body.org_id or (row.org_id if row else None), user, permission)
    if row and org_id != row.org_id:
        raise AppException("申请所属组织不能修改", 409)
    plans = await lock_plans(session, {body.campaign_id, *([row.campaign_id] if row else [])})
    plan = plans.get(body.campaign_id)
    if not plan or plan.org_id != org_id or plan.deleted_at:
        raise AppException("招生计划不存在或不属于所选学校/校区")
    changed_slot = not row or (row.campaign_id, row.major_id) != (body.campaign_id, body.major_id)
    if changed_slot and (plan.status_code != "active" or not plan.start_date <= local_now().date() <= plan.end_date):
        raise AppException("该招生计划尚未开放、已关闭或不在报名日期内", 409)
    await reference(session, EduMajor, body.major_id, org_id, "专业")
    quota = (await session.exec(select(AdmCampaignQuota).where(AdmCampaignQuota.campaign_id == plan.id, AdmCampaignQuota.major_id == body.major_id))).first()
    if not quota:
        raise AppException("招生简章未设置该专业的招生名额")
    used = await used_counts(session, [plan.id], exclude_id=row.id if row else None)
    if used.get((plan.id, body.major_id), 0) >= quota.quota:
        raise AppException("该专业招生名额已满，无法录入申请", 409)
    teacher = (await session.exec(select(AdmTeacher.id).where(
        AdmTeacher.id == body.teacher_id, AdmTeacher.org_id == org_id,
        *application_teacher_conditions(user, permission),
    ))).first()
    if teacher is None:
        raise AppException("只能选择有权办理的在用招生老师", 403)
    term = await reference(session, EduTerm, body.term_id, org_id, "学期")
    if term.academic_year_id != plan.academic_year_id:
        raise AppException("意向学期必须属于招生计划的学年")
    await validate_codes(session, body)
    changes = body.model_dump(exclude={"expected_updated_at", "org_id", "selected_fee_item_ids", "identity_no", "enrollment_progress_code"})
    if row and "recruitment_source" not in body.model_fields_set:
        changes.pop("recruitment_source", None)
    if row and not {"guardian_name", "guardian_mobile"}.intersection(body.model_fields_set):
        changes.pop("guardian_name", None)
        changes.pop("guardian_mobile", None)
    if row:
        await update_person_contact(session, party_id=row.party_id, changes=changes, actor_id=user.user_id)
    else:
        person = await create_person(session, full_name=body.full_name, mobile=body.mobile, email=body.email,
            gender_code=body.gender_code, actor_id=user.user_id)
        row = AdmApplication(org_id=org_id, party_id=person.party_id, application_no="SQ"+uuid7().hex,
            status_code="interested", created_by=user.user_id)
    row.status_code = "interested" if target == "interested" else "submitted"
    for key, value in changes.items():
        if key not in {"full_name", "gender_code", "mobile", "email"}:
            setattr(row, key, value)
    row.updated_by, row.updated_at = user.user_id, utc_now()
    session.add(row)
    await session.flush()
    if body.identity_no is not None:
        from app.modules.masterdata.identity import save_id_card
        await save_id_card(session, row.party_id, body.identity_no, user.user_id)
    if row.status_code == "interested":
        registered = (await payment_statuses(session, [row]))[row.id]["registered"]
        if registered:
            row.status_code = "submitted"
            row.updated_by, row.updated_at = user.user_id, utc_now()
            session.add(row)
            await session.flush()
    return (await application_items(session, [row]))[0]


async def release_registered_interest(session, *, org_id, party_id, academic_year_id, actor_id):
    """本学年已保存招生核算后，有意向改为已提交。缴清与否由进度计算决定。"""
    rows = (await session.exec(select(AdmApplication).where(
        AdmApplication.org_id == org_id, AdmApplication.party_id == party_id,
        AdmApplication.status_code == "interested",
    ))).all()
    if not rows:
        return
    from .ledger_repository import application_years
    years = {ident: year for ident, _, _, year in await application_years(session, rows)}
    now = utc_now()
    changed = False
    for row in rows:
        if years.get(row.id) == academic_year_id:
            row.status_code = "submitted"
            row.updated_by, row.updated_at = actor_id, now
            session.add(row)
            changed = True
    if changed:
        await session.flush()


async def fee_package(session, params, user):
    """历史缴费包查询的兼容响应；当前不读取财务收费方案，收费改在招生核算登记。"""
    permission = "admission_application:create"
    org_id = await write_org(session, params.org_id, user, permission)
    await reference(session, EduMajor, params.major_id, org_id, "专业")
    valid_on = to_local_datetime(params.applied_at).date() if params.applied_at else local_now().date()
    return {"items": [], "total_amount": "0.00", "valid_on": valid_on.isoformat(),
            "message": "学费标准、收款和减免由招生核算独立登记，不再匹配财务收费包"}


async def cancel_application(session, ident, version, user):
    row = await authorized(session, AdmApplication, ident, user, "admission_application:delete", lock=True)
    check_version(row, version)
    await lock_plans(session, [row.campaign_id])
    if row.status_code not in {"interested", "submitted"} or (await session.exec(select(AdmOffer.id).where(AdmOffer.application_id == row.id))).first():
        raise AppException("仅未进入后续流程的已报名申请可取消", 409)
    row.status_code, row.updated_at, row.updated_by = "cancelled", utc_now(), user.user_id
    session.add(row)
    return {"cancelled": True}


async def options(session, user, permission):
    if resolve_effective_data_scope(user, permission) == "related":
        raise AppException("招生申请及计划尚未配置关联关系范围", 403)
    result = {}
    for key, model, label in (("organization", SysOrg, "org_name"), ("academicYear", EduAcademicYear, "academic_year_no"),
                             ("major", EduMajor, "major_name"), ("term", EduTerm, "term_name")):
        query = select(model).where(model.deleted_at.is_(None))
        if hasattr(model, "is_active"):
            query = query.where(model.is_active.is_(True))
        if model is SysOrg:
            query = query.where(SysOrg.org_type_code.in_(["school", "campus"]))
        scope = org_column_scope_condition(model.id if model is SysOrg else model.org_id, user, permission)
        if scope is not None:
            query = query.where(scope)
        rows = (await session.exec(query.order_by(getattr(model, label)))).all()
        if model is SysOrg:
            result[key] = await organization_tree(session, list(rows))
            continue
        result[key] = [{"label": getattr(r, label), "value": str(r.id), "org_id": str(r.org_id),
                        **({"academic_year_id": str(r.academic_year_id)} if model is EduTerm else {})}
                       for r in rows]
    query = select(AdmCampaign).where(AdmCampaign.deleted_at.is_(None))
    scope = org_column_scope_condition(AdmCampaign.org_id, user, permission)
    if scope is not None:
        query = query.where(scope)
    plans = (await session.exec(query.order_by(AdmCampaign.start_date.desc()))).all()
    result["campaign"] = [{"label": r["campaign_name"], "value": r["id"], **r} for r in await campaign_items(session, plans)]
    query = select(AdmTeacher, MdPerson.full_name).join(MdPerson, MdPerson.party_id == AdmTeacher.party_id).join(MdParty, MdParty.id == MdPerson.party_id).where(
        AdmTeacher.deleted_at.is_(None), AdmTeacher.is_active.is_(True), MdPerson.deleted_at.is_(None), MdParty.deleted_at.is_(None))
    if permission.startswith("admission_application:"):
        query = query.where(*application_teacher_conditions(user, permission))
    else:
        scope = org_column_scope_condition(AdmTeacher.org_id, user, permission)
        if scope is not None:
            query = query.where(scope)
    result["admissionsTeacher"] = [{"label": name, "value": str(t.id), "org_id": str(t.org_id)} for t, name in (await session.exec(query)).all()]
    for code in ("md_gender", "edu_adm_residence_type", "edu_adm_category", "adm_application_status"):
        rows = (await session.exec(select(SysDictItem).join(SysDict, SysDict.id == SysDictItem.dict_id).where(
            SysDict.dict_code == code, SysDict.is_active.is_(True), SysDict.deleted_at.is_(None),
            SysDictItem.is_active.is_(True), SysDictItem.deleted_at.is_(None)).order_by(SysDictItem.sort_no))).all()
        result[code] = [{"label": r.item_name, "value": r.item_code} for r in rows]
    return result
