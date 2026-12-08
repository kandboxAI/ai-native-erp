"""班务日志拥有的字典；由标准目录同步幂等补齐。"""
DICTIONARIES = [{
    "dict_code": "edu_class_log_transcription_status",
    "dict_name": "访谈录音转写状态",
    "scope": "tenant",
    "items": [("ready", "待转写"), ("processing", "转写中"),
              ("succeeded", "转写完成"), ("failed", "转写失败")],
}]

DICTIONARIES.append({
    "dict_code": "edu_class_log_summary_status", "dict_name": "访谈画像摘要状态", "scope": "tenant",
    "items": [("manual", "教师总结已保存"), ("not_applicable", "不适用"), ("waiting_review", "待转写"), ("waiting_identity", "待确认发言人身份"),
              ("ready_summary", "可手动总结"), ("pending", "待总结"), ("processing", "AI 总结中"), ("succeeded", "摘要就绪"), ("failed", "总结失败")],
})
