"""招生存量数据转换；仅由已审核的环境迁移显式调用，不自行连接或提交事务。"""

import sqlalchemy as sa


def _table(connection, name):
    return sa.Table(name, sa.MetaData(), autoload_with=connection, resolve_fks=False)


def prepare_application_cohorts_v1(connection, *, proposed_year: int) -> dict:
    """核对招生计划年；年份为本环境审核口径，不从当前年份推断。"""
    if not 2000 <= proposed_year <= 2200:
        raise ValueError("入学年份超出允许范围")
    application = _table(connection, "edu_adm_application")
    settlement = _table(connection, "edu_adm_settlement_line")
    if connection.scalar(sa.select(sa.func.count()).select_from(application).where(
        application.c.is_payment_confirmed.is_(True)
    )) or connection.scalar(sa.select(sa.func.count()).select_from(settlement)):
        raise ValueError("发现已登记缴清申请或历史核算明细；须先审核缴费及核算映射，未自动转换")

    campaign = _table(connection, "edu_adm_campaign")
    year = _table(connection, "edu_academic_year")
    term = _table(connection, "edu_term")
    intended_year = year.alias("intended_year")
    statement = sa.select(
        application.c.id, application.c.org_id, application.c.batch_name, application.c.term_id,
        campaign.c.org_id.label("campaign_org_id"), campaign.c.deleted_at.label("campaign_deleted_at"),
        year.c.start_date.label("campaign_year_start"), year.c.deleted_at.label("year_deleted_at"),
        year.c.org_id.label("year_org_id"),
        term.c.org_id.label("term_org_id"), term.c.deleted_at.label("term_deleted_at"),
        intended_year.c.start_date.label("intended_year_start"),
        intended_year.c.deleted_at.label("intended_year_deleted_at"),
        intended_year.c.org_id.label("intended_year_org_id"),
    ).select_from(application.outerjoin(campaign, campaign.c.id == application.c.campaign_id)
        .outerjoin(year, year.c.id == campaign.c.academic_year_id)
        .outerjoin(term, term.c.id == application.c.term_id)
        .outerjoin(intended_year, intended_year.c.id == term.c.academic_year_id))
    plan = {}
    for row in connection.execute(statement).mappings():
        start = row["campaign_year_start"]
        if (start is None or start.year != proposed_year or row["campaign_org_id"] != row["org_id"]
                or row["year_org_id"] != row["org_id"]
                or row["campaign_deleted_at"] is not None or row["year_deleted_at"] is not None):
            raise ValueError("报名的招生计划缺失、跨组织、已删除或年份与审核口径不一致；未自动填届别")
        if row["term_id"] is not None:
            term_start = row["intended_year_start"]
            if (term_start is None or term_start.year != proposed_year or row["term_org_id"] != row["org_id"]
                    or row["term_deleted_at"] is not None or row["intended_year_deleted_at"] is not None):
                raise ValueError("报名的意向学期与计划届别不一致；须人工核对")
            if row["intended_year_org_id"] != row["org_id"]:
                raise ValueError("报名的意向学年跨组织，须人工核对")
        if str(row["batch_name"] or "").strip():
            raise ValueError("旧报名存在批次文字；须先安排保留或转换，未删除旧批次信息")
        plan[row["id"]] = proposed_year
    return plan


def backfill_application_cohorts_v1(connection, plan: dict) -> None:
    """先由迁移新增可空 cohort，回填完成后再由迁移设为非空。"""
    application = _table(connection, "edu_adm_application")
    if connection.scalar(sa.select(sa.func.count()).select_from(application)) != len(plan):
        raise ValueError("报名记录数在审核后发生变化，已停止转换")
    for ident, cohort in plan.items():
        result = connection.execute(application.update().where(
            application.c.id == ident, application.c.cohort.is_(None)
        ).values(cohort=cohort))
        if result.rowcount != 1:
            raise ValueError("报名届别状态与预检不一致，已停止转换")
    if connection.scalar(sa.select(sa.func.count()).select_from(application).where(application.c.cohort.is_(None))):
        raise ValueError("仍有报名未确定入学年份，不能设置非空约束")
