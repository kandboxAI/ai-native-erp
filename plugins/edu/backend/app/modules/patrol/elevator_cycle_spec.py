"""周月检查项取自用户提供的空白模板；程序标识固定，提交时保存文字快照。"""

from datetime import timedelta

WEEKLY_ITEMS = {
    "weekly_01": ('管理台账检查', '资质文件', '特种设备使用登记证在有效期内，张贴于轿厢内'),
    "weekly_02": ('管理台账检查', '人员资质', '安全管理员、维保人员资质有效，在有效期内'),
    "weekly_03": ('管理台账检查', '维保记录', '上周维保记录完整，签字齐全，内容规范'),
    "weekly_04": ('管理台账检查', '隐患台账', '隐患整改台账完整，闭环管理到位'),
    "weekly_05": ('管理台账检查', '应急演练', '应急演练记录完整，按要求开展'),
    "weekly_06": ('设备专项排查', '曳引系统', '曳引轮、钢丝绳磨损情况正常，无断丝、断股'),
    "weekly_07": ('设备专项排查', '制动系统', '制动器间隙正常，制动性能可靠，无漏油'),
    "weekly_08": ('设备专项排查', '门系统', '门机传动机构、导轨磨损正常，开关门无异常'),
    "weekly_09": ('设备专项排查', '安全保护装置', '限速器、安全钳联动试验正常，功能有效'),
    "weekly_10": ('设备专项排查', '电气系统', '控制柜内接线牢固，无松动、无过热迹象'),
    "weekly_11": ('设备专项排查', '消防功能', '消防返回功能正常，消防开关动作有效'),
    "weekly_12": ('应急管理检查', '应急器材', '机房救援器材齐全、完好，无缺失'),
    "weekly_13": ('应急管理检查', '消防器材', '机房、轿厢内消防器材完好，在有效期内'),
    "weekly_14": ('应急管理检查', '应急照明', '应急照明系统完好，断电切换正常'),
    "weekly_15": ('应急管理检查', '五方通话', '五方通话系统全天候正常，响应及时'),
    "weekly_16": ('运行环境检查', '机房环境', '机房内温度、湿度正常，无漏水、无杂物'),
    "weekly_17": ('运行环境检查', '井道环境', '井道内无杂物，导轨润滑正常'),
    "weekly_18": ('运行环境检查', '底坑环境', '底坑内无积水、无杂物，缓冲器状态正常'),
    "weekly_19": ('运行环境检查', '层门状态', '各层门门锁、标识完好，无破损'),
    "weekly_20": ('运行环境检查', '警示标识', '各层门、轿厢内警示标识完好、醒目'),
}

MONTHLY_ITEMS = {
    "monthly_01": ('合规性管理检查', '登记与检验', '特种设备使用登记证有效，定期检验报告在有效期内'),
    "monthly_02": ('合规性管理检查', '管理制度', '安全管理制度、操作规程完善，上墙公示'),
    "monthly_03": ('合规性管理检查', '人员配置', '安全管理员、维保人员配置符合要求，在岗履职'),
    "monthly_04": ('合规性管理检查', '培训教育', '安全管理人员、作业人员培训记录完整，按要求开展'),
    "monthly_05": ('合规性管理检查', '应急管理', '应急预案完善，应急演练按要求开展，记录完整'),
    "monthly_06": ('维保管理检查', '维保单位', '维保单位资质有效，合同在有效期内'),
    "monthly_07": ('维保管理检查', '维保计划', '月度维保计划完整，按计划开展维保工作'),
    "monthly_08": ('维保管理检查', '维保质量', '维保工作质量符合规范，维保记录规范、签字齐全'),
    "monthly_09": ('维保管理检查', '问题整改', '维保发现的问题整改及时，闭环管理到位'),
    "monthly_10": ('维保管理检查', '维保监督', '维保工作监督记录完整，管控到位'),
    "monthly_11": ('设备全面检查', '曳引系统', '曳引机、曳引轮、钢丝绳全面检查，磨损在允许范围内'),
    "monthly_12": ('设备全面检查', '制动系统', '制动器全面检查，制动性能符合要求，无异常'),
    "monthly_13": ('设备全面检查', '门系统', '门机、层门、轿门全面检查，开关门顺畅，无异常'),
    "monthly_14": ('设备全面检查', '安全保护装置', '限速器、安全钳、缓冲器等安全装置全面检查，功能有效'),
    "monthly_15": ('设备全面检查', '电气系统', '控制柜、随行电缆、电气元件全面检查，无隐患'),
    "monthly_16": ('设备全面检查', '消防功能', '消防功能全面测试，符合消防要求'),
    "monthly_17": ('设备全面检查', '运行性能', '电梯运行平稳性、平层精度、噪声等全面测试，符合标准'),
    "monthly_18": ('隐患管理检查', '隐患排查', '月度隐患排查全面，无遗漏隐患'),
    "monthly_19": ('隐患管理检查', '隐患台账', '隐患台账完整，分级分类管理规范'),
    "monthly_20": ('隐患管理检查', '隐患整改', '隐患整改责任、措施、时限明确，整改到位'),
    "monthly_21": ('隐患管理检查', '复查验收', '隐患整改后复查验收到位，闭环管理'),
    "monthly_22": ('应急保障检查', '应急器材', '应急救援器材全面检查，齐全完好，无缺失'),
    "monthly_23": ('应急保障检查', '消防器材', '全范围消防器材全面检查，完好有效，在有效期内'),
    "monthly_24": ('应急保障检查', '应急系统', '应急照明、五方通话、应急广播系统全面测试，正常有效'),
    "monthly_25": ('应急保障检查', '救援预案', '应急救援预案完善，救援流程清晰，人员熟练掌握'),
}

CYCLE_ITEMS = {"weekly": WEEKLY_ITEMS, "monthly": MONTHLY_ITEMS}
CYCLE_TYPES = {"weekly": "周排查", "monthly": "月调度"}
CYCLE_RESULTS = {"qualified": "合格", "unqualified": "不合格", "not_applicable": "无此项"}
CYCLE_STATUSES = {"recorded": "有效", "incomplete": "历史未完成", "voided": "已作废",
                  "draft": "历史未完成", "returned": "历史未完成", "pending": "有效", "archived": "有效"}
# 旧版已提交记录直接按有效记录读取；历史未完成数据保留，不自动补造正式检查。
VALID_CYCLE_STATUSES = ("recorded", "pending", "archived")
RISK_LEVELS = {"unassessed": "待核定", "general": "一般", "larger": "较大", "major": "重大"}
HAZARD_STATUSES = {"recorded": "已登记", "unrectified": "未整改", "rectifying": "整改中", "rectified": "已整改待复查", "passed": "复查通过"}
PERM_HAZARD_LIST = "patrol_hazard:list"
PERM_HAZARD_CREATE = "patrol_hazard:create"
PERM_HAZARD_RECTIFY = "patrol_hazard:rectify"
PERM_HAZARD_RECHECK = "patrol_hazard:recheck"


def period(kind, day):
    if kind == "weekly":
        start = day - timedelta(days=day.weekday())
        return start, start + timedelta(days=6)
    start = day.replace(day=1)
    return start, (start.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def cycle_checklists():
    return {kind: {"label": CYCLE_TYPES[kind], "items": [
        {"item_key": key, "category": item[0], "item_name": item[1], "content": item[2]}
        for key, item in spec.items()
    ], "results": [{"result_code": key, "label": label} for key, label in CYCLE_RESULTS.items()]}
        for kind, spec in CYCLE_ITEMS.items()}
