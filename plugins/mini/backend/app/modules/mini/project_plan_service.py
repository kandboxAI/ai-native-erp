"""创建人私有的新项目草案。锁定版本后，所有正式记录与生效标记一起提交。"""
from graphlib import TopologicalSorter
import re

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.core.exceptions import AppException
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.framework.harness_context import is_model_request
from . import project_plan_source_service as sources
from . import project_plan_repository as repo, service as business, scoped_service
from .models import (ProjectPlanDraft, ProjectTask, ProjectMilestone, ProjectRequirement,
                     RequirementTask, TaskDependency, MilestoneTask)
from .project_plan_schemas import ProjectPlan, ReviseDraft
from .project_plan_validation import check
from .flex_values import normalize_flex_form
from .repository import list_flex_fields


async def catalog(scope, page, size):
    async with get_session_context() as session:
        return await repo.catalog(session, scope, page, size)


async def receipt(scope, request_no):
    async with get_session_context() as session:
        row = await repo.receipt(session, scope, request_no)
        if not row:
            raise AppException(message="未找到该请求对应的草案", status_code=404)
        return {"id": row.id, "revision": row.revision, "is_applied": row.project_id is not None}


async def load(session, scope, identity, revision=None, *, applying=False, lock=True):
    draft = await repo.get(session, scope, identity, lock=lock)
    if not draft:
        raise AppException(message="草案不存在或不在当前授权范围", status_code=404)
    if revision is not None and draft.revision != revision:
        raise AppException(message="草案版本已变更，请刷新后重新确认", status_code=409)
    if draft.project_id and lock and not applying:
        raise AppException(message="已生效的草案不能修改或删除", status_code=409)
    return draft


def merge_changes(data, changes):
    if changes.project:
        data["project"] = {**data["project"], **changes.project.model_dump(exclude_unset=True)}
    for section in ("requirements", "tasks", "milestones"):
        rows = {item["ref"]: item for item in data[section]}
        for ref in getattr(changes, "remove_" + section):
            if ref not in rows:
                raise AppException(message="待删除的编号不存在，请重新读取草案", status_code=422)
            del rows[ref]
        for item in getattr(changes, section):
            rows[item.ref] = {**rows.get(item.ref, {}), **item.model_dump(exclude_unset=True)}
        data[section] = list(rows.values())
    resolved = set(changes.resolved_questions)
    if any(index > len(data["questions"]) for index in resolved):
        raise AppException(message="待确认事项序号无效，请重新读取草案", status_code=422)
    data["questions"] = [value for i, value in enumerate(data["questions"], 1)
                         if i not in resolved] + changes.add_questions


def read_plan(draft, members, patch=None):
    data = {**draft.plan_config, "members": [{"ref": m.member_no, "employee_id": m.employee_id} for m in members]}
    if isinstance(patch, ReviseDraft):
        merge_changes(data, patch)
    elif patch:
        data.update(patch.model_dump(exclude_unset=True, exclude={"revision"}))
    try:
        return ProjectPlan.model_validate(data)
    except ValidationError as exc:
        raise AppException(message=exc.errors()[0]["msg"].removeprefix("Value error, "), status_code=422) from exc


async def validate(session, org_id, plan, *, for_agent=False):
    result = check(plan)
    try:
        normalize_flex_form(await list_flex_fields(session, "project"), plan.project.flex_form, {})
    except AppException as exc:
        result["errors"].append("项目扩展字段校验失败，请在预览页面核对" if for_agent else exc.message)
    if await repo.name_exists(session, org_id, plan.project.project_name):
        result["errors"].append("已有同名项目")
    ids = {m.employee_id for m in plan.members}
    if ids != await repo.active_members(session, org_id, ids):
        result["errors"].append("项目成员必须是当前组织的在职员工")
    return result


def summary(draft):
    return {"id": draft.id, "org_id": draft.org_id, "revision": draft.revision,
            "project_id": draft.project_id, "updated_at": draft.updated_at}


async def version(scope, identity):
    async with get_session_context() as session:
        row = await repo.version(session, scope, identity)
        if not row:
            raise AppException(message="草案不存在或不在当前授权范围", status_code=404)
        return {"id": row.id, "revision": row.revision, "is_applied": row.project_id is not None}


def safe_ref(value):
    # 仅输出短的结构编号。电话、长串数字及其他自定义标识不进入模型上下文。
    return value if value and re.fullmatch(r"[A-Za-z]{0,4}[-_.]?[0-9]{0,4}(?:[._-][0-9]{1,3}){0,4}", value) else None


