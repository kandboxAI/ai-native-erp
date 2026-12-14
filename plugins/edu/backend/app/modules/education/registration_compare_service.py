"""按身份证号和姓名核对在校名单。"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.auth.scope_filters import ensure_org_access, resolve_effective_data_scope
from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.modules.masterdata.identity import normalize_id_card

from . import registration_compare_repository as repository
from .organization_rules import ensure_campus_org


class ExcelStudent(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    excel_row_no: int = Field(ge=2, le=1048576)
    full_name: str = Field(max_length=128)
    identity_no: str = Field(max_length=64)
    identity_type: str = Field(max_length=64)
    student_no: str = Field(max_length=64)
    registration_no: str = Field(max_length=64)
    class_name: str = Field(max_length=128)


class ExcelRoster(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    org_id: UUID
    file_name: str = Field(min_length=1, max_length=255)
    rows: list[ExcelStudent] = Field(min_length=1, max_length=20000)


@dataclass
class Student:
    full_name: str
    identity_no: str | None
    student_no: str | None
    registration_no: str | None
    class_name: str | None
    excel_row_no: int | None = None
    issue: str | None = None


def compare(system: list[Student], excel: list[Student]):
    differences = []
    matched = 0
    for side, own, other in (("system", system, excel), ("excel", excel, system)):
        own_counts = Counter(row.identity_no for row in own if row.identity_no)
        by_identity_no = defaultdict(list)
        for row in other:
            if row.identity_no:
                by_identity_no[row.identity_no].append(row)
        names = {row.full_name for row in other if row.full_name}
        for row in own:
            candidates = by_identity_no.get(row.identity_no, [])
            reason = row.issue
            if not reason and (own_counts[row.identity_no] > 1 or len(candidates) > 1):
                reason = "身份证号重复"
            if not reason and candidates:
                candidate = candidates[0]
                reason = candidate.issue or ("身份证号相同，姓名不一致" if candidate.full_name != row.full_name else None)
                if not reason:
                    matched += side == "system"
                    continue
            if not reason and row.full_name in names:
                reason = "另一侧有同名记录，需核对身份证号"
            differences.append({
                "side_key": side,
                "result_key": "review" if reason else "missing",
                "full_name_snapshot": row.full_name,
                "student_no_snapshot": row.student_no,
                "registration_no_snapshot": row.registration_no,
                "class_name_snapshot": row.class_name,
                "excel_row_no": row.excel_row_no,
                "reason": reason,
            })
    return matched, differences


def require_roster_scope(user, org_id=None):
    for permission in ("student:list", repository.PERMISSION):
        if permission not in user.permissions or resolve_effective_data_scope(user, permission) not in {"all", "organization"}:
            raise AppException("学籍对比需要对该学校或校区拥有完整学生名单权限", 403)
        if org_id is not None:
            ensure_org_access(user, org_id, permission)


async def organizations(user):
    require_roster_scope(user)
    async with get_session_context() as session:
        return await repository.organizations(session, user)


async def latest(user, org_id):
    require_roster_scope(user, org_id)
    async with get_session_context() as session:
        await ensure_campus_org(session, user, org_id)
        return await repository.latest(session, org_id)


async def run(user, payload):
    try:
        request = ExcelRoster.model_validate(payload)
    except ValidationError:
        raise AppException("名单格式无效，或名单行数超出 20000 行") from None
    require_roster_scope(user, request.org_id)
    if not request.file_name.lower().endswith((".xls", ".xlsx")):
        raise AppException("请选择 .xls 或 .xlsx 格式的 Excel 文件")
    excel = []
    for row in request.rows:
        issue = None
        number = normalize_id_card(row.identity_no)
        if row.identity_type not in {"", "居民身份证", "身份证", "中华人民共和国居民身份证"}:
            issue = "证件类型不是居民身份证"
            number = None
        elif not number:
            issue = "身份证号无效" if row.identity_no else "未填写身份证号"
        if not row.full_name:
            issue = "未填写姓名"
        excel.append(Student(
            row.full_name, number,
            row.student_no or None, row.registration_no or None, row.class_name or None,
            row.excel_row_no, issue,
        ))
    async with get_session_context() as session:
        org_id = await ensure_campus_org(session, user, request.org_id)
        roster, cards = await repository.current_roster(session, user, org_id)
        numbers = defaultdict(list)
        for party_id, number in cards:
            numbers[party_id].append(normalize_id_card(number))
        system = [
            Student(
                name.strip(), numbers[party_id][0] if len(numbers[party_id]) == 1 else None,
                student_no, registration_no, class_name,
                issue=("系统有多条身份证记录" if len(numbers[party_id]) > 1 else
                       "系统未录入有效身份证号" if not any(numbers[party_id]) else None),
            )
            for party_id, name, student_no, registration_no, class_name in roster
        ]
        matched, differences = compare(system, excel)
        return await repository.replace_latest(
            session, org_id, user.user_id, request.file_name, len(system), len(excel), matched, differences
        )
