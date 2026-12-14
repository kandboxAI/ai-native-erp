"""生成任务的读写；外部模型调用不持有数据库行锁。"""
from datetime import timedelta
from sqlalchemy.dialects.postgresql import insert
from sqlmodel import or_, select
from app.framework.db.models import utc_now
from .models import EduStudent, EduStuLeagueApplication
from .league_generation_models import EduStuLeagueDraftGeneration as Job


async def student(session, student_id, *, lock=False):
    query = select(EduStudent).where(EduStudent.id == student_id, EduStudent.deleted_at.is_(None))
    return (await session.exec(query.with_for_update() if lock else query)).one_or_none()


async def application(session, student_id, *, lock=False):
    query = select(EduStuLeagueApplication).where(EduStuLeagueApplication.student_id == student_id)
    return (await session.exec(query.with_for_update() if lock else query)).one_or_none()


async def get(session, student_id, kind, *, lock=False):
    query = select(Job).where(Job.student_id == student_id, Job.draft_kind_code == kind)
    return (await session.exec(query.with_for_update() if lock else query)).one_or_none()


async def states(session, student_ids):
    if not student_ids:
        return {}
    rows = (await session.exec(select(Job).where(Job.student_id.in_(student_ids)))).all()
    return {(row.student_id, row.draft_kind_code): row for row in rows}


async def save(session, row):
    session.add(row)
    await session.flush()


async def enqueue_approval(session, application, actor_id):
    # 审批事务已有申请行锁；不等待学生或既有任务行锁，避免与教师编辑/任务回写形成锁环。
    await session.exec(insert(Job).values(org_id=application.org_id, student_id=application.student_id,
        draft_kind_code='volunteer', status_code='queued', source_key='approval',
        requested_by=actor_id, created_by=actor_id, updated_by=actor_id).on_conflict_do_nothing(
            index_elements=['student_id', 'draft_kind_code']))


async def next_candidate(session, now):
    return (await session.exec(select(Job.student_id, Job.draft_kind_code).where(
        Job.completed_at.is_(None), or_(Job.status_code == 'queued',
            (Job.status_code == 'generating') & (Job.started_at < now - timedelta(minutes=15))))
        .order_by(Job.created_at, Job.id).limit(1))).first()


def claimable(job, now):
    return job.completed_at is None and (job.status_code == 'queued' or (
        job.status_code == 'generating' and job.started_at is not None and job.started_at < now - timedelta(minutes=15)))


def update(job, status, message=None):
    job.status_code, job.error_message, job.updated_at = status, message, utc_now()
