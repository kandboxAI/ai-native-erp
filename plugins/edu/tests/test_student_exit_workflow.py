"""统一离校编排的离线回归；直接加载实际函数，不初始化应用或访问数据库。"""
import sys
from types import SimpleNamespace as Row
from uuid import UUID, uuid4
from test_exit_finance import load, run, error, BusinessError, Context


def test_all_entry_types_start_configured_workflow_in_the_same_session():
    calls = []
    exit_id, org_id = uuid4(), uuid4()
    async def direct(session, payload, user):
        calls.append(("direct", session, payload.leaving_type))
        return {"id": str(exit_id), "org_id": str(org_id), "leaving_type": "退学"}
    async def approved(session, change, user):
        calls.append(("approved", session, change.change_type_code))
        return {"id": str(exit_id), "org_id": str(org_id), "leaving_type": "退学"}
    async def start(**kwargs): calls.append(("workflow", kwargs.pop("session"), kwargs))
    ns = {"UUID": UUID, "AppException": BusinessError,
          "repository": Row(apply_exit=direct, apply_exit_from_change=approved),
          "workflow_runtime_service": Row(start=start), "BUSINESS_TYPE": "student_exit"}
    load("education/student_exit_service.py", {"require"}, ns)
    load("education/student_exit_service.py", {"start_in_session"}, ns, "StudentExitService")
    session = object()
    for kind in ("毕业", "退学", "转学"):
        run(ns["start_in_session"](None, session, user=Row(permissions=["student:update"]), payload=Row(leaving_type=kind)))
    for kind in ("withdraw", "transfer_out"):
        run(ns["start_in_session"](None, session, user=Row(permissions=["workflow_task:approve"]), approved_change=Row(change_type_code=kind)))
    assert len(calls) == 10
    assert all(call[1] is session for call in calls)
    assert all(calls[i][0] == "workflow" and calls[i][2]["business_id"] == exit_id and calls[i][2]["business_type_code"] == "student_exit" for i in range(1, 10, 2))


def test_direct_entry_still_requires_permission_and_approved_source_is_checked():
    ns = {"AppException": BusinessError}
    load("education/student_exit_service.py", {"require"}, ns)
    load("education/student_exit_service.py", {"start_in_session"}, ns, "StudentExitService")
    error(lambda: run(ns["start_in_session"](None, None, user=None)))
    error(lambda: run(ns["start_in_session"](None, None, user=Row(permissions=[]))))
    load("education/student_archive_repository.py", {"apply_exit_from_change"}, ns)
    for status, kind, instance in [("submitted", "withdraw", "WF"), ("approved", "suspend", "WF"), ("approved", "transfer_out", None)]:
        change = Row(status_code=status, change_type_code=kind, wf_instance_id=instance)
        error(lambda: run(ns["apply_exit_from_change"](None, change, None)))


def test_completion_dispatches_without_cross_module_resource_checks_and_direct_confirmation_is_disabled():
    calls = []
    student_id, org_id = uuid4(), uuid4()
    async def finish(*args):
        calls.append("finish")
        return {"student_id": str(student_id), "org_id": str(org_id)}
    async def checkout(session, student, org, user):
        assert (student, org) == (student_id, org_id)
        calls.append("checkout")
    ns = {"get_session_context": Context, "AppException": BusinessError,
          "repository": Row(process_exit=finish), "UUID": UUID,
          "dormitory_service": Row(checkout_on_exit=checkout)}
    load("education/student_exit_service.py", {"require"}, ns)
    load("education/student_exit_service.py", {"process"}, ns, "StudentExitService")
    run(ns["process"](None, "EXIT", "complete", Row(permissions=["student:exit:complete"])))
    assert calls == ["finish", "checkout"]
    error(lambda: run(ns["process"](None, "EXIT", "confirm", Row(permissions=["student:exit:confirm:finance"]), "finance")))
    assert calls == ["finish", "checkout"]


def test_cleared_inspection_does_not_allow_new_dorm_occupancy():
    async def check(*args): return Row(status_code="cleared", student_id="S")
    async def assignment(*args): return Row(id="NEW_STAY")
    async def assets(*args): return None
    ns = {"AppException": BusinessError, "repo": Row(by_exit=check, active_assignment=assignment)}
    load("education/exit_asset_service.py", {"require_cleared"}, ns, "ExitAssetCheckService")
    error(lambda: run(ns["require_cleared"](Row(require_assets_returned=assets), None, "EXIT")))


def test_current_inventory_and_fixed_asset_custody_are_rechecked():
    async def student(*args): return Row(party_id="PARTY")
    async def user_id(*args): return "USER"
    async def lends(*args, **kwargs): return [Row(id="LEND")]
    async def no_lends(*args, **kwargs): return []
    async def held(*args, **kwargs): return True
    ns = {"AppException": BusinessError, "repo": Row(student=student, student_user_id=user_id),
          "stock_order_service": Row(outstanding_lends_for_party=lends)}
    load("education/exit_asset_service.py", {"require_assets_returned"}, ns, "ExitAssetCheckService")
    check = Row(student_id="S", org_id="O")
    error(lambda: run(ns["require_assets_returned"](None, None, check)))
    ns["stock_order_service"] = Row(outstanding_lends_for_party=no_lends)
    name = "app.modules.asset_management.service"
    previous = sys.modules.get(name)
    sys.modules[name] = Row(service=Row(has_custody_for_user=held))
    try:
        error(lambda: run(ns["require_assets_returned"](None, None, check)))
    finally:
        if previous is None: del sys.modules[name]
        else: sys.modules[name] = previous


