"""补考重修只通过已鉴权成绩单读取原成绩及追加结果，不更改原成绩。"""
from sqlmodel import select
from sqlalchemy import exists, or_
from .grade_models import EduScore
from .remediation_models import EduExamRemediationAttempt as Attempt


async def candidates(session, sheet, *, offset=0, limit=100):
    # Existing attempts remain visible after original correction or withdrawal.
    prior=exists(select(Attempt.id).where(Attempt.score_id==EduScore.id,Attempt.org_id==sheet.org_id))
    condition=or_(EduScore.is_absent.is_(True),EduScore.score_level_code=='fail',prior) if sheet.status_code=='published' else prior
    statement=select(EduScore).where(EduScore.sheet_id==sheet.id,EduScore.org_id==sheet.org_id,condition)
    from sqlalchemy import func
    total=(await session.exec(select(func.count()).select_from(statement.subquery()))).one()
    rows=(await session.exec(statement.order_by(EduScore.student_id,EduScore.id).offset(offset).limit(limit))).all()
    return list(rows),int(total)


async def attempts(session, score_ids, org_id):
    if not score_ids:return []
    return list((await session.exec(select(Attempt).where(Attempt.score_id.in_(score_ids),Attempt.org_id==org_id)
        .order_by(Attempt.score_id,Attempt.attempt_no.desc()))).all())


async def lock_score(session, sheet, score_id):
    return (await session.exec(select(EduScore).where(EduScore.id==score_id,EduScore.sheet_id==sheet.id,
        EduScore.org_id==sheet.org_id).with_for_update())).one_or_none()


async def append(session, row):
    session.add(row)
    await session.flush()


async def unmatched_count(session, sheet):
    from sqlalchemy import func
    return (await session.exec(select(func.count()).select_from(EduScore).where(EduScore.sheet_id==sheet.id,
        EduScore.org_id==sheet.org_id,EduScore.is_absent.is_(False),EduScore.score_value.is_not(None),
        EduScore.score_level_code.is_(None)))).one()
