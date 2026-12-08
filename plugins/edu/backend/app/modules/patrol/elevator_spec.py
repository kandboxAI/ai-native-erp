"""电梯日管控模板的固定检查项和结果映射。"""

DAILY_ITEMS = {
    "machine_operation": "主机运行情况",
    "distribution_box": "电梯机房配电箱",
    "machine_room_cleanliness": "机房环境卫生",
    "control_panel_sound": "控屏声音运行情况",
    "machine_room_temperature": "机房温度(5-40℃)",
    "car_lighting": "轿厢(照明)",
    "car_leveling": "轿厢(平整度)",
    "emergency_lighting": "轿厢(应急照明)",
    "intercom": "对讲系统",
    "car_buttons_display": "轿厢按钮、显示",
    "alarm_bell": "轿厢警铃",
    "car_operation": "轿厢运行无异常",
    "door_operation": "开关门是否正常",
    "pit_condition": "底坑清洁、无积水",
}

DAILY_RESULTS = {
    "normal": ("正常", "√"),
    "abnormal": ("不正常", "×"),
    "maintenance": ("调试、维修", "○"),
    "maintenance_notified": ("已通知维保公司维修", "△"),
}

PERM_EXPORT = "patrol_record:export"
PERM_BACKFILL = "patrol_record:backfill"
ELEVATOR_MANAGER_ROLE_NO = "logistics"


def daily_checklist():
    return {
        "items": [{"item_key": key, "item_name": name} for key, name in DAILY_ITEMS.items()],
        "results": [{"result_code": code, "label": label, "symbol": symbol}
                    for code, (label, symbol) in DAILY_RESULTS.items()],
    }
