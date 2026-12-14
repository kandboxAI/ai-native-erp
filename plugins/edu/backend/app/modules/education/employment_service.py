"""就业/升学统计业务：去向登记、材料审核、跟进闭环、统计与导出。

就业率口径（#7 已确认）：**灵活就业计入就业率**；口径集中在 EMPLOYED_TYPES，便于后续调整。
"""

import csv
import io
import math
from pathlib import Path
from uuid import UUID

from app.auth.data_scope import DATA_SCOPE_ALL, DATA_SCOPE_ORGANIZATION, effective_data_scope
from app.modules.education.settings import get_settings
from app.core.exceptions import AppException
from app.framework.db.list_sorting import sort_list_records
from app.framework.datetime_local import format_display_datetime, local_now
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context

from . import attachment_bridge
from .attachment_bridge import BUSINESS_EMPLOYMENT, SCENE_EMPLOYMENT_EVIDENCE
from .employment_models import EduEmploymentEvidence, EduEmploymentExportLog, EduEmploymentFollowup
from .employment_repository import employment_repository as repo
from .employment_storage import delete as delete_legacy_file
from .employment_storage import resolve_path as resolve_legacy_path
from .evaluation_support import parse_uuid
from .student_archive_models import EduStudentEmployment

PERM_VIEW = "education:employment:view"
PERM_MANAGE = "education:employment:manage"
PERM_REGISTER = "education:employment:register"
PERM_REVIEW = "education:employment:review"
PERM_EXPORT = "education:employment:export"
PERM_RECTIFY = "education:employment:rectify"

# 计入"就业"的去向（含灵活就业与创业）
EMPLOYED_TYPES = {"employed", "flexible", "entrepreneurship"}

DESTINATION_LABELS = {
    "employed": "就业",
    "further_study": "升学",
    "flexible": "灵活就业",
    "entrepreneurship": "自主创业",
    "unemployed": "待业",
    "not_seeking": "暂不就业",
}
MATERIAL_STATUS_LABELS = {"none": "未提交", "submitted": "待审核", "approved": "已通过", "rejected": "已驳回"}
FOLLOWUP_TYPE_LABELS = {
    "superior_check": "上级核查",
    "phone_follow_up": "电话回访",
    "onsite_follow_up": "实地回访",
}
FOLLOWUP_STATUS_LABELS = {
    "pending_visit": "待回访",
    "rectifying": "整改中",
    "corrected": "已整改",
    "verified": "已核实",
}

EVIDENCE_EXTENSIONS = {".pdf", ".doc", ".docx", ".jpg", ".jpeg", ".png", ".xlsx", ".xls", ".zip"}


def size_label(size: int | None) -> str:
    if not size:
        return ""
    if size < 1024:
        return f"{size} B"
    if size < 1024 * 1024:
        return f"{math.ceil(size / 1024)} KB"
    return f"{size / 1024 / 1024:.1f} MB"


def _sees_all_classes(user) -> bool:
    """当前用户是否可见**全校**毕业生名单。

    按角色上配置的数据范围（`data_scope_code`）判断，不在代码里判断角色编号：
    全校/全部 → 教务科（organization）、管理员与校领导（all）；
    关联范围（related/self）→ 只看自己任班主任的班级。
    """
    scope = effective_data_scope(PERM_VIEW, getattr(user, "permission_scopes", None))
    if scope is None:
        scope = getattr(user, "data_scope_code", None)
    return scope in (DATA_SCOPE_ALL, DATA_SCOPE_ORGANIZATION)


def _class_option(row) -> dict:
    """(id, name, cohort, major, department, majors) → 前端班级选项。majors 是该班学生的学籍专业。"""
    class_id, class_name, class_cohort, major_name, department_name, majors = row
    return {
        "id": str(class_id),
        "name": class_name,
        "cohort": class_cohort,
        "major": major_name or "",
        "majors": list(majors or []),
        "department": department_name or "",
    }