def test_approved_registration_hook_dispatches_to_unified_exit_service_only_for_exit_types():
    calls = []
    change = Row(change_type_code="withdraw")
    async def hook(*args): return change
    async def start(session, **kwargs): calls.append((session, kwargs))
    ns = {"repository": Row(hook=hook), "__name__": "app.modules.education.status_service",
          "__package__": "app.modules.education"}
    load("education/status_service.py", {"make_hook"}, ns)
    name = "app.modules.education.student_exit_service"
    previous = sys.modules.get(name)
    sys.modules[name] = Row(student_exit_service=Row(start_in_session=start))
    ctx = Row(session=object(), current_user=object())
    try:
        for kind in ("withdraw", "transfer_out", "suspend", "resume"):
            change.change_type_code = kind
            run(ns["make_hook"]("completed")(ctx))
        assert len(calls) == 2
        assert all(s is ctx.session and kwargs["user"] is ctx.current_user and kwargs["approved_change"] is change for s, kwargs in calls)
    finally:
        if previous is None: del sys.modules[name]
        else: sys.modules[name] = previous


def test_only_completed_workflow_can_finalize_even_with_debt_and_unreturned_assets(monkeypatch):
    from datetime import date, datetime, timezone
    class Query:
        def __eq__(self, other): return self
        def is_(self, other): return self
        def where(self, *args): return self
        def with_for_update(self): return self
    class Model:
        id = student_id = org_id = deleted_at = valid_to = Query()
    class Session:
        def __init__(self, rows): self.rows, self.writes = iter(rows), []
        async def exec(self, query):
            value = next(self.rows)
            return Row(first=lambda: value, all=lambda: value)
        def add(self, value): self.writes.append(value)
    student = Row(id="S", org_id="O", party_id="PERSON", status_code="enrolled", is_active=True)
    record = Row(id="E", org_id="O", student_id="S", status="pending", date_of_leaving=date(2026, 1, 1),
                 leaving_type="退学", reason_for_leaving="原因", flex_form={})
    record.model_dump = lambda **kwargs: {"status": record.status}
    async def locked(*args): return student
    status = [None]
    async def approval(*args): return Row(status_code=status[0]) if status[0] else None
    async def unexpected(*args, **kwargs): raise AssertionError("finalization must not inspect financial or asset state")
    ns = {"select": lambda *args: Query(), "EduStudentExit": Model, "EduRegistration": Model,
          "EduClassMember": Model, "locked_student": locked, "exit_approval": approval,
          "AppException": BusinessError, "local_now": lambda: Row(date=lambda: date(2026, 10, 29)),
          "utc_now": lambda: datetime.now(timezone.utc), "fees": unexpected,
          "EduRegistrationChange": lambda **kwargs: Row(**kwargs), "EduStudentExitAction": lambda **kwargs: Row(**kwargs)}
    from app.modules.education import relationship_governance_repository
    async def lock_relationships(session):
        pass
    monkeypatch.setattr(relationship_governance_repository, "lock_relationships", lock_relationships)
    ns.update(__name__="app.modules.education.student_archive_repository", __package__="app.modules.education")
    load("education/student_archive_repository.py", {"process_exit"}, ns)
    for state in [None, "running", "rejected", "cancelled"]:
        status[0] = state
        session = Session(["S", record])
        error(lambda: run(ns["process_exit"](session, "E", "complete", Row(user_id="U"))))
        assert session.writes == []
    status[0] = "completed"
    reg = Row(id="R", valid_from=date(2020, 1, 1), status_code="enrolled", valid_to=None)
    member = Row(valid_from=date(2020, 1, 1), valid_to=None)
    session = Session(["S", record, [reg], [member]])
    accounts = []
    async def set_account(*args): accounts.append(args[2])
    name = "app.modules.education.student_account"
    previous = sys.modules.get(name)
    sys.modules[name] = Row(set_student_account_active=set_account)
    ns.update(__name__="app.modules.education.student_archive_repository", __package__="app.modules.education")
    try:
        result = run(ns["process_exit"](session, "E", "complete", Row(user_id="U")))
        assert result["status"] == "completed" and reg.status_code == "withdrawn"
        assert student.status_code == "left" and student.is_active is False
        assert member.valid_to == record.date_of_leaving and accounts == [False]
    finally:
        if previous is None: del sys.modules[name]
        else: sys.modules[name] = previous


