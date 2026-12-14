"""独立学费模板解析，只读单元格缓存，不执行公式，证件只返回摘要和脱敏号。"""
import hashlib, re, unicodedata
from datetime import date, datetime
from io import BytesIO
from pathlib import PurePath
from zipfile import ZipFile
from openpyxl import load_workbook, Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from app.core.exceptions import AppException
from .fee_ledger_rules import amount, validate_opening
HEADERS = {'bill': ['序号', '姓名', '性别', '身份证件号', '身份2', '专业', '原班级', '现班级', '应收学费', '已交学费金额', '减免金额', '勤工俭学金额', '合计缴费金额', '欠费金额', '是否收费', '是否在校', '备注1', '分类'], 'cash': ['序号', '日期', '姓名', '性别', '身份证件号', '身份2', '专业', '班级', '应缴费金额', '本次缴费金额', '是否全款', '单据', '收款方式', '银行', '备注1'], 'finance': ['缴费单号', '缴费期', '机构名称', '应缴金额', '实缴金额', '已退金额', '入账规则', '启用时间', '缴费时间', '缴费状态', '支付渠道', '现金登记操作人', '有效期', '支付方式', '归集状态', '归集编号', '学生身份证号码', '姓名', '班级', '缴费金额(应缴)', '缴费金额(减免)', '缴费金额(实缴)', '缴费金额(减免信息)', '缴费说明', '备注', '归集编号', '启用时间', '有效期', '现金登记操作人', '缴费金额(减免信息)']}

def clean(v):
    return re.sub('\\s+', '', unicodedata.normalize('NFKC', str(v or '')))

def identity(v):
    if isinstance(v, (int, float)):
        raise AppException('证件号码须为文本格式，请从原始名单重新填写，避免Excel丢失精度', 422)
    no = clean(v).upper()
    if not re.fullmatch('[A-Z0-9-]{6,32}', no):
        raise AppException('缺少或无效的证件号码，不能仅按姓名匹配', 422)
    return (hashlib.sha256(no.encode()).hexdigest(), no[:3] + '*' * (len(no) - 7) + no[-4:])

def sheets(data, filename):
    if len(data) > 10 * 1024 * 1024:
        raise AppException('文件不能超过10MB', 422)
    suffix = PurePath(filename).suffix.lower()
    if suffix == '.xlsx':
        with ZipFile(BytesIO(data)) as z:
            if sum((i.file_size for i in z.infolist())) > 80 * 1024 * 1024:
                raise AppException('表格内容过大', 422)
        w = load_workbook(BytesIO(data), data_only=True, keep_links=False)
        try:
            for s in w:
                if s.max_row > 5020 or s.max_column > 100:
                    raise AppException('每张表最多5000行、100列', 422)
                yield (s.title, list(s.values))
        finally:
            w.close()
    elif suffix == '.xls':
        import xlrd
        w = xlrd.open_workbook(file_contents=data)
        try:
            for s in w.sheets():
                if s.nrows > 5020 or s.ncols > 100:
                    raise AppException('每张表最多5000行、100列', 422)
                yield (s.name, [[xlrd.xldate_as_datetime(c.value, w.datemode) if c.ctype == xlrd.XL_CELL_DATE else c.value for c in s.row(r)] for r in range(s.nrows)])
        finally:
            w.release_resources()
    else:
        raise AppException('请选择xls或xlsx文件', 422)

def day(v):
    if isinstance(v,datetime):return v.date()
    if isinstance(v,date):return v
    try:
        m=re.fullmatch(r'(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?(?:[T ].*)?',str(v or '').strip())
        if not m:raise ValueError()
        return date(*(int(x) for x in m.groups()))
    except ValueError:raise AppException('收款日期无效，请填写完整年月日',422)


def document_no(value):
    if isinstance(value,(int,float)):
        if not float(value).is_integer() or abs(value)>=10**15:
            raise AppException('数字单据编号可能丢失精度，请将原始编号以文本填写',422)
        return str(int(value))
    return clean(value)

def fingerprint(row,kind='manual'):
    if kind=='finance':return hashlib.sha256(('finance:'+row['source_no']).encode()).hexdigest()
    if kind=='cash':return hashlib.sha256(('cash:'+row['source_no']).encode()).hexdigest()
    value = row['source_no'] and 'no:' + row['source_no'] or f"date:{row['received_date']}:{row['amount']}"
    return hashlib.sha256((row['identity_hash'] + ':' + value).encode()).hexdigest()

