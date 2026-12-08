"""教务基础数据的通用增删改查编排（按实体规格）。"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import resolve_write_org_id
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context

from .repository import ENTITY_SPECS, EducationEntitySpec, next_entity_code, repository
from .schemas import EducationListQuery

@asynccontextmanager
async def _save_session(external):
    if external is None:
        async with get_session_context() as session:
            yield session
    else:
        from .master_data_audit import PendingCommitSession
        yield PendingCommitSession(external)

# 坐班模块自己的实体：编号**留空时**自动取号。
#
# 背景：需求 92 的「统一编码」模块回退后，通用 CRUD 的编号恢复「必填 + 手工填写」
# （major_no / course_no / class_no / schedulingRule.rule_no 等），
# 场地另在保存事务中补齐空编号，以与实训室新增入口保持一致。
# 但 P1-3 教师坐班的规则与门禁点位表单里**根本没有编号输入框**，导致保存直接
# 「请填写必填字段：rule_no / point_no」。这里只在留空时补号，与手工填写不冲突。
_AUTO_CODE_FIELDS: dict[str, tuple[str, str]] = {
    "dutyRule": ("rule_no", "ZB"),
    "accessPoint": ("point_no", "MJ"),
}


def validate_student_status_change(data, existing=None, *, entity="student"):
    """基础登记只维护在籍/毕业；保留审批形成的状态，避免编辑资料触发复学。"""
    previous = existing or {}
    previous_status = previous.get("registration_status_code") or previous.get("status_code")
    keys = ("status_code", "registration_status_code") if entity == "student" else ("status_code",)
    changed = []
    for key in keys:
        target = data.get(key)
        if target is None or target == previous.get(key):
            continue
        if target not in {"enrolled", "graduated"}:
            raise AppException("学生登记仅支持在籍、毕业；休学、复学、转学、退学请通过学籍审批办理", status_code=409)
        if target == "enrolled" and previous_status in {"suspended", "withdrawn", "transferred_out", "left"}:
            raise AppException("休学、转学或退学后的恢复在籍须通过学籍审批办理", status_code=409)
        changed.append(target)
    if entity == "student":
        target = data.get("registration_status_code")
        if target in {"enrolled", "graduated"}:
            data["status_code"] = target
        elif changed:
            data["registration_status_code"] = changed[-1]


FIELD_LABELS = {
    "admissions_teacher_id": "招生老师（须属于同一学校/校区）",
    "academic_year_id": "学年",
    "department_id": "所属部门",
    "user_id": "绑定账号",
    "major_id": "专业",
    "teacher_id": "教师",
    "course_id": "课程",
    "head_teacher_id": "班主任",
    "head_teacher_category_code": "班主任类别",
    "default_room_id": "固定教室",
    "class_id": "班级",
    "term_id": "学期",
    "class_major_id": "班级专业",
    "lead_teacher_id": "主讲教师",
    "assistant_teacher_id": "协助教师",
    "fixed_room_id": "固定场地",
    "time_slot_id": "节次",
    "student_id": "学生",
    "guardian_id": "监护人",
    "offering_id": "开课计划",
    "session_id": "考勤场次",
}

LIST_ACTION = "list"


def _clean(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        key: (None if isinstance(value, str) and not value.strip() else value.strip() if isinstance(value, str) else value)
        for key, value in payload.items()
    }


def validation_message(exc: ValidationError) -> str:
    from app.core.validation import format_validation_errors
    return format_validation_errors(exc.errors(), FIELD_LABELS)


class EducationService:
    @staticmethod
    def capabilities(current_user: AuthenticatedUser) -> dict:
        from .page_contracts import page_capabilities
        return page_capabilities(current_user.permissions)

    @staticmethod
    def spec(entity: str) -> EducationEntitySpec:
        spec = repository.spec(entity)
        if spec is None:
            from .page_contracts import UNBOUND_ENTITIES
            if entity in UNBOUND_ENTITIES:
                raise AppException(UNBOUND_ENTITIES[entity], status_code=409)
            raise AppException(f"不支持的教务基础数据类型：{entity}")
        return spec

    @staticmethod
    def require(current_user: AuthenticatedUser, spec: EducationEntitySpec, action: str) -> str:
        from .student_major_service import permission_for
        permission = permission_for(spec, action, current_user.permissions)
        if permission not in current_user.permissions:
            raise AppException(f"缺少权限：{permission}", status_code=403)
        return permission

    @staticmethod
    def _coerce_filters(spec: EducationEntitySpec, payload: dict[str, Any]) -> dict[str, Any]:
        """把查询条件按列类型转换（UUID、布尔、整数）。"""
        filters: dict[str, Any] = {}
        columns = [*spec.repository.filterable_columns, "class_id", *(["registration_status_code", "major_id"] if spec.key in {"student", "studentMajor"} else []), *(["title_level_code", "education_level_code", "employment_status_code"] if spec.key == "teacher" else [])]
        for name in columns:
            value = payload.get(name)
            if value in (None, ""):
                continue
            column = getattr(spec.table, name, None)
            python_type = None
            if column is not None:
                try:
                    python_type = column.type.python_type
                except (AttributeError, NotImplementedError):
                    python_type = None
            try:
                if python_type is UUID or name.endswith("_id"):
                    value = UUID(str(value))
                elif python_type is bool:
                    value = value if isinstance(value, bool) else str(value).lower() in {"1", "true", "yes"}
                elif python_type is int:
                    value = int(value)
            except (TypeError, ValueError) as exc:
                raise AppException(f"查询条件 {name} 格式不正确") from exc
            filters[name] = value
        return filters

    @staticmethod
    async def _fill_entity_no(session, spec: EducationEntitySpec, payload: dict[str, Any], org_id: UUID) -> None:
        """坐班实体编号留空时自动取号（见模块级 ``_AUTO_CODE_FIELDS``）。"""
        rule = _AUTO_CODE_FIELDS.get(spec.key)
        if not rule:
            return
        field, prefix = rule
        value = payload.get(field)
        if value is not None and str(value).strip():
            return
        payload[field] = await next_entity_code(
            session, table=spec.table, field=field, prefix=prefix, org_id=org_id
        )

    async def list(self, payload: dict[str, Any], current_user: AuthenticatedUser) -> dict[str, Any]:
        spec = self.spec(str(payload.get("entity") or ""))
        self.require(current_user, spec, LIST_ACTION)
        filters = self._coerce_filters(spec, payload)
        if spec.key == "studentMajor":
            filters.update(has_current_class=True, is_active=True, status_code="enrolled")
        if spec.key == "timeSlot" and "is_active" not in filters:
            filters["is_active"] = True
        try:
            params = EducationListQuery(
                page=payload.get("page", 1),
                page_size=payload.get("page_size", payload.get("pageSize", 10)),
                keyword=payload.get("keyword") or None,
                **filters,
            )
        except ValidationError as exc:
            raise AppException(validation_message(exc)) from exc
        async with get_session_context() as session:
            result = await spec.repository.list(session, params, current_user)
            rows = await spec.repository.enrich(session, result["items"])
            if spec.key == "guardian":
                rows = await spec.repository.enrich_associated_students(session, rows, current_user)
        return {"list": rows, "total": result["total"], "page": result["page"], "page_size": result["page_size"]}

    async def detail(self, entity: str, item_id: str, current_user: AuthenticatedUser) -> dict[str, Any]:
        spec = self.spec(entity)
        self.require(current_user, spec, "detail" if entity in {"guardian", "studentGuardian"} or f"{spec.permission_prefix}:detail" in current_user.permissions else LIST_ACTION)
        async with get_session_context() as session:
            item = await spec.repository.detail(session, item_id, current_user)
            if item is None:
                raise AppException("记录不存在或无权访问", status_code=404)
            return (await spec.repository.enrich(session, [item.model_dump(mode="json")]))[0]

    async def save_in_session(self,session,payload,current_user):
        """批量业务复用完整保存规则和审计；全部中间提交转flush，由调用方原子提交。"""
        return await self.save(payload,current_user,_transaction=session)

    async def save(self, raw_payload: dict[str, Any], current_user: AuthenticatedUser, *, import_links: list[dict[str, Any]] | None = None, _transaction=None) -> dict[str, Any]:
        payload = _clean(dict(raw_payload))
        entity = str(payload.pop("entity", "") or "")
        if import_links and entity not in {"class", "teacher"}:
            raise AppException("该资料不支持关联导入")
        binding_only = entity == "studentMajor"
        if binding_only:
            if not payload.get("id"):
                raise AppException("请编辑已有学生的专业，不通过此入口新增学生", status_code=409)
            from .student_major_service import save_binding
            return await save_binding(payload, current_user)
        if entity == "classMajor":
            payload.pop("group_size", None)
        if entity in {"attendanceSession", "attendanceRecord"}:
            raise AppException("请通过考勤登记与修正接口维护考勤记录", status_code=409)
        spec = self.spec(entity)
        raw_id = payload.pop("id", None)
        item_id: UUID | None = None
        if raw_id:
            try:
                item_id = UUID(str(raw_id))
            except ValueError as exc:
                raise AppException("记录ID格式不正确") from exc
        action = "update" if item_id else "create"
        permission = self.require(current_user, spec, action)
        identity_no = None
        if entity == "student" and payload.get("identity_no") is not None:
            from app.modules.masterdata.identity import normalize_id_card

            identity_no = normalize_id_card(payload["identity_no"])
            if identity_no is None:
                raise AppException("身份证号格式或校验位无效")
        payload.pop("identity_no", None)
        from .teacher_scheduling_permissions import MANAGE
        if permission == MANAGE:
            from .teacher_scheduling_service import save_own
            return await save_own(spec, {**payload, **({"id": item_id} if item_id else {})}, current_user)
        for key in ("created_at", "updated_at", "created_by", "updated_by", "deleted_at", "deleted_by"):
            payload.pop(key, None)

        async with _save_session(_transaction) as transaction:
            from .master_data_repository import MASTER_DATA, audit_snapshot
            from .master_data_audit import PendingCommitSession, stage_change, commit_changes
            audited = spec.key in MASTER_DATA
            portrait_source = hasattr(spec.table, 'can_use_in_portrait')
            session = PendingCommitSession(transaction) if audited or portrait_source or entity == "classHeadTeacher" else transaction
            existing = None
            existing_data = {}
            if item_id is not None:
                existing = await repository.editable_record(session, spec, item_id, current_user)
                if existing is None:
                    raise AppException("记录不存在或无权访问", status_code=404)
                existing_data = (await spec.repository.enrich(session, [existing.model_dump(mode="json")]))[0]
            if entity == "classMajor" and existing is not None and any(
                key in payload and str(payload[key]) != str(existing_data[key]) for key in ("class_id", "major_id")
            ):
                from .base_data_repository import require_unused_class_major
                await require_unused_class_major(session, spec, item_id, current_user, "update")
            requested_org = payload.get("org_id") or (existing.org_id if existing is not None else None)
            org_id = resolve_write_org_id(current_user, UUID(str(requested_org)) if requested_org else None, permission)
            payload["org_id"] = org_id
            if entity == "room" and existing is not None:
                from .lab_room_service import validate_room_change
                await validate_room_change(session, existing, payload)
            if (entity in {"class", "teacher", "course", "teacherCourse", "courseOffering"}
                    or (entity == 'room' and (existing is None or org_id != existing.org_id))):
                from app.modules.education.organization_rules import ensure_campus_org
                org_id = await ensure_campus_org(session, current_user, org_id)
            # 新建编号留空时按所属业务规则补齐；手工填写的值原样保留。
            if existing is None:
                await self._fill_entity_no(session, spec, payload, org_id)
                if entity == "room" and not str(payload.get("room_no") or "").strip():
                    from .lab_room_repository import lock_numbers
                    await lock_numbers(session, org_id)
                    payload["room_no"] = await next_entity_code(
                        session, table=spec.table, field="room_no", prefix="CD", org_id=org_id,
                    )

            try:
                if existing is None:
                    validated = spec.create_model.model_validate(payload)
                    write_data = validated.model_dump(exclude_unset=False)
                    write_data = {key: value for key, value in write_data.items() if value is not None or key in payload}
                    merged = write_data
                else:
                    write_data = spec.update_model.model_validate(payload).model_dump(exclude_unset=True)
                    merged = {**existing_data, **write_data}
                    # enrich 使用 JSON 表达日期/UUID；合并更新后恢复业务类型再做区间及关联校验。
                    merged = {**merged, **spec.create_model.model_validate(merged).model_dump()}
            except ValidationError as exc:
                raise AppException(validation_message(exc)) from exc

            if write_data.get("can_use_in_portrait") is None:
                write_data.pop("can_use_in_portrait", None)
            create_course_base = entity == "course" and write_data.pop("create_knowledge_base", False)
            course_review_exempt = write_data.pop("is_knowledge_review_exempt", None) if entity == "course" else None
            update_course_binding = entity == "course" and "knowledge_base_id" in write_data
            course_base_id = write_data.pop("knowledge_base_id") if update_course_binding else None
            teacher_account_result = None
            if entity == "teacher":
                from .teacher_account_service import prepare_account
                account_values = {**existing_data, **write_data}
                try:
                    teacher_account_result = await prepare_account(session, existing=existing,
                        existing_data=existing_data, values=account_values, actor=current_user)
                except IntegrityError as exc:
                    await session.rollback()
                    raise AppException("手机号或账号关联已被其他操作使用，本次未保存，请刷新后重试", 409) from exc
                write_data.pop("login_mobile", None)
                write_data.pop("account_link_mode", None)
                if "user_id" in account_values:
                    write_data["user_id"] = account_values["user_id"]
                elif existing is not None:
                    write_data.pop("user_id", None)

            room_details = None
            if entity == "room":
                if 'room_type_code' in write_data and write_data['room_type_code'] != existing_data.get('room_type_code'):
                    from app.modules.dictionary.service import validate_dictionary_item_reference
                    if not await validate_dictionary_item_reference(session, current_user=current_user,
                            dict_code='edu_room_type', item_code=write_data['room_type_code']):
                        raise AppException('请选择有效且已启用的场地类型', status_code=422)
                from .lab_room_service import prepare_details
                room_details = prepare_details(write_data.pop("lab_details", None), merged["room_type_code"], current_user)
                if room_details and room_details.get("open_status_code"):
                    is_active = room_details["open_status_code"] == "open"
                    if "is_active" in payload and write_data.get("is_active") != is_active:
                        raise AppException("场地启用状态与实训室使用状态不一致，请重新确认", status_code=422)
                    write_data["is_active"] = is_active
                    merged["is_active"] = is_active

            if entity == "timeSlot":
                from .base_data_validation import validate_time_slot
                validate_time_slot(merged)
            if entity == "term":
                from .base_data_repository import interval_conflict
                conflict = await interval_conflict(session, entity, merged, org_id, item_id)
                if conflict:
                    label = conflict.term_name if entity == "term" else conflict.slot_name
                    raise AppException(f"时间范围与已有{'学期' if entity == 'term' else '启用节次'}「{label}」重叠", status_code=409)

            # 基础数据业务规则（学年/学期/课程/班级）：中文提示，不改数据库结构
            from .base_data_validation import validate_base_entity

            await validate_base_entity(
                entity, merged, org_id=org_id, item_id=item_id, session=session
            )

            if entity in {"student", "registration"}:
                validate_student_status_change(write_data, existing_data if existing is not None else None, entity=entity)
                merged = {**merged, **write_data}
            if entity == "student":
                ethnicity_code = write_data.get("ethnicity_code")
                if ethnicity_code and ethnicity_code != existing_data.get("ethnicity_code"):
                    from app.modules.dictionary.service import validate_dictionary_item_reference

                    if not await validate_dictionary_item_reference(
                        session, current_user=current_user, dict_code="md_ethnicity", item_code=ethnicity_code
                    ):
                        raise AppException("请选择有效的民族")
                from .student_repository import require_student_class
                await require_student_class(session, merged, current_user, action)
                # 选了班级后，学生归属改成班级所在校区；后面的关联校验和落库都用这个组织。
                if merged.get("org_id") is not None:
                    org_id = merged["org_id"] if isinstance(merged["org_id"], UUID) else UUID(str(merged["org_id"]))
                    write_data["org_id"] = org_id
            if entity in {"physicalExam", "studentInsurance", "studentGuardian", "studentCertificate", "studentHonor", "studentPost", "studentSkill", "studentEmployment", "studentEmploymentFollowup", "studentFollowup"}:
                from .student_repository import require_student_reference
                referenced = await require_student_reference(session, spec, {**merged, "org_id": org_id, "id": item_id}, current_user, action)
                if referenced is not None:
                    org_id = referenced.org_id
                    write_data["org_id"] = org_id
                    merged["org_id"] = org_id
            if entity in {"studentCertificate", "studentHonor", "studentPost", "studentSkill", "studentEmployment", "studentEmploymentFollowup", "studentFollowup"} and existing is not None:
                for field in ("student_id", "employment_id", "exit_id"):
                    if hasattr(existing, field) and str(merged[field]) != str(getattr(existing, field)):
                        raise AppException("不能将已有档案迁移到其他学生或父记录", status_code=409)
            if entity == "studentInsurance" and existing is not None and any(
                str(merged.get(field)) != str(getattr(existing, field))
                for field in ("student_id", "insurance_year", "org_id")
            ):
                from .insurance_policy_repository import has_enrollment
                if await has_enrollment(session, existing.id):
                    raise AppException("已关联保单的保险登记不能修改学生、组织或登记年度", status_code=409)
            if entity in {"studentEmploymentFollowup", "studentFollowup"}:
                from .student_archive_repository import require_parent
                await require_parent(session, entity, merged)
            if entity == "student" and ("major_id" in write_data or "class_id" in write_data):
                from .base_data_repository import require_class_major
                await require_class_major(session, merged.get("class_id"), merged.get("major_id"), org_id)
            if entity=='course' and write_data.get('required_room_type_code')=='':write_data['required_room_type_code']=None
            if entity=='course' and 'required_room_type_code' in write_data and write_data['required_room_type_code']:
                from app.modules.dictionary.service import validate_dictionary_item_reference
                if write_data['required_room_type_code'] != existing_data.get('required_room_type_code') and not await validate_dictionary_item_reference(session,current_user=current_user,dict_code='edu_room_type',item_code=write_data['required_room_type_code']):
                    raise AppException('请选择有效的课程场地类型',422)
                write_data['is_lab_required']=write_data['required_room_type_code'] in {'computer_lab','training_room'}
                merged={**merged,**write_data}
            if entity == 'courseOffering' and await repository.self_study_course(session, merged.get('course_id'), org_id):
                raise AppException('自习由排课规则按班主任自动安排，每班每周4节，无需新增或导入自习开课计划', status_code=422)
            if entity == 'courseOffering' and existing is None and not merged.get('fixed_room_id'):
                default_room = await repository.default_offering_room(session, merged, org_id)
                if default_room:
                    write_data['fixed_room_id'] = default_room
                    merged = {**merged, **write_data}
            missing = await repository.validate_references(session, spec, write_data, org_id)
            if missing:
                if entity == 'courseOffering' and missing == ['fixed_room_id']:
                    raise AppException('固定场地须与开课计划属于同一归属机构，请重新选择本机构的可用场地', status_code=409)
                if missing == ["admissions_teacher_id"]:
                    from app.modules.organization.models import SysOrg
                    org = await session.get(SysOrg, org_id)
                    org_name = org.org_name if org is not None else "当前组织"
                    raise AppException(
                        f"招生老师须与学生属于同一学校。当前学生归属「{org_name}」。"
                        "选了班级时，跟该班级表单里选择的所属学校；没选班级时，跟当前账号的主组织"
                    )
                labels = "、".join(FIELD_LABELS.get(name, name) for name in missing)
                raise AppException(f"以下关联数据不存在或不属于当前学校：{labels}")
            if entity == "courseOffering" and merged.get("class_major_id"):
                link = await repository.class_major_of(session, UUID(str(merged["class_major_id"])))
                if link is None or str(link.class_id) != str(merged.get("class_id")):
                    raise AppException("所选班级专业不属于当前班级")

            if entity in {"class", "courseOffering"}:
                from .lab_room_service import require_room_reference
                field = "default_room_id" if entity == "class" else "fixed_room_id"
                if write_data.get(field) and str(write_data[field]) != str(existing_data.get(field) or ""):
                    await require_room_reference(session, write_data[field], org_id)

            from .master_data_repository import singleton_audit_snapshots
            side_effects = await singleton_audit_snapshots(session, spec, merged, item_id) if audited else []
            await repository.prepare_singletons(session, entity, write_data, org_id, item_id)
            ownership_number_changes = []
            if entity == 'room' and existing is not None and existing.org_id != org_id:
                from .room_ownership_service import transfer_room
                ownership_number_changes = await transfer_room(session, existing, org_id, current_user, details=room_details)
                for change in ownership_number_changes:
                    if change['field'] == 'room_no':
                        write_data['room_no'] = change['after']
                    elif change['field'] == 'lab_no' and room_details is not None:
                        room_details['lab_no'] = change['after']
            if identity_no is not None:
                write_data["identity_no"] = identity_no
            try:
                if existing is None:
                    saved = await spec.repository.create(session, write_data, current_user)
                else:
                    saved = await spec.repository.update(session, str(item_id), write_data, current_user)
                if saved is not None and entity == "course":
                    from .courseware_service import configure_course_knowledge
                    await configure_course_knowledge(
                        session, saved, current_user, create_base=create_course_base,
                        org_changed=existing is not None and str(saved.org_id) != existing_data["org_id"],
                        update_binding=update_course_binding, base_id=course_base_id, is_review_exempt=course_review_exempt,
                    )
                if saved is not None and entity in {"class", "classHeadTeacher"}:
                    from datetime import date
                    from .head_teacher_service import sync_head_teacher_identity
                    teacher_id = write_data.get("head_teacher_id") if entity == "class" else saved.teacher_id
                    if teacher_id and (entity == "class" or saved.valid_to is None or saved.valid_to > date.today()):
                        await sync_head_teacher_identity(session, teacher_id, current_user, permission)
                if entity == "room" and saved is not None:
                    from .lab_room_service import sync_from_room
                    await sync_from_room(session, saved.id, current_user, details=room_details, status_changed=(
                        existing is not None and "is_active" in write_data
                        and existing_data.get("is_active") != write_data["is_active"]
                    ))
            except IntegrityError as exc:
                await session.rollback()
                message = "该学生已登记此年度保险，请编辑已有记录" if entity == "studentInsurance" else "编号或关联关系已存在，不能重复保存"
                raise AppException(message, status_code=409) from exc
            if saved is None:
                raise AppException("记录不存在或无权访问", status_code=404)
            if hasattr(saved, 'can_use_in_portrait') and existing_data.get('can_use_in_portrait', True) != saved.can_use_in_portrait:
                from .student_portrait_scope_repository import invalidate_sources, invalidate_guardian_source
                if entity == 'studentGuardian':
                    await invalidate_guardian_source(session, saved.student_party_id, saved.org_id, current_user.user_id)
                elif hasattr(saved, 'student_id'):
                    await invalidate_sources(session, [saved.student_id], saved.org_id, current_user.user_id)
            if import_links:
                from .import_relations_service import save_import_links
                try:
                    await save_import_links(session, current_user, entity, saved.id, org_id, import_links)
                except IntegrityError as exc:
                    await session.rollback()
                    raise AppException("编号或关联关系已存在，整行未保存，请核对后重试", status_code=409) from exc
            result = (await spec.repository.enrich(session, [saved.model_dump(mode="json")]))[0]
            if audited:
                after = await audit_snapshot(session, spec, saved.id)
                device_changes = [dict(field=f"devices.{change['record_id']}.asset_no",
                    label=f"设备资产编号（原编号 {change['before']}）", before=change['before'], after=change['after'])
                    for change in ownership_number_changes if change['entity_key'] == 'device']
                await stage_change(session, spec, current_user, existing_data, after, action,
                                   **({'extra_changes': device_changes} if device_changes else {}))
                for previous in side_effects:
                    current = await audit_snapshot(session, spec, previous['id'])
                    await stage_change(session, spec, current_user, previous, current, 'update')
                await commit_changes(transaction)
            elif entity == "classHeadTeacher" or portrait_source:
                await commit_changes(transaction)
            if ownership_number_changes:
                result['ownership_number_changes'] = ownership_number_changes
            if teacher_account_result:
                result["account_result"] = teacher_account_result
                result["account_notice"] = {"created": "教师已保存，已创建登录账号", "linked": "教师已保存，已关联现有账号", "exists": "教师已保存，保留原登录账号"}[teacher_account_result["status"]]
        if create_course_base and item_id is not None:
            from .courseware_service import sync_courseware_knowledge
            result["knowledge_sync"] = await sync_courseware_knowledge(current_user, saved.id, saved.org_id)
        return result

    async def export(self, payload: dict[str, Any], current_user: AuthenticatedUser) -> dict:
        entity = str(payload.get("entity") or "")
        if entity not in {
            "academicYear", "term", "timeSlot", "major", "teacher", "course", "teacherCourse",
            "room", "class", "classMajor", "studentMajor", "student",
        }:
            raise AppException("该页面未提供基础资料导出")
        spec = self.spec(entity)
        self.require(current_user, spec, "list")
        self.require(current_user, spec, "export")
        filters = self._coerce_filters(spec, payload)
        if entity == "studentMajor":
            filters.update(has_current_class=True, is_active=True, status_code="enrolled")
        if entity == "timeSlot" and "is_active" not in filters:
            filters["is_active"] = True
        params = EducationListQuery(keyword=payload.get("keyword") or None, **filters)
        from .base_data_repository import export_rows
        async with get_session_context() as session:
            rows = await export_rows(session, spec, params, current_user)
            if entity == "student":
                from .student_archive_export import HEADERS, build_archive_rows
                archive_rows = await build_archive_rows(session, rows, current_user)
                return {
                    "format": "student_archive",
                    "headers": list(HEADERS),
                    "list": archive_rows,
                    "total": len(archive_rows),
                }
        from .base_data_export import EXPORT_FIELDS
        fields = EXPORT_FIELDS[entity]
        return {"list": [{key: row.get(key) for key in fields} for row in rows], "total": len(rows)}

    async def delete(self, payload: dict[str, Any], current_user: AuthenticatedUser) -> dict[str, bool]:
        if payload.get("entity") == "studentMajor":
            raise AppException("此入口不删除学生；清空专业请编辑学生专业", status_code=409)
        if payload.get("entity") in {"attendanceSession", "attendanceRecord"}:
            raise AppException("考勤记录保留审计，请通过考勤修正取消缺勤", status_code=409)
        spec = self.spec(str(payload.get("entity") or ""))
        permission = self.require(current_user, spec, "delete")
        raw_id = payload.get("id")
        if not raw_id:
            raise AppException("缺少记录ID")
        from .teacher_scheduling_permissions import MANAGE
        if permission == MANAGE:
            from .teacher_scheduling_service import delete_own
            return await delete_own(spec, raw_id, current_user)
        async with get_session_context() as transaction:
            from .master_data_repository import MASTER_DATA, audit_snapshot
            from .master_data_audit import PendingCommitSession, stage_change, commit_changes
            audited = spec.key in MASTER_DATA
            session = PendingCommitSession(transaction) if audited else transaction
            try:
                if spec.key == "academicYear":
                    from .academic_period_repository import year_delete_reference
                    reference = await year_delete_reference(session, spec, raw_id, current_user)
                    if reference:
                        raise AppException(
                            f"该学年已被{reference}引用，不能删除。停用或删除关联资料也不会解除历史引用，请保留该学年",
                            status_code=409,
                        )
                from .master_data_repository import MASTER_DATA, require_deletable
                if spec.key in MASTER_DATA:
                    await require_deletable(session, spec, raw_id, current_user)
                if spec.key == "classMajor":
                    from .base_data_repository import require_unused_class_major
                    await require_unused_class_major(session, spec, raw_id, current_user, "delete")
                if spec.key == "studentEmployment":
                    from .student_archive_repository import require_no_followups
                    await require_no_followups(session, spec, str(raw_id), current_user)
                before = await audit_snapshot(session, spec, raw_id) if audited else {}
                if spec.key == 'courseOffering':
                    from .master_data_repository import remove_unused_offering_teachers
                    await remove_unused_offering_teachers(session, raw_id, before['org_id'])
                deleted = await spec.repository.delete(session, str(raw_id), current_user)
                if deleted and spec.key == "course" and "knowledge" in current_user.enabled_plugin_keys:
                    from .courseware_service import COURSE_KNOWLEDGE_OWNER
                    from app.modules.knowledge.service import release_owner_base_in_session
                    await release_owner_base_in_session(session, COURSE_KNOWLEDGE_OWNER, UUID(str(raw_id)), current_user)
                if deleted and spec.key == 'room':
                    from .lab_room_service import retire_deleted_room_archives
                    await retire_deleted_room_archives(session, UUID(str(raw_id)), UUID(str(before['org_id'])), current_user)
                if deleted and audited:
                    await stage_change(session, spec, current_user, before, {}, 'delete')
                    await commit_changes(transaction)
            except IntegrityError as exc:
                await session.rollback()
                raise AppException("该数据已被其他教务资料引用，不能删除", status_code=409) from exc
        if not deleted:
            raise AppException("记录不存在或无权访问", status_code=404)
        return {"deleted": True}

    async def student_profile(self, student_id: str, current_user: AuthenticatedUser, *,
                              include_interviews: bool = False) -> dict[str, Any]:
        self.require(current_user, self.spec("student"), "list")
        try:
            UUID(student_id)
        except ValueError as exc:
            raise AppException("学生ID格式不正确") from exc
        from .student_avatar_repository import student_avatar_urls
        from .student_repository import profile
        async with get_session_context() as session:
            result = await profile(session, student_id, current_user)
            student = result["student"]
            profile_id = UUID(student["id"])
            student["avatar_url"] = (await student_avatar_urls(session, {profile_id})).get(profile_id)
            from .student_permissions import can_manage_student_identity
            if can_manage_student_identity(current_user, UUID(student["org_id"])):
                from app.modules.masterdata.identity import masked_id_card

                student["identity_no_masked"] = await masked_id_card(session, UUID(student["party_id"]))
            if include_interviews:
                from app.modules.class_log.service import service as class_logs

                result["recent_interviews"] = await class_logs.recent_student_interviews(
                    session, current_user, UUID(student["id"]), UUID(student["org_id"]),
                )
            return result

    async def guardian_students(self, guardian_id: str, current_user):
        self.require(current_user, self.spec("guardian"), "list")
        self.require(current_user, self.spec("studentGuardian"), "list")
        try:
            UUID(guardian_id)
        except ValueError as exc:
            raise AppException("监护人ID格式不正确") from exc
        async with get_session_context() as session:
            return await self.spec("guardian").repository.associated_students(session, guardian_id, current_user)

    async def guardian_student_options(self, current_user, keyword, org_id):
        from .student_options_repository import student_options
        self.require(current_user, self.spec("studentGuardian"), "list")
        async with get_session_context() as session:
            return await student_options(session, current_user, "student_guardian:list", keyword[:128], org_id)

    async def class_knowledge_configuration(self, class_id, current_user):
        return await self._knowledge_configuration("class", class_id, "班级", current_user)

    async def course_knowledge_configuration(self, course_id, current_user):
        return await self._knowledge_configuration("course", course_id, "课程", current_user)

    async def _knowledge_configuration(self, entity, item_id, label, current_user):
        spec = self.spec(entity)
        self.require(current_user, spec, "update")
        async with get_session_context() as session:
            item = await repository.editable_record(session, spec, item_id, current_user)
            if item is None:
                raise AppException(f"{label}不存在或不在管理范围内", status_code=404)
            if "knowledge" not in current_user.enabled_plugin_keys:
                return {"enabled": False, "knowledge_base_id": None, "bases": []}
            from app.modules.knowledge.service import owner_base_configuration
            return {"enabled": True, **await owner_base_configuration(
                session, f"education.{entity}", item.id, item.org_id, current_user)}

    async def options(self, current_user: AuthenticatedUser) -> dict[str, list[dict[str, Any]]]:
        allowed = {
            key for key, spec in ENTITY_SPECS.items() if f"{spec.permission_prefix}:{LIST_ACTION}" in current_user.permissions
        }
        async with get_session_context() as session:
            data = await repository.options(session, current_user, allowed)
            if "student" in allowed:
                from app.modules.dictionary.service import service as dictionary_service

                dictionaries = await dictionary_service.options_in_session(session, ["md_ethnicity"])
                data["ethnicity"] = [
                    {"label": item["item_name"], "value": item["item_code"]}
                    for item in dictionaries["md_ethnicity"]
                ]
            return data


service = EducationService()


__all__ = ["service", "validation_message"]
