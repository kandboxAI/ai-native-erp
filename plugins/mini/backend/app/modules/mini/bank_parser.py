"""企业网银历史明细。仅保留核对所需的脱敏信息，金额计算使用 Decimal。"""
import base64
import hashlib
import re
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from io import BytesIO
from zipfile import ZipFile
from zoneinfo import ZoneInfo

from openpyxl import load_workbook

from app.core.exceptions import AppException, ModelValidationError

HEADER = "凭证号 本方账号 对方账号 交易时间 借/贷 借方发生额 贷方发生额 对方行号 摘要 用途 对方单位名称 余额 个性化信息".split()
LIMIT = 2 * 1024 * 1024
ZONE = ZoneInfo("Asia/Shanghai")
RULES = (
    ("expense", "手续费", "fee_interest"), ("expense", "报销", "reimbursement"),
    ("expense", "工资", "payroll_social"), ("expense", "社保", "payroll_social"),
    ("expense", "公积金", "payroll_social"), ("expense", "个税", "payroll_social"),
    ("expense", "个人所得税", "payroll_social"),
    ("income", "利息", "interest"), ("income", "结息", "interest"),
    ("expense", "税", "other_expense"), ("expense", "服务费", "other_expense"),
    ("expense", "研发费", "other_expense"),
)


class BankIssue(StrEnum):
    """允许返回给智能体的校验信息，只保留原表行号。"""

    AMOUNT_FORMAT = "第 {row_no} 行金额格式错误"
    ROW_LIMIT = "每次最多导入 1000 笔，请分段导出"
    FORMULA = "仅支持网银原始明细，不接受公式"
    FIELD_FORMAT = "第 {row_no} 行银行明细字段异常"
    ACCOUNT = "第 {row_no} 行账号无效或混有多个账户"
    TIME = "第 {row_no} 行交易时间错误"
    DEBIT_CREDIT = "第 {row_no} 行借贷方向、金额或余额异常"
    DUPLICATE = "第 {row_no} 行交易疑似重复，请核对源文件"
    EMPTY_STATEMENT = "未识别到企业网银历史明细，请上传原始 XLSX（1 至 1000 笔）"
    CONTINUITY = "第 {row_no} 行与前笔时间或余额不连续，请导出完整流水"
    OPENING_BALANCE = "期初余额超出支持范围"
    FILE_LIMIT = "银行文件不能超过 2 MiB"
    ARCHIVE_LIMIT = "文件解压后过大，请分段导出"
    STRUCTURE = "不支持的工作簿结构"
    SHEET_COUNT = "请上传单个明细工作表"
    UNREADABLE = "无法读取银行明细，请使用未加密的原始 XLSX"


def bank_text(value, own, other, name):
    """保留交易说明，遮盖已知交易对象及可能包含分隔符的长号码。"""
    for token in (own, other, name):
        if len(token) > 1:
            value = value.replace(token, "***")
    return re.sub(r"(?:\d[ -]?){10,}\d[Xx]?", "***", value) or None


def digest(*parts):
    return hashlib.sha256("\0".join(map(str, parts)).encode()).hexdigest()


def money(value, number):
    if not value:
        return Decimal("0.00")
    if not re.fullmatch(r"-?(?:[0-9]+|[0-9]{1,3}(?:,[0-9]{3})+)(?:\.[0-9]{1,2})?", value) or len(value.replace(",", "").split(".")[0].lstrip("-")) > 16:
        raise ModelValidationError(BankIssue.AMOUNT_FORMAT, number)
    return Decimal(value.replace(",", "")).quantize(Decimal("0.01"))


