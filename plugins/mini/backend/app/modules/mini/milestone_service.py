from collections import defaultdict

from app.core.exceptions import AppException
from app.framework.datetime_local import local_now, to_local_datetime
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context

from . import milestone_repository as repo
from . import project_spec_repository
from .models import ProjectMilestone
from .project_access_service import require_project


async def timeline(scope, project_id):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id)
        rows = await repo.milestones(session, project)
        links = await repo.links(session, project, [row.id for row in rows], utc_now())
        tasks = await repo.tasks(session, scope, project, {link.task_id for link in links})
        grouped = defaultdict(list)
        for link in links:
            if task := tasks.get(link.task_id):
                grouped[link.milestone_id].append({
                    "id": str(task.id), "task_name": task.task_name, "status_code": task.status_code,
                })
        today = local_now().date()
        result = []
        for row in rows:
            items = sorted(grouped[row.id], key=lambda item: (item["task_name"], item["id"]))
            end = to_local_datetime(row.submitted_at).date() if row.submitted_at else today
            data = row.model_dump(mode="json", include={
                "id", "title", "due_date", "acceptance_criteria", "status_code", "submitted_at",
                "reviewed_at", "review_note", "updated_at",
            })
            result.append({**data, "tasks": items, "done": sum(t["status_code"] == "done" for t in items),
                           "late_days": max(0, (end - row.due_date).days)})
        return result


def existing(rows, identity, updated_at):
    row = next((item for item in rows if item.id == identity), None)
    if not row:
        raise AppException(message="里程碑不存在或已删除", status_code=404)
    if row.updated_at != updated_at:
        raise AppException(message="里程碑已变更，请刷新后重试", status_code=409)
    return row


def require_active(row):
    if row.status_code != "active":
        raise AppException(message="仅进行中的里程碑可以编辑或删除", status_code=409)


async def save(scope, project_id, identity, body):
    async with get_session_context() as session:
        # 项目行锁串行化同一项目下的重名检查、关联编辑和验收。
        project = await require_project(session, scope, project_id, lock=True, manage=True)
        rows = await repo.milestones(session, project)
        if identity:
            row = existing(rows, identity, body.updated_at)
            require_active(row)
        else:
            row = ProjectMilestone(org_id=project.org_id, project_id=project.id, created_by=scope.user_id)
        if any(item.id != identity and item.title == body.title for item in rows):
            raise AppException(message="该项目已有同名里程碑", status_code=409)
        wanted = set(body.task_ids)
        tasks = await repo.tasks(session, scope, project, wanted, lock=True)
        if wanted != tasks.keys():
            raise AppException(message="关联任务必须属于当前项目且在授权范围内", status_code=422)
        now = utc_now()
        current = await repo.links(session, project, [row.id], now) if identity else []
        row.title, row.due_date, row.acceptance_criteria = body.title, body.due_date, body.acceptance_criteria
        await repo.save(session, row, scope.user_id, now)
        await repo.replace_links(session, row, current, wanted, scope.user_id, now)
        result = {"id": str(row.id)}
        await session.commit()
        return result


def transition(row, body, tasks, user_id, now):
    expected = "active" if body.action == "submit" else "submitted"
    if row.status_code != expected:
        raise AppException(message="当前状态不允许此操作", status_code=409)
    if body.action != "reject" and any(task.status_code != "done" for task in tasks):
        raise AppException(message="请先完成全部关联任务，或调整里程碑关联", status_code=409)
    if body.action == "submit":
        row.status_code = "submitted"
        row.submitted_by, row.submitted_at = user_id, now
    else:
        row.reviewed_by, row.reviewed_at, row.review_note = user_id, now, body.note
        if body.action == "accept":
            row.status_code = "accepted"
        else:
            row.status_code = "active"
            row.submitted_by = row.submitted_at = None


async def review(scope, project_id, identity, body):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id, lock=True, manage=True)
        row = existing(await repo.milestones(session, project), identity, body.updated_at)
        links = await repo.links(session, project, [identity], utc_now())
        tasks = await repo.tasks(session, scope, project, {link.task_id for link in links}, lock=True)
        if body.action != "reject" and len(tasks) != len(links):
            raise AppException(message="部分任务已不可用，请编辑里程碑重新确认关联", status_code=409)
        now = utc_now()
        transition(row, body, tasks.values(), scope.user_id, now)
        await repo.save(session, row, scope.user_id, now)
        await session.commit()


async def remove(scope, project_id, identity, updated_at):
    async with get_session_context() as session:
        project = await require_project(session, scope, project_id, lock=True, manage=True)
        row = existing(await repo.milestones(session, project), identity, updated_at)
        require_active(row)
        if await project_spec_repository.milestone_in_use(session, project, identity):
            raise AppException(message="请先调整需求的验收节点再删除里程碑", status_code=409)
        now = utc_now()
        current = await repo.links(session, project, [identity], now)
        await repo.replace_links(session, row, current, set(), scope.user_id, now)
        row.deleted_at, row.deleted_by = now, scope.user_id
        await repo.save(session, row, scope.user_id, now)
        await session.commit()
