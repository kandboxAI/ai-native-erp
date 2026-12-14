"""离校退费的离线业务测试；加载实际函数，避免应用初始化和真实数据库访问。

可直接 python 本文件运行，也可通过 pytest 收集。
"""
import ast
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from types import SimpleNamespace as Row
from uuid import UUID

ROOT = Path(__file__).parents[1] / "backend/app/modules"


class BusinessError(Exception):
    def __init__(self, message, status_code):
        super().__init__(message)
        self.status_code = status_code


def load(path, names, namespace, class_name=None):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    body = next(n.body for n in tree.body if isinstance(n, ast.ClassDef) and n.name == class_name) if class_name else tree.body
    nodes = [n for n in body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name in names]
    future = ast.ImportFrom(module="__future__", names=[ast.alias(name="annotations")], level=0)
    exec(compile(ast.fix_missing_locations(ast.Module(body=[future, *nodes], type_ignores=[])), str(ROOT / path), "exec"), namespace)
    return namespace


def run(coroutine):
    # 所有替身均立即完成，不调度网络/数据库 I/O。
    try:
        coroutine.send(None)
    except StopIteration as done:
        return done.value
    raise AssertionError("unexpected asynchronous I/O")


def error(call):
    try:
        call()
    except BusinessError as exc:
        assert exc.status_code in {403, 409}
        return
    raise AssertionError("expected rejection")


def test_refund_review_allows_generated_but_unpaid_refund():
    ns = load("education/exit_finance_repository.py", {"require_refund_review"}, {"AppException": BusinessError})
    review = ns["require_refund_review"]
    review(False, [])
    for status in ["pending_approval", "approved", "refunded"]:
        review(True, [Row(status_code=status)])
    error(lambda: review(None, []))
    error(lambda: review(True, []))
    error(lambda: review(True, [Row(status_code="rejected")]))
    error(lambda: review(False, [Row(status_code="pending_approval")]))


def sources(refunds, exclude=None, diagnostics=None):
    async def data(*args):
        return ([Row(id="P", payment_no="PAY", unallocated_amount=Decimal("100"))],
                [(Row(payment_id="P", amount=Decimal("500")), Row(id="L", paid_amount=Decimal("400")),
                  Row(bill_no="BILL"), Row(item_name="住宿费"))], refunds)
    ns = load("ar/service.py", {"money"}, {"Decimal": Decimal, "CENT": Decimal("0.01"), "ROUND_HALF_UP": ROUND_HALF_UP})
    ns.update(repository=Row(refund_sources=data), ZERO=Decimal("0"))
    load("ar/service.py", {"refundable_sources"}, ns, "ArService")
    return run(ns["refundable_sources"](None, None, account_id="A", org_id="O", exclude_refund_id=exclude, diagnostics=diagnostics))


def test_source_diagnostics_explain_empty_balances_without_exposing_payment_details():
    summary = {}
    result = sources([
        Row(id="R1", payment_id="P", bill_line_id=None, amount=Decimal("100"), status_code="approved"),
        Row(id="R2", payment_id="P", bill_line_id="L", amount=Decimal("500"), status_code="refunded"),
    ], diagnostics=summary)
    assert result == []
    assert summary == {"successful_payment_count": 1, "refundable_allocation_count": 1, "active_refund_count": 2}


def test_refundable_ceiling_reserves_pending_and_completed_money():
    result = sources([
        Row(id="R1", payment_id="P", bill_line_id="L", amount=Decimal("100"), status_code="refunded"),
        Row(id="R2", payment_id="P", bill_line_id="L", amount=Decimal("50"), status_code="pending_approval"),
        Row(id="R3", payment_id="P", bill_line_id=None, amount=Decimal("30"), status_code="approved"),
    ])
    assert {s["bill_line_id"]: s["refundable_amount"] for s in result} == {None: Decimal("70"), "L": Decimal("350")}


def test_refund_completion_does_not_reserve_itself_twice():
    pending = Row(id="R", payment_id="P", bill_line_id=None, amount=Decimal("100"), status_code="pending_approval")
    assert not any(s["bill_line_id"] is None for s in sources([pending]))
    assert next(s for s in sources([pending], "R") if s["bill_line_id"] is None)["refundable_amount"] == Decimal("100")


class Context:
    async def __aenter__(self): return self
    async def __aexit__(self, *args): return False
    def begin(self): return self


def test_exit_refund_retry_returns_existing_order_without_creating_again():
    existing = Row(payment_id="P", bill_line_id="L", amount=Decimal("10"))
    async def context(*args): return Row(org_id="O"), Row(status="completed"), None
    async def prior(*args): return existing
    ns = {"AppException": BusinessError, "get_session_context": Context,
          "ensure_org_access": lambda *args: None, "refund_item": lambda row: row,
          "repository": Row(context=context, refund_for_request=prior)}
    load("education/exit_finance_service.py", {"require"}, ns)
    load("education/exit_finance_service.py", {"create"}, ns, "ExitFinanceService")
    body = Row(request_key="KEY", payment_id="P", bill_line_id="L", amount=Decimal("10"))
    user = Row(permissions=["student:exit:confirm:finance", "ar_refund:manage"])
    assert run(ns["create"](None, "EXIT", body, user)) is existing
    body.amount = Decimal("20")
    error(lambda: run(ns["create"](None, "EXIT", body, user)))


def test_finance_permissions_required_before_reading_or_writing():
    ns = {"AppException": BusinessError}
    load("education/exit_finance_service.py", {"require"}, ns)
    load("education/exit_finance_service.py", {"detail", "create"}, ns, "ExitFinanceService")
    error(lambda: run(ns["detail"](None, "EXIT", Row(permissions=[]))))
    error(lambda: run(ns["create"](None, "EXIT", None, Row(permissions=["student:exit:confirm:finance"]))))


def test_request_refund_rejects_cross_organization_account():
    async def account(*args, **kwargs): return Row(org_id="OTHER", deleted_at=None)
    ns = {"repository": Row(account=account), "AppException": BusinessError}
    load("ar/service.py", {"request_refund"}, ns, "ArService")
    error(lambda: run(ns["request_refund"](None, None, org_id="O", account_id="A", payment_id="P", amount=Decimal("1"))))


if __name__ == "__main__":
    for name, function in list(globals().items()):
        if name.startswith("test_"):
            function()
            print("PASS", name)
