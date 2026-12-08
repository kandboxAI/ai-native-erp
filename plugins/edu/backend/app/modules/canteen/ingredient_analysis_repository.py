"""食材分析队列及有权限的复核查询。"""

from datetime import timedelta

from sqlalchemy.dialects.postgresql import insert
from sqlmodel import and_, func, or_, select

from app.modules.inventory.models import MdItem, MdItemCategory
from app.modules.inventory.public import material_catalog_scope_conditions

from .models import CanIngredientAnalysisJob as Job, CanIngredientProfile as Profile
from .schemas import IngredientAnalysisContext

LEASE = timedelta(minutes=2)
MAX_ATTEMPTS = 4
RECENT_COMPLETION = timedelta(days=1)
OPEN_STATUSES = ("pending", "processing", "review", "failed")


def _eligible_material():
    return (
        MdItem.deleted_at.is_(None),
        MdItem.is_active.is_(True),
        MdItemCategory.deleted_at.is_(None),
        MdItemCategory.category_name == "食堂食材",
    )


def _without_profile(*, include_deleted=True):
    query = select(Profile.id).where(Profile.item_id == MdItem.id)
    if not include_deleted:
        query = query.where(Profile.deleted_at.is_(None))
    return ~query.exists()


async def enqueue_new(session, enabled_from, *, limit=24):
    """在当前租户共享目录中发现已提交的新食材。"""
    items = (await session.exec(
        select(MdItem.id).join(MdItemCategory, MdItemCategory.id == MdItem.category_id)
        .where(
            *_eligible_material(), MdItem.created_at >= enabled_from, _without_profile(),
            ~select(Job.id).where(Job.item_id == MdItem.id).exists(),
        ).order_by(MdItem.created_at, MdItem.id).limit(limit)
    )).all()
    if items:
        statement = insert(Job).values([Job(item_id=item_id).model_dump() for item_id in items])
        await session.exec(statement.on_conflict_do_nothing(index_elements=[Job.item_id]))


async def claim(session, now):
    job = (await session.exec(
        select(Job).where(Job.status_code.in_(("pending", "processing")), Job.next_attempt_at <= now)
        .order_by(Job.next_attempt_at, Job.id).limit(1).with_for_update(skip_locked=True)
    )).first()
    if job is None:
        return None
    if job.attempt_count >= MAX_ATTEMPTS:
        job.status_code = "failed"
        job.result_json = {"message": "后台分析多次未完成，请手工维护档案",
                           "analysis_context": job.result_json.get("analysis_context", {})}
    else:
        job.status_code = "processing"
        job.attempt_count += 1
        job.next_attempt_at = now + LEASE
        job.result_json = {**job.result_json, "analysis_stage": "searching"}
    job.updated_at = now
    job.updated_by = None
    if job.status_code != "processing":
        return None
    context = IngredientAnalysisContext.model_validate(job.result_json.get("analysis_context", {}))
    return job.id, job.item_id, job.attempt_count, job.next_attempt_at, context


async def job_for_result(session, job_id, attempt_count, lease_until):
    return (await session.exec(
        select(Job).where(Job.id == job_id, Job.attempt_count == attempt_count, Job.status_code == "processing",
                          Job.next_attempt_at == lease_until)
        .with_for_update()
    )).first()


def _profile_condition(profile_id, *, requested=False):
    if profile_id is None:
        # 自动建档保留删除记录的约束，人工重新建档只校验仍有效的档案。
        return _without_profile(include_deleted=not requested)
    return select(Profile.id).where(Profile.id == profile_id, Profile.item_id == MdItem.id,
                                    Profile.deleted_at.is_(None)).exists()


async def material_for_analysis(session, item_id, enabled_from, *, lock=False, context=None):
    profile_id = context.profile_id if context else None
    query = (
        select(MdItem).join(MdItemCategory, MdItemCategory.id == MdItem.category_id)
        .where(MdItem.id == item_id, *_eligible_material(),
               _profile_condition(profile_id, requested=bool(context and context.requested)))
    )
    if not context or not context.requested:
        query = query.where(MdItem.created_at >= enabled_from)
    if lock:
        query = query.with_for_update(of=MdItem)
    return (await session.exec(query)).first()


