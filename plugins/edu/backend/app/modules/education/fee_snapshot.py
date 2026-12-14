"""学费汇总快照白名单：只导出已按双权限收窄的聚合结果。"""
from app.modules.ai_assistant.page_snapshot import SnapshotMetric, SnapshotSection, issue_page_snapshot


def tuition_ledger_snapshot(summary,user):
    return tuition_snapshot(summary,user,permissions=['education:fee-ledger:view'],deferred_label='其中勤工俭学欠费',title='Excel学费台账汇总')


def tuition_snapshot(summary, user, *, permissions=None, deferred_label='其中缓缴学费',title='学费汇总'):
    return issue_page_snapshot(page_key="finance.dashboard", user=user,
        permissions=permissions or ["education:fee:view", "ar_report:view"], plugin_key="edu", sections=[SnapshotSection(
            key="tuition", title=title, data_source="live", state="loaded",
            scope=summary["period_label"], updated_at=summary["updated_at"].isoformat(),
            metrics=[SnapshotMetric(key="paid_amount", label="学费实收", value=str(summary["paid_amount"]), unit=summary["currency_code"]),
                     SnapshotMetric(key="balance_amount", label="学费应收未收", value=str(summary["balance_amount"]), unit=summary["currency_code"]),
                     SnapshotMetric(key="deferred_amount", label=deferred_label, value=str(summary["deferred_amount"]), unit=summary["currency_code"]),
                     SnapshotMetric(key="bill_count", label="学费单数", value=summary["bill_count"], unit="张")])])
