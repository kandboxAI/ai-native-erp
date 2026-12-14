"""履职待办状态，不将人工说明当作已补齐原业务记录。"""

DICTIONARIES = [{
    "dict_code": "edu_duty_review_status", "dict_name": "班主任履职待办状态", "scope": "tenant",
    "items": [("pending", "待核实"), ("recorded", "已找到记录"), ("explained", "已说明"), ("exempt", "不适用"), ("expired", "已逾期")],
}]
