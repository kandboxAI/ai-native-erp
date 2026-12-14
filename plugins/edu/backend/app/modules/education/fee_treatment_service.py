"""特殊待遇名单维护，与标准管理复用授权；名单变更不改已发布个人安排。"""

from app.auth.scope_filters import resolve_write_org_id
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from .fee_treatment_repository import repository as repo
from .fee_treatment_schemas import TreatmentGroupSave


class FeeTreatmentService:
    async def list_groups(self, params, user):
        resolve_write_org_id(user, params.org_id, "ar_fee_standard:manage")
        async with get_session_context() as session:
            groups, counts, total = await repo.group_page(session, user, params)
            return dict(items=[dict(id=str(g.id), org_id=str(g.org_id), group_name=g.group_name,
                remark=getattr(g,"remark",None), member_count=counts.get(g.id, 0)) for g in groups], total=total, page=params.page, page_size=params.page_size)

    async def _group(self, session, ident, user, lock=False):
        group = await repo.group(session, ident, user, lock=lock)
        if group is None:
            raise AppException("特殊待遇名单不存在或无权访问", 404)
        return group

    async def students(self, ident, params, user):
        async with get_session_context() as session:
            group = await self._group(session, ident, user)
            rows, total = await repo.student_page(session, group, user, params)
            return dict(items=rows, total=total, page=params.page, page_size=params.page_size)

    async def rename(self, ident, body, user):
        async with get_session_context() as session, session.begin():
            group = await self._group(session, ident, user, lock=True)
            fields=getattr(body,"model_fields_set",set())
            options=dict(remark=body.remark,update_remark=True) if "remark" in fields else {}
            await repo.rename(session, group, body.group_name, user,**options)
            return {"id": str(group.id)}

    async def change_members(self, ident, body, user):
        async with get_session_context() as session, session.begin():
            group = await self._group(session, ident, user, lock=True)
            current = {m.student_id for m in await repo.current_members(session, [group.id])}
            selected = set(body.student_ids)
            if await repo.allowed_students(session, user, group.org_id, selected) != selected:
                raise AppException("所选学生不存在或不在授权范围内", 403)
            desired = current | selected if body.action_key == "add" else current - selected
            if len(desired) > 5000:
                raise AppException("单个特殊待遇名单最多维护 5000 名学生", 409)
            await repo.save(session, group, TreatmentGroupSave(org_id=group.org_id, group_name=group.group_name,
                student_ids=list(desired)), user)
            return dict(added_count=len(desired-current), removed_count=len(current-desired))

    async def import_members(self, ident, content, filename, mode, user):
        from .import_excel import parse_import_workbook
        if mode not in {"add", "replace"}:
            raise AppException("请选择仅新增或覆盖本组名单", 422)
        rows, errors = parse_import_workbook("feeTreatmentMembers", content, filename)
        errors = [dict(row=e.row, message=e.message) for e in errors]
        if not rows and not errors:
            raise AppException("导入文件没有学生数据，不能使用空文件清空名单")
        async with get_session_context() as session, session.begin():
            group = await self._group(session, ident, user, lock=True)
            numbers = [str(v.get("student_no") or "").strip() for _, v in rows]
            students = await repo.import_students(session, group.org_id, numbers, user)
            by_no = {}
            for student, name in students:
                by_no.setdefault(student.student_no, []).append((student, name))
            selected, seen = set(), set()
            for row_no, values in rows:
                number = str(values.get("student_no") or "").strip()
                found = by_no.get(number, [])
                if number in seen:
                    errors.append(dict(row=row_no, message="学号在文件中重复"))
                elif len(found) != 1:
                    errors.append(dict(row=row_no, message="学号不存在、不唯一或不在当前机构授权范围内"))
                elif values.get("student_name") and str(values["student_name"]).strip() != (found[0][1] or "").strip():
                    errors.append(dict(row=row_no, message="姓名与学号不一致"))
                else:
                    selected.add(found[0][0].id)
                seen.add(number)
            if errors:
                return dict(is_applied=False, errors=errors, added_count=0, removed_count=0)
            current = {m.student_id for m in await repo.current_members(session, [group.id])}
            desired = current | selected if mode == "add" else selected
            if len(desired) > 5000:
                raise AppException("单个特殊待遇名单最多维护 5000 名学生", 409)
            await repo.save(session, group, TreatmentGroupSave(org_id=group.org_id, group_name=group.group_name,
                student_ids=list(desired)), user)
            return dict(is_applied=True, errors=[], added_count=len(desired-current), removed_count=len(current-desired))

    async def groups(self, org_id, user):
        org_id = resolve_write_org_id(user, org_id, "ar_fee_standard:manage")
        async with get_session_context() as session:
            groups = await repo.groups(session, user, org_id)
            members = await repo.current_members(session, [g.id for g in groups])
            allowed = await repo.allowed_students(session, user, org_id, {m.student_id for m in members})
            options = await repo.student_options(session, user, org_id, allowed)
            return {"items": [dict(id=str(g.id), org_id=str(g.org_id), group_name=g.group_name,
                student_ids=[str(m.student_id) for m in members if m.group_id == g.id and m.student_id in allowed],
                member_options=[o for o in options if o["value"] in {str(m.student_id) for m in members if m.group_id == g.id}],
                can_edit_members=all(m.student_id in allowed for m in members if m.group_id == g.id)) for g in groups]}

    async def save(self, body, user, ident=None):
        org_id = resolve_write_org_id(user, body.org_id, "ar_fee_standard:manage")
        async with get_session_context() as session, session.begin():
            if ident:
                group = await repo.group(session, ident, user, lock=True)
                if group is None or group.org_id != org_id:
                    raise AppException("特殊待遇名单不存在或无权修改", 404)
            else:
                group = await repo.create(session, org_id, body, user)
            await repo.save(session, group, body, user)
            return {"id": str(group.id)}


service = FeeTreatmentService()