def test_cancel_closes_workflow_and_historical_prepare_is_idempotent():
    calls = []
    async def process(session, *args): calls.append(("cancel", session)); return {"id": "E"}
    async def cancel(**kwargs): calls.append(("close_todo", kwargs["session"]))
    async def row(*args): return Row(id="E", org_id="O", leaving_type="毕业")
    state = [None]
    async def approval(*args): return state[0]
    async def start(**kwargs): calls.append(("start", kwargs["session"])); state[0] = Row(status_code="running")
    ns = {"get_session_context": Context, "AppException": BusinessError, "BUSINESS_TYPE": "student_exit",
          "repository": Row(process_exit=process, exit_for_prepare=row, exit_approval=approval),
          "workflow_runtime_service": Row(cancel_by_business=cancel, start=start)}
    load("education/student_exit_service.py", {"require"}, ns)
    load("education/student_exit_service.py", {"process", "prepare"}, ns, "StudentExitService")
    user = Row(permissions=["student:update"])
    run(ns["process"](None, "E", "cancel", user))
    assert calls[0][0] == "cancel" and calls[1][0] == "close_todo" and calls[0][1] is calls[1][1]
    run(ns["prepare"](None, "E", user))
    run(ns["prepare"](None, "E", user))
    assert [c[0] for c in calls].count("start") == 1


def test_workflow_hooks_track_results_validate_instance_and_preserve_pending_until_finalization():
    class Query:
        def __eq__(self, other): return self
        def where(self, *args): return self
        def with_for_update(self): return self
    class Model:
        id = org_id = Query()
    writes, cancelled = [], []
    async def execute(*args): return None
    session = Row(exec=execute, add=lambda value: writes.append(value))
    record = Row(id="E", org_id="O", student_id="S", created_by="U", status="pending")
    async def get(*args, **kwargs): return record
    latest = Row(id="WF")
    async def approval(*args): return latest
    async def cancel(*args): cancelled.append(args)
    ns = {"select": lambda *args: Query(), "EduStudent": Model,
          "exit_record": get, "exit_approval": approval, "mark_exit_change_cancelled": cancel,
          "AppException": BusinessError, "utc_now": lambda: "NOW",
          "EduStudentExitAction": lambda **kwargs: Row(**kwargs)}
    load("education/student_archive_repository.py", {"exit_workflow_hook"}, ns)
    ctx = Row(session=session, business_id="E", org_id="O", instance_id="WF",
              current_user=Row(user_id="U"), payload={"task_name": "自定义审核科室"}, comment="同意")
    for event in ["started", "task_completed", "rejected", "completed"]:
        run(ns["exit_workflow_hook"](ctx, event))
        assert record.status == "pending"
    assert writes[3].note == "自定义审核科室：同意"
    ctx.instance_id = "OTHER"
    error(lambda: run(ns["exit_workflow_hook"](ctx, "completed")))
    ctx.instance_id = "WF"
    ctx.org_id = "OTHER"
    try:
        run(ns["exit_workflow_hook"](ctx, "completed"))
    except BusinessError as exc:
        assert exc.status_code == 404
    else:
        raise AssertionError("cross organization hook must be rejected")
    ctx.org_id = "O"
    ctx.current_user = Row(user_id="OTHER")
    error(lambda: run(ns["exit_workflow_hook"](ctx, "started")))
    ctx.current_user = Row(user_id="U")
    run(ns["exit_workflow_hook"](ctx, "cancelled"))
    assert record.status == "cancelled" and cancelled
    error(lambda: run(ns["exit_workflow_hook"](ctx, "completed")))


def test_rejected_application_edit_keeps_student_and_linked_change_identity():
    from datetime import date
    record = Row(id="E", org_id="O", student_id="S", created_by="U", leaving_type="退学",
                 date_of_leaving=date(2026, 1, 1), flex_form={"registration_change_id": "CHANGE"})
    record.model_dump = lambda **kwargs: {"id": record.id}
    async def get(*args): return record
    status = ["running"]
    async def approval(*args): return Row(status_code=status[0])
    writes = []
    ns = {"exit_for_prepare": get, "exit_approval": approval, "utc_now": lambda: "AFTER_EDIT",
          "AppException": BusinessError, "EduStudentExitAction": lambda **kwargs: Row(**kwargs)}
    load("education/student_archive_repository.py", {"update_exit"}, ns)
    session = Row(add=lambda item: writes.append(item))
    payload = Row(student_id="S", leaving_type="退学", date_of_leaving=date(2026, 1, 1),
                  model_dump=lambda **kwargs: {"reason_for_leaving": "补充说明"})
    user = Row(user_id="U")
    error(lambda: run(ns["update_exit"](session, "E", payload, user)))
    status[0] = "rejected"
    error(lambda: run(ns["update_exit"](session, "E", payload, Row(user_id="OTHER"))))
    payload.student_id = "OTHER"
    error(lambda: run(ns["update_exit"](session, "E", payload, user)))
    payload.student_id, payload.leaving_type = "S", "毕业"
    error(lambda: run(ns["update_exit"](session, "E", payload, user)))
    payload.leaving_type = "退学"
    run(ns["update_exit"](session, "E", payload, user))
    assert record.reason_for_leaving == "补充说明" and record.updated_at == "AFTER_EDIT"


if __name__ == "__main__":
    for name, function in list(globals().items()):
        if name.startswith("test_"):
            function()
            print("PASS", name)