def review_item(section, item):
    result = {"ref": safe_ref(item.ref)}
    if section == "tasks":
        result.update(parent_ref=safe_ref(item.parent_ref), has_assignee=bool(item.assignee_ref),
                      estimated_hours=item.estimated_hours, planned_start_at=item.planned_start_at,
                      planned_end_at=item.planned_end_at,
                      requirement_refs=list(map(safe_ref, item.requirement_refs)),
                      predecessor_refs=list(map(safe_ref, item.predecessor_refs)))
    elif section == "requirements":
        result.update(milestone_ref=safe_ref(item.milestone_ref), has_acceptance=bool(item.acceptance_criteria))
    else:
        result.update(due_date=item.due_date, task_count=len(item.task_refs))
    return result


async def review(scope, identity, section, page):
    async with get_session_context() as session:
        draft = await load(session, scope, identity, lock=False)
        result = {"id": draft.id, "revision": draft.revision, "is_applied": draft.project_id is not None}
        if draft.project_id:
            return result
        plan = read_plan(draft, await repo.members(session, draft))
        if section == "summary":
            report = await validate(session, draft.org_id, plan, for_agent=True)
            # 校验文案由服务端生成，插入的临时编号仍需过滤。禁止回传草案正文、人员及扩展字段。
            for key in ("errors", "warnings"):
                messages = report[key]
                report[key + "_count"] = len(messages)
                report[key] = [re.sub(r"[A-Za-z0-9_.-]+", lambda m: safe_ref(m[0]) or "（编号隐藏）", msg)
                               for msg in messages[:20]]
            return {**result, **report, "planned_start_date": plan.project.planned_start_date,
                    "planned_end_date": plan.project.planned_end_date, "node_count": len(plan.tasks)}
        rows = getattr(plan, section)
        start = (page - 1) * 5
        return {**result, "page": page, "total": len(rows), "has_more": start + 5 < len(rows),
                "items": [review_item(section, item) for item in rows[start:start + 5]]}


async def detail(scope, identity, *, validate_only=False):
    async with get_session_context() as session:
        draft = await load(session, scope, identity, lock=False)
        plan = read_plan(draft, await repo.members(session, draft))
        result = summary(draft)
        if not validate_only:
            result["can_create_library"] = sources.can_create(scope.user, draft.org_id)
            result["sources"] = [{"id": r.id, "source_no": r.source_no, "kind_code": r.kind_code,
                                  "name": r.file_name_snapshot, "submitted": bool(r.knowledge_version_id)}
                                 for r in await repo.sources(session, draft)]
            result["plan"] = plan.model_dump(mode="json")
            result["member_labels"] = await repo.member_labels(session, draft.org_id, plan.members)
        if not draft.project_id:
            result["validation"] = await validate(session, draft.org_id, plan)
        elif validate_only:
            raise AppException(message="该计划已生效", status_code=409)
        return result


async def save(scope, body, identity=None):
    async with get_session_context() as session:
        if identity is None:
            org_id = await scoped_service.new_org(scope, body.org_id)
            draft = ProjectPlanDraft(org_id=org_id, created_by=scope.user_id, request_no=body.request_no)
            plan, current = body.plan, []
        else:
            draft = await load(session, scope, identity, body.revision)
            current = await repo.members(session, draft)
            plan = read_plan(draft, current, body)
            if isinstance(body, ReviseDraft):
                if plan == read_plan(draft, current):
                    raise AppException(message="修订未产生变化", status_code=422)
                errors = check(plan)["errors"]
                if errors:
                    raise AppException(message=errors[0], status_code=422)
            draft.revision += 1
        wanted = {m.ref: m.employee_id for m in plan.members}
        ids = set(wanted.values())
        if ids != await repo.active_members(session, draft.org_id, ids):
            raise AppException(message="项目成员必须是当前组织的在职员工", status_code=422)
        draft.project_name = plan.project.project_name
        if plan.project.flex_form:
            normalize_flex_form(await list_flex_fields(session, "project"), plan.project.flex_form, {})
        draft.plan_config = plan.model_dump(mode="json", exclude={"members"})
        try:
            await repo.save(session, draft, scope.user_id, current=current, wanted=wanted)
            result = summary(draft)
            await session.commit()
            return result
        except IntegrityError as exc:
            await session.rollback()
            if identity is None and body.request_no and getattr(exc.orig, "sqlstate", None) == "23505":
                raise AppException(message="请求编号已使用，请查询原草案回执", status_code=409) from exc
            raise


