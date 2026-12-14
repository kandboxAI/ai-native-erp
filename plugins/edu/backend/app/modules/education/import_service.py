"""教务基础数据 Excel 导入：把编号、名称解析为外键后按实体规格保存。"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from app.auth.schemas import AuthenticatedUser
from app.auth.scope_filters import resolve_write_org_id
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.modules.department.models import SysDepartment
from app.modules.admission.models import AdmTeacher

from .import_excel import ARCHIVE_IMPORT_ENTITIES, IMPORT_SPECS, parse_import_workbook
from .import_relations_service import resolve_import_links
from .import_models import EducationImportError, EducationImportResult
from .insurance_policy_schemas import INSURANCE_FLAGS, InsuranceType
from .models import (
    EduAcademicYear,
    EduClass,
    EduCourse,
    EduMajor,
    EduRoom,
    EduTeacher,
    EduTimeSlot,
)
from .repository import ENTITY_SPECS, repository
from .service import service


PARTIAL_IMPORT_ENTITIES = {"academicYear", "term", "timeSlot", "major", "teacher", "course", "teacherCourse", "room", "class", "classMajor", "studentMajor"}


class EducationImportService:
    async def import_file(
        self,
        *,
        entity: str,
        content: bytes,
        filename: str,
        allow_update_existing: bool,
        current_user: AuthenticatedUser,
        org_id: UUID | None = None,
        insurance_type_codes: list[InsuranceType] | None = None,
    ) -> EducationImportResult:
        spec = ENTITY_SPECS.get(entity)
        if spec is None:
            raise AppException(f"不支持的导入类型：{entity}")
        scope_permission = self._import_permission(current_user, spec, entity)
        if entity == "guardian":
            service.require(current_user, ENTITY_SPECS["studentGuardian"], "create")
        room_types = None
        if entity == 'room':
            from app.modules.dictionary.service import service as dictionary_service
            options = await dictionary_service.options(['edu_room_type'])
            room_types = {r['item_name']: r['item_code'] for r in options.get('edu_room_type', [])}
        rows, errors = parse_import_workbook(entity, content, filename, room_types=room_types)
        insurance_roster = entity == "studentInsurance" and any(
            "insurance_purchased" in raw or "identity_no" in raw for _, raw in rows
        )
        if insurance_roster and not insurance_type_codes:
            raise AppException("按身份证导入保险名单前，请至少选择一种保险类型", status_code=422)
        insurance_flags = {INSURANCE_FLAGS[code]: True for code in (insurance_type_codes or [])}
        allow_partial = insurance_roster or entity in PARTIAL_IMPORT_ENTITIES
        result = EducationImportResult(entity=entity, rows=len(rows), errors=errors)
        if errors and (not rows or not allow_partial):
            result.failed = len({error.row for error in errors})
            return result
        if not rows:
            raise AppException("Excel 中没有可导入的数据")

        insurance_year = date.today().year
        # 监护人和身份证保险名单按授权范围匹配学生，再取学生所在校区。
        if entity == "guardian":
            org_id = None
        elif org_id is not None or not insurance_roster:
            org_id = resolve_write_org_id(
                current_user,
                org_id or current_user.org_id,
                scope_permission if entity in {"student", "studentMajor", *ARCHIVE_IMPORT_ENTITIES} else f"{spec.permission_prefix}:create",
            )

        prepared: list[tuple[int, dict[str, Any], UUID | None]] = []
        seen: set[tuple[Any, ...]] = set()
        async with get_session_context() as session:
            invalid_rows = {error.row for error in errors}
            for row_no, raw in rows:
                if row_no in invalid_rows:
                    continue
                try:
                    payload = await self._resolve(session, entity, raw, org_id)
                    import_links = payload.pop("_import_links", [])
                    if entity != "guardian":
                        payload["org_id"] = org_id
                    if entity == "studentMajor":
                        matches = await repository.find_scoped_students_by_no(session, payload.pop("student_no"), current_user, scope_permission)
                        if len(matches) != 1:
                            raise AppException("学号不存在、无权维护或不唯一，请先核对学生资料")
                        student = matches[0]
                        payload["org_id"] = student.org_id
                        payload["class_id"] = await self._id(session, EduClass, "class_no", payload.pop("class_no"), student.org_id, "班级编号", required=True)
                        payload["major_id"] = await self._id(session, EduMajor, "major_no", payload.pop("major_no"), student.org_id, "专业编号", required=True)
                        from .base_data_repository import current_student_major
                        previous = await current_student_major(session, student.id)
                        if previous is not None and not allow_update_existing:
                            raise AppException("该学生已绑定专业；如需修改，请选择允许更新已有数据")
                        identity = (student.id,)
                        if identity in seen:
                            raise AppException("导入文件中存在重复学号")
                        seen.add(identity)
                        service.require(current_user, spec, "update")
                        payload["_binding_created"] = previous is None
                        existing_id = student.id
                    elif entity == "guardian":
                        binding = self._guardian_binding(payload)
                        matches = await repository.find_scoped_students_by_no(
                            session, binding["student_no"], current_user, "student_guardian:create")
                        if not matches:
                            raise AppException(f"学号“{binding['student_no']}”不存在或无权关联")
                        if len(matches) > 1:
                            raise AppException(f"学号“{binding['student_no']}”对应多名学生，请先处理重复学号后再导入")
                        student = matches[0]
                        payload["org_id"] = student.org_id
                        spec.create_model.model_validate(payload)
                        binding["student_party_id"] = student.party_id
                        binding["org_id"] = student.org_id
                        payload["_binding"] = binding
                        guardian_key = self._guardian_key(payload)
                        identity = (*guardian_key, binding["student_no"])
                        if identity in seen:
                            raise AppException("导入文件中同一监护人重复关联了同一学号")
                        seen.add(identity)
                        mobile = str(payload.get("mobile") or "").strip()
                        existing_id = await repository.find_import_guardian(
                            session, payload, student.org_id, current_user, scope_permission, same_org=not bool(mobile))
                        link_id = None
                        if existing_id is not None:
                            link_id = await repository.find_open_guardian_link(session, existing_id, student.party_id)
                        if link_id is not None and not allow_update_existing:
                            raise AppException("该监护人已关联此学生；如需更新关系，请选择允许更新已有数据")
                        if existing_id is None:
                            service.require(current_user, spec, "create")
                        elif allow_update_existing:
                            service.require(current_user, spec, "update")
                        service.require(current_user, ENTITY_SPECS["studentGuardian"], "update" if link_id else "create")
                        binding["link_id"] = link_id
                    elif entity in ARCHIVE_IMPORT_ENTITIES:
                        if insurance_roster:
                            if not payload.pop("insurance_purchased"):
                                result.skipped += 1
                                continue
                            matches = await repository.find_import_students_by_identity(
                                session, payload.pop("identity_no"), org_id, current_user, scope_permission)
                            if len(matches) != 1:
                                raise AppException("身份证号码未匹配到唯一的可维护学生，请核对学生档案")
                            student = matches[0]
                            payload.update(
                                org_id=student.org_id,
                                insurance_year=insurance_year,
                                **insurance_flags,
                            )
                        else:
                            student_no = str(payload.pop("student_no", "") or "").strip()
                            payload.pop("student_name", None)
                            if not student_no:
                                raise AppException("请填写学号")
                            student = await repository.find_import_student_for_guardian(
                                session, student_no, org_id, current_user, scope_permission)
                            if student is None:
                                raise AppException(f"学号“{student_no}”不存在于当前学校或无权维护")
                        payload["student_id"] = student.id
                        spec.create_model.model_validate(payload)
                        identity = self._archive_identity(entity, student.id, payload)
                        if identity in seen:
                            raise AppException("导入文件中存在重复记录")
                        seen.add(identity)
                        existing_id = await repository.find_import_archive(session, entity, payload)
                        if existing_id is not None and not allow_update_existing:
                            raise AppException(self._archive_exists_message(entity))
                        service.require(current_user, spec, "update" if existing_id else "create")
                    else:
                        spec.create_model.model_validate(payload)
                        identity = tuple(payload.get(name) for name in spec.identity_fields)
                        if spec.identity_fields and identity in seen:
                            raise AppException("导入文件中存在重复记录")
                        seen.add(identity)
                        existing_id = (await repository.find_import_student(session, payload, org_id, current_user)
                            if entity == "student" else await repository.find_existing(session, spec, payload, org_id))
                        if existing_id is not None and not allow_update_existing:
                            if entity == "teacher":
                                result.skipped += 1
                                continue
                            raise AppException("数据已存在；如需覆盖，请选择允许更新已有数据")
                        service.require(current_user, spec, "update" if existing_id else "create")
                    if entity == "student" and (existing_id is None or "class_id" in payload):
                        from .student_repository import require_student_class
                        await require_student_class(session, payload, current_user, "import")
                    if entity == "student" and payload.get("identity_no"):
                        from .student_permissions import can_manage_student_identity

                        if not can_manage_student_identity(current_user, payload["org_id"]):
                            raise AppException("没有该学校或校区的身份证维护权限", 403)
                    if import_links:
                        payload["_import_links"] = import_links
                    prepared.append((row_no, payload, existing_id))
                except (AppException, ValidationError) as exc:
                    result.errors.append(EducationImportError(row=row_no, message=self._message(exc, entity)))
        if result.errors and not allow_partial:
            result.failed = len({error.row for error in result.errors})
            return result

        saved_guardians: dict[tuple[Any, ...], str] = {}
        for row_no, payload, existing_id in prepared:
            try:
                if entity == "studentMajor":
                    first = payload.pop("_binding_created")
                    await service.save({"entity": entity, "id": str(existing_id), **payload}, current_user)
                    if first:
                        result.created += 1
                    else:
                        result.updated += 1
                    continue
                if entity == "guardian":
                    await self._save_guardian_row(payload, existing_id, allow_update_existing, current_user, saved_guardians)
                else:
                    save_payload = {"entity": entity, **payload}
                    if existing_id is not None:
                        save_payload["id"] = str(existing_id)
                    import_links = save_payload.pop("_import_links", None)
                    if import_links:
                        saved = await service.save(save_payload, current_user, import_links=import_links)
                    else:
                        saved = await service.save(save_payload, current_user)
                    if entity == "teacher" and saved and saved.get("account_result"):
                        from .import_models import TeacherAccountImportResult
                        account = saved["account_result"]
                        counter = {"created": "accounts_created", "linked": "accounts_linked", "exists": "accounts_existing"}[account["status"]]
                        setattr(result, counter, getattr(result, counter) + 1)
                        result.account_results.append(TeacherAccountImportResult(row=row_no,
                            teacher_no=payload["teacher_no"], full_name=payload["full_name"], **account))
                if entity == "guardian":
                    if payload["_binding"]["link_id"] is None:
                        result.created += 1
                    else:
                        result.updated += 1
                elif existing_id is None:
                    result.created += 1
                else:
                    result.updated += 1
            except AppException as exc:
                result.errors.append(EducationImportError(row=row_no, message=exc.message))
        result.failed = len({error.row for error in result.errors})
        return result

    async def _id(self, session, table, column: str, value: Any, org_id: UUID, label: str, *, required: bool) -> UUID | None:
        if value in (None, ""):
            if required:
                raise AppException(f"{label}不能为空")
            return None
        found = await repository.lookup_id(session, table, column, value, org_id)
        if found is None:
            raise AppException(f"{label}“{value}”不存在于当前学校")
        return found

    async def _term(self, session, data: dict[str, Any], org_id: UUID) -> UUID:
        year_no = data.pop("academic_year_no", None)
        term_name = data.pop("term_name", None)
        found = await repository.term_id(session, year_no, term_name, org_id)
        if found is None:
            raise AppException(f"学期“{year_no or ''} / {term_name or ''}”不存在于当前学校")
        return found

    async def _resolve(self, session, entity: str, raw: dict[str, Any], org_id: UUID) -> dict[str, Any]:
        data = dict(raw)
        links = await resolve_import_links(session, entity, data, org_id)
        if links:
            data["_import_links"] = links
        if entity in {"major", "teacher"} and "department_no" in data:
            # ⚠️ 用部门**编号**（唯一）而不是名称（可能重名 ⇒ 匹配到别的部门）
            data["department_id"] = await self._id(
                session, SysDepartment, "department_no", data.pop("department_no", None), org_id, "所属部门编号", required=False
            )
        if entity == "term":
            data["academic_year_id"] = await self._id(
                session, EduAcademicYear, "academic_year_no", data.pop("academic_year_no", None), org_id, "学年编号", required=True
            )
        if entity == "course":
            data["major_id"] = await self._id(session, EduMajor, "major_no", data.pop("major_no", None), org_id, "专业编号", required=False)
        if entity in {"teacherCourse", "teacherScheduleProfile", "teacherUnavailable"}:
            data["teacher_id"] = await self._id(session, EduTeacher, "teacher_no", data.pop("teacher_no", None), org_id, "教师工号", required=True)
        if entity == "teacherCourse":
            data["course_id"] = await self._id(session, EduCourse, "course_no", data.pop("course_no", None), org_id, "课程编号", required=True)
        if entity == "class":
            head_no = data.pop("head_teacher_no", None)
            data["head_teacher_id"] = await repository.class_head_teacher_id_by_no(session, head_no, org_id) if head_no else None
            if head_no and not data["head_teacher_id"]:
                raise AppException("班主任工号不存在于当前学校，请填写本校或本校校区的教师工号")
            data["default_room_id"] = await self._id(
                session, EduRoom, "room_no", data.pop("default_room_no", None), org_id, "固定教室编号", required=False
            )
            if data.get("class_type_code") is None:
                data.pop("class_type_code", None)
        if entity == "classMajor":
            data["class_id"] = await self._id(session, EduClass, "class_no", data.pop("class_no", None), org_id, "班级编号", required=True)
            data["major_id"] = await self._id(session, EduMajor, "major_no", data.pop("major_no", None), org_id, "专业编号", required=True)
        if entity == "student":
            # ⚠️ 班级/招生老师都用**编号**（唯一）而不是名称（可重名）。
            # 原来按名称查「重名取创建时间最早的那条」⇒ 学生会被分到错误的班。
            class_no = data.pop("class_no", None)
            if class_no:
                data["class_id"] = await self._id(
                    session, EduClass, "class_no", class_no, org_id, "班级编号", required=True
                )
            major_no = data.pop("major_no", None)
            if major_no:
                data["major_id"] = await self._id(session, EduMajor, "major_no", major_no, org_id, "专业编号", required=True)
            teacher_no = data.pop("admissions_teacher_no", None)
            if teacher_no:
                data["admissions_teacher_id"] = await self._id(
                    session, AdmTeacher, "teacher_no", teacher_no, org_id, "招生老师工号", required=True
                )
        if entity in {"courseOffering", "teacherUnavailable", "schedulingRule"}:
            data["term_id"] = await self._term(session, data, org_id)
        if entity == "courseOffering":
            data["class_id"] = await self._id(session, EduClass, "class_no", data.pop("class_no", None), org_id, "班级编号", required=True)
            target_major_no = data.pop("target_major_no", None)
            data["class_major_id"] = None
            if target_major_no:
                major_id = await self._id(session, EduMajor, "major_no", target_major_no, org_id, "方向组专业编号", required=True)
                data["class_major_id"] = await repository.class_major_id(session, data["class_id"], major_id)
                if data["class_major_id"] is None:
                    raise AppException("所填班级尚未关联该方向组专业")
            data["course_id"] = await self._id(session, EduCourse, "course_no", data.pop("course_no", None), org_id, "课程编号", required=True)
            data["lead_teacher_id"] = await self._id(
                session, EduTeacher, "teacher_no", data.pop("lead_teacher_no", None), org_id, "主讲教师工号", required=True
            )
            data["assistant_teacher_id"] = await self._id(
                session, EduTeacher, "teacher_no", data.pop("assistant_teacher_no", None), org_id, "协助教师工号", required=False
            )
            data["fixed_room_id"] = await self._id(
                session, EduRoom, "room_no", data.pop("fixed_room_no", None), org_id, "固定场地编号", required=False
            )
        if entity == "teacherUnavailable":
            data["time_slot_id"] = await self._id(
                session, EduTimeSlot, "slot_name", data.pop("slot_name", None), org_id, "节次名称", required=True
            )
        return data

    @staticmethod
    def _guardian_key(payload: dict[str, Any]) -> tuple[str, str]:
        mobile = str(payload.get("mobile") or "").strip()
        if mobile:
            return ("mobile", mobile)
        return ("name", str(payload.get("full_name") or "").strip())

    @staticmethod
    def _guardian_binding(payload: dict[str, Any]) -> dict[str, Any]:
        student_no = str(payload.pop("student_no", "") or "").strip()
        relation_code = payload.pop("relation_code", None)
        if not student_no:
            raise AppException("请填写学号")
        if not relation_code:
            raise AppException("请填写关系")
        return {"student_no": student_no, "relation_code": relation_code}

    async def _save_guardian_row(self, payload, existing_id, allow_update, current_user, saved_guardians: dict[tuple[Any, ...], str]) -> None:
        """同一监护人的多行共用一条监护人记录，每行各写一条学生关联。"""
        binding = payload["_binding"]
        key = self._guardian_key(payload)
        guardian_fields = {name: value for name, value in payload.items() if name != "_binding"}
        # 已有监护人档案留在原组织；只有新建时才记到本次学生所在校区。
        update_fields = {name: value for name, value in guardian_fields.items() if name != "org_id"}
        guardian_id = saved_guardians.get(key)
        if guardian_id is None:
            if existing_id is None:
                saved = await service.save({"entity": "guardian", **guardian_fields}, current_user)
                guardian_id = str(saved["id"])
            else:
                guardian_id = str(existing_id)
                if allow_update:
                    await service.save({"entity": "guardian", "id": guardian_id, **update_fields}, current_user)
            saved_guardians[key] = guardian_id
        elif allow_update:
            await service.save({"entity": "guardian", "id": guardian_id, **update_fields}, current_user)
        link = {
            "entity": "studentGuardian",
            "org_id": binding["org_id"],
            "guardian_id": guardian_id,
            "student_party_id": binding["student_party_id"],
            "relation_code": binding["relation_code"],
        }
        if binding.get("link_id") is None:
            link["valid_from"] = date.today().isoformat()
        else:
            link["id"] = str(binding["link_id"])
        await service.save(link, current_user)

    @staticmethod
    def _archive_identity(entity: str, student_id: UUID, payload: dict[str, Any]) -> tuple[Any, ...]:
        if entity == "studentInsurance":
            return (student_id, payload.get("insurance_year"))
        if entity == "physicalExam":
            exam_no = str(payload.get("exam_no") or "").strip()
            return (student_id, "no", exam_no) if exam_no else (student_id, "date", payload.get("exam_date"))
        return (student_id, payload.get("type"), payload.get("company"), payload.get("start_date"))

    @staticmethod
    def _archive_exists_message(entity: str) -> str:
        if entity == "studentInsurance":
            return "该学生已登记此年度保险；如需覆盖，请选择允许更新已有数据"
        if entity == "physicalExam":
            return "该学生已有对应体检记录；如需覆盖，请选择允许更新已有数据"
        return "该学生已有对应就业记录；如需覆盖，请选择允许更新已有数据"

    @staticmethod
    def _import_permission(current_user: AuthenticatedUser, spec, entity: str) -> str:
        """监护人和学生档案导入同时接受导入权限和新增权限，已有账号无需重新授权即可使用。"""
        from .student_major_service import permission_for
        import_key = permission_for(spec, "import", current_user.permissions)
        if import_key in current_user.permissions:
            return import_key
        create_key = f"{spec.permission_prefix}:create"
        if entity in {"guardian", *ARCHIVE_IMPORT_ENTITIES} and create_key in current_user.permissions:
            return create_key
        raise AppException(f"缺少权限：{import_key}", status_code=403)

    @staticmethod
    def _message(exc: AppException | ValidationError, entity: str) -> str:
        if isinstance(exc, AppException):
            return exc.message
        from app.core.validation import format_validation_errors
        return format_validation_errors(exc.errors(), {c.field: c.label for c in IMPORT_SPECS[entity][1]})


import_service = EducationImportService()


__all__ = ["import_service"]
