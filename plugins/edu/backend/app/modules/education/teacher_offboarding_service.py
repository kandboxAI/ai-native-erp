"""离职交接业务：建档（自动生成固定手续与数据交接模板）、办理、接任确认与导出。

归属教务科（#5 已确认）。状态由三类交接的完成度自动推导（与前端 syncOffboardingStatus 一致）。
"""

import hashlib
import json
from decimal import Decimal

from app.auth.scope_filters import ensure_org_access
from app.core.exceptions import AppException
from app.framework.datetime_local import format_display_datetime, local_now
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.asset_management.handover_service import handover_service as asset_handover_service
from app.modules.user_profile.service import service as user_profile_service

from .evaluation_support import parse_uuid
from .teacher_offboarding_models import (
    EduOffboardingAssetCheck,
    EduOffboardingHandoverItem,
    EduOffboardingProcedure,
    EduTeacherOffboarding,
)
from .teacher_offboarding_repository import teacher_offboarding_repository as repo

PERM_VIEW = "education:offboarding:view"
PERM_APPLY = "education:offboarding:apply"
PERM_MANAGE = "education:offboarding:manage"
PERM_REVIEW = "education:offboarding:review"

STATUS_LABELS = {
    "pending": "待交接",
    "handing_over": "交接中",
    "awaiting_receipt": "待接收",
    "completed": "已完成",
}
PROCEDURE_STATUS_LABELS = {"pending": "待办理", "done": "已完成"}
ACCOUNT_PROCEDURE = "账号停用"
DATA_STATUS_LABELS = {"pending": "待移交", "awaiting": "待接收", "received": "已接收"}
ASSET_STATUS_LABELS = {
    "pending": "待处理",
    "awaiting": "待接收",
    "rejected": "已拒收",
    "received": "已接收",
    "returned": "已归还",
}
DISPOSITION_LABELS = {
    "transfer_teacher": "移交接任教师",
    "return_logistics": "退回后勤",
    "transfer": "移交接任教师",
    "return": "归还学校",
}

# 固定手续模板（与前端 procedureItems 完全一致）
DEFAULT_PROCEDURES = [
    ("工作交接", "所属部门"),
    ("财务结清", "财务处"),
    ("资产处理", "资产管理员"),
    (ACCOUNT_PROCEDURE, "信息中心"),
    ("人事手续", "人事处"),
]

# 数据交接模板（课程统计教师课程能力关联，其余数量仍为待接入占位）
DATA_TEMPLATES = [
    ("班级", "负责班级", "个"),
    ("学生", "在读学生及跟进记录", "人"),
    ("课程", "教师课程能力记录", "门"),
    ("教学资料", "教案、课件与题库", "份"),
    ("待办事项", "未完成教学待办", "项"),
]


