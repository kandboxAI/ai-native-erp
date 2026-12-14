"""财务演示看板快照白名单；不导出成本中心名、单据编号及任意明细正文。"""
from decimal import Decimal
from app.modules.ai_assistant.page_snapshot import SnapshotMetric, SnapshotSection, issue_page_snapshot


def dashboard_snapshot(summary, user):
    def metric(key, label, value, unit=""):
        return SnapshotMetric(key=key, label=label, value=value, unit=unit)
    def section(key, title, metrics, scope, state="loaded"):
        return SnapshotSection(key=key, title=title, metrics=metrics, scope=scope, state=state,
                               data_source="demo", updated_at=summary["updated_at"])
    year = summary["fiscal_year"]
    months = summary["expense_trend"]["months"]
    expenses = []
    for index, month in enumerate(months):
        expenses.append(metric(f"expense_{index}", f"{month}支出", summary["expense_trend"]["amounts"][index], "万元"))
    bars = summary["budget_bars"]
    sections = [section("demo_metrics", "费用、预算和资产（演示台账）", [
        metric("expense_amount", "费用支出", summary["expense_amount"], "CNY"),
        metric("budget_rate", "预算执行率", summary["budget_rate"], "%"),
        metric("asset_amount", "固定资产净值", summary["asset_amount"], "CNY")], f"{year}年度；资产为在用演示资产"),
        section("demo_expense_trend", "近六个月费用支出（报销实付及采购台账）", expenses,
                f"{months[0]}至{months[-1]}；正式报销实际付款（按付款日期）与人民币采购发票已付金额" if months else "未提供月份", "loaded" if months else "empty"),
        section("demo_budget", "预算执行汇总（演示台账）", [
            metric("center_count", "当前展示成本中心数", len(bars), "个"),
            metric("budget_amount", "当前展示预算合计", str(sum((Decimal(row["budget"]) for row in bars), Decimal(0))), "CNY"),
            metric("actual_amount", "当前展示实际发生合计", str(sum((Decimal(row["actual"]) for row in bars), Decimal(0))), "CNY")],
            f"{year}年度；已提交预算", "loaded" if bars else "empty"),
        section("demo_activity", "业务数量（演示台账）", [
            metric(f"module_{index}", label, row["value"])
            for index, (label, row) in enumerate(zip(["预算与收支", "报销", "采购", "固定资产"], summary["module_stats"]))],
            "当前账号可访问的演示台账"),
        section("demo_attention", "当前页面展示数量（演示台账）", [
            metric("alert_count", "风险事项展示数量", len(summary["alerts"]), "项"),
            metric("document_count", "近期财务单据展示数量", len(summary["recent_docs"]), "条")],
            "风险事项最多展示20项；近期单据最多展示10条；不代表全部记录数")]
    return issue_page_snapshot(page_key="finance.dashboard", sections=sections, user=user,
                               permissions=["finance_demo:list"], plugin_key="edu")