async def analysis_target(session, user, item_id, profile_id, permission, *, lock=False):
    query = select(MdItem).join(MdItemCategory, MdItemCategory.id == MdItem.category_id).where(
        MdItem.id == item_id, *_eligible_material(), _profile_condition(profile_id, requested=True),
        *material_catalog_scope_conditions(user, permission),
    )
    if lock:
        query = query.with_for_update(of=MdItem).execution_options(populate_existing=True)
    return (await session.exec(query)).first()


async def profile_for_analysis(session, item_id, profile_id=None):
    query = select(Profile).where(Profile.item_id == item_id, Profile.deleted_at.is_(None))
    if profile_id is not None:
        query = query.where(Profile.id == profile_id)
    return (await session.exec(query)).first()


async def job_for_item(session, item_id, *, create=False, lock=False):
    if create:
        statement = insert(Job).values(**Job(item_id=item_id).model_dump())
        await session.exec(statement.on_conflict_do_nothing(index_elements=[Job.item_id]))
    query = select(Job).where(Job.item_id == item_id)
    if lock:
        query = query.with_for_update()
    return (await session.exec(query)).first()


async def insert_profile_if_missing(session, values):
    statement = insert(Profile).values(**Profile(**values).model_dump())
    return (await session.exec(statement.on_conflict_do_nothing(
        index_elements=[Profile.item_id], index_where=Profile.deleted_at.is_(None),
    ).returning(Profile.id))).first() is not None


def _scoped_materials(user):
    return (
        select(Job, MdItem).select_from(MdItem)
        .join(MdItemCategory, MdItemCategory.id == MdItem.category_id)
        .where(*_eligible_material(),
               *material_catalog_scope_conditions(user, "canteen_ingredient:create"))
    )


def _open_job_for_missing_profile():
    context = Job.result_json["analysis_context"]
    # 删除档案后，仅保留为重新建档提交的新分析。
    deleted_since_analysis = select(Profile.id).where(
        Profile.item_id == MdItem.id, Profile.deleted_at >= Job.updated_at,
    ).exists()
    return and_(
        Job.status_code.in_(OPEN_STATUSES),
        context["profile_id"].as_string().is_(None),
        _without_profile(include_deleted=False),
        or_(_without_profile(), and_(context["requested"].as_boolean().is_(True), ~deleted_since_analysis)),
    )


def _recent_completion(now):
    return and_(
        Job.status_code == "done", Job.updated_at >= now - RECENT_COMPLETION,
        ~_without_profile(include_deleted=False),
    )


async def job_for_retry(session, user, job_id):
    query = (
        _scoped_materials(user).join(Job, Job.item_id == MdItem.id)
        .where(Job.id == job_id, _open_job_for_missing_profile()).with_for_update(of=Job)
    )
    row = (await session.exec(query)).first()
    return row[0] if row else None


async def list_jobs(session, user, *, page, page_size, now):
    query = _scoped_materials(user).outerjoin(Job, and_(
        Job.item_id == MdItem.id, or_(_open_job_for_missing_profile(), _recent_completion(now)),
    )).where(or_(_without_profile(include_deleted=False), Job.id.is_not(None)))
    total = (await session.exec(select(func.count()).select_from(query.subquery()))).one()
    rows = (await session.exec(
        query.order_by(func.coalesce(Job.created_at, MdItem.created_at).desc(), MdItem.id.desc())
        .offset((page - 1) * page_size).limit(page_size)
    )).all()
    return rows, total


async def jobs_by_ids(session, user, job_ids, *, now):
    query = _scoped_materials(user).join(Job, Job.item_id == MdItem.id).where(
        Job.id.in_(job_ids), or_(_open_job_for_missing_profile(), _recent_completion(now)),
    )
    return (await session.exec(query)).all()