async def discard(scope, identity, revision):
    async with get_session_context() as session:
        draft = await load(session, scope, identity, revision)
        removed = await sources.select_sources(session, draft, [], None)
        draft.deleted_by, draft.deleted_at = scope.user_id, utc_now()
        await repo.save(session, draft, scope.user_id, current=await repo.members(session, draft), wanted={})
        await session.commit()
        await sources.cleanup(removed)
        return {"id": identity}


async def generate(session, scope, draft, plan, source_ids):
    employees = {m.ref: m.employee_id for m in plan.members}
    payload = plan.project.model_dump(exclude={"manager_ref"})
    payload.update(manager_employee_id=employees.get(plan.project.manager_ref),
                   member_employee_ids=list(employees.values()))
    project = await business.save_project_in_session(
        session, draft.org_id, scope.user_id, None, payload, actor=scope.user)
    audit = dict(org_id=draft.org_id, created_by=scope.user_id, updated_by=scope.user_id)
    fields = dict(**audit, project_id=project.id)
    marks = {m.ref: ProjectMilestone(**fields, title=m.title, due_date=m.due_date,
             acceptance_criteria=m.acceptance_criteria, status_code="active") for m in plan.milestones}
    tasks = {}
    items = {t.ref: (i, t) for i, t in enumerate(plan.tasks, 1)}
    tree = TopologicalSorter({t.ref: [t.parent_ref] if t.parent_ref else [] for t in plan.tasks})
    for ref in tree.static_order():
        index, t = items[ref]
        tasks[ref] = ProjectTask(**fields, task_name=t.task_name, sort_order=index,
            parent_task_id=tasks[t.parent_ref].id if t.parent_ref else None,
            priority_code=t.priority_code, estimated_hours=t.estimated_hours,
            planned_start_at=t.planned_start_at, planned_end_at=t.planned_end_at,
            assignee_employee_id=employees.get(t.assignee_ref), status_code="todo")
    await repo.insert(session, [*tasks.values(), *marks.values()])
    requirements = {}
    for index, r in enumerate(plan.requirements, 1):
        requirements[r.ref] = ProjectRequirement(**fields, draft_source_id=source_ids.get(r.source_no),
            requirement_no=f"REQ-{index:04d}",
            title=r.title, description=r.description, acceptance_criteria=r.acceptance_criteria,
            milestone_id=marks[r.milestone_ref].id if r.milestone_ref else None, is_shared=False)
    await repo.insert(session, list(requirements.values()))
    links = []
    relation = dict(**audit, valid_from=utc_now())
    for t in plan.tasks:
        links.extend(TaskDependency(**relation, task_id=tasks[t.ref].id, predecessor_task_id=tasks[key].id)
                     for key in t.predecessor_refs)
        links.extend(RequirementTask(**relation, task_id=tasks[t.ref].id, requirement_id=requirements[key].id)
                     for key in t.requirement_refs)
    for m in plan.milestones:
        links.extend(MilestoneTask(**relation, milestone_id=marks[m.ref].id, task_id=tasks[key].id)
                     for key in m.task_refs)
    await repo.insert(session, links)
    return project


async def apply(scope, identity, body):
    if is_model_request() or not body.confirmed:
        raise AppException(message="请明确确认创建项目", status_code=422)
    async with get_session_context() as session:
        draft = await load(session, scope, identity, body.revision, applying=True)
        if draft.project_id:
            return summary(draft)
        plan = read_plan(draft, await repo.members(session, draft))
        report = await validate(session, draft.org_id, plan)
        if report["errors"]:
            raise AppException(message=report["errors"][0], status_code=422)
        try:
            rows = await repo.sources(session, draft)
            selected = {row.source_no: row.id for row in rows if row.id in body.archive_ids}
            if len(selected) != len(body.archive_ids) or (selected and not body.create_knowledge_base):
                raise AppException("请核对待归档原件和建库选项", 422)
            project = await generate(session, scope, draft, plan, selected)
            draft.project_id = project.id
            base_id = None
            if body.create_knowledge_base:
                from .project_collaboration import enable
                if not sources.can_create(scope.user, draft.org_id):
                    raise AppException("没有当前组织的知识库创建权限", 403)
                base = await enable(session, project, scope.user, reuse_by_name=False,
                                    review=body.is_knowledge_review_exempt)
                from .project_team_service import sync
                await sync(session, project, scope.user, initializing=True)
                base_id = base.id
            removed = await sources.select_sources(session, draft, body.archive_ids, base_id)
            await repo.save(session, draft, scope.user_id)
            result = summary(draft)
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise AppException(message="项目或计划记录重复，请刷新后核对", status_code=409) from exc
            raise
    await sources.cleanup(removed)
    if body.archive_ids:
        result["archive_failed"] = await sources.archive(scope, identity, body.archive_ids)
    return result