class TeacherOffboardingService:
    async def _account_states(self, session, records, user):
        bindings = await repo.teacher_account_user_ids(session, [record.teacher_id for record in records])
        availability = await user_profile_service.login_availability(
            session, user.tenant_id, list(set(bindings.values())),
        )
        return {
            teacher_id: "active" if availability[user_id] else "disabled"
            for teacher_id, user_id in bindings.items() if user_id in availability
        }

    @staticmethod
    def _procedure_status(ob, procedure, account_state):
        if procedure.item_name != ACCOUNT_PROCEDURE or account_state is None:
            return procedure.status_code
        if account_state == "missing":
            return "done"
        if ob.submitted_at is not None:
            return procedure.status_code
        if account_state == "active" or procedure.status_code == "reopened":
            return "pending"
        return "done"

    async def _update_account_procedure(self, session, ob, procedure, status, user):
        if procedure is None or ob.submitted_at is not None:
            raise AppException("当前交接单不能修改账号停用手续", 409)
        auth_user_id = None
        if status == "done":
            bindings = await repo.teacher_account_user_ids(session, [ob.teacher_id])
            linked_user_id = bindings.get(ob.teacher_id)
            if linked_user_id:
                auth_user_id = await user_profile_service.disable_linked_user_in_session(
                    session, linked_user_id, user, permission_key=PERM_MANAGE,
                )
            # 与用户删除保持相同锁顺序。绑定在停用期间变化时，整笔操作回滚。
            locked_bindings = await repo.teacher_account_user_ids(session, [ob.teacher_id], lock=True)
            if locked_bindings.get(ob.teacher_id) != linked_user_id:
                raise AppException("教师关联的账号已变更，请刷新后重新办理", 409)
        procedure.status_code = "done" if status == "done" else "reopened"
        procedure.done_at = utc_now() if status == "done" else None
        procedure.done_by = user.user_id if status == "done" else None
        procedure.updated_at, procedure.updated_by = utc_now(), user.user_id
        session.add(procedure)
        return auth_user_id

    async def _asset_org_ids(self, session, ob, user, permission=PERM_MANAGE):
        org_ids = await repo.asset_org_ids(session, ob.org_id)
        for org_id in org_ids:
            try:
                ensure_org_access(user, org_id, permission)
            except AppException as exc:
                raise AppException("核对学校及校区资产需要相应组织的数据权限，请由覆盖全校范围的办理人操作", 403) from exc
        return org_ids

    async def _all_assets(self, session, ob, user, *, logistics=False):
        result = []
        for org_id in await self._asset_org_ids(session, ob, user):
            if logistics:
                ensure_org_access(user, org_id, "asset_handover:manage")
            result.extend(await asset_handover_service.offboarding_assets(session, org_id, ob.teacher_user_id))
        return result

    async def _asset_details(self, session, ob, user):
        details = await asset_handover_service.source_details(session, "teacher_offboarding", ob.id, user)
        # 指定交出人/接任人沿用来源单据的本人关系；其他查看人逐组织校验。
        if user.user_id not in {ob.teacher_user_id, ob.receiver_user_id}:
            for detail in details:
                ensure_org_access(user, parse_uuid(detail["org_id"], "资产所属组织"), PERM_VIEW)
        return details

    async def _ensure_asset_handovers(self, session, ob, department_id, user, *, refresh=False):
        org_ids = await self._asset_org_ids(session, ob, user)
        existing = await asset_handover_service.source_records(session, "teacher_offboarding", ob.id, lock=True)
        if any(row.org_id not in org_ids for row in existing):
            raise AppException("已有资产单所属组织已不在当前学校范围，请先核实组织变更", 409)
        handovers = []
        for org_id in org_ids:
            handover = await asset_handover_service.ensure_for_teacher_offboarding(
                session, source_id=ob.id, org_id=org_id,
                transferor_user_id=ob.teacher_user_id, transferor_name=ob.teacher_name_snapshot,
                receiver_user_id=ob.receiver_user_id, receiver_department_id=department_id,
                user=user, refresh=refresh, source_org_ids=set(org_ids),
            )
            if handover is not None:
                handovers.append(handover)
        return handovers

    @staticmethod
    def _pending_legacy(items):
        return [item for item in items if item.item_type_code == "asset"
                and item.asset_handover_line_id is None
                and item.excluded_at is None
                and item.status_code not in {"received", "returned"}]

    async def _asset_action_record(self, session, offboarding_id, user):
        ob = await repo.offboarding(session, parse_uuid(offboarding_id, "离职交接单"), user, PERM_MANAGE, lock=True)
        if ob is None:
            raise AppException("离职交接单不存在或无权办理", 404)
        if ob.submitted_at is not None or ob.status_code == "completed":
            raise AppException("请先撤回离职交接后核对资产；已完成记录仅供查看", 409)
        teacher_row = await repo.teacher_row(session, ob.teacher_id, user, PERM_MANAGE)
        if not teacher_row or not teacher_row[1] or not teacher_row[1].user_id:
            raise AppException("离职教师尚未关联租户用户，请先完善人员档案", 409)
        if ob.teacher_user_id and ob.teacher_user_id != teacher_row[1].user_id:
            raise AppException("离职教师关联用户已变化，请核对人员与资产档案", 409)
        ob.teacher_user_id = teacher_row[1].user_id
        return ob

    async def asset_options(self, offboarding_id, user):
        async with get_session_context() as session:
            ob = await repo.offboarding(session, parse_uuid(offboarding_id, "离职交接单"), user, PERM_MANAGE)
            if ob is None:
                raise AppException("离职交接单不存在或无权办理", 404)
            teacher_row = await repo.teacher_row(session, ob.teacher_id, user, PERM_MANAGE)
            user_id = teacher_row[1].user_id if teacher_row and teacher_row[1] else None
            if ob.teacher_user_id and user_id != ob.teacher_user_id:
                raise AppException("离职教师关联用户已变化，请核对人员与资产档案", 409)
            ob.teacher_user_id = user_id
            return await self._all_assets(session, ob, user)

    async def reconcile_assets(self, offboarding_id, payload, user):
        async with get_session_context() as session, session.begin():
            ob = await self._asset_action_record(session, offboarding_id, user)
            items = (await repo.handover_items(session, [ob.id])).get(ob.id, [])
            legacy = self._pending_legacy(items)
            matchable = {item.id: item for item in items if item.item_type_code == "asset" and item.excluded_at is None}
            matches = {item.legacy_item_id: item.asset_id for item in payload.legacy_matches}
            if (len(matches) != len(payload.legacy_matches) or not set(matches) <= set(matchable)
                    or not {item.id for item in legacy} <= set(matches)):
                raise AppException("请为每项待核实历史资产选择对应台账，且不能重复匹配", 409)
            if len(set(matches.values())) != len(matches):
                raise AppException("多项历史记录不能重复匹配同一台账，请先核实重复记录", 409)
            if ob.receiver_teacher_id is None:
                raise AppException("请先选择接任教师，再办理资产交接", 409)
            receiver_row = await repo.teacher_row(session, ob.receiver_teacher_id, user, PERM_MANAGE)
            if receiver_row is None:
                raise AppException("接任教师不存在或无权选择", 409)
            receiver, person, department = receiver_row
            ob.receiver_user_id = person.user_id if person else None
            handovers = await self._ensure_asset_handovers(
                session, ob, department.id if department else None, user, refresh=True,
            )
            # 普通核对不需要历史匹配详情；响应阶段只读取一次展示清单。
            details = await asset_handover_service.source_details(session, "teacher_offboarding", ob.id, user) if matches else []
            lines = {line["asset_register_id"] or line["location_item_id"]: line for detail in details for line in detail["lines"]}
            for item_id, asset_id in matches.items():
                item = matchable[item_id]
                line = lines.get(str(asset_id))
                if line is None or Decimal(str(item.quantity)) != Decimal(str(line["quantity"])):
                    raise AppException("历史资产须匹配教师名下已确认台账且数量一致；请先在资产台账核实", 409)
                if item.asset_handover_line_id and str(item.asset_handover_line_id) != line["id"]:
                    raise AppException("历史记录已匹配其他台账，不能重复变更关联", 409)
                item.asset_handover_line_id = parse_uuid(line["id"], "资产交接明细")
                item.updated_at, item.updated_by = utc_now(), user.user_id
                session.add(item)
            if handovers:
                ob.no_assets_confirmed_at = ob.no_assets_confirmed_by = None
            ob.updated_at, ob.updated_by = utc_now(), user.user_id
            await session.flush()
            await self.recompute_status(session, ob, user)
            session.add(ob)
        return await self.detail(str(ob.id), user)

    async def exclude_legacy_asset(self, offboarding_id, item_id, payload, user):
        if "asset_handover:manage" not in user.permissions:
            raise AppException("历史资产误登记核实需要后勤资产管理权限", 403)
        reason = payload.reason.strip()
        if not reason:
            raise AppException("请填写误登记核实原因")
        async with get_session_context() as session, session.begin():
            ob = await self._asset_action_record(session, offboarding_id, user)
            ensure_org_access(user, ob.org_id, "asset_handover:manage")
            item = await repo.handover_item(session, parse_uuid(item_id, "历史资产记录"))
            if item is None or item.offboarding_id != ob.id or item.item_type_code != "asset":
                raise AppException("历史资产记录不存在", 404)
            if item.asset_handover_line_id or item.status_code in {"received", "returned"}:
                raise AppException("已匹配台账或已办结的历史资产不能排除", 409)
            if item.excluded_at is None:
                item.excluded_at, item.excluded_by = utc_now(), user.user_id
                item.exclusion_reason = reason
                item.updated_at, item.updated_by = utc_now(), user.user_id
                session.add(item)
            await session.flush()
            await self.recompute_status(session, ob, user)
            ob.updated_at, ob.updated_by = utc_now(), user.user_id
            session.add(ob)
        return await self.detail(str(ob.id), user)

    async def confirm_no_assets(self, offboarding_id, user):
        if "asset_handover:manage" not in user.permissions:
            raise AppException("无资产核实需要后勤资产管理权限", 403)
        async with get_session_context() as session, session.begin():
            ob = await self._asset_action_record(session, offboarding_id, user)
            ensure_org_access(user, ob.org_id, "asset_handover:manage")
            items = (await repo.handover_items(session, [ob.id])).get(ob.id, [])
            handover = await asset_handover_service.source_records(session, "teacher_offboarding", ob.id, lock=True)
            if handover or self._pending_legacy(items):
                raise AppException("仍有关联资产单或待核实历史资产，不能确认无资产", 409)
            if await self._all_assets(session, ob, user, logistics=True):
                raise AppException("教师名下仍有资产（含待确认登记），请先核对并办理交接", 409)
            ob.no_assets_confirmed_at = utc_now()
            ob.no_assets_confirmed_by = user.user_id
            ob.updated_at, ob.updated_by = utc_now(), user.user_id
            await self.recompute_status(session, ob, user)
            session.add(ob)
        return await self.detail(str(ob.id), user)

    # ───────── 选项 ─────────
    async def options(self, user):
        can_manage = PERM_MANAGE in user.permissions
        async with get_session_context() as session:
            teachers = await repo.teacher_options(session, user) if can_manage else []
        departments: dict[str, None] = {}
        items = []
        for teacher, person, department in teachers:
            department_name = department.department_name if department else ""
            if department_name:
                departments[department_name] = None
            items.append(
                {
                    "id": str(teacher.id),
                    "name": person.full_name if person and person.full_name else teacher.teacher_no,
                    "teacherCode": teacher.teacher_no,
                    "department": department_name,
                    "is_active": teacher.is_active,
                    "has_account": bool(person and person.user_id),
                }
            )
        return {
            "teachers": items,
            "departments": list(departments),
            "canManage": can_manage,
            "canApply": PERM_APPLY in user.permissions,
        }

    # ───────── 列表与详情 ─────────
    async def list_offboardings(self, params, user):
        own_only = PERM_VIEW not in user.permissions
        async with get_session_context() as session:
            rows, total = await repo.list_offboardings(session, params, user, own_only=own_only)
            procedures = await repo.procedures(session, [row.id for row in rows])
            items = await repo.handover_items(session, [row.id for row in rows])
            counts = await repo.status_counts(session, user, own_only=own_only)
            account_states = await self._account_states(session, rows, user) if rows else {}
            payload = []
            for row in rows:
                handover = await self._asset_details(session, row, user)
                payload.append(
                    self._item(
                        row,
                        procedures.get(row.id, []),
                        items.get(row.id, []),
                        handover,
                        user,
                        account_state=account_states.get(row.teacher_id, "missing"),
                    )
                )
        summary = {
            "total": sum(counts.values()),
            "pending": counts.get("pending", 0),
            "processing": counts.get("handing_over", 0),
            "receiving": counts.get("awaiting_receipt", 0),
            "completed": counts.get("completed", 0),
        }
        return {"list": payload, "total": total, "page": params.page, "pageSize": params.page_size, "summary": summary}

    async def detail(self, offboarding_id, user):
        async with get_session_context() as session:
            ob = await repo.offboarding(session, parse_uuid(offboarding_id, "离职交接单"), user, PERM_VIEW,
                                       own_only=PERM_VIEW not in user.permissions)
            if not ob:
                raise AppException("离职交接单不存在", 404)
            procedures = (await repo.procedures(session, [ob.id])).get(ob.id, [])
            items = (await repo.handover_items(session, [ob.id])).get(ob.id, [])
            handover = await self._asset_details(session, ob, user)
            account_states = await self._account_states(session, [ob], user)
            result = self._item(ob, procedures, items, handover, user, account_state=account_states.get(ob.teacher_id, "missing"))
            if ob.asset_checked_at and (user.user_id == ob.teacher_user_id or (
                PERM_MANAGE in user.permissions and await repo.offboarding(session, ob.id, user, PERM_MANAGE)
            )):
                result["reason"] = ob.reason or ""
                result["application_assets"] = await self._application_asset_items(session, ob.id)
                result["application_asset_checked_at"] = format_display_datetime(ob.asset_checked_at)
            return result

    async def _applicant(self, session, user):
        teacher = await repo.active_teacher_by_user(session, user.user_id, user.org_id) if user.org_id else None
        if teacher is None:
            raise AppException("当前账号未关联在岗教师，无法发起离职申请", 403)
        row = await repo.teacher_row(session, teacher.id)
        if not row or not row[1] or row[1].user_id != user.user_id:
            raise AppException("当前账号未关联在岗教师，无法发起离职申请", 403)
        return row

    async def _applicant_assets(self, session, teacher, user):
        assets = []
        for org_id in await repo.asset_org_ids(session, teacher.org_id):
            assets.extend(await asset_handover_service.offboarding_assets(session, org_id, user.user_id))
        assets.sort(key=lambda item: (item["name"], item["asset_id"]))
        snapshot = hashlib.sha256(json.dumps(assets, sort_keys=True).encode("utf-8")).hexdigest()
        return assets, snapshot

    @staticmethod
    def _application_item(ob):
        return {
            "id": str(ob.id), "offboarding_no": ob.offboarding_no, "leave_date": ob.leave_date.isoformat(),
            "status_label": STATUS_LABELS.get(ob.status_code, ob.status_code) if ob.receiver_teacher_id else "待选择接任教师",
            "receiver_name": ob.receiver_name_snapshot,
            "assets_checked": ob.asset_checked_at is not None,
            "reason": ob.reason or "",
        }

    @staticmethod
    async def _application_asset_items(session, offboarding_id):
        return [{
            "asset_id": str(row.asset_register_id or row.location_item_id), "asset_no": row.asset_no_snapshot,
            "name": row.asset_name_snapshot, "specification": row.specification_snapshot,
            "quantity": str(row.quantity_snapshot), "registration_status_code": row.registration_status_code_snapshot,
            "remark": row.remark or "",
        } for row in await repo.application_assets(session, offboarding_id)]

    async def application_options(self, user):
        async with get_session_context() as session:
            teacher, person, department = await self._applicant(session, user)
            existing = await repo.current_application(session, teacher.id, user.user_id)
            assets, snapshot = ([], "") if existing else await self._applicant_assets(session, teacher, user)
            return {
                "teacher_name": self._name(teacher, person), "teacher_no": teacher.teacher_no,
                "department_name": department.department_name if department else "",
                "org_name": await repo.organization_name(session, teacher.org_id) or "",
                "assets": assets, "asset_snapshot": snapshot,
                "application": self._application_item(existing) if existing else None,
                "application_assets": await self._application_asset_items(session, existing.id) if existing and existing.asset_checked_at else [],
            }

    async def apply(self, payload, user):
        async with get_session_context() as session, session.begin():
            teacher, _, _ = await self._applicant(session, user)
            await repo.lock_teacher(session, teacher.id)
            teacher_row = await self._applicant(session, user)
            if teacher_row[0].id != teacher.id:
                raise AppException("教师档案已变化，请刷新后重试", 409)
            if await repo.active_count_of_teacher(session, teacher.id):
                raise AppException("你已有未完成的离职交接单", 409)
            assets, snapshot = await self._applicant_assets(session, teacher_row[0], user)
            remarks = {str(item.asset_id): item.remark.strip() for item in payload.assets}
            if payload.asset_snapshot != snapshot or set(remarks) != {item["asset_id"] for item in assets} or len(remarks) != len(payload.assets):
                raise AppException("名下资产清单已变化，请刷新后重新核对", 409)
            ob = await self._create_record(session, teacher_row, payload.leave_date, user,
                                           reason=(payload.reason or "").strip() or None)
            ob.asset_checked_at = utc_now()
            for item in assets:
                asset_id = parse_uuid(item["asset_id"], "资产")
                is_register = item["asset_type_key"] == "register"
                await repo.add(session, EduOffboardingAssetCheck(
                    org_id=parse_uuid(item["org_id"], "资产所属组织"), offboarding_id=ob.id,
                    asset_register_id=asset_id if is_register else None, location_item_id=None if is_register else asset_id,
                    asset_no_snapshot=item["asset_no"], asset_name_snapshot=item["name"],
                    specification_snapshot=item["specification"], quantity_snapshot=Decimal(item["quantity"]),
                    registration_status_code_snapshot=item["registration_status_code"], remark=remarks[item["asset_id"]] or None,
                    created_by=user.user_id, updated_by=user.user_id,
                ))
        return self._application_item(ob)

    # ───────── 建档 ─────────
    async def create(self, payload, user):
        async with get_session_context() as session, session.begin():
            teacher_row = await repo.teacher_row(session, parse_uuid(payload.teacher_id, "离职教师"), user, PERM_MANAGE)
            if not teacher_row:
                raise AppException("离职教师不存在", 404)
            teacher = teacher_row[0]
            receiver_row = await repo.teacher_row(session, parse_uuid(payload.receiver_id, "接任教师"), user, PERM_MANAGE)
            if not receiver_row:
                raise AppException("接任教师不存在", 404)
            if receiver_row[0].id == teacher.id:
                raise AppException("接任教师不能与离职教师相同")

            await repo.lock_teacher(session, teacher.id)
            if await repo.active_count_of_teacher(session, teacher.id):
                raise AppException("该教师已有未完成的离职交接单", 409)

            ob = await self._create_record(session, teacher_row, payload.leave_date, user, receiver_row=receiver_row,
                                           apply_type_code=payload.apply_type_code, reason=payload.reason)
            if ob.teacher_user_id is not None:
                receiver_department = receiver_row[2]
                await self._ensure_asset_handovers(session, ob, receiver_department.id if receiver_department else None, user)
        return await self.detail(str(ob.id), user)

    async def _create_record(self, session, teacher_row, leave_date, user, *, receiver_row=None,
                             apply_type_code="resign", reason=None):
        teacher, person, department = teacher_row
        receiver, receiver_person, _ = receiver_row or (None, None, None)
        prefix = f"LZJJ-{local_now():%Y%m}-"
        sequence = await repo.offboarding_no_sequence(session, prefix) + 1
        ob = await repo.add(session, EduTeacherOffboarding(
            org_id=teacher.org_id, offboarding_no=f"{prefix}{sequence:03d}",
            teacher_id=teacher.id, teacher_user_id=person.user_id if person else None,
            teacher_name_snapshot=self._name(teacher, person), teacher_no_snapshot=teacher.teacher_no,
            department_name_snapshot=department.department_name if department else None,
            leave_date=leave_date, apply_type_code=apply_type_code or "resign", reason=reason,
            receiver_teacher_id=receiver.id if receiver else None,
            receiver_user_id=receiver_person.user_id if receiver_person else None,
            receiver_name_snapshot=self._name(receiver, receiver_person) if receiver else "",
            receiver_no_snapshot=receiver.teacher_no if receiver else None,
            created_by=user.user_id, updated_by=user.user_id,
        ))
        for index, (name, owner) in enumerate(DEFAULT_PROCEDURES):
            await repo.add(session, EduOffboardingProcedure(
                org_id=ob.org_id, offboarding_id=ob.id, item_name=name, owner_dept=owner,
                sort_no=index, created_by=user.user_id, updated_by=user.user_id,
            ))

        course_count = await repo.teacher_course_count(session, teacher.id)
        for index, (type_label, name, unit) in enumerate(DATA_TEMPLATES):
            await repo.add(session, EduOffboardingHandoverItem(
                org_id=ob.org_id, offboarding_id=ob.id, item_type_code="data", item_type_label=type_label,
                name=name, quantity=course_count if type_label == "课程" else 0, unit=unit,
                sort_no=index, created_by=user.user_id, updated_by=user.user_id,
            ))
        return ob

    # ───────── 办理（整单保存） ─────────
    async def update(self, offboarding_id, payload, user):
        revoked_account_id = None
        async with get_session_context() as session, session.begin():
            ob = await repo.offboarding(session, parse_uuid(offboarding_id, "离职交接单"), user, PERM_MANAGE, lock=True)
            if not ob:
                raise AppException("离职交接单不存在", 404)
            if ob.status_code not in {"pending", "handing_over"}:
                raise AppException("交接单已提交或完成，不能继续修改", 409)

            if payload.leave_date is not None:
                ob.leave_date = payload.leave_date
            if payload.receiver_id:
                current_items = (await repo.handover_items(session, [ob.id])).get(ob.id, [])
                if any(item.item_type_code == "data" and item.status_code == "received" for item in current_items):
                    raise AppException("已有数据接收记录，不能直接更换接任教师", 409)
                receiver_row = await repo.teacher_row(session, parse_uuid(payload.receiver_id, "接任教师"), user, PERM_MANAGE)
                if not receiver_row:
                    raise AppException("接任教师不存在", 404)
                receiver, receiver_person, receiver_department = receiver_row
                if receiver.id == ob.teacher_id:
                    raise AppException("接任教师不能与离职教师相同")
                first_assignment = ob.receiver_teacher_id is None
                if first_assignment and (not receiver.is_active or not receiver_person or not receiver_person.user_id):
                    raise AppException("请选择已关联账号的在岗接任教师", 409)
                org_ids = await self._asset_org_ids(session, ob, user)
                if first_assignment and receiver.org_id not in org_ids:
                    raise AppException("请选择本校或所属校区的接任教师", 409)
                linked = await asset_handover_service.source_records(session, "teacher_offboarding", ob.id, lock=True)
                if any(row.org_id not in org_ids for row in linked):
                    raise AppException("关联资产单的组织归属已变化，请先核实", 409)
                await asset_handover_service.change_source_receiver(
                    session, ob.id, ob.receiver_user_id,
                    receiver_person.user_id if receiver_person else None,
                    receiver_department.id if receiver_department else None, user,
                    source_org_ids=set(org_ids),
                )
                ob.receiver_teacher_id = receiver.id
                ob.receiver_user_id = receiver_person.user_id if receiver_person else None
                ob.receiver_name_snapshot = self._name(receiver, receiver_person)
                ob.receiver_no_snapshot = receiver.teacher_no
                if first_assignment and ob.teacher_user_id and not linked:
                    await self._ensure_asset_handovers(session, ob, receiver_department.id if receiver_department else None, user)
                for item in current_items:
                    if item.item_type_code == "data" and item.status_code == "awaiting":
                        item.receiver_name_snapshot = ob.receiver_name_snapshot
                        item.updated_at, item.updated_by = utc_now(), user.user_id
                        session.add(item)
            if payload.reason is not None:
                ob.reason = payload.reason
            if payload.remark is not None:
                ob.remark = payload.remark

            if payload.procedures is not None or payload.account_procedure_status is not None:
                rows = (await repo.procedures(session, [ob.id])).get(ob.id, [])
                existing = {row.item_name: row for row in rows}

            if payload.procedures is not None:
                if len(payload.procedures) != len(existing) or {item.item_name for item in payload.procedures} != set(existing):
                    raise AppException("离职手续清单不能增删，请刷新后办理", 409)
                for item in payload.procedures:
                    row = existing[item.item_name]
                    if row.item_name not in {"资产处理", ACCOUNT_PROCEDURE} and row.status_code != item.status_code:
                        row.status_code = item.status_code
                        row.done_at = utc_now() if item.status_code == "done" else None
                        row.done_by = user.user_id if item.status_code == "done" else None
                    row.remark = item.remark
                    row.updated_at, row.updated_by = utc_now(), user.user_id
                    session.add(row)

            if payload.account_procedure_status is not None:
                revoked_account_id = await self._update_account_procedure(
                    session, ob, existing.get(ACCOUNT_PROCEDURE), payload.account_procedure_status, user,
                )

            if payload.data_items is not None:
                await self._replace_items(session, ob, "data", payload.data_items, user)
            if payload.assets is not None:
                raise AppException("资产交接统一从台账办理；历史手工资产请先匹配台账", 409)

            ob.updated_by = user.user_id
            await session.flush()
            await self.recompute_status(session, ob, user)
            session.add(ob)
        if revoked_account_id is not None:
            await user_profile_service.revoke_account_sessions(revoked_account_id)
        return await self.detail(str(ob.id), user)

    @staticmethod
    def _delete_block_reason(ob, procedures, items, has_asset_handover):
        if ob.submitted_at is not None or ob.completed_at is not None or ob.status_code != "pending":
            return "只有尚未开始办理、未提交的离职交接单可以删除"
        if has_asset_handover:
            return "已关联资产交接单，不能删除；补登记资产请在办理页核对名下资产"
        if any(row.status_code != "pending" for row in procedures) or any(
            row.status_code != "pending" for row in items
        ):
            return "已有手续办理或交接记录，不能删除，请继续办理"
        return ""

    async def delete(self, offboarding_id, user):
        if PERM_MANAGE not in (user.permissions or []):
            raise AppException("无权删除离职交接单", 403)
        async with get_session_context() as session, session.begin():
            ob = await repo.offboarding(session, parse_uuid(offboarding_id, "离职交接单"), user, PERM_MANAGE, lock=True)
            if not ob:
                raise AppException("离职交接单不存在", 404)
            asset_handover = await asset_handover_service.source_records(
                session, "teacher_offboarding", ob.id, lock=True
            )
            procedures = (await repo.procedures(session, [ob.id])).get(ob.id, [])
            items = (await repo.handover_items(session, [ob.id])).get(ob.id, [])
            blocked = self._delete_block_reason(ob, procedures, items, bool(asset_handover))
            if blocked:
                raise AppException(blocked, 409)
            ob.deleted_at = utc_now()
            ob.deleted_by = user.user_id
            ob.updated_at = ob.deleted_at
            ob.updated_by = user.user_id
            session.add(ob)
        return {"deleted": True}

    # ───────── 内部工具 ─────────
    async def _replace_items(self, session, ob, item_type: str, items, user) -> None:
        rows = (await repo.handover_items(session, [ob.id])).get(ob.id, [])
        if item_type == "data":
            if ob.receiver_teacher_id is None and any(item.status_code != "pending" for item in items):
                raise AppException("请先选择接任教师，再登记数据移交", 409)
            existing = {row.id: row for row in rows if row.item_type_code == "data"}
            ids = [parse_uuid(item.id, "数据交接项") if item.id else None for item in items]
            if len(ids) != len(existing) or set(ids) != set(existing):
                raise AppException("数据交接清单已变化，请刷新后办理", 409)
            for item, item_id in zip(items, ids):
                row = existing[item_id]
                if item.status_code == "received" and row.status_code != "received":
                    raise AppException("数据须提交后由指定接任教师确认接收", 409)
                if row.status_code == "received" and item.status_code != "received":
                    raise AppException("已接收数据不能直接修改交接状态", 409)
                row.status_code = item.status_code
                row.receiver_name_snapshot = ob.receiver_name_snapshot if item.status_code != "pending" else None
                row.updated_at, row.updated_by = utc_now(), user.user_id
                session.add(row)
            return

    async def recompute_status(self, session, ob, user) -> None:
        procedures = (await repo.procedures(session, [ob.id])).get(ob.id, [])
        all_items = (await repo.handover_items(session, [ob.id])).get(ob.id, [])
        data = [item for item in all_items if item.item_type_code == "data"]
        asset_handover = await asset_handover_service.source_records(
            session, "teacher_offboarding", ob.id
        )

        data_received = all(item.status_code == "received" for item in data)
        assets_settled = (
            all(row.status_code == "completed" for row in asset_handover)
            if asset_handover
            else ob.no_assets_confirmed_at is not None
        ) and not self._pending_legacy(all_items)
        for item in procedures:
            if item.item_name == "资产处理":
                target = "done" if assets_settled else "pending"
                if item.status_code != target:
                    item.status_code = target
                    item.done_at = utc_now() if assets_settled else None
                    item.done_by = user.user_id if assets_settled else None
                    item.updated_at, item.updated_by = utc_now(), user.user_id
                    session.add(item)
        procedures_done = bool(procedures) and all(item.status_code == "done" for item in procedures)
        procedures_prepared = bool(procedures) and all(item.status_code == "done" for item in procedures if item.item_name != "资产处理")
        data_transferred = all(item.status_code != "pending" for item in data)
        assets_processed = (
            all(row.status_code in ("awaiting_receipt", "completed") for row in asset_handover)
            if asset_handover
            else ob.no_assets_confirmed_at is not None
        ) and not self._pending_legacy(all_items)
        has_started = any(row.status_code != "draft" for row in asset_handover) or any(item.status_code != "pending" for item in procedures) or any(
            item.status_code != "pending" for item in all_items
        )

        # 说明：三类交接项为空时 all([]) 恒为 True，因此"待接收"必须由显式提交（submitted_at）触发，
        # 否则刚办完数据交接就会提前锁单，导致资产交接无法继续编辑。
        submitted = ob.submitted_at is not None

        if submitted and procedures_done and data_received and assets_settled:
            code = "completed"
        elif submitted and procedures_prepared and data_transferred and assets_processed:
            code = "awaiting_receipt"
        elif has_started:
            code = "handing_over"
        else:
            code = "pending"

        if code == "completed" and ob.status_code != "completed":
            ob.completed_at = utc_now()
            ob.completed_by = user.user_id
        if code != "completed":
            ob.completed_at = None
            ob.completed_by = None
        ob.status_code = code

    # ───────── 提交 / 撤回（显式进入"待接收"） ─────────
    async def submit(self, offboarding_id, user):
        async with get_session_context() as session, session.begin():
            ob = await repo.offboarding(session, parse_uuid(offboarding_id, "离职交接单"), user, PERM_MANAGE, lock=True)
            if not ob:
                raise AppException("离职交接单不存在", 404)
            if ob.status_code == "completed":
                raise AppException("交接单已完成，无需重复提交", 409)
            if ob.receiver_teacher_id is None:
                raise AppException("请先选择接任教师，再提交交接", 409)

            procedures = (await repo.procedures(session, [ob.id])).get(ob.id, [])
            all_items = (await repo.handover_items(session, [ob.id])).get(ob.id, [])
            data = [item for item in all_items if item.item_type_code == "data"]
            asset_handover = await asset_handover_service.source_records(
                session, "teacher_offboarding", ob.id, lock=True
            )

            account_procedure = next((item for item in procedures if item.item_name == ACCOUNT_PROCEDURE), None)
            account_states = await self._account_states(session, [ob], user) if account_procedure is not None else {}
            account_state = account_states.get(ob.teacher_id, "missing") if account_procedure is not None else None
            if not procedures or any(
                self._procedure_status(ob, item, account_state) != "done"
                for item in procedures if item.item_name != "资产处理"
            ):
                raise AppException("请先完成全部离职手续，再提交交接")
            if any(item.status_code == "pending" for item in data):
                raise AppException("请先完成全部数据交接，再提交交接")
            if self._pending_legacy(all_items):
                raise AppException("请先将待核实历史资产匹配到台账，再提交交接", 409)
            if not asset_handover and ob.no_assets_confirmed_at is None:
                raise AppException("请先核对名下资产，或由后勤核实无待交接资产", 409)
            org_ids = await self._asset_org_ids(session, ob, user)
            if any(row.org_id not in org_ids for row in asset_handover):
                raise AppException("关联资产单的组织归属已变化，请先核实", 409)
            by_org = {row.org_id: row for row in asset_handover}
            for org_id in org_ids:
                await asset_handover_service.validate_offboarding_assets(
                    session, org_id, ob.teacher_user_id, by_org.get(org_id),
                )
            for handover in asset_handover:
                await asset_handover_service.submit_in_session(session, handover, user)

            if account_procedure is not None and account_procedure.status_code != "done":
                account_procedure.status_code = "done"
                account_procedure.done_at = utc_now()
                account_procedure.updated_at, account_procedure.updated_by = utc_now(), user.user_id
                session.add(account_procedure)

            ob.submitted_at = utc_now()
            ob.submitted_by = user.user_id
            ob.updated_by = user.user_id
            session.add(ob)
            await session.flush()
            await self.recompute_status(session, ob, user)
        return await self.detail(str(ob.id), user)

    async def withdraw(self, offboarding_id, user):
        async with get_session_context() as session, session.begin():
            ob = await repo.offboarding(session, parse_uuid(offboarding_id, "离职交接单"), user, PERM_MANAGE, lock=True)
            if not ob:
                raise AppException("离职交接单不存在", 404)
            if ob.status_code == "completed":
                raise AppException("交接单已完成，无法撤回", 409)
            ob.submitted_at = None
            ob.submitted_by = None
            ob.updated_by = user.user_id
            asset_handover = await asset_handover_service.source_records(
                session, "teacher_offboarding", ob.id, lock=True
            )
            for handover in asset_handover:
                ensure_org_access(user, handover.org_id, PERM_MANAGE)
                await asset_handover_service.withdraw_in_session(session, handover, user)
            session.add(ob)
            await session.flush()
            await self.recompute_status(session, ob, user)
        return await self.detail(str(ob.id), user)

    async def receive(self, offboarding_id, user):
        """由指定接任教师确认业务数据；资产仅由资产交接模块逐项接收。"""
        async with get_session_context() as session, session.begin():
            ob = await repo.offboarding(
                session,
                parse_uuid(offboarding_id, "离职交接单"),
                user,
                PERM_VIEW,
                lock=True,
            )
            if not ob:
                raise AppException("离职交接单不存在或无权接收", 404)
            if ob.receiver_user_id != user.user_id:
                raise AppException("只有指定的接任教师可以确认接收", 403)
            if ob.status_code != "awaiting_receipt":
                raise AppException("交接单当前不在待接收状态", 409)

            grouped = await repo.handover_items(session, [ob.id])
            changed = False
            now = utc_now()
            for item in grouped.get(ob.id, []):
                if item.item_type_code != "data":
                    continue
                if item.status_code != "awaiting":
                    continue
                item.status_code = "received"
                item.receiver_user_id = user.user_id
                item.receiver_name_snapshot = ob.receiver_name_snapshot
                item.updated_at = now
                item.updated_by = user.user_id
                session.add(item)
                changed = True
            if not changed:
                raise AppException("当前没有待接任教师确认的数据", 409)

            ob.updated_at = now
            ob.updated_by = user.user_id
            await self.recompute_status(session, ob, user)
            session.add(ob)
        return await self.detail(str(ob.id), user)

    @staticmethod
    def _name(teacher, person) -> str:
        return person.full_name if person and person.full_name else teacher.teacher_no

    def _procedure_item(self, ob, procedure, account_state):
        status_code = self._procedure_status(ob, procedure, account_state)
        item = {
            "id": str(procedure.id),
            "name": procedure.item_name,
            "owner": procedure.owner_dept or "",
            "status": PROCEDURE_STATUS_LABELS.get(status_code, status_code),
            "statusCode": status_code,
            "remark": procedure.remark or "",
        }
        if procedure.item_name == ACCOUNT_PROCEDURE and account_state is not None:
            item["account_state"] = account_state
        return item

    def _item(self, ob, procedures, items, asset_handover=None, user=None, *, account_state=None) -> dict:
        asset_handovers = asset_handover if isinstance(asset_handover, list) else ([asset_handover] if asset_handover else [])
        delete_block_reason = self._delete_block_reason(ob, procedures, items, bool(asset_handover))
        data_items = [item for item in items if item.item_type_code == "data"]
        assets = [item for item in items if item.item_type_code == "asset"]
        handover_assets = []
        for asset_handover in asset_handovers:
            for item in asset_handover["lines"]:
                handover_assets.append(
                    {
                        "id": item["id"],
                        "asset_handover_id": asset_handover.get("id"),
                        "asset_handover_status_code": asset_handover["status_code"],
                        "org_id": asset_handover.get("org_id"),
                        "org_name": asset_handover.get("org_name", ""),
                        "assetNo": item.get("asset_no_snapshot") or "",
                        "name": item["asset_name_snapshot"],
                        "type": "单件资产" if item.get("asset_register_id") else "批量资产",
                        "model": item.get("specification_snapshot") or "",
                        "quantity": float(item["quantity"]),
                        "disposition": DISPOSITION_LABELS.get(item["disposition_code"], item["disposition_code"]),
                        "dispositionCode": item["disposition_code"],
                        "receiver": item.get("to_custodian_name") or item.get("to_department_name") or "",
                        "status": (
                            "待处理"
                            if asset_handover["status_code"] == "draft"
                            else "待接收" if item["status_code"] == "pending"
                            else ASSET_STATUS_LABELS.get(
                                item["status_code"], item["status_code"]
                            )
                        ),
                        "statusCode": item["status_code"],
                        "canReceive": item.get("can_receive", False),
                        "remark": item.get("rejection_reason") or "",
                    }
                )
        return {
            "id": str(ob.id),
            "offboardingNo": ob.offboarding_no,
            "teacherId": ob.teacher_no_snapshot or str(ob.teacher_id),
            "teacherUuid": str(ob.teacher_id),
            "teacherName": ob.teacher_name_snapshot,
            "department": ob.department_name_snapshot or "",
            "leaveDate": ob.leave_date.isoformat() if ob.leave_date else "",
            "receiverId": ob.receiver_no_snapshot or (str(ob.receiver_teacher_id) if ob.receiver_teacher_id else ""),
            "receiverUuid": str(ob.receiver_teacher_id) if ob.receiver_teacher_id else "",
            "receiverName": ob.receiver_name_snapshot,
            "canManage": bool(user and PERM_MANAGE in (user.permissions or [])),
            "can_delete": bool(user and PERM_MANAGE in (user.permissions or []) and not delete_block_reason),
            "delete_block_reason": delete_block_reason,
            "canReceive": bool(user and ob.receiver_user_id == user.user_id),
            "status": STATUS_LABELS.get(ob.status_code, ob.status_code),
            "statusCode": ob.status_code,
            "reason": "" if getattr(ob, "asset_checked_at", None) else (ob.reason or ""),
            "remark": ob.remark or "",
            "submittedAt": format_display_datetime(ob.submitted_at) or "",
            "createdAt": format_display_datetime(ob.created_at) or "",
            "updatedAt": format_display_datetime(ob.updated_at) or "",
            "completedAt": format_display_datetime(ob.completed_at) or "",
            "procedures": [self._procedure_item(ob, row, account_state) for row in procedures],
            "dataItems": [
                {
                    "id": str(row.id),
                    "type": row.item_type_label or "",
                    "name": row.name,
                    "count": row.quantity,
                    "unit": row.unit or "",
                    "receiver": row.receiver_name_snapshot or "",
                    "status": DATA_STATUS_LABELS.get(row.status_code, row.status_code),
                    "statusCode": row.status_code,
                }
                for row in data_items
            ],
            "assetHandover": asset_handovers[0] if len(asset_handovers) == 1 else None,
            "asset_handovers": asset_handovers,
            "no_assets_confirmed_at": format_display_datetime(ob.no_assets_confirmed_at) or "",
            "can_confirm_no_assets": bool(user and PERM_MANAGE in user.permissions and "asset_handover:manage" in user.permissions),
            "asset_ready_to_submit": not self._pending_legacy(items) and (
                bool(asset_handovers) and all(row["status_code"] in {"draft", "awaiting_receipt", "completed"} for row in asset_handovers)
                or ob.no_assets_confirmed_at is not None
            ),
            "asset_check_hint": (
                "离职教师未关联租户用户，请先完善人员档案"
                if ob.teacher_user_id is None
                else "请核对名下资产；未查到台账时由后勤核实，不能直接认定无资产"
            ),
            "assets": handover_assets,
            "legacy_assets": [
                {
                    "id": str(row.id),
                    "asset_no": row.asset_no or "",
                    "name": row.name,
                    "type": row.item_type_label or "",
                    "model": row.model or "",
                    "quantity": row.quantity,
                    "disposition": DISPOSITION_LABELS.get(row.disposition_code or "", ""),
                    "disposition_code": row.disposition_code or "",
                    "receiver": row.receiver_name_snapshot or "",
                    "status": ASSET_STATUS_LABELS.get(row.status_code, row.status_code),
                    "status_code": row.status_code,
                    "asset_handover_line_id": str(row.asset_handover_line_id) if row.asset_handover_line_id else None,
                    "excluded_at": format_display_datetime(row.excluded_at) or "",
                    "exclusion_reason": row.exclusion_reason or "",
                    "remark": row.remark or "",
                }
                for row in assets
            ],
        }


teacher_offboarding_service = TeacherOffboardingService()
