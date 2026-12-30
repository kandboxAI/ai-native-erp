"""项目团队按有效员工账号关系投影知识权限。项目范围由调用服务先行校验。"""
from sqlalchemy import union_all
from sqlmodel import select

from app.framework.db.models import utc_now
from app.modules.user_profile.models import SysUser
from .employee_self_models import EmployeeUser as Link
from .models import ProjectEmployee as Team, ProjectMember as Grant, SampleEmployee as Employee


def active_accounts():
    return (select(Link.employee_id, Link.user_id, Link.org_id)
            .join(Employee, Employee.id == Link.employee_id)
            .join(SysUser, SysUser.id == Link.user_id)
            .where(Link.deleted_at.is_(None), Link.valid_to.is_(None), Link.valid_from <= utc_now(),
                   Employee.org_id == Link.org_id, Employee.deleted_at.is_(None),
                   Employee.employment_status_code.in_(("active", "probation")),
                   SysUser.org_id == Link.org_id, SysUser.deleted_at.is_(None), SysUser.is_active.is_(True)))


def effective_members():
    accounts = active_accounts().subquery()
    team = select(Team.id, Team.org_id, Team.project_id, accounts.c.user_id,
                  Team.knowledge_role_key.label("role_key"), Team.created_at).join_from(
        Team, accounts, (accounts.c.employee_id == Team.employee_id) & (accounts.c.org_id == Team.org_id)
    ).where(Team.deleted_at.is_(None), Team.knowledge_role_key.is_not(None)).subquery()
    # 旧授权只在未由团队接管时生效，显式无权限同样覆盖旧授权。
    extra = select(Grant.id, Grant.org_id, Grant.project_id, Grant.user_id, Grant.role_key, Grant.created_at).where(
        Grant.deleted_at.is_(None), select(SysUser.id).where(
            SysUser.id == Grant.user_id, SysUser.org_id == Grant.org_id,
            SysUser.is_active.is_(True), SysUser.deleted_at.is_(None)).correlate(Grant).exists(),
        ~select(team.c.id).where(
            team.c.project_id == Grant.project_id, team.c.user_id == Grant.user_id,
            team.c.org_id == Grant.org_id).exists())
    return union_all(select(team).where(team.c.role_key.in_(("owner", "member", "reader"))), extra).subquery()


async def members(db, project):
    grants = effective_members().c
    rows = await db.exec(select(grants.user_id, grants.role_key).where(
        grants.project_id == project.id, grants.org_id == project.org_id))
    return {r.user_id: r for r in rows.all()}


async def accounts(db, org_id, ids=None):
    stmt = active_accounts().where(Link.org_id == org_id)
    if ids is not None:
        stmt = stmt.where(Link.employee_id.in_(ids))
    return {r.employee_id: r.user_id for r in (await db.exec(stmt)).all()}


async def team(db, project):
    rows = await db.exec(select(Team).where(Team.project_id == project.id, Team.org_id == project.org_id,
                                           Team.deleted_at.is_(None)))
    return {r.employee_id: r for r in rows.all()}


async def extras(db, project):
    rows = await db.exec(select(Grant).where(Grant.project_id == project.id, Grant.org_id == project.org_id,
                                             Grant.deleted_at.is_(None)))
    return {r.user_id: r for r in rows.all()}


async def names(db, org_id, user_ids):
    if not user_ids:
        return {}
    return dict((await db.exec(select(SysUser.id, SysUser.display_name).where(
        SysUser.id.in_(user_ids), SysUser.org_id == org_id,
        SysUser.deleted_at.is_(None), SysUser.is_active.is_(True)))).all())