def parse(data, filename, kind):
    if kind not in HEADERS:
        raise AppException('请选择正确的导入类型', 422)
    rows = []
    errors = []
    warnings = []
    seen = set()
    source_nos = set()
    found = False
    try:
        for sheet, grid in sheets(data, filename):
            h = next((i for i, r in enumerate(grid[:15]) if '姓名' in [clean(v) for v in r] and any((clean(v) in {'身份证件号', '学生身份证号码'} for v in r))), None)
            if h is None:
                continue
            found = True
            headers = [clean(v) for v in grid[h]]
            required = ['姓名', '身份证件号', '应收学费', '合计缴费金额', '欠费金额', '勤工俭学金额'] if kind == 'bill' else ['姓名', '身份证件号', '日期', '本次缴费金额', '单据'] if kind == 'cash' else ['姓名', '学生身份证号码', '缴费单号', '缴费时间', '实缴金额']
            missing = [x for x in required if clean(x) not in headers]
            if missing:
                errors.append(dict(sheet=sheet, row=h + 1, message='缺少列：' + '、'.join(missing)))
                continue
            for n, raw in enumerate(grid[h + 1:], h + 2):
                get = lambda k: raw[headers.index(clean(k))] if clean(k) in headers else None
                name = str(get('姓名') or '').strip()
                if not name or clean(name) in {'合计', '总计', '小计'}:
                    continue
                try:
                    if len(name) > 128:
                        raise AppException('姓名超过128字', 422)
                    ident, masked = identity(get('学生身份证号码' if kind == 'finance' else '身份证件号'))
                    item = dict(name=name, identity_hash=ident, identity_masked=masked, sheet=sheet, row=n)
                    keys = ['已交学费金额', '减免金额', '性别', '身份2', '专业', '原班级', '现班级', '班级', '是否收费', '是否在校', '备注1', '分类', '是否全款', '收款方式', '银行', '缴费期', '机构名称', '入账规则', '缴费状态', '支付渠道', '支付方式', '归集状态', '缴费说明', '备注', '归集编号', '启用时间', '有效期', '现金登记操作人', '缴费金额(减免信息)']
                    item['source'] = {k: str(get(k) if get(k) is not None else '').strip()[:1000] for k in keys if clean(k) in headers}
                    if kind == 'bill':
                        a, b, c, d = validate_opening(get('应收学费'), get('合计缴费金额'), get('欠费金额'), get('勤工俭学金额') or 0)
                        item.update(due=a, paid=b, arrears=c, work_study=d, class_name=str(get('现班级') or ''))
                        key = ident
                    else:
                        value = amount(get('本次缴费金额' if kind == 'cash' else '实缴金额'))
                        if kind == 'finance':
                            if amount(get('已退金额') or 0) != 0:
                                raise AppException('该记录包含退款，请核对后仅提供未入账的新增收款', 422)
                            other = get('缴费金额(实缴)')
                            if other not in (None, '') and amount(other) != value:
                                raise AppException('两列实缴金额不一致，请先核对', 422)
                            if value == 0:
                                warnings.append(f'{sheet}第{n}行未实缴，已跳过')
                                continue
                        if value <= 0:
                            raise AppException('本次缴费金额必须大于零', 422)
                        no = document_no(get('单据' if kind == 'cash' else '缴费单号'))
                        if kind in {'finance','cash'} and (not no):
                            raise AppException('缺少单据编号，请填写后导入', 422)
                        if len(no) > 128:
                            raise AppException('单据编号过长', 422)
                        item.update(amount=value, received_date=day(get('日期' if kind == 'cash' else '缴费时间')), source_no=no or None)
                        if kind=='finance' and no in source_nos:
                            raise AppException('本文件缴费单号重复，不能导入', 422)
                        if kind=='finance':
                            source_nos.add(no)
                        mapping = {'source_due_amount_snapshot': '应缴费金额' if kind == 'cash' else '应缴金额', 'source_item_due_amount_snapshot': '缴费金额(应缴)', 'source_waiver_amount_snapshot': '缴费金额(减免)', 'source_refunded_amount_snapshot': '已退金额'}
                        item['source_amounts'] = {k: amount(get(label)) if get(label) not in (None, '') else None for k, label in mapping.items()}
                        key = fingerprint(item,kind)
                        item['fingerprint'] = key
                    if key in seen:
                        raise AppException('本文件单据编号重复，不能导入' if kind=='cash' else '本文件有重复学生账单或缴费单号，不能导入', 422)
                    seen.add(key)
                    rows.append(item)
                except AppException as e:
                    errors.append(dict(sheet=sheet, row=n, message=e.message))
        if not found:
            raise AppException('未找到包含姓名和证件号的表头，请核对导入类型和文件', 422)
        if len(rows) > 5000:
            raise AppException('每次最多导入5000条', 422)
        if not rows and (not errors):
            errors.append(dict(sheet='', row=0, message='没有可导入的数据'))
        return dict(rows=rows, errors=errors, warnings=warnings)
    except AppException:
        raise
    except Exception as e:
        raise AppException('无法读取表格，请确认文件完整、未加密且已保存计算结果', 422) from e

def template(kind):
    if kind not in HEADERS:
        raise AppException('模板类型无效', 422)
    w = Workbook()
    s = w.active
    s.title = {'bill': '学期学费账单', 'cash': '现金缴费记录', 'finance': '财务系统清单'}[kind]
    s.append(HEADERS[kind])
    s.freeze_panes = 'A2'
    s.auto_filter.ref = s.dimensions
    for c in s[1]:
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = PatternFill('solid', fgColor='245B89')
        c.alignment = Alignment(horizontal='center')
    for col in s.columns:
        s.column_dimensions[col[0].column_letter].width = 20
    s.row_dimensions[1].height = 30
    for row in range(2, 102):
        col = HEADERS[kind].index('学生身份证号码' if kind == 'finance' else '身份证件号') + 1
        s.cell(row, col).number_format = '@'
    b = BytesIO()
    w.save(b)
    return b.getvalue()
