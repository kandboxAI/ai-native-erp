"""教师坐班（需求 10）的业务层：打卡录入与批量导入、日汇总、离岗预警。

需求原文：「对教师坐班（8:00-12:20）进行监管：通过指纹/刷脸门禁打卡，中途离岗时自动预警，
确保坐班在岗。取决于设备对接。」

**硬件边界（明确不做）**：本模块不与任何门禁厂商做协议对接，打卡数据只有两个入口——
人工录入与 Excel/CSV 批量导入；`edu_att_access_point.device_code` 仅作人工对照
（导入模板的「点位编号」列正式口径是 `point_no`，但填设备编码也会兜底认，见 `_point_index`）。

判定口径（写死在 `_compute_day`，便于复核）：

1. 坐班窗口 = 规则的 `start_time ~ end_time`，日期取 `edu_att_duty_daily.duty_date`；
2. 只用 `result_code='success'` 的打卡事件；失败事件只做留痕；
3. 累计离岗 = 把时间轴上相邻的「离开 → 再次进入」空档累加；末次离开未闭合时，
   按"截止到现在（或坐班结束）"补齐；
4. **有效例外**：
   - 自动识别 `normal_teaching`：离岗时段与当天**已发布课表**的上课区间重叠的部分不计入离岗；
   - 人工例外 `leave` / `business_trip` / `official_out`：整天免判（写 `exception_type_code`，由 `set_exception` 落库）；
5. 预警四类：`absent`（未到岗）/ `late`（迟到）/ `temporary_leave`（中途离岗）/ `early_leave`（早退），
   受规则里对应的 `enable_*` 开关控制；
6. 幂等：重算先软删当天旧日汇总行与**未处置**的预警，再按同一口径重算；
   已处置（`handled`）的预警保留，不会被重算抹掉人工核实结论。
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, time, timedelta
from typing import Any
from uuid import UUID

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.comments import Comment
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.datetime_local import LOCAL_TIMEZONE, format_display_datetime, local_now, parse_datetime_input
from app.framework.export.xlsx_builder import XLSX_MEDIA_TYPE
from app.framework.db.session import get_session_context

from . import duty_repository as repository
from .models import EduAccessEvent, EduDutyDaily, EduDutyWarning
from .schemas import DutyExceptionPayload, DutyRecomputePayload, DutyWarningHandle

PERM_LIST = "education:duty:list"
PERM_IMPORT = "education:duty:import"
PERM_RECOMPUTE = "education:duty:recompute"
PERM_HANDLE = "education:duty:handle"

DIRECTIONS = ("enter", "leave")
RESULTS = ("success", "fail")
SOURCES = ("manual", "import", "device")
# 整天免判的人工例外：这些情况下一律不产生迟到/未到岗/中途离岗/早退预警
FULL_EXEMPTIONS = ("leave", "business_trip", "official_out")
# 只免「离岗类」判定（中途离岗、早退），迟到与未到岗照判
LEAVE_ONLY_EXEMPTIONS = ("normal_teaching",)
IMPORT_HEADERS = ("教师工号", "打卡时间", "进出方向", "识别方式", "识别结果", "点位编号", "外部流水号", "置信度", "备注")
_DIRECTION_ALIASES = {"进入": "enter", "进": "enter", "入": "enter", "enter": "enter", "in": "enter",
                      "离开": "leave", "出": "leave", "leave": "leave", "out": "leave"}
_RESULT_ALIASES = {"成功": "success", "success": "success", "ok": "success",
                   "失败": "fail", "fail": "fail"}
_METHOD_ALIASES = {"刷脸": "face", "人脸": "face", "face": "face",
                   "指纹": "fingerprint", "fingerprint": "fingerprint",
                   "刷卡": "card", "card": "card", "ic": "card",
                   "手工": "manual", "manual": "manual"}


def _minutes(delta: timedelta) -> int:
    return max(0, int(delta.total_seconds() // 60))


def _as_local(value: datetime) -> datetime:
    """统一成学校本地时区。

    库里 `timestamptz` 取回来可能是 UTC（或其它偏移），而 `rule.start_time` 这类是**本地墙上时间**。
    一旦用 `.time()` 取时分（丢掉 tzinfo），跨时区就会错判（曾把 07:55 本地误算成 23:55 → 全天判「未到岗」）。
    """
    if value.tzinfo is None:
        return value.replace(tzinfo=LOCAL_TIMEZONE)
    return value.astimezone(LOCAL_TIMEZONE)


def _overlap(total_start: datetime, total_end: datetime, intervals: list[tuple[datetime, datetime]]) -> timedelta:
    """`[total_start, total_end)` 与若干区间集合的重叠总时长。"""
    overlap = timedelta()
    for start, end in intervals:
        low, high = max(total_start, start), min(total_end, end)
        if high > low:
            overlap += high - low
    return overlap


def _gaps(events: list[EduAccessEvent], day: date, now: datetime, window_end: datetime) -> tuple[list[tuple[datetime, datetime]], bool]:
    """把打卡事件收敛成「离岗空档」列表；返回 `(空档, 末次离开是否仍未闭合)`。"""
    pending_out: datetime | None = None
    gaps: list[tuple[datetime, datetime]] = []
    for occurred_at, direction in sorted((_as_local(event.occurred_at), event.direction_code) for event in events):
        if direction == "leave":
            if pending_out is None or occurred_at > pending_out:
                pending_out = occurred_at
        else:
            if pending_out is not None and occurred_at > pending_out:
                gaps.append((pending_out, occurred_at))
                pending_out = None
    if pending_out is None:
        return gaps, False
    closed_at = min(now, window_end)
    if closed_at > pending_out:
        gaps.append((pending_out, closed_at))
    return gaps, True


def _compute_day(
    *,
    day: date,
    rule: Any,
    events: list[EduAccessEvent],
    intervals: list[tuple[datetime, datetime]],
    exception_code: str | None,
    now: datetime,
) -> dict[str, Any]:
    """按规则把一天的打卡事件算成一条日汇总 + 若干预警（纯函数，便于复核与复现）。"""
    window_start = datetime.combine(day, rule.start_time, tzinfo=LOCAL_TIMEZONE)
    window_end = datetime.combine(day, rule.end_time, tzinfo=LOCAL_TIMEZONE)
    enters = [_as_local(event.occurred_at) for event in events if event.direction_code == "enter"]
    leaves = [_as_local(event.occurred_at) for event in events if event.direction_code == "leave"]
    first_in = min(enters) if enters else None
    last_out = max(leaves) if leaves else None
    gaps, currently_out = _gaps(events, day, now, window_end)

    released = sum((end - start for start, end in gaps), timedelta())
    excused = sum((_overlap(start, end, intervals) for start, end in gaps), timedelta())
    unexcused = released - excused
    total_leave_minutes = _minutes(released)
    unexcused_minutes = _minutes(unexcused)

    full_exempt = exception_code in FULL_EXEMPTIONS
    leave_only_exempt = exception_code in LEAVE_ONLY_EXEMPTIONS
    suppress_leave_judgement = full_exempt or leave_only_exempt

    late_minutes = 0
    absent = False
    early_leave = False
    early_leave_minutes = 0
    if not full_exempt:
        if rule.enable_late and first_in is not None and first_in.time() > rule.late_after_time:
            late_minutes = _minutes(first_in - window_start) or 1
        if rule.enable_absent and (first_in is None or first_in.time() > rule.absent_after_time):
            absent = True
        if rule.enable_early_leave and last_out is not None and last_out.time() < rule.early_leave_before_time:
            early_leave = True
            early_leave_minutes = _minutes(window_end - last_out) or 1

    if full_exempt:
        status_code = "exempt"
    elif exception_code in LEAVE_ONLY_EXEMPTIONS:
        # 全天在上课 → 既非在岗也非离岗，统一记「有效例外」
        status_code = "exempt"
    elif absent:
        status_code = "absent"
    elif late_minutes:
        status_code = "late"
    elif early_leave:
        status_code = "early_leave"
    elif currently_out and now < window_end:
        status_code = "left"
    elif now < window_end:
        status_code = "on_duty"
    else:
        status_code = "finished"

    warnings: list[dict[str, Any]] = []
    if full_exempt:
        warnings = []
    else:
        if absent:
            warnings.append({
                "warning_type_code": "absent",
                "severity_code": "major",
                "triggered_at": datetime.combine(day, rule.absent_after_time, tzinfo=LOCAL_TIMEZONE),
                "duration_minutes": 0,
                "evidence": f"坐班时段 {rule.start_time.strftime('%H:%M')}-{rule.end_time.strftime('%H:%M')}，"
                            f"截至 {rule.absent_after_time.strftime('%H:%M')} 无有效进校打卡",
            })
        if late_minutes:
            warnings.append({
                "warning_type_code": "late",
                "severity_code": "major" if late_minutes > 30 else "normal",
                "triggered_at": first_in,
                "duration_minutes": late_minutes,
                "evidence": f"首次进校 {first_in.strftime('%H:%M')}，晚于判定线 {rule.late_after_time.strftime('%H:%M')}",
            })
        if not suppress_leave_judgement:
            if rule.enable_temporary_leave and unexcused_minutes > rule.allowed_leave_minutes:
                longest = max(gaps, key=lambda item: item[1] - item[0])
                warnings.append({
                    "warning_type_code": "temporary_leave",
                    "severity_code": "major" if unexcused_minutes > max(60, rule.allowed_leave_minutes * 2) else "normal",
                    "triggered_at": longest[0],
                    "duration_minutes": unexcused_minutes,
                    "evidence": f"累计离岗 {total_leave_minutes} 分钟，其中非上课时段 {unexcused_minutes} 分钟，"
                                f"超出允许 {rule.allowed_leave_minutes} 分钟",
                })
            if early_leave:
                warnings.append({
                    "warning_type_code": "early_leave",
                    "severity_code": "normal",
                    "triggered_at": last_out,
                    "duration_minutes": early_leave_minutes,
                    "evidence": f"最后离校 {last_out.strftime('%H:%M')}，早于判定线 {rule.early_leave_before_time.strftime('%H:%M')}",
                })
    return {
        "status_code": status_code,
        "first_in_at": first_in,
        "last_out_at": last_out,
        "late_minutes": late_minutes,
        "early_leave_minutes": early_leave_minutes,
        "leave_minutes": total_leave_minutes,
        "punch_count": len(events),
        "warning_count": len(warnings),
        "exception_type_code": exception_code,
        "warnings": warnings,
    }


class DutyService:
    """教师坐班的唯一业务入口。"""

    async def options(self, user: AuthenticatedUser) -> dict[str, Any]:
        async with get_session_context() as session:
            return {
                "organizations": await repository.rule_organizations(session, user),
                "teachers": await repository.teachers(session, user),
                "points": [
                    {"id": str(row.id), "point_no": row.point_no, "point_name": row.point_name,
                     "point_type_code": row.point_type_code, "area_name": row.area_name, "is_active": row.is_active}
                    for row in await repository.points(session, user)
                ],
                "directions": await repository.dictionaries(session, "edu_duty_access_direction"),
                "methods": await repository.dictionaries(session, "edu_duty_access_method"),
                "results": await repository.dictionaries(session, "edu_duty_access_result"),
                "sources": await repository.dictionaries(session, "edu_duty_access_source"),
                "duty_statuses": await repository.dictionaries(session, "edu_duty_status"),
                "exception_types": await repository.dictionaries(session, "edu_duty_exception_type"),
                "warning_types": await repository.dictionaries(session, "edu_duty_warning_type"),
                "warning_severities": await repository.dictionaries(session, "edu_duty_warning_severity"),
                "warning_statuses": await repository.dictionaries(session, "edu_duty_warning_status"),
                "point_types": await repository.dictionaries(session, "edu_duty_point_type"),
            }

    async def teachers(self, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
        """教师分页清单（下拉与部门筛选共用，人数超过单次上限时必须走分页）。"""
        async with get_session_context() as session:
            return await repository.teachers_paged(
                session,
                user,
                keyword=getattr(params, "keyword", "") or "",
                department_id=getattr(params, "department_id", None),
                page=getattr(params, "page", 1),
                page_size=getattr(params, "page_size", 100),
            )

    # ───────── S-2：打卡数据入口 ─────────
    async def list_events(self, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
        async with get_session_context() as session:
            return await repository.list_events(session, user, params)

    async def export_events(self, user, params):
        permission = "education:duty:export"
        if permission not in user.permissions or PERM_LIST not in user.permissions:
            raise AppException(f"缺少权限：{permission}", status_code=403)
        async with get_session_context() as session:
            data = await repository.list_events(session, user, params.model_copy(update={"page":1,"page_size":10000}), permission=permission)
        if data["total"] > 10000:
            raise AppException("单次最多导出10000条，请缩小筛选范围")
        headers = [("occurred_at","打卡时间"),("teacher_name","教师"),("teacher_no","工号"),
            ("department_name","部门"),("point_name","门禁点位"),("direction_code","进出方向"),
            ("method_code","识别方式"),("result_code","识别结果"),("external_no","外部流水号"),
            ("confidence","置信度"),("note","备注")]
        labels = {"enter":"进入","leave":"离开","face":"刷脸","fingerprint":"指纹", "card":"刷卡","manual":"手工","success":"成功","fail":"失败"}
        wb = Workbook()
        sheet = wb.active
        sheet.title = "打卡流水"
        sheet.append([label for key,label in headers])
        for item in data["items"]:
            sheet.append([labels.get(item.get(key),item.get(key)) if key.endswith("_code") else item.get(key) for key,label in headers])
        for row in sheet:
            for cell in row:
                if isinstance(cell.value,str): cell.data_type = "s"
        sheet.freeze_panes = "A2"
        sheet.auto_filter.ref = sheet.dimensions
        for i in range(1,len(headers)+1): sheet.column_dimensions[sheet.cell(1,i).column_letter].width=22
        buffer = io.BytesIO()
        wb.save(buffer)
        return "教师打卡流水.xlsx",buffer.getvalue()

    async def add_events(self, user: AuthenticatedUser, payload: Any) -> dict[str, Any]:
        """手工录入：单条（`AccessEventEntry`）或批量（`AccessEventBatch`）共用一条落库路径。

        入参既接受 `AccessEventEntry` 模型，也接受等价字典（便于脚本与冒烟直接调用）。
        """
        from pydantic import ValidationError

        from .schemas import AccessEventBatch, AccessEventEntry

        if PERM_IMPORT not in user.permissions:
            raise AppException(f"缺少权限：{PERM_IMPORT}", status_code=403)
        if isinstance(payload, list):
            raw_items: list[Any] = payload
            source_code = "manual"
        elif isinstance(payload, AccessEventBatch):
            raw_items = list(payload.items)
            source_code = payload.source_code or "manual"
        else:
            raw_items = [payload]
            source_code = "manual"
        if not raw_items:
            raise AppException("打卡数据不能为空", status_code=400)
        try:
            items = [
                item if isinstance(item, AccessEventEntry) else AccessEventEntry.model_validate(item)
                for item in raw_items
            ]
        except ValidationError as exc:
            raise AppException("；".join(error["msg"] for error in exc.errors())) from exc
        entries = [
            {
                "teacher_id": UUID(str(item.teacher_id)),
                "point_id": UUID(str(item.point_id)) if item.point_id else None,
                "occurred_at": parse_datetime_input(item.occurred_at),
                "direction_code": item.direction_code,
                "method_code": item.method_code,
                "result_code": item.result_code,
                "external_no": item.external_no or None,
                "confidence": item.confidence,
                "note": item.note,
            }
            for item in items
        ]
        async with get_session_context() as session:
            return await self._insert_entries(session, user, entries, source_code=source_code, total_rows=len(items))

    async def remove_event(self, user: AuthenticatedUser, event_id: UUID) -> dict[str, Any]:
        if PERM_IMPORT not in user.permissions:
            raise AppException(f"缺少权限：{PERM_IMPORT}", status_code=403)
        async with get_session_context() as session:
            org_ids = await repository.org_ids_of(user)
            removed = await repository.soft_delete_event(session, event_id, org_ids, user.user_id)
            if not removed:
                raise AppException("打卡记录不存在或无权删除", status_code=404)
            await session.commit()
            return {"id": str(event_id), "deleted": True}

    def build_template(self) -> tuple[str, bytes]:
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = "教师打卡"
        head_font = Font(bold=True, color="FFFFFF")
        head_fill = PatternFill("solid", fgColor="4472C4")
        sheet.append(list(IMPORT_HEADERS))
        for cell in sheet[1]:
            cell.font = head_font
            cell.fill = head_fill
            cell.alignment = Alignment(horizontal="center")
        sheet.append(["T0001", "2026-10-12 08:05", "进入", "刷脸", "成功", "GATE-01", "IMP-0001", 96, ""])
        sheet.append(["T0001", "2026-10-12 11:30", "离开", "刷脸", "成功", "GATE-01", "IMP-0002", 95, "去实训室"])
        sheet.append(["T0001", "2026-10-12 11:55", "进入", "刷脸", "成功", "GATE-01", "IMP-0003", 97, ""])
        for index, header in enumerate(IMPORT_HEADERS, start=1):
            sheet.column_dimensions[sheet.cell(row=1, column=index).column_letter].width = max(12, len(header) * 2 + 4)
        for column, labels in (("C", "进入,离开"), ("D", "刷脸,指纹,刷卡,手工"), ("E", "成功,失败")):
            validation = DataValidation(type="list", formula1=f'"{labels}"', allow_blank=False)
            validation.showDropDown = False
            validation.showErrorMessage = True
            validation.errorTitle = "请选择有效值"
            validation.error = "请从下拉列表选择，不要填写其他内容。"
            validation.errorStyle = "stop"
            sheet.add_data_validation(validation)
            validation.add(f"{column}2:{column}5001")
        sheet["G1"].comment = Comment("同组织内每条源事件使用唯一流水号；重复上传相同事件跳过。修改时间需要更正原记录，不能将同号作为另一条新事件。没有可靠流水号时可留空。", "导入说明")
        sheet.freeze_panes = "A2"
        buffer = io.BytesIO()
        workbook.save(buffer)
        return "教师打卡导入模板.xlsx", buffer.getvalue()

    def parse_workbook(self, filename: str, content: bytes) -> list[dict[str, Any]]:
        """解析 xlsx / csv。返回原始行（中文表头），字段清洗在 `import_events` 里做。

        **不做门禁厂商协议对接**：只认这份固定模板（或同构 CSV）。
        """
        name = (filename or "").lower()
        if name.endswith(".csv"):
            text = content.decode("utf-8-sig", errors="replace")
            rows = list(csv.reader(io.StringIO(text)))
            header_index = 0
        elif name.endswith((".xlsx", ".xlsm")):
            workbook = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
            sheet = workbook.worksheets[0]
            rows = [[cell for cell in row] for row in sheet.iter_rows(values_only=True)]
            header_index = 0
        else:
            raise AppException("只支持 .xlsx / .csv 格式的打卡数据文件", status_code=400)
        if not rows:
            raise AppException("导入文件为空", status_code=400)
        header = [str(value).strip() if value is not None else "" for value in rows[header_index]]
        missing = [name_ for name_ in ("教师工号", "打卡时间") if name_ not in header]
        if missing:
            raise AppException(f"导入文件缺少必需列：{'、'.join(missing)}", status_code=400)
        items: list[dict[str, Any]] = []
        for offset, raw in enumerate(rows[header_index + 1:], start=header_index + 2):
            if raw is None or all(value in (None, "") for value in raw):
                continue
            record = {header[index]: (raw[index] if index < len(raw) else None) for index in range(len(header))}
            record["__row__"] = offset
            items.append(record)
        if not items:
            raise AppException("导入文件没有数据行", status_code=400)
        if len(items) > 5000:
            raise AppException("单次导入最多 5000 行，请拆分文件", status_code=400)
        return items

    @staticmethod
    def _point_index(point_rows: list[Any]) -> tuple[dict[str, UUID], dict[str, UUID]]:
        """点位索引：`点位编号 → id` 与 `设备编码 → id` 两张表。

        导入模板里的「点位编号」列要求填 `edu_att_access_point.point_no`（如 MJ0001），
        但门禁点位管理页面上更显眼的是「设备编码」（如 DM-001），实际使用时经常填混。
        这里再做一张设备编码索引做兜底：只有当设备编码在当前学校唯一时才登记，
        避免重号时把打卡记到错误的点位上。
        """
        by_no: dict[str, UUID] = {}
        by_device: dict[str, UUID] = {}
        ambiguous: set[str] = set()
        for row in point_rows:
            point_id = UUID(str(row.id))
            by_no[str(row.point_no).strip()] = point_id
            device = str(row.device_code or "").strip()
            if not device:
                continue
            if device in by_device and by_device[device] != point_id:
                ambiguous.add(device)
            by_device[device] = point_id
        for device in ambiguous:
            by_device.pop(device, None)
        # 点位编号优先：设备编码若与某个点位编号重名，以点位编号为准
        return by_no, {k: v for k, v in by_device.items() if k not in by_no}

    def _to_entries(self, rows: list[dict[str, Any]], teachers: dict[str, str], points: dict[str, str], devices: dict[str, UUID] | None = None) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        devices = devices or {}
        valid_nos = "、".join(list(points.keys())[:10]) or "（当前学校还没有门禁点位）"
        for row in rows:
            row_no = row.get("__row__")
            teacher_no = str(row.get("教师工号") or "").strip()
            if teacher_no not in teachers:
                raise AppException(f"第 {row_no} 行：教师工号 {teacher_no or '（空）'} 不存在或不在当前学校", status_code=400)
            occurred_at = parse_datetime_input(row.get("打卡时间"))
            if occurred_at is None:
                raise AppException(f"第 {row_no} 行：打卡时间格式不正确，建议形如 2026-10-12 08:05", status_code=400)
            direction_raw = str(row.get("进出方向") or "进入").strip()
            direction = _DIRECTION_ALIASES.get(direction_raw.lower() if direction_raw.isascii() else direction_raw, direction_raw)
            if direction not in DIRECTIONS:
                raise AppException(f"第 {row_no} 行：进出方向取值无效（应为 进入/离开）", status_code=400)
            method_raw = str(row.get("识别方式") or "manual").strip()
            method = _METHOD_ALIASES.get(method_raw.lower() if method_raw.isascii() else method_raw, method_raw)
            result_raw = str(row.get("识别结果") or "成功").strip()
            result = _RESULT_ALIASES.get(result_raw.lower() if result_raw.isascii() else result_raw, result_raw)
            if result not in RESULTS:
                raise AppException(f"第 {row_no} 行：识别结果取值无效（应为 成功/失败）", status_code=400)
            point_no = str(row.get("点位编号") or "").strip()
            if point_no and point_no not in points and point_no not in devices:
                raise AppException(
                    f"第 {row_no} 行：点位编号 {point_no} 不存在；"
                    f"请填「门禁点位管理」里的点位编号（当前可用：{valid_nos}）",
                    status_code=400,
                )
            point_id = points.get(point_no) or devices.get(point_no)
            confidence = row.get("置信度")
            try:
                confidence = int(confidence) if confidence not in (None, "") else None
            except (TypeError, ValueError):
                raise AppException(f"第 {row_no} 行：置信度应为 0-100 的整数", status_code=400) from None
            if confidence is not None and not 0 <= confidence <= 100:
                raise AppException(f"第 {row_no} 行：置信度应在 0-100 之间", status_code=400)
            entries.append({
                "teacher_id": teachers[teacher_no],
                "point_id": point_id,
                "occurred_at": occurred_at,
                "direction_code": direction,
                "method_code": method,
                "result_code": result,
                "external_no": (str(row.get("外部流水号")).strip() or None) if row.get("外部流水号") not in (None, "") else None,
                "confidence": confidence,
                "note": (str(row.get("备注")).strip() or None) if row.get("备注") not in (None, "") else None,
            })
        return entries

    async def import_events(self, user: AuthenticatedUser, filename: str, content: bytes, *, allow_update_existing=False) -> dict[str, Any]:
        if PERM_IMPORT not in user.permissions:
            raise AppException(f"缺少权限：{PERM_IMPORT}", status_code=403)
        rows = self.parse_workbook(filename, content)
        async with get_session_context() as session:
            teachers = {
                row["teacher_no"]: UUID(row["id"]) for row in await repository.teachers(session, user)
            }
            by_no, by_device = self._point_index(await repository.points(session, user))
            entries = self._to_entries(rows, teachers, by_no, by_device)
            return await self._insert_entries(session, user, entries, source_code="import", total_rows=len(rows), allow_update_existing=allow_update_existing)

    async def import_events_text(self, user: AuthenticatedUser, rows: list[dict[str, Any]]) -> dict[str, Any]:
        """结构化导入（供冒烟与其它模块调用，绕过文件解析）。"""
        if PERM_IMPORT not in user.permissions:
            raise AppException(f"缺少权限：{PERM_IMPORT}", status_code=403)
        async with get_session_context() as session:
            teachers = {row["teacher_no"]: UUID(row["id"]) for row in await repository.teachers(session, user)}
            by_no, by_device = self._point_index(await repository.points(session, user))
            entries = self._to_entries(rows, teachers, by_no, by_device)
            return await self._insert_entries(session, user, entries, source_code="import", total_rows=len(rows))

    async def _insert_entries(
        self,
        session: AsyncSession,
        user: AuthenticatedUser,
        entries: list[dict[str, Any]],
        *,
        source_code: str,
        total_rows: int,
        allow_update_existing: bool = False,
    ) -> dict[str, Any]:
        """落库前的统一校验 + 幂等写入。人工录入与批量导入都走这里。"""
        org_ids = await repository.org_ids_of(user)
        if not org_ids:
            raise AppException("当前账号没有可写组织，无法录入打卡数据", status_code=403)
        teacher_ids = {entry["teacher_id"] for entry in entries}
        org_of_teacher = {
            UUID(row["id"]): UUID(row["org_id"]) for row in await repository.teachers(session, user, ids=list(teacher_ids))
        }
        missing = teacher_ids - set(org_of_teacher)
        if missing:
            raise AppException("教师不存在或无权录入该教师的打卡数据", status_code=404)
        point_ids = {entry["point_id"] for entry in entries if entry["point_id"]}
        if point_ids:
            known_points = {UUID(str(row.id)) for row in await repository.points(session, user, ids=list(point_ids))}
            if point_ids - known_points:
                raise AppException("门禁点位不存在或不属于当前学校", status_code=404)
        directions = await repository.dict_codes(session, "edu_duty_access_direction")
        results = await repository.dict_codes(session, "edu_duty_access_result")
        methods = await repository.dict_codes(session, "edu_duty_access_method")

        now = local_now()
        external_nos = {str(entry["external_no"]) for entry in entries if entry["external_no"]}
        event_org_ids = set(org_of_teacher.values())
        await repository.lock_import_organizations(session, event_org_ids)
        duplicates = await repository.existing_external_events(session, event_org_ids, external_nos)
        created = 0
        updated = 0
        skipped = 0
        seen = {}
        duplicate_details = []
        for entry in entries:
            if entry["occurred_at"] is None:
                raise AppException("打卡时间格式不正确", status_code=400)
            if entry["direction_code"] not in directions:
                raise AppException(f"进出方向取值无效：{entry['direction_code']}", status_code=400)
            if entry["result_code"] not in results:
                raise AppException(f"识别结果取值无效：{entry['result_code']}", status_code=400)
            if entry["method_code"] not in methods:
                raise AppException(f"识别方式取值无效：{entry['method_code']}", status_code=400)
            if entry["occurred_at"] > now:
                raise AppException("不能录入未来时间的打卡数据", status_code=400)
            external_no = entry["external_no"]
            identity = (org_of_teacher[entry["teacher_id"]], external_no)
            fields = ("teacher_id","point_id","occurred_at","direction_code","method_code","result_code","confidence","note")
            if external_no and identity in seen:
                if any(seen[identity].get(key) != entry.get(key) for key in fields):
                    raise AppException(f"同一文件中外部流水号 {external_no} 对应不同打卡事件，请为每条源事件填写唯一流水号")
                skipped += 1
                continue
            if external_no:
                seen[identity] = entry
            existing = duplicates.get(identity) if external_no else None
            if existing is not None:
                if existing.teacher_id != entry["teacher_id"]:
                    raise AppException(f"外部流水号 {external_no} 已属于另一名教师，请核对源流水号")
                changed = any(getattr(existing, key) != entry.get(key) for key in fields)
                if changed and allow_update_existing:
                    for key in fields:
                        setattr(existing, key, entry.get(key))
                    existing.updated_by = user.user_id
                    existing.updated_at = local_now()
                    session.add(existing)
                    updated += 1
                else:
                    skipped += 1
                    duplicate_details.append({"external_no":external_no,"existing_time":format_display_datetime(existing.occurred_at),
                        "incoming_time":format_display_datetime(entry["occurred_at"]),"changed":changed})
                continue
            # 打卡事件的 org_id 取教师所属组织，保证数据范围与教师一致
            session.add(EduAccessEvent(
                org_id=org_of_teacher[entry["teacher_id"]],
                source_code=source_code,
                created_by=user.user_id,
                updated_by=user.user_id,
                **entry,
            ))
            created += 1
        await session.commit()
        return {"total_rows": total_rows, "created": created, "updated": updated, "skipped": skipped,
            "duplicate_details":duplicate_details[:20], "source": source_code}

    # ───────── S-3：日汇总与预警计算 ─────────
    async def recompute(self, user: AuthenticatedUser, payload: Any) -> dict[str, Any]:
        if PERM_RECOMPUTE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_RECOMPUTE}", status_code=403)
        if not isinstance(payload, DutyRecomputePayload):
            payload = DutyRecomputePayload.model_validate(payload)
        org_ids = await repository.org_ids_of(user)
        if not org_ids:
            raise AppException("当前账号没有可写组织，无法重算", status_code=403)
        teacher_filter = [UUID(str(payload.teacher_id))] if payload.teacher_id else None
        async with get_session_context() as session:
            teachers = await repository.teachers(session, user, ids=teacher_filter)
            departments = await repository.departments_of_teachers(session, {UUID(row["id"]) for row in teachers})
            org_of_teacher = {UUID(row["id"]): UUID(row["org_id"]) for row in teachers}
            now = local_now()
            days = [
                payload.date_from + timedelta(days=offset)
                for offset in range((payload.date_to - payload.date_from).days + 1)
            ]
            day_count = len(days)
            daily_written = 0
            warnings_written = 0
            skipped_days = 0
            skipped_no_rule = 0
            skipped_weekend = 0
            pending: list[dict[str, Any]] = []
            seen_pairs: set[tuple[UUID, date]] = set()
            for row in teachers:
                teacher_id = UUID(row["id"])
                for day in days:
                    # 周末不坐班：不生成日汇总，「未到岗」也不在周末成立
                    if day.isoweekday() >= 6:
                        skipped_days += 1
                        skipped_weekend += 1
                        continue
                    rule = await repository.active_rule(
                        session, [org_of_teacher[teacher_id]], day, departments.get(teacher_id)
                    )
                    if rule is None:
                        skipped_days += 1
                        skipped_no_rule += 1
                        continue
                    start = datetime.combine(day, time.min, tzinfo=LOCAL_TIMEZONE)
                    events = await repository.events_between(
                        session,
                        org_ids=[org_of_teacher[teacher_id]],
                        teacher_ids={teacher_id},
                        start=start,
                        end=start + timedelta(days=1),
                    )
                    intervals = await repository.published_teaching_intervals(
                        session, org_ids=[org_of_teacher[teacher_id]], teacher_id=teacher_id, day=day
                    )
                    existing_day = (await repository.daily_map(
                        session, org_ids=[org_of_teacher[teacher_id]], teacher_ids={teacher_id}, day=day
                    )).get(teacher_id)
                    exception_code = existing_day.exception_type_code if existing_day is not None else None
                    # 同一 (教师, 日期) 只算一次：重复进入会让同一组合被写两遍，撞唯一索引
                    if (teacher_id, day) in seen_pairs:
                        continue
                    seen_pairs.add((teacher_id, day))
                    result = _compute_day(
                        day=day, rule=rule, events=events, intervals=intervals,
                        exception_code=exception_code, now=now,
                    )
                    pending.append({
                        "teacher_id": teacher_id,
                        "org_id": org_of_teacher[teacher_id],
                        "day": day,
                        "rule_id": rule.id,
                        "existing": existing_day,
                        "result": result,
                    })
            # 先软删旧行（日汇总全部重算，预警只清未处置的），再落新行，避免撞部分唯一索引
            old_daily = [
                item["existing"] for item in pending if item["existing"] is not None
            ]
            await repository.soft_delete_daily(session, old_daily, user.user_id, now)
            old_warnings = await repository.warning_rows(
                session,
                teacher_ids={item["teacher_id"] for item in pending},
                date_from=payload.date_from,
                date_to=payload.date_to,
            )
            await repository.soft_delete_warnings(session, old_warnings, user.user_id, now)
            live_keys = await repository.live_warning_keys(
                session, org_ids, {item["teacher_id"] for item in pending}, set(days)
            )

            per_org_new: dict[UUID, int] = {}
            for item in pending:
                new_warning_count = sum(
                    1 for warning in item["result"]["warnings"]
                    if (item["teacher_id"], item["day"], warning["warning_type_code"]) not in live_keys
                )
                per_org_new[item["org_id"]] = per_org_new.get(item["org_id"], 0) + new_warning_count
            numbers: dict[UUID, list[str]] = {}
            for org_id, count in per_org_new.items():
                numbers[org_id] = await repository.next_warning_nos(session, org_id=org_id, count=count)
            cursors: dict[UUID, int] = {}
            # 本批次已插入的唯一键：`live_keys` 是插入前的快照，同一批次内若出现
            # 重复的 (教师, 日期, 类型)（例如教师清单重复），第二行会撞唯一索引。
            inserted_keys: set[tuple[UUID, date, str]] = set()

            for item in pending:
                result = item["result"]
                session.add(EduDutyDaily(
                    org_id=item["org_id"],
                    teacher_id=item["teacher_id"],
                    duty_date=item["day"],
                    rule_id=item["rule_id"],
                    status_code=result["status_code"],
                    first_in_at=result["first_in_at"],
                    last_out_at=result["last_out_at"],
                    late_minutes=result["late_minutes"],
                    early_leave_minutes=result["early_leave_minutes"],
                    leave_minutes=result["leave_minutes"],
                    punch_count=result["punch_count"],
                    warning_count=result["warning_count"],
                    exception_type_code=result["exception_type_code"],
                    computed_at=now,
                    created_by=user.user_id,
                    updated_by=user.user_id,
                ))
                daily_written += 1
                org_numbers = numbers.get(item["org_id"], [])
                for warning in result["warnings"]:
                    key = (item["teacher_id"], item["day"], warning["warning_type_code"])
                    if key in live_keys or key in inserted_keys:
                        continue
                    cursor = cursors.get(item["org_id"], 0)
                    if cursor >= len(org_numbers):
                        continue
                    session.add(EduDutyWarning(
                        org_id=item["org_id"],
                        warning_no=org_numbers[cursor],
                        teacher_id=item["teacher_id"],
                        duty_date=item["day"],
                        created_by=user.user_id,
                        updated_by=user.user_id,
                        **warning,
                    ))
                    cursors[item["org_id"]] = cursor + 1
                    inserted_keys.add(key)
                    warnings_written += 1
            await session.commit()
            return {
                "date_from": payload.date_from.isoformat(),
                "date_to": payload.date_to.isoformat(),
                "teachers": len(teachers),
                "days": day_count,
                "daily_written": daily_written,
                "warnings_written": warnings_written,
                "skipped_days": skipped_days,
                "skipped_no_rule": skipped_no_rule,
                "skipped_weekend": skipped_weekend,
                "computed_at": format_display_datetime(now),
            }

    async def set_exception(self, user: AuthenticatedUser, payload: Any) -> dict[str, Any]:
        """登记/撤销某教师某天的有效例外，并立刻按新例外重算该天。"""
        if PERM_HANDLE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_HANDLE}", status_code=403)
        if not isinstance(payload, DutyExceptionPayload):
            payload = DutyExceptionPayload.model_validate(payload)

        async with get_session_context() as session:
            org_ids = await repository.org_ids_of(user)
            teacher_id = UUID(str(payload.teacher_id))
            known = await repository.teachers(session, user, ids=[teacher_id])
            if not known:
                raise AppException("教师不存在或无权维护该教师坐班", status_code=404)
            if payload.exception_type_code:
                allowed = await repository.dict_codes(session, "edu_duty_exception_type")
                if payload.exception_type_code not in allowed:
                    raise AppException(f"有效例外类型取值无效：{payload.exception_type_code}", status_code=400)
            row = (await repository.daily_map(
                session, org_ids=org_ids, teacher_ids={teacher_id}, day=payload.duty_date
            )).get(teacher_id)
            if row is None:
                raise AppException("该教师当天还没有坐班汇总，请先重算再登记例外", status_code=404)
            row.exception_type_code = payload.exception_type_code
            row.remark = payload.remark
            row.updated_by = user.user_id
            session.add(row)
            await session.commit()
        return await self.recompute(
            user,
            DutyRecomputePayload(date_from=payload.duty_date, date_to=payload.duty_date, teacher_id=payload.teacher_id),
        )

    async def list_daily(self, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
        async with get_session_context() as session:
            return await repository.list_daily(session, user, params)

    async def list_warnings(self, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
        if PERM_LIST not in user.permissions:
            raise AppException("没有查看坐班预警的权限", status_code=403)
        async with get_session_context() as session:
            return await repository.list_warnings(session, user, params)

    async def handle_warning(self, user: AuthenticatedUser, warning_id: UUID, payload: Any) -> dict[str, Any]:
        if PERM_HANDLE not in user.permissions:
            raise AppException(f"缺少权限：{PERM_HANDLE}", status_code=403)
        if not isinstance(payload, DutyWarningHandle):
            payload = DutyWarningHandle.model_validate(payload)
        async with get_session_context() as session:
            row = await repository.warning_of(session, user, warning_id)
            if row is None:
                raise AppException("预警不存在或无权处置", status_code=404)
            if row.status_code == "handled":
                raise AppException("该预警已处置，请勿重复提交", status_code=409)
            row.status_code = "handled"
            row.conclusion = payload.conclusion
            row.remark = payload.remark
            row.handler_id = user.user_id
            row.handled_at = local_now()
            row.updated_by = user.user_id
            session.add(row)
            await session.flush()
            response = {
                "id": str(row.id),
                "status_code": row.status_code,
                "handler_id": str(row.handler_id),
                "handled_at": format_display_datetime(row.handled_at),
            }
            await session.commit()
            return response

    async def _live_today_rows(
        self,
        session: AsyncSession,
        *,
        teachers: list[dict[str, Any]],
        teacher_ids: set[UUID],
        existing: set[tuple[UUID, date]],
        names: dict[UUID, dict[str, Any]],
        depts: dict[UUID, str | None],
        today: date,
    ) -> tuple[list[dict[str, Any]], int]:
        """实时算「今天」的日汇总（不落库），并给出当天应坐班教师数。

        日汇总只有重算之后才存在，而重算需要 `education:duty:recompute`（只给了教务处）。
        若今日监管只读落库数据，管理员/校长这类没有重算权限的账号打开页面就是空的。
        这里复用 `_compute_day` 的同一口径在内存里算一遍，保证「实时看到的」与
        「点重算后落库的」完全一致；预警仍然只由重算落库，避免绕过权限写数据。
        """
        # 周末不坐班：与重算保持同一口径（`day.isoweekday() >= 6` 直接跳过）
        if today.isoweekday() >= 6:
            return [], 0
        departments = await repository.departments_of_teachers(session, teacher_ids)
        org_of_teacher = {UUID(row["id"]): UUID(row["org_id"]) for row in teachers}
        all_orgs = sorted(set(org_of_teacher.values()), key=str)
        if not all_orgs:
            return [], 0
        day_start = datetime.combine(today, time.min, tzinfo=LOCAL_TIMEZONE)
        events = await repository.events_between(
            session,
            org_ids=all_orgs,
            teacher_ids=teacher_ids,
            start=day_start,
            end=day_start + timedelta(days=1),
        )
        events_of: dict[UUID, list[EduAccessEvent]] = {}
        for event in events:
            events_of.setdefault(UUID(str(event.teacher_id)), []).append(event)
        intervals_of = await repository.published_teaching_intervals_bulk(
            session, org_ids=all_orgs, teacher_ids=teacher_ids, day=today
        )

        rule_cache: dict[tuple[UUID, UUID | None], Any] = {}
        now = local_now()
        live: list[dict[str, Any]] = []
        expected = 0
        for row in teachers:
            teacher_id = UUID(row["id"])
            org_id = org_of_teacher[teacher_id]
            department_id = departments.get(teacher_id)
            cache_key = (org_id, department_id)
            if cache_key not in rule_cache:
                rule_cache[cache_key] = await repository.active_rule(
                    session, [org_id], today, department_id
                )
            rule = rule_cache[cache_key]
            if rule is None:
                continue
            expected += 1
            if (teacher_id, today) in existing:
                continue
            result = _compute_day(
                day=today,
                rule=rule,
                events=events_of.get(teacher_id, []),
                intervals=intervals_of.get(teacher_id, []),
                exception_code=None,
                now=now,
            )
            live.append({
                "id": f"live-{today.isoformat()}-{teacher_id}",
                "teacher_id": str(teacher_id),
                "teacher_no": (names.get(teacher_id) or {}).get("teacher_no"),
                "teacher_name": (names.get(teacher_id) or {}).get("full_name"),
                "department_name": depts.get(teacher_id),
                "duty_date": today.isoformat(),
                "status_code": result["status_code"],
                "first_in_at": format_display_datetime(result["first_in_at"]),
                "last_out_at": format_display_datetime(result["last_out_at"]),
                "leave_minutes": result["leave_minutes"],
                "late_minutes": result["late_minutes"],
                "warning_count": result["warning_count"],
                "exception_type_code": result["exception_type_code"],
                # 实时行：提醒前端这行还没落库，预警要点「重算」才会生成
                "is_live": True,
            })
        return live, expected

    async def dashboard(self, user: AuthenticatedUser, params: Any) -> dict[str, Any]:
        """坐班看板：日汇总 + 月度统计（S-4 的「本人看板与月度统计来自后端」）。

        **组织口径**：教师清单走权限数据范围（`scoped_conditions`），日汇总/预警
        只按这批教师收口，不再叠加「可写组织」过滤——教师挂校区、操作人可能是根组织
        管理员，叠加组织过滤会让管理员看不到任何校区数据。
        """
        async with get_session_context() as session:
            scope_teacher_ids: set[UUID] | None = None
            if params.mine:
                scope_teacher_ids = set(await repository.current_teacher_ids(session, user))
                if not scope_teacher_ids:
                    return {"is_teacher": False, "daily": [], "monthly": [], "summary": _empty_summary()}
            if params.teacher_id:
                scope_teacher_ids = {UUID(str(params.teacher_id))}
            teachers = await repository.teachers(session, user, ids=list(scope_teacher_ids) if scope_teacher_ids else None)
            teacher_ids = {UUID(row["id"]) for row in teachers}
            teacher_orgs = {UUID(row["id"]): row["org_id"] for row in teachers}
            month_start = params.month_start or _default_month_start()
            month_end = params.month_end or _month_end(month_start)
            rows = await repository.daily_rows(
                session, teacher_ids=teacher_ids, date_from=month_start, date_to=month_end
            )
            warnings = await repository.warning_rows(
                session, teacher_ids=teacher_ids, date_from=month_start, date_to=month_end
            )
            names = {
                UUID(row["id"]): {"teacher_no": row["teacher_no"], "full_name": row["full_name"]} for row in teachers
            }
            # 部门随行带回：教师人数超过单页时，前端拿不到完整教师清单来反推部门
            depts = await repository.teacher_department_names(session, teacher_ids)
            daily = [
                {
                    "id": str(row.id),
                    "teacher_id": str(row.teacher_id),
                    "org_id": teacher_orgs.get(row.teacher_id),
                    "teacher_no": (names.get(row.teacher_id) or {}).get("teacher_no"),
                    "teacher_name": (names.get(row.teacher_id) or {}).get("full_name"),
                    "department_name": depts.get(row.teacher_id),
                    "duty_date": row.duty_date.isoformat(),
                    "status_code": row.status_code,
                    "first_in_at": format_display_datetime(row.first_in_at),
                    "last_out_at": format_display_datetime(row.last_out_at),
                    "leave_minutes": row.leave_minutes,
                    "late_minutes": row.late_minutes,
                    "warning_count": row.warning_count,
                    "exception_type_code": row.exception_type_code,
                    "is_live": False,
                }
                for row in sorted(rows, key=lambda item: (item.duty_date, str(item.teacher_id)), reverse=True)
            ]
            # 「今日监管」不能只靠重算产物：日汇总是「重算」之后才落库的，当天没人重算
            # 就一行都没有，页面会显示应坐班 0 人、列表空白。这里对当天缺日汇总的教师
            # 按同一套 `_compute_day` 实时算一行（**不落库**，落库仍由重算负责），
            # 让「应坐班/在岗/异常」的口径与重算结果一致。
            today = local_now().date()
            expected_today = 0
            if month_start <= today <= month_end and teacher_ids:
                live_daily, expected_today = await self._live_today_rows(
                    session,
                    teachers=teachers,
                    teacher_ids=teacher_ids,
                    existing={(row.teacher_id, row.duty_date) for row in rows},
                    names=names,
                    depts=depts,
                    today=today,
                )
                for live_row in live_daily:
                    live_row["org_id"] = teacher_orgs.get(UUID(live_row["teacher_id"]))
                daily = sorted(
                    live_daily + daily,
                    key=lambda item: (item["duty_date"], str(item["teacher_id"])),
                    reverse=True,
                )
            monthly: dict[UUID, dict[str, Any]] = {
                teacher_id: {
                    "teacher_id": str(teacher_id),
                    "org_id": teacher_orgs.get(teacher_id),
                    "teacher_no": (names.get(teacher_id) or {}).get("teacher_no"),
                    "teacher_name": (names.get(teacher_id) or {}).get("full_name"),
                    "department_name": depts.get(teacher_id),
                    "month": month_start.strftime("%Y-%m"),
                    "required_days": 0,
                    "normal_days": 0,
                    "late_count": 0,
                    "absent_count": 0,
                    "temporary_leave_count": 0,
                    "early_leave_count": 0,
                    "exception_days": 0,
                    "leave_minutes": 0,
                    "attendance_rate": 100.0,
                }
                for teacher_id in teacher_ids
            }
            for row in rows:
                item = monthly[row.teacher_id]
                item["required_days"] += 1
                item["leave_minutes"] += row.leave_minutes
                if row.exception_type_code:
                    item["exception_days"] += 1
                if row.warning_count == 0:
                    item["normal_days"] += 1
            for row in warnings:
                item = monthly[row.teacher_id]
                item[f"{row.warning_type_code}_count"] = item.get(f"{row.warning_type_code}_count", 0) + 1
            for item in monthly.values():
                required = item["required_days"]
                abnormal = item["late_count"] + item["absent_count"] + item["temporary_leave_count"] + item["early_leave_count"]
                item["attendance_rate"] = round(100.0 * (required - (item["absent_count"] + item["temporary_leave_count"])) / required, 1) if required else 100.0
                item["abnormal_count"] = abnormal
            return {
                "is_teacher": bool(scope_teacher_ids) if scope_teacher_ids is not None else True,
                "month": month_start.strftime("%Y-%m"),
                # 「今日监管」用这个日期判断哪些行属于今天，避免前端本地时区与后端不一致
                "today": today.isoformat(),
                "daily": daily,
                "monthly": sorted(monthly.values(), key=lambda item: str(item["teacher_no"])),
                "summary": {
                    "teachers": len(teacher_ids),
                    "daily_records": len(rows),
                    # 今日应坐班教师数 = 当天命中生效坐班规则的教师数（与是否已重算无关）
                    "expected_today": expected_today,
                    "warning_total": len(warnings),
                    "pending_warnings": sum(1 for row in warnings if row.status_code == "pending"),
                    "absent_total": sum(1 for row in warnings if row.warning_type_code == "absent"),
                    "late_total": sum(1 for row in warnings if row.warning_type_code == "late"),
                    "temporary_leave_total": sum(1 for row in warnings if row.warning_type_code == "temporary_leave"),
                    "early_leave_total": sum(1 for row in warnings if row.warning_type_code == "early_leave"),
                },
            }


def _default_month_start() -> date:
    today = local_now().date()
    return today.replace(day=1)


def _month_end(month_start: date) -> date:
    if month_start.month == 12:
        following = month_start.replace(year=month_start.year + 1, month=1, day=1)
    else:
        following = month_start.replace(month=month_start.month + 1, day=1)
    return following - timedelta(days=1)


def _empty_summary() -> dict[str, int]:
    return {
        "teachers": 0, "daily_records": 0, "warning_total": 0, "pending_warnings": 0,
        "absent_total": 0, "late_total": 0, "temporary_leave_total": 0, "early_leave_total": 0,
    }


service = DutyService()