class EmploymentService:
    # ───────── 选项与统计 ─────────
    async def options(self, user, cohort: int | None = None):
        async with get_session_context() as session:
            cohorts = await repo.cohorts(session)
            majors = await repo.majors(session, cohort)
            classes = await repo.classes(session, cohort)
            scope_all = _sees_all_classes(user)
            # 非全校范围（班主任/任课教师）按真实班主任任职推导可见班级
            scope_classes = classes if scope_all else await repo.head_teacher_classes(session, user)
        return {
            "cohorts": cohorts,
            "majors": [{"id": str(major_id), "name": name} for major_id, name in majors],
            "classes": [_class_option(row) for row in classes],
            # 当前用户的数据范围：true = 全校（教务科/管理员/校领导），false = 仅所带班级
            "scopeAll": scope_all,
            "scopeClasses": [_class_option(row) for row in scope_classes],
            "destinations": [{"code": code, "name": name} for code, name in DESTINATION_LABELS.items()],
            "followupTypes": [{"code": code, "name": name} for code, name in FOLLOWUP_TYPE_LABELS.items()],
            "followupStatuses": [{"code": code, "name": name} for code, name in FOLLOWUP_STATUS_LABELS.items()],
            "canManage": PERM_MANAGE in (user.permissions or []),
            "canRegister": bool({PERM_MANAGE, PERM_REGISTER} & set(user.permissions or [])),
            "canReview": PERM_REVIEW in (user.permissions or []),
        }

    async def stats(self, user, cohort: int | None = None):
        async with get_session_context() as session:
            counts = await repo.destination_counts(session, cohort)
            # 分母 = 该届别毕业生总数（来自在班学生名单），而非已登记记录数
            total = await repo.roster_count(session, cohort)
        registered = sum(counts.values())
        employed = sum(counts.get(code, 0) for code in EMPLOYED_TYPES)
        further = counts.get("further_study", 0)
        unemployed = counts.get("unemployed", 0)
        not_seeking = counts.get("not_seeking", 0)

        def rate(value: int) -> float:
            return round(value * 100 / total, 1) if total else 0.0

        return {
            "total": total,
            "registered": registered,
            "unregistered": max(total - registered, 0),
            "employed": employed,
            "furtherStudy": further,
            "unemployed": unemployed,
            "notSeeking": not_seeking,
            "employmentRate": rate(employed),
            "furtherStudyRate": rate(further),
            "breakdown": [{"code": code, "name": DESTINATION_LABELS.get(code, code), "count": counts.get(code, 0)} for code in DESTINATION_LABELS],
            "flexibleIncludedInRate": True,
        }

    # ───────── 学生去向 ─────────
    async def _scope_class_ids(self, session, user) -> list[UUID] | None:
        """数据范围：None = 全校可见；否则只返回当前用户任班主任的班级 id。"""
        if _sees_all_classes(user):
            return None
        return [row[0] for row in await repo.head_teacher_classes(session, user)]

    async def list_students(self, params, user):
        """毕业生名单：在班学生左连就业登记，**未登记去向的学生也会返回**。

        教务科/管理员可见全校；班主任按 `edu_class_head_teacher` 任职只看到所带班级。
        """
        async with get_session_context() as session:
            scope_class_ids = await self._scope_class_ids(session, user)
            rows = await repo.roster(session, params, scope_class_ids)
            employment_ids = [row[3].id for row in rows if row[3] is not None]
            evidence = await repo.evidence(session, employment_ids)
            items = [
                self._roster_item(
                    student,
                    person,
                    klass,
                    employment,
                    major_name,
                    department_name,
                    evidence.get(employment.id, []) if employment is not None else [],
                )
                for student, person, klass, employment, major_name, department_name in rows
            ]
        total = len(items)
        start = (params.page - 1) * params.page_size
        page_items = sort_list_records(items)[start : start + params.page_size]
        employed = sum(1 for item in items if item["destinationType"] in EMPLOYED_TYPES)
        summary = {
            "total": total,
            "registered": sum(1 for item in items if item["registered"]),
            "unregistered": sum(1 for item in items if not item["registered"]),
            "employed": employed,
            "employmentRate": round(employed * 100 / total, 1) if total else 0.0,
            "pendingReview": sum(1 for item in items if item["materialStatus"] == "submitted"),
        }
        return {"list": page_items, "total": total, "page": params.page, "pageSize": params.page_size, "summary": summary}

    async def upsert_student(self, payload, user):
        student_id = parse_uuid(payload.student_id, "学生")
        async with get_session_context() as session, session.begin():
            await self._require_registration_scope(session, student_id, user)
            student_row = await repo.student_row(session, student_id)
            if not student_row:
                raise AppException("学生不存在", 404)
            student, person = student_row
            record = await repo.employment_of_student(session, student_id)
            if record is None:
                record = EduStudentEmployment(
                    org_id=student.org_id,
                    student_id=student_id,
                    type="employment",
                    company=payload.employer_or_school or "待完善",
                    position=payload.position_major,
                    start_date=local_now().date(),
                    status="active",
                    created_by=user.user_id,
                    updated_by=user.user_id,
                )
                await repo.add(session, record)
            record.destination_type_code = payload.destination_type_code
            record.employer_or_school = payload.employer_or_school
            record.company = (payload.employer_or_school or record.company or "待完善")[:128]
            record.position_major = payload.position_major
            record.position = payload.position_major
            record.industry = payload.industry
            record.region = payload.region
            record.organization_type = payload.organization_type
            record.monthly_salary = payload.monthly_salary
            record.phone = payload.phone
            if payload.cohort is not None:
                record.cohort = payload.cohort
            record.confirm_status_code = "confirmed"
            record.confirm_at = utc_now()
            if await repo.evidence_count(session, record.id):
                self._mark_materials_submitted(record, user)
            else:
                record.material_status_code = "none"
                record.submitted_at = record.submitted_by = None
                record.review_note = record.reviewed_at = record.reviewed_by = None
            record.updated_by = user.user_id
            session.add(record)
        return await self._student_detail(str(record.id), user)

    @staticmethod
    def _mark_materials_submitted(record, user):
        """每次提交均重新审核，包括沿用已有材料修改去向的情况。"""
        record.material_status_code = "submitted"
        record.submitted_at = utc_now()
        record.submitted_by = user.user_id
        record.review_note = None
        record.reviewed_at = None
        record.reviewed_by = None

    async def review_material(self, employment_id, payload, user):
        if PERM_REVIEW not in user.permissions:
            raise AppException("没有审核就业材料的权限", 403)
        async with get_session_context() as session, session.begin():
            record = await repo.employment(session, parse_uuid(employment_id, "就业记录"))
            if not record:
                raise AppException("就业记录不存在", 404)
            contexts = await repo.followup_student_contexts(session, {record.student_id}, user, PERM_REVIEW)
            if record.student_id not in contexts:
                raise AppException("无权审核该学生的就业材料", 403)
            record.material_status_code = payload.material_status_code
            record.review_note = payload.review_note
            record.reviewed_at = utc_now()
            record.reviewed_by = user.user_id
            record.updated_by = user.user_id
            session.add(record)
        return await self._student_detail(str(record.id), user)

    # ───────── 证据材料 ─────────
    async def _require_registration_scope(self, session, student_id, user):
        permission = PERM_MANAGE if PERM_MANAGE in user.permissions else PERM_REGISTER
        if permission not in user.permissions:
            raise AppException("没有登记就业去向的权限", 403)
        context = await repo.followup_student_contexts(session, {student_id}, user, permission)
        if student_id not in context:
            raise AppException("只能维护授权范围内学生的就业去向及材料", 403)
        if permission == PERM_REGISTER and not await repo.is_head_teacher_student(session, student_id, user):
            raise AppException("只能登记本人所带班级学生的就业去向及材料", 403)

    async def add_evidence(self, employment_id, files, user):
        if not files:
            raise AppException("请至少选择一个材料文件")
        stored_ids: list[UUID] = []
        try:
            async with get_session_context() as session, session.begin():
                record = await repo.employment(session, parse_uuid(employment_id, "就业记录"))
                if not record:
                    raise AppException("就业记录不存在", 404)
                await self._require_registration_scope(session, record.student_id, user)
                max_bytes = get_settings().employment_max_file_size_mb * 1024 * 1024
                sort_no = await repo.evidence_count(session, record.id)
                for upload in files:
                    filename = Path(upload.filename or "").name
                    extension = Path(filename).suffix.lower()
                    if extension not in EVIDENCE_EXTENSIONS:
                        raise AppException(f"不支持的就业材料类型：{extension or '无扩展名'}")
                    stored = await attachment_bridge.store(
                        session,
                        scene_code=SCENE_EMPLOYMENT_EVIDENCE,
                        business_type_code=BUSINESS_EMPLOYMENT,
                        business_id=record.id,
                        upload=upload,
                        max_bytes=max_bytes,
                        user=user,
                        org_id=record.org_id,
                    )
                    stored_ids.append(stored.file_id)
                    sort_no += 1
                    await repo.add(
                        session,
                        EduEmploymentEvidence(
                            org_id=record.org_id,
                            employment_id=record.id,
                            file_id=stored.file_id,
                            original_file_name=stored.file_name,
                            extension=extension,
                            content_type=stored.content_type,
                            file_size=stored.size,
                            checksum_sha256=stored.sha256,
                            sort_no=sort_no,
                            created_by=user.user_id,
                            updated_by=user.user_id,
                        ),
                    )
                self._mark_materials_submitted(record, user)
                record.updated_by = user.user_id
                session.add(record)
        except Exception:
            await attachment_bridge.safe_discard(stored_ids, user)
            raise
        return await self._student_detail(employment_id, user)

    async def delete_evidence(self, employment_id, evidence_id, user):
        stored_file_id: UUID | None = None
        legacy_key: str | None = None
        async with get_session_context() as session, session.begin():
            record = await repo.employment(session, parse_uuid(employment_id, "就业记录"))
            if not record:
                raise AppException("就业记录不存在", 404)
            await self._require_registration_scope(session, record.student_id, user)
            item = await repo.evidence_item(session, parse_uuid(evidence_id, "材料"))
            if not item or item.employment_id != record.id:
                raise AppException("就业材料不存在", 404)
            stored_file_id = item.file_id
            legacy_key = item.file_storage_key
            await session.delete(item)
        await attachment_bridge.purge(stored_file_id)
        if legacy_key:
            delete_legacy_file(legacy_key)
        return await self._student_detail(employment_id, user)

    async def download_evidence(self, employment_id, evidence_id, user):
        async with get_session_context() as session:
            record = await repo.employment(session, parse_uuid(employment_id, "就业记录"))
            if not record:
                raise AppException("就业记录不存在", 404)
            contexts = await repo.followup_student_contexts(session, {record.student_id}, user, PERM_VIEW)
            if record.student_id not in contexts:
                raise AppException("无权查看该学生的佐证材料", 403)
            item = await repo.evidence_item(session, parse_uuid(evidence_id, "材料"))
            if not item or item.employment_id != record.id:
                raise AppException("就业材料不存在", 404)
            url = await attachment_bridge.signed_url(session, item.file_id)
            if url:
                return url, None, item.original_file_name, item.content_type
            if not item.file_storage_key:
                raise AppException("就业材料文件不存在", 404)
            path = resolve_legacy_path(item.file_storage_key)
            if not path.is_file():
                raise AppException("就业材料文件不存在", 404)
            return None, path, item.original_file_name, item.content_type

    # ───────── 跟进 ─────────
    async def list_followups(self, user):
        async with get_session_context() as session:
            rows = await repo.followups(session,user=user)
            students = await repo.followup_student_contexts(session,{row.student_id for row in rows},user)
            names = await repo.user_names(session,{row.verified_by for row in rows})
            return [self._followup_item(row, students.get(row.student_id), names) for row in rows]

    async def followup_destination(self, followup_id, user):
        """从有权读取的回访任务定位该学生当前的去向，不依赖名单分页和筛选。"""
        async with get_session_context() as session:
            followup = await repo.followup(session, parse_uuid(followup_id, "跟进记录"), user=user)
            if not followup:
                raise AppException("回访记录不存在或无权查看", 404)
            contexts = await repo.followup_student_contexts(session, {followup.student_id}, user, PERM_VIEW)
            context = contexts.get(followup.student_id)
            if not context:
                raise AppException("无权查看该学生的去向登记", 403)
            employment = await repo.employment_of_student(session, followup.student_id)
            if not employment:
                raise AppException("该学生尚未登记去向，请先完成去向登记", 404)
            employment_id = str(employment.id)
        result = await self._student_detail(employment_id, user)
        result.update(registered=True, studentNo=context[0].student_no,
            studentName=context[1].full_name if context[1] and context[1].full_name else context[0].student_no,
            className=context[2] or "", major=context[3] or "")
        return result

    async def create_followup(self, payload, user):
        student_id = parse_uuid(payload.student_id, "学生")
        async with get_session_context() as session, session.begin():
            student_row = (await repo.followup_student_contexts(session,{student_id},user,PERM_MANAGE)).get(student_id)
            if not student_row:
                raise AppException("学生不存在", 404)
            student, _person = student_row[:2]
            if payload.status_code != "pending_visit":
                raise AppException("新增回访应从待回访开始，请登记结果后推进流程")
            record = EduEmploymentFollowup(
                org_id=student.org_id,
                student_id=student_id,
                cohort=payload.cohort,
                followup_type_code=payload.followup_type_code,
                method=payload.method,
                contact=payload.contact,
                planned_at=payload.planned_at,
                completed_at=payload.completed_at,
                result=payload.result,
                issue=payload.issue,
                rectification=payload.rectification,
                deadline=payload.deadline,
                status_code=payload.status_code,
                owner_name=payload.owner,
                created_by=user.user_id,
                updated_by=user.user_id,
            )
            await repo.add(session, record)
        return await self._followup_detail(str(record.id), user)

    async def patch_followup(self, followup_id, payload, user):
        target = payload.status_code
        is_return = payload.return_reason is not None
        if is_return and target != "rectifying":
            raise AppException("打回原因仅用于回访复核打回整改")
        permission = PERM_REVIEW if is_return or target == "verified" else PERM_RECTIFY if target == "corrected" else PERM_MANAGE
        if permission not in user.permissions:
            raise AppException(f"缺少权限：{permission}",status_code=403)
        async with get_session_context() as session, session.begin():
            record = await repo.followup(session, parse_uuid(followup_id, "跟进记录"),user=user,permission=permission)
            if not record:
                raise AppException("跟进记录不存在", 404)
            transitions={"pending_visit":{"rectifying","verified"},"rectifying":{"corrected"},"corrected":{"verified","rectifying"},"verified":set()}
            if target not in transitions.get(record.status_code,set()):
                raise AppException("当前回访状态不允许该操作，请刷新后重试",status_code=409)
            if target == "rectifying" and record.status_code == "corrected":
                if not is_return or not payload.return_reason.strip():
                    raise AppException("请填写打回整改原因")
                if payload.model_fields_set - {"status_code", "return_reason"}:
                    raise AppException("打回整改仅允许填写原因，不能修改原检查结果或教师整改说明", status_code=403)
                record.return_reason = payload.return_reason.strip()
                record.verified_at = record.verified_by = None
            elif is_return:
                raise AppException("只有待复核的整改记录可以打回", status_code=409)
            if target == "corrected":
                if not (payload.rectification or "").strip():
                    raise AppException("请填写整改情况")
                if payload.model_fields_set - {"status_code","rectification","completed_at"}:
                    raise AppException("整改入口仅允许填写整改情况，不能修改检查结果",status_code=403)
            if target == "rectifying" and (not (payload.issue or record.issue) or not (payload.deadline or record.deadline)):
                raise AppException("存在问题时请填写问题及整改期限")
            if payload.status_code is not None:
                record.status_code = payload.status_code
                if payload.status_code == "verified":
                    record.verified_at = utc_now()
                    record.verified_by = user.user_id
            if payload.result is not None:
                record.result = payload.result
            if payload.issue is not None:
                record.issue = payload.issue
            if payload.rectification is not None:
                record.rectification = payload.rectification
            if payload.deadline is not None:
                record.deadline = payload.deadline
            if payload.completed_at is not None:
                record.completed_at = payload.completed_at
            if payload.owner is not None:
                record.owner_name = payload.owner
            record.updated_by = user.user_id
            session.add(record)
        return await self._followup_detail(str(record.id), user)

    # ───────── 导出 ─────────
    async def list_exports(self, user):
        async with get_session_context() as session:
            rows = await repo.export_logs(session,user=user)
            names = await repo.user_names(session,{row.exported_by for row in rows})
            return [self._export_item(row,names) for row in rows]

    async def create_export(self, payload, user):
        """导出当前筛选范围内的**毕业生名单**（含未登记去向的行）。"""
        params = type(
            "Q",
            (),
            {
                "keyword": None,
                "cohort": payload.cohort,
                "major": getattr(payload, "major", None),
                "destination_type": None,
                "material_status": payload.material_status,
                "class_id": getattr(payload, "class_id", None),
            },
        )()
        async with get_session_context() as session:
            scope_class_ids = await self._scope_class_ids(session, user)
            rows = await repo.roster(session, params, scope_class_ids)
        buffer = io.StringIO()
        writer = csv.writer(buffer)
        writer.writerow([
            "学号", "姓名", "毕业届", "班级", "专业", "系部", "登记状态", "毕业去向",
            "单位/院校", "岗位/专业", "行业", "地区", "单位性质", "月薪", "材料状态",
        ])
        for student, person, klass, employment, major_name, department_name in rows:
            registered = employment is not None
            destination = (employment.destination_type_code or "") if registered else ""
            writer.writerow([
                student.student_no if student else "",
                person.full_name if person and person.full_name else "",
                klass.cohort if klass and klass.cohort else "",
                klass.class_name if klass else "",
                major_name or "",
                department_name or "",
                "已登记" if registered else "未登记",
                DESTINATION_LABELS.get(destination, destination) if registered else "未登记",
                (employment.employer_or_school or "") if registered else "",
                (employment.position_major or "") if registered else "",
                (employment.industry or "") if registered else "",
                (employment.region or "") if registered else "",
                (employment.organization_type or "") if registered else "",
                float(employment.monthly_salary) if registered and employment.monthly_salary is not None else "",
                MATERIAL_STATUS_LABELS.get((employment.material_status_code or "none") if registered else "none", ""),
            ])
        content = ("\ufeff" + buffer.getvalue()).encode("utf-8")
        filename = f"就业升学统计-{local_now():%Y%m%d%H%M%S}.csv"
        async with get_session_context() as session, session.begin():
            log = EduEmploymentExportLog(
                org_id=user.org_id,
                file_name=filename,
                scope=payload.scope,
                row_count=len(rows),
                exported_at=utc_now(),
                exported_by=user.user_id,
                created_by=user.user_id,
                updated_by=user.user_id,
            )
            await repo.add(session, log)
            names = await repo.user_names(session,{user.user_id})
        return content, filename, self._export_item(log,names)

    # ───────── 详情与 DTO ─────────
    async def _student_detail(self, employment_id, user):
        async with get_session_context() as session:
            row = await repo.employment_detail_row(session, parse_uuid(employment_id, "就业记录"))
            if not row:
                raise AppException("就业记录不存在", 404)
            evidence = (await repo.evidence(session, [row[0].id])).get(row[0].id, [])
        return self._student_item(*row, evidence)

    async def _followup_detail(self, followup_id, user):
        async with get_session_context() as session:
            record = await repo.followup(session, parse_uuid(followup_id, "跟进记录"),user=user)
            if not record:
                raise AppException("跟进记录不存在", 404)
            student = (await repo.followup_student_contexts(session,{record.student_id},user)).get(record.student_id)
            names = await repo.user_names(session,{record.verified_by})
        return self._followup_item(record, student,names)

    def _student_item(self, employment, student, person, klass, major, department, evidence) -> dict:
        return {
            "id": str(employment.id),
            "studentId": str(employment.student_id),
            "cohort": f"{employment.cohort}届" if employment.cohort else "",
            "department": department.department_name if department else "",
            "major": major.major_name if major else "",
            "className": klass.class_name if klass else "",
            "teacherAccount": "",
            "studentNo": student.student_no if student else "",
            "studentName": (person.full_name if person and person.full_name else (student.student_no if student else "")),
            "phone": employment.phone or "",
            "destinationType": employment.destination_type_code or "",
            "destinationLabel": DESTINATION_LABELS.get(employment.destination_type_code or "", ""),
            "companySchool": employment.employer_or_school or "",
            "positionMajor": employment.position_major or "",
            "industry": employment.industry or "",
            "region": employment.region or "",
            "organizationType": employment.organization_type or "",
            "monthlySalary": float(employment.monthly_salary) if employment.monthly_salary is not None else None,
            "confirmedAt": format_display_datetime(employment.confirm_at) or "",
            "materials": [
                {
                    "id": str(item.id),
                    "name": item.original_file_name,
                    "sizeLabel": size_label(item.file_size),
                    "uploadedAt": format_display_datetime(item.created_at) or "",
                    "uploadedBy": "",
                }
                for item in evidence
            ],
            "materialStatus": employment.material_status_code or "none",
            "submittedAt": format_display_datetime(employment.submitted_at) or "",
            "submittedBy": "",
            "reviewedAt": format_display_datetime(employment.reviewed_at) or "",
            "reviewedBy": "",
            "reviewNote": employment.review_note or "",
        }

    def _roster_item(self, student, person, klass, employment, major_name, department_name, evidence) -> dict:
        """名单行 DTO：`employment` 可能为 None（未登记去向）。

        - `registered=false` 时 `id` 为空字符串，前端据此走"登记去向"而不是"编辑/审核"。
        - 专业、部门来自该生当前学籍专业，不跟随班级主专业。
        """
        registered = employment is not None
        destination = (employment.destination_type_code or "") if registered else ""
        materials = [
            {
                "id": str(item.id),
                "name": item.original_file_name,
                "sizeLabel": size_label(item.file_size),
                "uploadedAt": format_display_datetime(item.created_at) or "",
                "uploadedBy": "",
            }
            for item in evidence
        ]
        return {
            "id": str(employment.id) if registered else "",
            "studentId": str(student.id),
            "registered": registered,
            "cohort": f"{klass.cohort}届" if klass and klass.cohort else "",
            "department": department_name or "",
            "major": major_name or "",
            "className": klass.class_name if klass else "",
            "teacherAccount": "",
            "studentNo": student.student_no or "",
            "studentName": (
                person.full_name if person and person.full_name else (student.student_no or "")
            ),
            "phone": (employment.phone or "") if registered else "",
            "destinationType": destination,
            "destinationLabel": DESTINATION_LABELS.get(destination, "") if registered else "未登记",
            "companySchool": (employment.employer_or_school or "") if registered else "",
            "positionMajor": (employment.position_major or "") if registered else "",
            "industry": (employment.industry or "") if registered else "",
            "region": (employment.region or "") if registered else "",
            "organizationType": (employment.organization_type or "") if registered else "",
            "monthlySalary": (
                float(employment.monthly_salary)
                if registered and employment.monthly_salary is not None
                else None
            ),
            "confirmedAt": (format_display_datetime(employment.confirm_at) or "") if registered else "",
            "materials": materials,
            "materialStatus": (employment.material_status_code or "none") if registered else "none",
            "submittedAt": (format_display_datetime(employment.submitted_at) or "") if registered else "",
            "submittedBy": "",
            "reviewedAt": (format_display_datetime(employment.reviewed_at) or "") if registered else "",
            "reviewedBy": "",
            "reviewNote": (employment.review_note or "") if registered else "",
        }

    def _followup_item(self, row, student_row, names=None) -> dict:
        student, person = (student_row[:2] if student_row else (None, None))
        return {
            "id": str(row.id),
            "studentId": str(row.student_id),
            "studentNo": student.student_no if student else "",
            "studentName": (person.full_name if person and person.full_name else (student.student_no if student else "")),
            "major": student_row[3] or "" if student_row and len(student_row)>3 else "",
            "className": student_row[2] or "" if student_row and len(student_row)>2 else "",
            "type": row.followup_type_code,
            "typeLabel": FOLLOWUP_TYPE_LABELS.get(row.followup_type_code, row.followup_type_code),
            "method": row.method or "",
            "contact": row.contact or "",
            "plannedAt": row.planned_at.isoformat() if row.planned_at else "",
            "completedAt": row.completed_at.isoformat() if row.completed_at else "",
            "result": row.result or "",
            "issue": row.issue or "",
            "rectification": row.rectification or "",
            "returnReason": row.return_reason or "",
            "deadline": row.deadline.isoformat() if row.deadline else "",
            "status": row.status_code,
            "statusLabel": FOLLOWUP_STATUS_LABELS.get(row.status_code, row.status_code),
            "owner": row.owner_name or "",
            "verifiedAt": format_display_datetime(row.verified_at) or "",
            "verifiedBy": (names or {}).get(row.verified_by,""),
        }

    def _export_item(self, row, names=None) -> dict:
        return {
            "id": str(row.id),
            "fileName": row.file_name,
            "exportedAt": format_display_datetime(row.exported_at) or "",
            "exportedBy": (names or {}).get(row.exported_by,""),
            "rowCount": row.row_count,
            "scope": row.scope or "",
        }


employment_service = EmploymentService()
