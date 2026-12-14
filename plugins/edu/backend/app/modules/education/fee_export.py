"""教育学费（L3）Excel 导出（需求 85 / 87 ·缺口 F-3）。

设计要点
--------
1. **列顺序按业务口径，不按字母序**：``build_xlsx_bytes`` 默认按字段名排序，
   业务导出需要「先班级后金额」的可读列序，因此显式传 ``column_order``。
2. **导出行用语义化键**（``student_no`` / ``class_name``），避开框架
   ``prepare_export_row`` 会剔除的 ``id`` 与 ``*_id``。
3. **导出口径与列表一致**：行数据直接复用 ``fee_row`` / ``payment_row`` 的同一份查询与
   同一套数据范围（``PERM_VIEW``），不另开查询，避免「页面看到的」与「导出的」对不上。
4. **筛选条件与列表相同**：导出入口直接接收列表页的 query 模型（``StudentBillQuery`` 等），
   前端把当前筛选条件原样传过来即可。
5. **单次行数上限**：``DEFAULT_EXPORT_ROWS`` 默认 2000、``MAX_EXPORT_ROWS`` 上限 10000，
   超限在响应头 ``X-Export-Truncated`` 标记，前端提示「仅导出前 N 行」。

收款来源口径（F-4 / B-6）
------------------------
原阻塞项问的是「``ar_payment.source_code``（登记来源）要不要建列区分财务代录与家长自助」。
**本轮结论：不建列。**

- 需求原文里「线上交 / 线下交」是口语化表达，财务室确认的实际区分维度就是**缴费方式**
  （现金 / 支付宝 / 微信 / 银行转账 / 刷卡）——这正是 ``ar_payment.pay_method_code``
  已有的字典 ``ar_pay_method``。
- 因此：**线上 / 线下 = 由缴费方式派生**，不再加一个语义重复的 ``source_code`` 列
  （否则同一事实存两处，会出现「方式=现金但来源=线上」的自相矛盾数据）。
- 派生规则集中在本模块 ``PAY_CHANNEL_OFFLINE_METHODS``：**只有现金是线下**，其余（含未来新增取值）
  均为线上（财务室2026-10-16 确认：银行转账走家长手机端、刷卡走第三方通道，都不属「到柜面」）。
  导出与列表共用同一份派生，新增字典取值时只改这一处。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.core.exceptions import AppException
from app.framework.db.session import get_session_context
from app.framework.export.xlsx_builder import build_xlsx_bytes

from .fee_service import (
    PERM_VIEW,
    fee_row,
    payment_row,
    service,
)
from .fee_repository import fee_repository as repo
from .fee_schemas import (
    ArrearsQuery,
    FeePaymentQuery,
    FeeProgressQuery,
    StudentBillQuery,
)

# 缴费方式 → 收付渠道（需求 87：区分线上交与线下交，由缴费方式派生，不另建列）
#
# ⚠️ 口径以**财务室确认**为准（2026-10-16）：字典 `ar_pay_method` 里**只有 `cash`（现金）
# 属于线下**，其余一律算线上 —— 银行转账是家长在手机上操作的、刷卡（POS）走的是
# 第三方支付通道，财务室都不把它们当「到柜面现场交」。
# 因此这里是「白名单排除」而不是「线上白名单」：**新增任何缴费方式都默认线上**，
# 除非财务室明确说它是现金类。
PAY_CHANNEL_LABELS = {"online": "线上", "offline": "线下"}
PAY_CHANNEL_OFFLINE_METHODS = frozenset({"cash"})
# 未登记方式默认按线上处理；确属现场收取的新方式加入上面的集合即可
PAY_CHANNEL_DEFAULT = "online"


def pay_channel(pay_method_code: str | None) -> str:
    """缴费方式 → 收付渠道字典值。**只有现金是线下**，其余（含未来新增取值）均为线上。"""
    return "offline" if (pay_method_code or "") in PAY_CHANNEL_OFFLINE_METHODS else PAY_CHANNEL_DEFAULT


# ───────────────────────────── 导出类型登记表 ─────────────────────────────
# 每个导出类型 = （中文名、列顺序、列头映射）。列顺序即业务阅读顺序。

_BILL_COLUMNS = (
    "bill_no", "student_no", "student_name", "class_name", "major_name",
    "item_name", "term_name", "period_label", "grand_total", "adjusted_amount",
    "paid_amount", "outstanding_amount", "status", "due_date", "bill_date",
)
_BILL_HEADERS = {
    "bill_no": "账单号",
    "student_no": "学号",
    "student_name": "学生姓名",
    "class_name": "班级",
    "major_name": "专业",
    "item_name": "收费项目",
    "term_name": "学期",
    "period_label": "计费周期",
    "grand_total": "应收金额",
    "adjusted_amount": "调整金额",
    "paid_amount": "已收金额",
    "outstanding_amount": "未收金额",
    "status": "状态",
    "due_date": "应缴日期",
    "bill_date": "账单日期",
}

_ARREARS_COLUMNS = (
    "student_no", "student_name", "class_name", "major_name", "item_name",
    "grand_total", "adjusted_amount", "paid_amount", "outstanding_amount",
    "status", "due_date",
)
_ARREARS_HEADERS = {
    **_BILL_HEADERS,
}

_PAYMENT_COLUMNS = (
    "payment_no", "pay_method_label", "pay_channel_label", "student_no", "student_name",
    "account_no", "amount", "unallocated_amount", "payment_date", "reference", "status",
)
_PAYMENT_HEADERS = {
    "payment_no": "收款编号",
    "pay_method_label": "缴费方式",
    "pay_channel_label": "收付渠道",
    "student_no": "学号",
    "student_name": "学生姓名",
    "account_no": "收费户号",
    "amount": "收款金额",
    "unallocated_amount": "未核销余额",
    "payment_date": "到账时间",
    "reference": "第三方流水号",
    "status": "收款状态",
}

_PROGRESS_COLUMNS = (
    "class_name", "cohort", "grade_level", "student_count", "bill_count",
    "total_amount", "adjusted_amount", "paid_amount", "balance_amount", "collect_rate",
)
_PROGRESS_HEADERS = {
    "class_name": "班级",
    "cohort": "届",
    "grade_level": "年级",
    "student_count": "学生数",
    "bill_count": "账单数",
    "total_amount": "应收金额",
    "adjusted_amount": "调整金额",
    "paid_amount": "已收金额",
    "balance_amount": "未收金额",
    "collect_rate": "完成率",
}

_TERM_PLAN_COLUMNS = (
    "term_name", "start_date", "end_date", "student_count", "bill_count",
    "grand_total", "adjusted_amount", "paid_amount", "outstanding_amount", "status",
)
_TERM_PLAN_HEADERS = {
    "term_name": "学期",
    "start_date": "开始日期",
    "end_date": "结束日期",
    "student_count": "学生数",
    "bill_count": "账单数",
    "grand_total": "应收金额",
    "adjusted_amount": "调整金额",
    "paid_amount": "已收金额",
    "outstanding_amount": "未收金额",
    "status": "出账状态",
}

# 金额 / 数量列：写进 Excel 时用真数字，财务可直接求和（否则是文本，SUM 出来是 0）
_BILL_NUMBERS = {"grand_total", "adjusted_amount", "paid_amount", "outstanding_amount"}
_ARREARS_NUMBERS = {"grand_total", "adjusted_amount", "paid_amount", "outstanding_amount"}
_PAYMENT_NUMBERS = {"amount", "unallocated_amount"}
_PROGRESS_NUMBERS = {"student_count", "bill_count", "total_amount", "adjusted_amount",
                     "paid_amount", "balance_amount"}
_TERM_PLAN_NUMBERS = {"student_count", "bill_count", "grand_total", "adjusted_amount",
                      "paid_amount", "outstanding_amount"}

EXPORT_TYPES: dict[str, dict[str, Any]] = {
    "bills": {"label": "学费单", "columns": _BILL_COLUMNS, "headers": _BILL_HEADERS,
              "numbers": _BILL_NUMBERS},
    "arrears": {"label": "欠费名单", "columns": _ARREARS_COLUMNS, "headers": _ARREARS_HEADERS,
                "numbers": _ARREARS_NUMBERS},
    "payments": {"label": "收款记录", "columns": _PAYMENT_COLUMNS, "headers": _PAYMENT_HEADERS,
                 "numbers": _PAYMENT_NUMBERS},
    "progress": {"label": "收费进度", "columns": _PROGRESS_COLUMNS, "headers": _PROGRESS_HEADERS,
                 "numbers": _PROGRESS_NUMBERS},
    "term-plans": {"label": "收费计划", "columns": _TERM_PLAN_COLUMNS, "headers": _TERM_PLAN_HEADERS,
                   "numbers": _TERM_PLAN_NUMBERS},
}

# 缴费方式字典值 → 中文（与 sys_dict_item `ar_pay_method` 一致；未登记时回显原值）
PAY_METHOD_LABELS = {
    "wechat": "微信", "alipay": "支付宝", "bank_transfer": "银行转账",
    "cash": "现金", "pos": "刷卡",
}
PAYMENT_STATUS_LABELS = {
    "pending": "待确认", "succeeded": "已到账", "failed": "失败", "voided": "已作废",
}


def _payment_status_label(code: str | None) -> str:
    return PAYMENT_STATUS_LABELS.get(code or "", code or "")


def _percent(value: float | None) -> str:
    """完成率导出为百分比字符串（列表页是进度条，导出后要能直接读）。"""
    if value is None:
        return ""
    return f"{round(float(value) * 100, 2)}%"


def _row_from(row: dict, columns: tuple[str, ...]) -> dict[str, Any]:
    """把 service 层的列表行整理成导出行。

    - 只保留导出类型登记过的列：service 行里还带 ``name`` / ``mode`` / ``*_code`` 等
      原始字典值，与已翻译成中文的列重复，出现在导出里会让财务看到两列同义内容；
    - 金额保持 ``Decimal``，由 ``build_xlsx_bytes(numeric_keys=...)`` 转成 Excel 数字，
      避免 18,2 精度在 Python 侧就被截断。
    """
    return {key: row.get(key) for key in columns}


def _payment_export_row(row: dict, columns: tuple[str, ...]) -> dict[str, Any]:
    """收款导出行：在列表行基础上把字典值翻译成中文（方式 / 渠道 / 状态）。"""
    data = _row_from(row, columns)
    method = row.get("pay_method_code") or ""
    data["pay_method_label"] = PAY_METHOD_LABELS.get(method, method)
    data["pay_channel_label"] = PAY_CHANNEL_LABELS[pay_channel(method)]
    data["status"] = _payment_status_label(row.get("status_code"))
    return data


def _summary_rows(kind: str, items: list[dict]) -> list[dict]:
    """汇总类导出（收费进度 / 收费计划）：明细行 + 一行合计，便于财务直接对账。"""
    rows = list(items)
    if kind == "progress":
        total_amount = sum((float(item.get("total_amount") or 0) for item in items), 0.0)
        paid_amount = sum((float(item.get("paid_amount") or 0) for item in items), 0.0)
        rows.append({
            "class_name": "合计",
            "student_count": sum(int(item.get("student_count") or 0) for item in items),
            "bill_count": sum(int(item.get("bill_count") or 0) for item in items),
            "total_amount": total_amount,
            "adjusted_amount": sum((float(item.get("adjusted_amount") or 0) for item in items), 0.0),
            "paid_amount": paid_amount,
            "balance_amount": sum((float(item.get("balance_amount") or 0) for item in items), 0.0),
            "collect_rate": _percent(paid_amount / total_amount) if total_amount > 0 else "",
        })
    else:
        rows.append({
            "term_name": "合计",
            "student_count": sum(int(item.get("student_count") or 0) for item in items),
            "bill_count": sum(int(item.get("bill_count") or 0) for item in items),
            "grand_total": sum((float(item.get("grand_total") or 0) for item in items), 0.0),
            "adjusted_amount": sum((float(item.get("adjusted_amount") or 0) for item in items), 0.0),
            "paid_amount": sum((float(item.get("paid_amount") or 0) for item in items), 0.0),
            "outstanding_amount": sum((float(item.get("outstanding_amount") or 0) for item in items), 0.0),
        })
    return rows


@dataclass(frozen=True, slots=True)
class FeeExportResult:
    """一次导出的结果。``total`` 是筛选后的总行数，与 ``rows`` 的差即被截断的部分。"""

    filename: str
    content: bytes
    rows: int
    total: int

    @property
    def truncated(self) -> bool:
        return self.total > self.rows


async def export_fee(kind: str, user, query, *, limit: int) -> FeeExportResult:
    """按导出类型生成 xlsx。

    ``query`` 是列表页同一个查询模型（``StudentBillQuery`` / ``ArrearsQuery`` /
    ``FeePaymentQuery`` / ``FeeProgressQuery``），保证「页面筛选 = 导出范围」。
    """
    spec = EXPORT_TYPES.get(kind)
    if spec is None:
        raise AppException(f"不支持的导出类型：{kind}", 400)

    if kind == "bills":
        params = query if isinstance(query, StudentBillQuery) else StudentBillQuery.model_validate(query or {})
        rows, total = await _export_bills(params, user, limit)
    elif kind == "arrears":
        params = query if isinstance(query, ArrearsQuery) else ArrearsQuery.model_validate(query or {})
        rows, total = await _export_arrears(params, user, limit)
    elif kind == "payments":
        params = query if isinstance(query, FeePaymentQuery) else FeePaymentQuery.model_validate(query or {})
        rows, total = await _export_payments(params, user, limit)
    elif kind == "progress":
        params = query if isinstance(query, FeeProgressQuery) else FeeProgressQuery.model_validate(query or {})
        rows, total = await _export_progress(params, user)
    else:
        rows, total = await _export_term_plans(user)

    label = spec["label"]
    content = build_xlsx_bytes(
        rows,
        sheet_title=label,
        header_lookup=spec["headers"],
        column_order=spec["columns"],
        numeric_keys=spec["numbers"],
    )
    return FeeExportResult(filename=f"{label}.xlsx", content=content, rows=len(rows), total=total)


async def _export_bills(params: StudentBillQuery, user, limit: int) -> tuple[list[dict], int]:
    columns = EXPORT_TYPES["bills"]["columns"]
    async with get_session_context() as session:
        records = await repo.student_bills_for_export(session, params, user, PERM_VIEW, limit=limit)
        bill_ids = [row[0].id for row in records]
        lines_map = await repo.bill_lines(session, bill_ids)
        terms = await repo.terms_by_ids(session, [row[1].term_id for row in records if row[1].term_id])
        items = []
        for bill, ext, student, person, edu_class, major in records:
            term = terms.get(ext.term_id) if ext and ext.term_id else None
            items.append(fee_row(bill, ext, student, person, edu_class, major,
                                 term_name=term.term_name if term else None,
                                 lines=lines_map.get(bill.id, [])))
        total = await repo.count_bills(session, params, user, PERM_VIEW)
    return [_row_from(item, columns) for item in items], total


async def _export_arrears(params: ArrearsQuery, user, limit: int) -> tuple[list[dict], int]:
    columns = EXPORT_TYPES["arrears"]["columns"]
    async with get_session_context() as session:
        records = await repo.arrears_for_export(session, params, user, PERM_VIEW, limit=limit)
        lines_map = await repo.bill_lines(session, [row[0].id for row in records])
        total = await repo.count_arrears(session, params, user, PERM_VIEW)
        items = [
            fee_row(bill, ext, student, person, edu_class, major,
                    lines=lines_map.get(bill.id, []), term_name=None)
            for bill, ext, student, person, edu_class, major in records
        ]
    return [_row_from(item, columns) for item in items], total


async def _export_payments(params: FeePaymentQuery, user, limit: int) -> tuple[list[dict], int]:
    columns = EXPORT_TYPES["payments"]["columns"]
    async with get_session_context() as session:
        records = await repo.payment_records_for_export(session, params, user, PERM_VIEW, limit=limit)
        total = await repo.count_payments(session, params, user, PERM_VIEW)
        rows = [_payment_export_row(payment_row(*record), columns) for record in records]
    return rows, total


async def _export_progress(params: FeeProgressQuery, user) -> tuple[list[dict], int]:
    columns = EXPORT_TYPES["progress"]["columns"]
    payload = await service.fee_progress(user, params)
    items = []
    for source in payload["items"]:
        row = _row_from(source, columns)
        # 完成率在列表页是进度条（0~1），导出后直接给百分数文本，财务不用再手算
        row["collect_rate"] = _percent(source.get("collect_rate"))
        items.append(row)
    return _summary_rows("progress", items), len(payload["items"])


async def _export_term_plans(user) -> tuple[list[dict], int]:
    columns = EXPORT_TYPES["term-plans"]["columns"]
    payload = await service.term_plans(user)
    items = [_row_from(item, columns) for item in payload["items"]]
    return _summary_rows("term-plans", items), len(payload["items"])


__all__ = [
    "EXPORT_TYPES",
    "PAY_CHANNEL_DEFAULT",
    "PAY_CHANNEL_OFFLINE_METHODS",
    "PAY_CHANNEL_LABELS",
    "PAY_METHOD_LABELS",
    "export_fee",
    "pay_channel",
]