def parse_rows(rows, org_id):
    result, seen = [], set()
    header = account = None
    for number, cells in enumerate(rows, 1):
        if number > 1010 or len(cells) > 32:
            raise ModelValidationError(BankIssue.ROW_LIMIT)
        if any(c.data_type == "f" for c in cells):
            raise ModelValidationError(BankIssue.FORMULA)
        values = [str(c.value if c.value is not None else "").strip() for c in cells]
        if not any(values):
            continue
        if header is None:
            if values[:13] == HEADER:
                header = number
            elif number >= 5:
                break
            continue
        values.extend([""] * max(0, 13 - len(values)))
        voucher, own, other, time, side, debit, credit, bank_no, summary, purpose, name, balance, extra = values[:13]
        if max(len(voucher), len(bank_no)) > 64 or any("\0" in text for text in values):
            raise ModelValidationError(BankIssue.FIELD_FORMAT, number)
        if not re.fullmatch("[0-9]{6,40}", own) or (account and own != account):
            raise ModelValidationError(BankIssue.ACCOUNT, number)
        account = own
        try:
            stamp = datetime.strptime(time, "%Y-%m-%d %H:%M:%S").replace(tzinfo=ZONE)
        except ValueError:
            raise ModelValidationError(BankIssue.TIME, number) from None
        debit, credit = money(debit, number), money(credit, number)
        if not balance or not ((side == "借" and debit != 0 and not credit) or
                               (side == "贷" and credit != 0 and not debit)):
            raise ModelValidationError(BankIssue.DEBIT_CREDIT, number)
        # 冲正可能在原借贷列记负数，实际收支方向取决于余额变动。
        amount = credit - debit
        after = money(balance, number)
        key = digest(org_id, own, stamp.isoformat(), amount, after)
        if key in seen:
            raise ModelValidationError(BankIssue.DUPLICATE, number)
        seen.add(key)
        direction = "income" if amount > 0 else "expense"
        tag, category = next(((tag, category) for kind, tag, category in RULES
                              if direction == kind and (tag in summary or tag in purpose)),
                             ("待核对", "other_" + direction))
        if tag == "待核对" and (purpose or summary) in {"借款", "还款"}:
            tag = purpose or summary
        # 仅凭末四位无法区分对方。无完整对方标识时不猜测历史用途。
        history_key = digest(org_id, direction, other, name, tag) if re.fullmatch(r"\d{6,40}", other) else None
        result.append(dict(row_no=number, occurred_at=stamp, transaction_hash=key, purpose_match_hash=history_key,
                           amount=amount, balance=after, category_code=category, hint=tag,
                           voucher_no=bank_text(voucher, own, other, name),
                           counterparty_bank_no=bank_no if re.fullmatch(r"\d{1,12}", bank_no)
                           and bank_no not in (own, other) else bank_text(bank_no, own, other, name),
                           bank_summary=bank_text(summary, own, other, name),
                           bank_purpose=bank_text(purpose, own, other, name),
                           bank_extra_masked=bank_text(extra, own, other, name),
                           counterparty_masked=("**" + name[-1:] if len(name) > 1 else "") +
                           (" 尾号" + other[-4:] if len(other) > 4 and other.isdigit() else "")))
    if not result or len(result) > 1000:
        raise ModelValidationError(BankIssue.EMPTY_STATEMENT)
    if result[0]["occurred_at"] > result[-1]["occurred_at"]:
        result.reverse()
    for before, current in zip(result, result[1:]):
        if (before["occurred_at"] > current["occurred_at"] or
                before["balance"] + current["amount"] != current["balance"]):
            raise ModelValidationError(BankIssue.CONTINUITY, current['row_no'])
    if abs(result[0]["balance"] - result[0]["amount"]) >= 10**16:
        raise ModelValidationError(BankIssue.OPENING_BALANCE)
    return digest(org_id, account), "****" + account[-4:], result


def parse(content, org_id):
    try:
        raw = base64.b64decode(content, validate=True)
        if len(raw) > LIMIT:
            raise ModelValidationError(BankIssue.FILE_LIMIT)
        with ZipFile(BytesIO(raw)) as archive:
            if len(archive.infolist()) > 128 or sum(x.file_size for x in archive.infolist()) > 12 * 1024**2:
                raise ModelValidationError(BankIssue.ARCHIVE_LIMIT)
            for item in archive.infolist():
                body = archive.read(item).replace(b"\0", b"").upper()
                if b"<!DOCTYPE" in body or b"<!ENTITY" in body:
                    raise ModelValidationError(BankIssue.STRUCTURE)
        book = load_workbook(BytesIO(raw), read_only=True, keep_links=False)
        try:
            if len(book.worksheets) != 1:
                raise ModelValidationError(BankIssue.SHEET_COUNT)
            sheet = book.worksheets[0]
            # 网银导出将 dimension 写成 A1，必须以实际行列为准。
            sheet.reset_dimensions()
            return parse_rows(sheet.iter_rows(), org_id)
        finally:
            book.close()
    except AppException:
        raise
    except Exception:
        raise ModelValidationError(BankIssue.UNREADABLE) from None
