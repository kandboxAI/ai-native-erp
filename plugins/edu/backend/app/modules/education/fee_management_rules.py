"""收费纯计算规则：预测和出账使用同一周期算法，不访问数据库。"""
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from app.core.exceptions import AppException


def money(value):
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def add_months(value, count):
    year, month = divmod(value.year * 12 + value.month - 1 + count, 12)
    return date(year, month + 1, min(value.day, monthrange(year, month + 1)[1]))


def plan_waiver(gross, rule):
    """Each cycle uses its own locked original price, never another group's price."""
    gross = money(gross)
    if rule is None:
        return money(0)
    if rule.method_key == 'full':
        return gross
    amount = money(gross * rule.value / Decimal('100')) if rule.method_key == 'percent' else money(rule.value)
    return min(gross, amount)


def waiver_matches(rule, student, residences, groups):
    if rule.audience_key == 'work_study':
        return bool(getattr(student, 'is_work_study', False))
    if rule.audience_key in {'day', 'boarding'}:
        return residences.get(student.id) == rule.audience_key
    return student.id in groups[rule.treatment_group_id]['students']


def periods(arrangement, terms, academic_years=None):
    """固定期间全额；不按日折算。学期/学年仅用已维护日历，不猜测缺失学期。"""
    if not getattr(arrangement, "is_active", True):
        return []
    start, end, cycle = arrangement.valid_from, arrangement.valid_to, arrangement.billing_cycle_code
    if cycle == 'academic_year' and academic_years is not None:
        return [(max(start, y.start_date), min(end, y.end_date + timedelta(days=1)), y.academic_year_no)
            for y in sorted(academic_years, key=lambda y:y.start_date)
            if y.start_date < end and y.end_date + timedelta(days=1) > start]
    result = []
    if cycle == "once":
        return [(start, min(end, start + timedelta(days=1)), "一次性")]
    if cycle in ("term", "academic_year"):
        grouped = {}
        for term in terms:
            if term.end_date is None or term.start_date is None:
                continue
            # 现有学期结束日期为业务日期，转换为左闭右开服务期。
            a, b = term.start_date, term.end_date + timedelta(days=1)
            key = term.id if cycle == "term" else term.academic_year_id
            old = grouped.get(key)
            grouped[key] = (min(a, old[0]) if old else a, max(b, old[1]) if old else b,
                            term.term_name if cycle == "term" else f"{min(a, old[0]).year if old else a.year} 学年")
        for a, b, label in sorted(grouped.values()):
            if a < end and b > start:
                result.append((max(a, start), min(b, end), label))
        return result
    step = {"month": 1, "quarter": 3, "year": 12}.get(cycle)
    if step is None:
        raise AppException("不支持的固定收费周期", 409)
    cursor = date(start.year, start.month, 1) if cycle in ("month", "quarter") else start
    origin, index = cursor, 0
    while cursor < end:
        index += 1
        following = add_months(origin, index * step)
        a, b = max(cursor, start), min(following, end)
        # 月费以自然月为一个固定金额周期；纯假期月份不生成周期。
        # 保持原周期边界，避免调整学期日期后改变期间键而重复出账。
        if cycle != "month" or any(t.start_date < b and t.end_date + timedelta(days=1) > a for t in terms):
            result.append((a, b, cursor.strftime("%Y-%m")))
        cursor = following
    return result


def calendar_warnings(arrangement, terms, academic_years):
    """区分正常假期与缺少学年/学期资料，不要求学期覆盖寒暑假。"""
    cycle = arrangement.billing_cycle_code
    if cycle not in {"academic_year", "term", "month"} or not arrangement.is_applicable or not getattr(arrangement, "is_active", True):
        return []
    start, end = arrangement.valid_from, arrangement.valid_to
    years = sorted((y for y in academic_years or []
        if y.start_date < end and y.end_date + timedelta(days=1) > start), key=lambda y:y.start_date)
    cursor, warnings = start, []
    for year in years:
        a, b = max(start, year.start_date), min(end, year.end_date + timedelta(days=1))
        if a > cursor:
            warnings.append(f"{cursor}至{a - timedelta(days=1)}缺少学年，请在学年与学期中补充")
        cursor = max(cursor, b)
        if cycle == "academic_year":
            continue
        year_terms = [t for t in terms if t.academic_year_id == year.id]
        # 短期计划完整落在已知学期内时，不要求另外一个无关学期。
        inside_known_term = any(t.start_date <= a and t.end_date + timedelta(days=1) >= b for t in year_terms)
        if not inside_known_term and not {1, 2} <= {t.term_no for t in year_terms}:
            warnings.append(f"{year.academic_year_no}学年的学期未维护完整，请在学年与学期中补齐两个学期；学年收费计划不能代替学期日期")
    if cursor < end:
        warnings.append(f"{cursor}至{end - timedelta(days=1)}缺少学年，请在学年与学期中补充")
    return warnings


def select_standard(candidates):
    """同收费项目取唯一最高优先级；相同优先级不按导入/查询顺序猜价格。"""
    if not candidates:
        return None
    highest = max(rank for rank, _ in candidates)
    winners = [row for rank, row in candidates if rank == highest]
    if len(winners) != 1:
        raise AppException("同一学生同一收费项目匹配多个同优先级标准，请调整适用范围或优先级", 409)
    return winners[0]


def outstanding_deferred(occurrence, outstanding, today):
    until = getattr(occurrence, "deferred_until_snapshot", getattr(occurrence, "deferred_until", None))
    if not occurrence or not until or until < today:
        return money(0)
    return min(max(money(0), money(outstanding)), money(occurrence.deferred_amount_snapshot))
