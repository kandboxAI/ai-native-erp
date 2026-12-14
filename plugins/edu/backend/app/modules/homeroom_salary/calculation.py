from decimal import Decimal, ROUND_HALF_UP

def money(value):
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def population_counts(members):
    """统计日仍在班的学生：(是否在籍, 是否勤工俭学)。

    在校人数是在籍学生，包含其中的勤工俭学。勤工俭学人数只计在籍且已标记的学生。
    学生管理费按这个人数另加差额，计算时不从在校人数里扣除。
    """
    rows = [(bool(enrolled), bool(flagged)) for enrolled, flagged in members]
    enrolled_count = sum(is_enrolled for is_enrolled, _flagged in rows)
    work_study = sum(is_enrolled and flagged for is_enrolled, flagged in rows)
    return len(rows), enrolled_count, work_study


def fees(enrolled, work_study, rule):
    # 人数可能尚未写入；空值按 0 计，避免 None 参与金额运算。
    enrolled_count = int(enrolled or 0)
    work_study_count = int(work_study or 0)
    class_fee = money(Decimal(str(rule["minimum_fee"])) + max(0, enrolled_count - rule["threshold"]) * Decimal(str(rule["extra_rate"])))
    student_fee = money(work_study_count * Decimal(str(rule["student_rate"])))
    return class_fee, student_fee, class_fee + student_fee
