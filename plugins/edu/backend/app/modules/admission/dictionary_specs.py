"""Module-owned dictionary definitions and contributions."""
DICTIONARIES = [{'dict_code': 'adm_campaign_status', 'dict_name': '招生计划状态', 'scope': 'global', 'items': [('draft', '草稿'), ('active', '进行中'), ('closed', '已结束')]}, {'dict_code': 'adm_channel', 'dict_name': '招生渠道', 'scope': 'tenant', 'items': [('school_visit', '进校宣讲'), ('referral', '老生推荐'), ('online', '网络咨询'), ('open_day', '开放日'), ('agent', '合作机构'), ('walk_in', '自行到访')]}, {'dict_code': 'adm_lead_status', 'dict_name': '线索状态', 'scope': 'global', 'items': [('new', '新线索'), ('contacted', '已联系'), ('visited', '已到校'), ('applied', '已报名'), ('offered', '已录取'), ('enrolled', '已报到'), ('lost', '流失')]}, {'dict_code': 'adm_follow_up_type', 'dict_name': '跟进方式', 'scope': 'tenant', 'items': [('phone', '电话'), ('visit', '到校参观'), ('home_visit', '家访'), ('message', '微信或短信')]}, {'dict_code': 'adm_application_status', 'dict_name': '报名状态', 'scope': 'global', 'items': [('interested', '有意向'), ('submitted', '已报名'), ('reviewing', '审核中'), ('approved', '审核通过'), ('rejected', '未通过'), ('cancelled', '已取消')]}, {'dict_code': 'adm_offer_status', 'dict_name': '录取状态', 'scope': 'global', 'items': [('offered', '已录取'), ('enrolled', '已报到'), ('declined', '放弃')]}]
DICT_ITEMS = {
    "ar_account_type": [("applicant", "招生申请人")],
    "ar_source_type": [("edu_adm_application", "招生申请学费")],
}
DICTIONARIES += [
    {'dict_code':'edu_adm_billing_cycle','dict_name':'招生台账计费周期','scope':'global','items':[('term','按期'),('year','按年')]},
]

DICT_ITEMS.setdefault("audit_target_type", []).append(("admission_student_ledger", "招生年度核算"))
