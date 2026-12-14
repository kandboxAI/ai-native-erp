# 固定考核项目，与当前班主任考核页面一致。后续项目维护另行扩展。
ITEMS = {
    "quant": [("male_dorm", "男寝"), ("female_dorm", "女寝"), ("exercise3", "三操"), ("dining", "就餐"), ("hygiene", "卫生"), ("bans", "三禁"), ("good_deed", "好人好事")],
    "routine": [("dorm", "查寝出勤"), ("exercise", "两操情况"), ("material", "资料上交、消息推送"), ("activity", "活动组织"), ("fee", "生活费收费"), ("leave", "批假情况"), ("handbook", "班主任工作日志、手册"), ("inspect", "校长巡查")],
}
def item_label(bucket, key):
    return dict(ITEMS[bucket]).get(key, "未分项")
