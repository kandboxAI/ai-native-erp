"""工资原表只读解析：读取缓存值，不计算薪资或执行工作簿公式/宏。"""
import hashlib, re, unicodedata
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from io import BytesIO
from pathlib import PurePath
from zipfile import ZipFile, BadZipFile
from openpyxl import load_workbook
from app.core.exceptions import AppException
OTHER_PERSONNEL_TYPE = 'other'
TYPES = {'admin': '行政管理', 'teacher': '老师', 'canteen': '食堂', OTHER_PERSONNEL_TYPE: '其他人员'}
EXCLUDED_SHEET_LABELS = ('原件', '备份', '绩效', '汇总')
MAX_BYTES = 10 * 1024 * 1024

def clean(value):
    return re.sub('\\s+', '', unicodedata.normalize('NFKC', str(value or '')))

def category(name):
    n = clean(name)
    if any(label in n for label in EXCLUDED_SHEET_LABELS):
        return None
    return next((key for key, prefix in TYPES.items() if n.startswith(prefix)), None)

def _check_unrecognized_sheet(name, rows):
    if any(label in clean(name) for label in EXCLUDED_SHEET_LABELS):
        return
    headers = {clean(cell) for row in rows for cell in row}
    if {'姓名', '实发工资'} <= headers:
        raise AppException(f'工资工作表「{name}」的分类无法识别，请改名为对应分类的工作表（如“其他人员工作表”）后重试', 422)


def books(content, filename):
    if len(content) > MAX_BYTES:
        raise AppException('工资表不能超过10MB', 422)
    suffix = PurePath(filename).suffix.lower()
    if suffix == '.xls':
        import xlrd
        w = xlrd.open_workbook(file_contents=content, formatting_info=True)
        try:
            for s in w.sheets():
                if not category(s.name) and '汇总' not in s.name:
                    _check_unrecognized_sheet(
                        s.name, (s.row_values(i, end_colx=min(s.ncols, 256)) for i in range(min(s.nrows, 15))),
                    )
                    continue
                if s.nrows > 10020 or s.ncols > 256:
                    raise AppException('每个工资表最多10000名人员、256列', 422)
                rows = []
                for r in range(s.nrows):
                    values = []
                    for c in s.row(r):
                        if c.ctype == xlrd.XL_CELL_DATE:
                            values.append(xlrd.xldate_as_datetime(c.value, w.datemode).date())
                        elif c.ctype == xlrd.XL_CELL_ERROR:
                            values.append('#EXCEL_ERROR!')
                        else:
                            values.append(c.value)
                    rows.append(values)
                yield (s.name, rows, s.merged_cells)
        finally:
            w.release_resources()
    elif suffix == '.xlsx':
        with ZipFile(BytesIO(content)) as z:
            if sum((i.file_size for i in z.infolist())) > 100 * 1024 * 1024:
                raise AppException('工资表解压后内容过大', 422)
        w = load_workbook(BytesIO(content), data_only=True, keep_links=False)
        try:
            for s in w:
                if not category(s.title) and '汇总' not in s.title:
                    _check_unrecognized_sheet(s.title, s.iter_rows(
                        max_row=min(s.max_row, 15), max_col=min(s.max_column, 256), values_only=True,
                    ))
                    continue
                if s.max_row > 10020 or s.max_column > 256:
                    raise AppException('每个工资表最多10000名人员、256列', 422)
                yield (s.title, [list(r) for r in s.iter_rows(values_only=True)], [(m.min_row - 1, m.max_row, m.min_col - 1, m.max_col) for m in s.merged_cells.ranges])
        finally:
            w.close()
    else:
        raise AppException('仅支持.xls或.xlsx工资表', 422)

def value(raw):
    if raw is None or raw == '':
        return (None, 'text')
    if isinstance(raw, (date, datetime)):
        return (raw.strftime('%Y-%m-%d'), 'date')
    if isinstance(raw, (int, float, Decimal)) and (not isinstance(raw, bool)):
        v = Decimal(str(raw))
        if not v.is_finite():
            raise ValueError('不是有效数字')
        return (format(v.normalize(), 'f'), 'number')
    text = str(raw).strip()
    if text.startswith(('#REF!', '#VALUE!', '#DIV/0!', '#EXCEL_ERROR!', '#N/A', '#NUM!')):
        raise ValueError('含Excel错误，请在原表修正并保存')
    if len(text) > 4000:
        raise ValueError('单元格内容超过4000字')
    return (text, 'text')

def money(raw, label):
    try:
        v = Decimal(str(raw).replace(',', ''))
        if not v.is_finite() or abs(v) >= Decimal('10000000000000000'):
            raise InvalidOperation()
        return format(v.quantize(Decimal('.01'), rounding=ROUND_HALF_UP), 'f')
    except (InvalidOperation, TypeError, ValueError):
        raise AppException(f'{label}不是有效金额；请在Excel中完成计算并保存后导入', 422)

def parse(content, filename, month=None):
    try:
        return _parse(content, filename, month)
    except AppException:
        raise
    except Exception as exc:
        raise AppException('无法读取工资表，请确认文件未加密且格式完整', 422) from exc

