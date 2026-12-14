from app.modules.patrol.elevator_spec import DAILY_RESULTS
from app.modules.patrol.elevator_cycle_spec import CYCLE_TYPES, CYCLE_RESULTS, CYCLE_STATUSES, RISK_LEVELS, HAZARD_STATUSES

DICTIONARIES = []
DICT_ITEMS = {}

DICTIONARIES += [
    {"dict_code": key, "dict_name": label, "scope": "tenant", "items": list(values.items())}
    for key, label, values in (
        ("patrol_elevator_inspection_type", "电梯周期检查类型", CYCLE_TYPES),
        ("patrol_elevator_cycle_result", "电梯周月检查结果", CYCLE_RESULTS),
        ("patrol_elevator_cycle_status", "电梯周期检查状态", CYCLE_STATUSES),
        ("patrol_elevator_risk_level", "电梯隐患风险等级", RISK_LEVELS),
        ("patrol_elevator_hazard_status", "电梯隐患整改状态", HAZARD_STATUSES),
    )
]

DICT_ITEMS.setdefault("sys_module", []).append(('facility', '设施'))

DICTIONARIES = globals().get("DICTIONARIES", []) + [{'dict_code': 'patrol_range_status', 'dict_name': '巡查定位范围', 'scope': 'tenant', 'items': [('inside', '范围内'), ('outside', '范围外')]}, {'dict_code': 'patrol_result', 'dict_name': '巡查结果', 'scope': 'tenant', 'items': [('normal', '正常'), ('abnormal', '异常')]}]
DICT_ITEMS = globals().get("DICT_ITEMS", {})
DICTIONARIES.append({
    "dict_code": "patrol_elevator_result",
    "dict_name": "电梯日管控检查项结果",
    "scope": "tenant",
    "items": [(code, label) for code, (label, _) in DAILY_RESULTS.items()],
})
