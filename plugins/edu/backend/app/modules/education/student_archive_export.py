"""学生档案固定列导出：序号、姓名、性别、证件、身份2、专业、班级、是否跑通、在校状态、备注。"""

from __future__ import annotations

from uuid import UUID

from sqlmodel import select

from app.auth.schemas import AuthenticatedUser
from app.framework.datetime_local import local_now
from app.modules.masterdata.identity import active_id_cards, normalize_id_card
from app.modules.student_leave.models import EduLeaveRequest

from .student_permissions import can_manage_student_identity

GENDER = {"male": "男", "female": "女"}
HEADERS = ("序号", "姓名", "性别", "身份证件号", "身份2", "专业", "班级", "是否跑通", "在校状态", "备注")


def _mask_id(number: str | None) -> str:
    normalized = normalize_id_card(number) if number else None
    return f"{normalized[:3]}***********{normalized[-4:]}" if normalized else ""


def campus_status(*, registration_status: str | None, student_status: str | None, on_leave: bool) -> str:
    """请假优先；在籍→在校；休学→保留学籍；退学/转学→流失；毕业单独标注。"""
    if on_leave:
        return "请假"
    code = registration_status or student_status or ""
    if code == "enrolled":
        return "在校"
    if code == "suspended":
        return "保留学籍"
    if code in {"withdrawn", "transferred_out", "left"}:
        return "流失"
    if code == "graduated":
        return "已毕业"
    return ""


def commute_flag(residence_type: str | None) -> str:
    """档案住宿类型：寄宿不可跑通，走读可跑通。"""
    if residence_type == "寄宿":
        return "否"
    if residence_type == "走读":
        return "是"
    return ""


async def active_leave_student_ids(session, student_ids: set[UUID]) -> set[UUID]:
    if not student_ids:
        return set()
    now = local_now()
    rows = (
        await session.exec(
            select(EduLeaveRequest.student_id).where(
                EduLeaveRequest.student_id.in_(student_ids),
                EduLeaveRequest.status_code == "approved",
                EduLeaveRequest.returned_at.is_(None),
                EduLeaveRequest.from_at <= now,
                EduLeaveRequest.to_at >= now,
            )
        )
    ).all()
    return {UUID(str(item)) for item in rows}


async def identity_map(session, party_ids: set[UUID], user: AuthenticatedUser, org_by_party: dict[UUID, UUID]) -> dict[UUID, str]:
    """有身份证维护权限输出明文；否则脱敏；无证件则空。不因证件权限阻断整表导出。"""
    if not party_ids:
        return {}
    cards = {
        UUID(str(party_id)): number
        for party_id, number in await active_id_cards(session, party_ids)
        if number
    }
    result: dict[UUID, str] = {}
    for party_id, number in cards.items():
        org_id = org_by_party.get(party_id)
        if org_id is not None and can_manage_student_identity(user, org_id):
            result[party_id] = str(number)
        else:
            result[party_id] = _mask_id(str(number))
    return result


def remark_of(row: dict) -> str:
    """学生档案无独立备注字段时留空；若 flex_form 含 remark 则带出。"""
    flex = row.get("flex_form") or {}
    if isinstance(flex, dict):
        value = flex.get("remark")
        if isinstance(value, str) and value.strip():
            return value.strip()
    value = row.get("remark") or row.get("note")
    return str(value).strip() if value else ""


async def build_archive_rows(session, rows: list[dict], user: AuthenticatedUser) -> list[dict]:
    student_ids = {UUID(str(row["id"])) for row in rows if row.get("id")}
    party_ids = {UUID(str(row["party_id"])) for row in rows if row.get("party_id")}
    org_by_party = {
        UUID(str(row["party_id"])): UUID(str(row["org_id"]))
        for row in rows
        if row.get("party_id") and row.get("org_id")
    }
    on_leave = await active_leave_student_ids(session, student_ids)
    identities = await identity_map(session, party_ids, user, org_by_party)

    export_rows: list[dict] = []
    for index, row in enumerate(rows, start=1):
        student_id = UUID(str(row["id"]))
        party_id = UUID(str(row["party_id"])) if row.get("party_id") else None
        name = row.get("full_name") or row.get("student_name") or ""
        class_name = row.get("class_name") or ""
        gender = GENDER.get(row.get("gender_code") or "", "") or (row.get("gender") or "")
        registration_status = row.get("registration_status_code") or row.get("status_code")
        export_rows.append(
            {
                "序号": index,
                "姓名": name,
                "性别": gender,
                "身份证件号": identities.get(party_id, "") if party_id else "",
                "身份2": f"{class_name}{name}" if class_name or name else "",
                "专业": row.get("major_name") or "",
                "班级": class_name,
                "是否跑通": commute_flag(row.get("residence_type")),
                "在校状态": campus_status(
                    registration_status=registration_status,
                    student_status=row.get("status_code"),
                    on_leave=student_id in on_leave,
                ),
                "备注": remark_of(row),
            }
        )
    return export_rows