def _parse(content, filename, month):
    columns = {}
    people = []
    summaries = []
    sheets = []
    periods = set()
    seen = set()
    warnings = []
    errors = []
    for sheet, rows, merges in books(content, filename):
        for row in rows[:2]:
            for text in row:
                m = re.search('(20\\d{2})年(\\d{1,2})月', str(text or ''))
                if m:
                    periods.add(f'{m[1]}-{int(m[2]):02d}')
        kind = category(sheet)
        if kind is None:
            for row in rows[2:]:
                label = str(row[0] or '').strip() if row else ''
                if not label or label == '·' or '制表' in label:
                    continue
                try:
                    summaries.append(dict(label=label, people_count=money(row[1], label) if len(row) > 1 and isinstance(row[1], (int, float)) else None, amount=money(row[2], label) if len(row) > 2 and isinstance(row[2], (int, float)) else None, remark=str(row[3] or '') if len(row) > 3 else ''))
                except AppException:
                    pass
            continue
        header = next((r for r, row in enumerate(rows[:15]) if any((clean(v) == '姓名' for v in row))), None)
        if header is None:
            raise AppException(f'{sheet}缺少“姓名”表头', 422)
        name_col = next((i for i, v in enumerate(rows[header]) if clean(v) == '姓名'))
        start = max([header + 1] + [rhi for rlo, rhi, clo, chi in merges if rlo <= header < rhi and clo <= name_col < chi])
        grid = [list(row) for row in rows]
        for rlo, rhi, clo, chi in merges:
            if rlo < header or rlo >= start:
                continue
            for r in range(rlo, min(rhi, start)):
                for c in range(clo, chi):
                    grid[r][c] = rows[rlo][clo]
        defs = []
        duplicates = {}
        for c in range(max((len(r) for r in rows))):
            path = []
            for r in range(header, start):
                label = clean(grid[r][c])
                if label and (not path or path[-1] != label):
                    path.append(label)
            if not path:
                if not any((row[c] not in (None, '') for row in rows[start:])):
                    continue
                path = [f'未命名列{c + 1}']
                warnings.append(f'{sheet}第{c + 1}列未填写表头，已保留为{path[0]}')
            leaf = path[-1]
            label = ' / '.join(path)
            label = re.sub('(?<!\\d)\\d{1,2}月工作量', '本月工作量', label)
            duplicates[label] = duplicates.get(label, 0) + 1
            if duplicates[label] > 1:
                label += f'（{duplicates[label]}）'
            key = hashlib.sha256(label.encode()).hexdigest()[:32]
            columns.setdefault(key, dict(key=key, label=label))
            defs.append(dict(index=c, key=key, label=label, leaf=leaf))
        selected = next((d['key'] for d in defs if d['leaf'] == '实发工资'), None)
        if selected is None:
            raise AppException(f'{sheet}缺少“实发工资”列，请补齐后导入', 422)
        net = next((d for d in defs if d['key'] == selected))
        gross = next((d for d in defs if d['leaf'] in {'应发工资', '应发工资合计'}), None)
        count = 0
        for r, row in enumerate(rows[start:], start + 1):
            name = str(row[name_col] or '').strip()
            if not name or clean(name) in {'合计', '总计', '小计', '姓名'}:
                continue
            if len(name) > 128:
                raise AppException(f'{sheet}第{r}行姓名过长', 422)
            identity = (kind, clean(name))
            if identity in seen:
                raise AppException(f'{sheet}第{r}行姓名在同类工资表中重复，请先核对', 422)
            seen.add(identity)
            values = {}
            for d in defs:
                try:
                    values[d['key']] = value(row[d['index']])
                except ValueError as exc:
                    raise AppException(f"{sheet}第{r}行“{d['label']}”{exc}", 422)
            try:
                net_amount = money(row[net['index']], f'{sheet}第{r}行实发工资')
            except AppException as exc:
                net_amount = None
                errors.append(dict(sheet=sheet, row=r, message=str(exc)))
            people.append(dict(name=name, type=kind, sheet=sheet, row=r, values=values, net_field=selected, net=net_amount, gross=money(row[gross['index']], f'{sheet}第{r}行应发工资') if gross and row[gross['index']] not in (None, '') else None))
            count += 1
        sheets.append(dict(type=kind, name=sheet, count=count, net_field=selected))
    if not people:
        raise AppException('四类工资表中没有可导入的姓名记录', 422)
    if len(people) > 10000:
        raise AppException('每次最多导入10000条工资', 422)
    if len(periods) > 1:
        raise AppException('所选工资工作表的月份不一致，请核对原文件', 422)
    detected = next(iter(periods), None)
    if month and detected and (month != detected):
        raise AppException(f'所选月份与原表{detected}不一致', 422)
    period = month or detected
    if not period or not re.fullmatch('20\\d{2}-(0[1-9]|1[0-2])', period):
        raise AppException('请选择有效的工资月份', 422)
    return dict(month=period, columns=list(columns.values()), rows=people, sheets=sheets, summaries=summaries, warnings=warnings, errors=errors)
