"""询价真实事务回归；只用临时 SQLite，不连接业务库或调用模型。"""
import asyncio
from decimal import Decimal
from contextlib import asynccontextmanager
from io import BytesIO
from types import SimpleNamespace as NS
from uuid import UUID, uuid4

import pytest
from openpyxl import load_workbook
from pydantic import ValidationError
from sqlalchemy import Column, JSON, MetaData, Table, Uuid, create_engine, event, select
from sqlalchemy.dialects.postgresql import ExcludeConstraint, JSONB
from sqlalchemy.orm import Session

from app.core.exceptions import AppException
from app.modules.mes import quotation_service as module
from app.modules.mes.quotation_service import service
from app.modules.mes.quotation_models import MesQuotationRecognition
from app.modules.mes.quotation_schemas import QuotationRecognitionBody
from app.modules.dictionary.models import SysDict
from app.modules.dictionary_item.models import SysDictItem
from app.modules.mes.dictionary_specs import DICTIONARIES, QUOTATION_ADDITIONAL_ITEM_DICT
from app.modules.mes.quotation_models import MesQuotation, MesQuotationLine, MesQuotationFile, MesQuotationCnc, MesQuotationEvent, MesQuotationPriceTier, MesQuotationAdditionalItem
from app.modules.mes.quotation_schemas import QuotationBody, EngineeringBody, QuotationCommand, QuotationAdoptBody, QuotationCncBody, QuotationApprovalBody, QuotationAdoptionPreview, QuotationBatchAdopt
from app.modules.mes.quotation_schemas import QuotationFinalReviewSubmission
from app.modules.mes.quotation_exports import workbook
from app.modules.mes.archive_models import MesCustomer, MesCustomerAssignment
from app.modules.mes.archive_repository import CUSTOMER_LIST_PERMISSION
from app.framework.db.registry import import_all_models

import_all_models()


def run(value):
    return asyncio.run(value)


@pytest.fixture
def store(monkeypatch):
    from app.modules.mes.cnc.models import CncRuleEntry, CncRuleSet
    perms = [f"mes:quotation:{key}" for key in ("list", "manage", "price", "approve", "export")]
    user = NS(user_id=uuid4(), auth_user_id=uuid4(), org_id=uuid4(), org_ids=[], department_id=None, enabled_plugin_keys=["mes"],
        org_access_mode_code="selected", permissions=perms, permission_scopes={key: "organization" for key in perms})
    reviewer = NS(**{**vars(user), "user_id": uuid4()})
    final_keys = ["mes:quotation:list", "mes:quotation:final_approve"]
    final = NS(**{**vars(user), "user_id": uuid4(), "permissions": final_keys,
                  "permission_scopes": {key: "organization" for key in final_keys}})
    engine = create_engine("sqlite:///:memory:")
    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
    metadata = MetaData()
    models = (MesCustomer, MesCustomerAssignment, MesQuotation, MesQuotationLine, MesQuotationFile, MesQuotationCnc,
              MesQuotationEvent, MesQuotationPriceTier, MesQuotationAdditionalItem, SysDict, SysDictItem,
              CncRuleSet, CncRuleEntry, MesQuotationRecognition)
    names = {model.__tablename__ for model in models}
    external = {fk.target_fullname.rsplit(".", 1)[0] for model in models for fk in model.__table__.foreign_keys} - names
    for name in external:
        columns = [Column("id", Uuid, primary_key=True)]
        if name == "mes_cnc_quote":
            columns.extend([Column("org_id", Uuid), Column("part_id", Uuid), Column("inputs_snapshot", JSON)])
        schema, _, table_name = name.rpartition(".")
        Table(table_name, metadata, *columns, schema=schema or None)
    for model in models:
        table = model.__table__.to_metadata(metadata)
        for constraint in table.constraints:
            if isinstance(constraint, ExcludeConstraint):
                constraint.ddl_if(dialect="postgresql")
        for column in table.columns:
            column.server_default = None
            if isinstance(column.type, JSONB):
                column.type = JSON()
        for index in table.indexes:
            where = index.dialect_options["postgresql"].get("where")
            if where is not None:
                index.dialect_options["sqlite"]["where"] = where
    from approval_fixture import approval_department
    department = approval_department(metadata)
    metadata.create_all(engine, tables=[table for table in metadata.tables.values() if table.schema != "public"])
    foreign_org, foreign_user, attachment_id = uuid4(), uuid4(), uuid4()
    with engine.begin() as connection:
        connection.execute(department)
        for identifier in (user.org_id, foreign_org):
            connection.execute(metadata.tables["sys_org"].insert().values(id=identifier))
        for identifier in (user.user_id, reviewer.user_id, foreign_user, final.user_id):
            connection.execute(metadata.tables["sys_user"].insert().values(id=identifier))
        connection.execute(metadata.tables["file_attachment"].insert().values(id=attachment_id))
        account = metadata.tables["sys_user"]
        connection.execute(account.update().where(account.c.id == final.user_id).values(department_id=None))
    customer = MesCustomer(org_id=user.org_id, customer_no="C01", customer_name="客户代号", created_by=user.user_id)
    outside = MesCustomer(org_id=foreign_org, customer_no="C02", customer_name="其他组织", created_by=foreign_user)
    with Session(engine) as session:
        spec = next(spec for spec in DICTIONARIES if spec["dict_code"] == QUOTATION_ADDITIONAL_ITEM_DICT)
        dictionary = SysDict(dict_code=spec["dict_code"], dict_name=spec["dict_name"],
                             is_tenant_extensible=spec["scope"] == "tenant")
        session.add_all([customer, outside, dictionary])
        session.flush()
        session.add_all(SysDictItem(dict_id=dictionary.id, item_code=code, item_name=name)
                        for code, name in spec["items"])
        session.commit()
        customer_id, outside_id = customer.id, outside.id
    class Adapter:
        def __init__(self, session): self.session = session
        async def get(self, model, identifier): return self.session.get(model, identifier)
        async def execute(self, statement): return self.session.execute(statement)
        async def exec(self, statement): return self.session.execute(statement)
        async def flush(self): self.session.flush()
        async def commit(self): self.session.commit()
        @asynccontextmanager
        async def begin_nested(self):
            with self.session.begin_nested():
                yield
        def add(self, row): self.session.add(row)
    @asynccontextmanager
    async def sessions():
        with Session(engine, expire_on_commit=False) as session:
            try:
                yield Adapter(session)
            except BaseException:
                session.rollback()
                raise
    monkeypatch.setattr(module, "get_session_context", sessions)
    monkeypatch.setattr(module, "cnc_settings", lambda: NS(quotation_auto_recognition="local"))
    async def download(identifier, actor):
        return {"name": "P1.pdf", "file_size": 20}
    monkeypatch.setattr(module.files, "download_url", download)
    async def ignore_alert(*args, **kwargs):
        return None
    monkeypatch.setattr(module, "publish_quote_alert", ignore_alert)
    body = QuotationBody(title="真实询价", customer_id=customer_id, currency="EUR", lines=[dict(
        drawing_no="P1", description="零件", quantity=10, customer_material="6082", unit_name="件")])
    return NS(user=user, reviewer=reviewer, final=final, engine=engine, body=body, customer_id=customer_id,
        outside_id=outside_id, attachment_id=attachment_id, foreign_org=foreign_org, sessions=sessions)


def create(store):
    return run(service.save(None, store.body, store.user))


def test_quotation_list_and_detail_follow_current_customer_assignment(store):
    visible = create(store)
    with Session(store.engine) as session:
        other_customer = MesCustomer(org_id=store.user.org_id, customer_no="C03", customer_name="另一客户")
        assignment = MesCustomerAssignment(org_id=store.user.org_id, customer_id=store.customer_id,
            sales_user_id=store.reviewer.user_id, valid_from=module.utc_now())
        session.add_all([other_customer, assignment])
        session.commit()
        other_id = other_customer.id
        assignment_id = assignment.id
    hidden = run(service.save(None, store.body.model_copy(update={"customer_id": other_id}), store.user))
    sales = NS(**{**vars(store.reviewer), "permissions": [*store.reviewer.permissions, CUSTOMER_LIST_PERMISSION],
        "permission_scopes": {**store.reviewer.permission_scopes, CUSTOMER_LIST_PERMISSION: "self"}})
    page = run(service.page(sales, size=1))
    assert page["total"] == 1 and [row["id"] for row in page["items"]] == [visible["id"]]
    assert run(service.page(sales, keyword=hidden["quote_no"]))["total"] == 0
    assert run(service.detail(visible["id"], sales))["id"] == visible["id"]
    with pytest.raises(AppException, match="无权访问"):
        run(service.detail(hidden["id"], sales))
    assert run(service.page(store.user))["total"] == 2

    with Session(store.engine) as session:
        assignment = session.get(MesCustomerAssignment, assignment_id)
        assignment.valid_to = module.utc_now()
        session.add(MesCustomerAssignment(org_id=store.user.org_id, customer_id=store.customer_id,
            sales_user_id=store.user.user_id, valid_from=assignment.valid_to))
        session.commit()
    assert run(service.page(sales))["total"] == 0
    with pytest.raises(AppException, match="无权访问"):
        run(service.detail(visible["id"], sales))


def attach(store, quote):
    with Session(store.engine) as session:
        session.add(MesQuotationFile(org_id=store.user.org_id, line_id=UUID(quote["lines"][0]["id"]),
            attachment_id=store.attachment_id, kind="pdf", created_by=store.user.user_id))
        session.commit()


def submit(store):
    quote = create(store)
    attach(store, quote)
    return run(service.command(quote["id"], "submit", QuotationCommand(version_no=quote["version_no"]), store.user))


def price(store, quote):
    return run(service.engineering(quote["id"], EngineeringBody(version_no=quote["version_no"], lines=[dict(
        id=quote["lines"][0]["id"], quoted_material="AL6082", weight_kg="0.5", unit_price="12.80")]), store.user))


def approval(quote, days=14):
    return QuotationApprovalBody(version_no=quote["version_no"], lines=[
        dict(id=row["id"], lead_days=days) for row in quote["lines"]])


def final_approval(quote, user):
    return run(service.command(quote["id"], "final_approve", QuotationCommand(version_no=quote["version_no"]), user))


def submit_final_review(quote, user, **adjustments):
    body = QuotationFinalReviewSubmission(version_no=quote["version_no"], **adjustments)
    return run(service.submit_final_review(quote["id"], body, user))


def test_quotation_todos_follow_handoffs_without_notifications_or_workflow(store, monkeypatch):
    from app.modules.mes import todos
    monkeypatch.setattr(todos, "get_session_context", store.sessions)
    def actor(base, *actions):
        return NS(**{**vars(base), "permissions": ["mes:quotation:list", *[f"mes:quotation:{a}" for a in actions]]})
    sales = actor(store.user, "manage")
    engineer = actor(store.reviewer, "price")
    boss = actor(store.user, "approve")
    tasks = lambda person: run(todos.load(person, 100))
    quote = create(store)
    assert tasks(sales).total == tasks(engineer).total == tasks(boss).total == 0
    attach(store, quote)
    quote = run(service.command(quote["id"], "submit", QuotationCommand(version_no=quote["version_no"]), sales))
    task = tasks(engineer)
    assert task.total == 1 and task.items[0].description == "待工程报价"
    assert f"quote_id={quote['id']}&mode=engineering" in task.items[0].path
    assert tasks(sales).total == tasks(boss).total == 0
    quote = price(NS(**{**vars(store), "user": engineer}), quote)
    assert tasks(engineer).total == 1  # 保存不完成待办
    assert run(todos.search(engineer, quote["quote_no"], 10)).total == 1
    assert run(todos.search(engineer, "__not_an_existing_quote__", 10)).total == 0
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), engineer))
    assert tasks(engineer).total == 0 and tasks(boss).total == 1
    assert "mode=review" in tasks(boss).items[0].path
    assert tasks(actor(store.reviewer, "price", "approve")).total == 0  # 不能自审
    admin = actor(store.reviewer, "price", "approve", "approve_self")
    admin.permission_scopes = {**admin.permission_scopes, "mes:quotation:approve_self": "organization"}
    assert tasks(admin).total == 1  # 管理员获自审授权后也能收到自己的待审核报价。
    admin.permission_scopes["mes:quotation:approve_self"] = "self"
    assert tasks(admin).total == 0  # 此单由业务人员创建，自审授权的数据范围仍须满足。
    quote = run(service.command(quote["id"], "reject", QuotationCommand(version_no=quote["version_no"], note="补核材料"), boss))
    assert tasks(boss).total == 0 and tasks(engineer).items[0].description == "报价退回修改"
    quote = run(service.command(quote["id"], "return", QuotationCommand(version_no=quote["version_no"], note="补图纸"), engineer))
    assert tasks(engineer).total == 0 and tasks(sales).total == 1
    assert "mode=sales" in tasks(sales).items[0].path
    assert tasks(actor(store.reviewer, "manage")).total == 0
    quote = run(service.command(quote["id"], "submit", QuotationCommand(version_no=quote["version_no"]), sales))
    quote = price(NS(**{**vars(store), "user": engineer}), quote)
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), engineer))
    quote = run(service.approve(quote["id"], approval(quote), boss))
    assert tasks(boss).total == tasks(store.final).total == 0
    assert tasks(sales).items[0].description == "待业务补充报价"
    assert "mode=sales_adjustment" in tasks(sales).items[0].path
    quote = submit_final_review(quote, sales)
    assert tasks(boss).total == 0 and tasks(store.final).items[0].description == "待报价复审"
    assert tasks(sales).total == 0
    assert "mode=final_review" in tasks(store.final).items[0].path
    assert tasks(engineer).total == tasks(admin).total == 0
    final_approval(quote, store.final)
    assert tasks(sales).total == tasks(engineer).total == tasks(boss).total == 0


def test_quotation_todos_intersect_list_and_action_scopes_and_hide_deleted(store, monkeypatch):
    from app.modules.mes import todos
    monkeypatch.setattr(todos, "get_session_context", store.sessions)
    quote = submit(store)
    with Session(store.engine) as session:
        session.add(MesQuotation(org_id=store.foreign_org, quote_no="OTHER", title="其他组织",
            customer_id=store.outside_id, customer_name_snapshot="外部客户", currency="EUR",
            status_code="pending", created_by=store.user.user_id))
        session.commit()
    assert run(todos.load(store.user, 100)).total == 1
    scoped = NS(**{**vars(store.reviewer), "permission_scopes": {**store.user.permission_scopes, "mes:quotation:list": "self"}})
    assert run(todos.load(scoped, 100)).total == 0
    scoped = NS(**{**vars(store.reviewer), "permission_scopes": {**store.user.permission_scopes, "mes:quotation:price": "self"}})
    assert run(todos.load(scoped, 100)).total == 0
    reader = NS(**{**vars(store.user), "permissions": ["mes:quotation:list"]})
    assert run(todos.load(reader, 100)).total == 0
    with Session(store.engine) as session:
        row = session.get(MesQuotation, UUID(quote["id"]))
        row.deleted_at = module.utc_now()
        session.commit()
    assert run(todos.load(store.user, 100)).total == 0


def test_persistence_and_engineer_receives_customer_requirements(store):
    quote = submit(store)
    loaded = run(service.detail(quote["id"], store.reviewer))
    assert loaded["lines"][0]["customer_material"] == "6082"
    assert loaded["lines"][0]["files"][0]["name"] == "P1.pdf"
    assert loaded["status_code"] == "pending"
    page = run(service.page(store.reviewer))
    assert page["total"] == 1
    assert page["items"][0]["created_at"] == loaded["created_at"]
    assert page["items"][0]["updated_at"] == loaded["updated_at"]


def test_drawing_review_draft_confirmation_and_invalidation(store):
    from app.modules.mes.quotation_schemas import DrawingReviewRetry
    from app.modules.mes.quotation_recognition import authorized_source
    sales = NS(**{**vars(store.user), "permissions": ["mes:quotation:list", "mes:quotation:manage"],
                  "enabled_plugin_keys": ["mes"]})
    draft = create(store)
    attach(store, draft)
    line_id = draft["lines"][0]["id"]

    def save(previous, **changes):
        line = dict(store.body.lines[0].model_dump(), id=line_id,
                    files=[dict(attachment_id=store.attachment_id, kind="pdf")])
        line.update(changes)
        body = QuotationBody(title="草稿", customer_id=store.customer_id, currency="EUR",
                             version_no=previous["version_no"], lines=[line], review_drawings=True)
        return run(service.save(draft["id"], body, sales))

    queued = save(draft)
    task_id = UUID(queued["lines"][0]["recognition"]["id"])
    async def check_worker():
        async with store.sessions() as session:
            job = await session.get(MesQuotationRecognition, task_id)
            assert job.is_drawing_review and not job.is_cloud_allowed
            assert len(await authorized_source(session, job, sales)) == 1
            job.status_code, job.quick_data = "completed", {"material": "6061", "density": 2.7}
            await session.commit()
    run(check_worker())
    detail = run(service.detail(draft["id"], sales))
    assert detail["lines"][0]["recognition"]["quick_data"] == {"material": "6061"}
    assert detail["lines"][0]["customer_material"] == "6082"
    with pytest.raises(AppException):
        run(service.drawing_reviews(draft["id"], NS(**{**vars(sales), "permissions": ["mes:quotation:list"]})))
    with pytest.raises(AppException, match="原件"):
        save(queued, drawing_revision="B", confirm_recognition_id=task_id)
    confirmed = save(queued, customer_material="6061", confirm_recognition_id=task_id)
    assert confirmed["lines"][0]["recognition"]["reviewed_at"]
    changed = save(confirmed, customer_dimensions="20×30×40")
    assert not changed["lines"][0]["recognition"]["reviewed_at"]
    submitted = run(service.command(draft["id"], "submit", QuotationCommand(version_no=changed["version_no"]), sales))
    body = DrawingReviewRetry(version_no=submitted["version_no"], line_id=line_id, recognition_id=task_id)
    with pytest.raises(AppException, match="状态"):
        run(service.drawing_reviews(draft["id"], sales, retry=body))
    with pytest.raises(AppException, match="状态"):
        run(service.drawing_reviews(draft["id"], sales))
    assert not run(service.detail(draft["id"], sales))["lines"][0].get("recognition")
    assert run(service.recognition_progress(draft["id"], store.user))["lines"][0]["recognition"]["id"] == str(task_id)
    with Session(store.engine) as db:
        assert db.execute(select(MesQuotationRecognition)).scalar_one().reviewed_by == sales.user_id


def test_drawing_review_retry_only_latest_failure(store, monkeypatch):
    from app.modules.mes.quotation_schemas import DrawingReviewRetry
    draft = create(store)
    attach(store, draft)
    line_id = draft["lines"][0]["id"]
    line = dict(store.body.lines[0].model_dump(), id=line_id,
                files=[dict(attachment_id=store.attachment_id, kind="pdf", role_key="drawing")])
    body = QuotationBody(title="客户询价", customer_id=store.customer_id, version_no=draft["version_no"],
                         lines=[line], review_drawings=True)
    saved = run(service.save(draft["id"], body, store.user))
    task_id = UUID(saved["lines"][0]["recognition"]["id"])
    def retry():
        return run(service.drawing_reviews(draft["id"], store.user, retry=DrawingReviewRetry(
            version_no=saved["version_no"], line_id=line_id, recognition_id=task_id)))
    with pytest.raises(AppException, match="任务"):
        retry()
    with Session(store.engine) as session:
        session.get(MesQuotationRecognition, task_id).status_code = "failed"
        session.commit()
    saved = run(service.save(draft["id"], body.model_copy(update={"version_no": saved["version_no"]}), store.user))
    assert saved["lines"][0]["recognition"]["id"] == str(task_id)
    monkeypatch.setattr(module, "cnc_settings", lambda: NS(quotation_auto_recognition="off"))
    with pytest.raises(AppException, match="已关闭"):
        retry()
    monkeypatch.setattr(module, "cnc_settings", lambda: NS(quotation_auto_recognition="local"))
    result = retry()["lines"]
    assert len(result) == 1 and result[0]["id"] == line_id
    assert result[0]["recognition"]["status_code"] == "queued"
    assert UUID(result[0]["recognition"]["id"]) != task_id
    with pytest.raises(AppException, match="任务"):
        retry()
    assert run(service.detail(draft["id"], store.user))["version_no"] == saved["version_no"]


def test_returned_drawing_correction_reuses_same_original_and_keeps_engineering_record(store):
    draft = create(store)
    attach(store, draft)
    line_id = draft["lines"][0]["id"]
    line = dict(store.body.lines[0].model_dump(), id=line_id,
                files=[dict(attachment_id=store.attachment_id, kind="pdf", role_key="drawing")])
    def body(version, **fields):
        return QuotationBody(title="客户询价", customer_id=store.customer_id, version_no=version,
                             lines=[{**line, **fields}])
    quote = run(service.save(draft["id"], body(draft["version_no"]), store.user, submit=True))
    with Session(store.engine) as session:
        task = session.execute(select(MesQuotationRecognition)).scalar_one()
        task.status_code, task.quick_data = "completed", {"material": "6061", "volume_mm3": 5}
        original_id = task.id
        session.commit()
    returned = run(service.command(quote["id"], "return", QuotationCommand(
        version_no=quote["version_no"], note="核对材料"), store.user))
    result = run(service.save(quote["id"], body(returned["version_no"], customer_material="6061",
                                              confirm_recognition_id=original_id), store.user))
    assert result["lines"][0]["recognition"]["reviewed_at"]
    assert result["lines"][0]["recognition"]["quick_data"] == {"material": "6061"}
    with Session(store.engine) as session:
        assert session.get(MesQuotationRecognition, original_id).reviewed_by is None
        assert all(t.status_code == "completed" for t in session.execute(select(MesQuotationRecognition)).scalars())


@pytest.mark.parametrize("status", ["queued", "running", "completed", "failed", "unavailable"])
def test_submit_during_drawing_review(store, monkeypatch, status):
    draft = create(store)
    attach(store, draft)
    line = dict(store.body.lines[0].model_dump(), id=draft["lines"][0]["id"],
                files=[dict(attachment_id=store.attachment_id, kind="pdf", role_key="drawing")])
    body = QuotationBody(title="客户询价", customer_id=store.customer_id, version_no=draft["version_no"],
                         lines=[line], review_drawings=True)
    saved = run(service.save(draft["id"], body, store.user))
    with Session(store.engine) as session:
        task = session.execute(select(MesQuotationRecognition)).scalar_one()
        task.status_code = "failed" if status == "unavailable" else status
        if status == "completed":
            task.quick_data = {"material": "与录入不符"}
        session.commit()
    if status == "unavailable":
        async def unavailable(*args, **kwargs):
            raise RuntimeError("queue unavailable")
        monkeypatch.setattr(service, "recognition_rows", unavailable)
    submit = body.model_copy(update={"version_no": saved["version_no"], "review_drawings": False})
    result = run(service.save(draft["id"], submit, store.user, submit=True))
    assert result["status_code"] == "pending"
    assert result["lines"][0]["customer_material"] == line["customer_material"]
    if status in {"queued", "running", "completed"}:
        with Session(store.engine) as session:
            assert session.execute(select(MesQuotationRecognition)).scalar_one().is_drawing_review


def test_drawing_review_disabled_or_failed_does_not_block_business_save(store, monkeypatch):
    body = store.body.model_copy(update={"review_drawings": True})
    monkeypatch.setattr(module, "cnc_settings", lambda: NS(quotation_auto_recognition="off"))
    assert "已关闭" in run(service.save(None, body, store.user))["review_message"]
    async def unavailable(*args, **kwargs):
        raise RuntimeError("worker failure")
    monkeypatch.setattr(module, "cnc_settings", lambda: NS(quotation_auto_recognition="local"))
    monkeypatch.setattr(service, "recognition_rows", unavailable)
    result = run(service.save(None, body, store.user))
    assert "已保存" in result["review_message"] and run(service.detail(result["id"], store.user))["status_code"] == "draft"


def test_paddle_supplement_is_explicit_and_retains_previous(store, monkeypatch):
    from app.modules.mes.quotation_recognition import supplement_result
    from pydantic import SecretStr
    quote = submit(store)
    user = cnc_reader(store)
    for key in (module.MANAGE, module.ANALYZE):
        user.permissions.append(key)
        user.permission_scopes[key] = "organization"
    with Session(store.engine) as session:
        task = session.execute(select(MesQuotationRecognition)).scalar_one()
        task.status_code, task.quick_data = "completed", {"material":"AL6061"}
        task_id = task.id
        session.commit()
    body = QuotationRecognitionBody(version_no=quote["version_no"], line_ids=[quote["lines"][0]["id"]],
                                    paddle_recognition_id=task_id)
    call = lambda: run(service.recognition_progress(quote["id"], user, body))
    with pytest.raises(AppException, match="云端"):
        call()
    monkeypatch.setattr(module, "cnc_settings", lambda: NS(paddleocr_access_token=SecretStr("mock"), ai_api_key=SecretStr("mock")))
    body = body.model_copy(update={"cloud_allowed":True})
    new = call()["lines"][0]["recognition"]
    assert new["status_code"] == "queued" and not new["quick_data"]
    with pytest.raises(AppException, match="任务"):
        call()
    with Session(store.engine) as session:
        base = session.get(MesQuotationRecognition, UUID(new["id"])).quick_data["_paddle_base"]
        data, stage = supplement_result(base, {"material":"AL5083", "weight_kg":2})
        assert data["material"] == "AL6061" and data["weight_kg"] == 2 and data["warnings"]


def test_recognition_submit_retry_and_manual_independence(store, monkeypatch):
    draft = create(store)
    attach(store, draft)
    progress = lambda: run(service.recognition_progress(draft["id"], store.user))["lines"]
    assert progress() == []
    quote = run(service.command(draft["id"], "submit", QuotationCommand(version_no=draft["version_no"]), store.user))
    task = progress()[0]["recognition"]
    assert task["status_code"] == "queued"
    body = QuotationRecognitionBody(version_no=quote["version_no"], line_ids=[quote["lines"][0]["id"]])
    with pytest.raises(AppException):
        run(service.recognition_progress(quote["id"], store.user, body))
    user = cnc_reader(store)
    for key in (module.MANAGE, module.ANALYZE):
        user.permissions.append(key)
        user.permission_scopes[key] = "organization"
    assert run(service.recognition_progress(quote["id"], user, body))["lines"][0]["recognition"]["id"] == task["id"]
    with Session(store.engine) as db:
        row = db.get(MesQuotationRecognition, UUID(task["id"]))
        assert row.is_automatic and not row.is_cloud_allowed
        row.status_code = "failed"
        db.commit()
    retry = run(service.recognition_progress(quote["id"], user, body))["lines"][0]["recognition"]
    assert retry["id"] != task["id"]
    saved = price(store, quote)
    assert saved["version_no"] == quote["version_no"] + 1
    with Session(store.engine) as db:
        row = db.get(MesQuotationRecognition, UUID(retry["id"]))
        row.status_code, row.quick_data = "completed", {"material": "钢"}
        db.commit()
    assert progress()[0]["recognition"]["quick_data"] == {"material": "钢"}
    detail = run(service.detail(quote["id"], store.user))
    assert detail["version_no"] == saved["version_no"] and detail["lines"][0]["quoted_material"] == "AL6082"
    with Session(store.engine) as db:
        db.get(MesQuotationLine, body.line_ids[0]).drawing_revision = "changed"
        db.commit()
    assert progress() == []


@pytest.mark.parametrize("status", ["queued", "running", "failed"])
def test_manual_review_never_waits_for_recognition(store, status):
    quote = submit(store)
    with Session(store.engine) as db:
        task = db.execute(select(MesQuotationRecognition)).scalar_one()
        task.status_code = status
        db.commit()
    result = run(service.engineering(quote["id"], EngineeringBody(version_no=quote["version_no"], lines=[
        dict(id=quote["lines"][0]["id"], quoted_material="AL6082", weight_kg="0.5", unit_price="12.80")
    ]), store.user, submit=True))
    assert result["lines"][0]["status_code"] == "review"
    assert result["version_no"] == quote["version_no"] + 1


def test_recognition_unavailable_does_not_block_submission(store, monkeypatch):
    async def unavailable(*args):
        raise RuntimeError("queue unavailable")
    monkeypatch.setattr(module.repo, "recognition_sources", unavailable)
    monkeypatch.setattr(module.repo, "cnc_links", unavailable)
    quote = submit(store)
    assert quote["status_code"] == "pending"
    assert price(store, quote)["lines"][0]["quoted_material"] == "AL6082"
    assert run(service.detail(quote["id"], cnc_reader(store)))["lines"][0]["cnc_records"] == []


def cnc_reader(store):
    return NS(**{**vars(store.user), "permissions": [*store.user.permissions, "mes:quote:list"],
        "permission_scopes": {**store.user.permission_scopes, "mes:quote:list": "organization"}})


def test_cnc_quick_progress_requires_current_source_and_completed_job(store, monkeypatch):
    quote = submit(store)
    user = cnc_reader(store)
    job = NS(id=uuid4(), status_code="running", stage="快速识别")
    analysis = {"mode": "quick", "quick_data": {"area_mm2": 1200}, "artifact_job": str(job.id)}
    stale = False
    async def links(session, line_id):
        line = session.session.get(MesQuotationLine, line_id)
        digest = module.source_hash(line, await module.repo.files(session, line_id))
        return [NS(id=uuid4(), part_id=uuid4(), source_hash="stale" if stale else digest, created_at=line.created_at)]
    async def part(*args):
        return NS(org_id=UUID(str(quote["org_id"])), analysis=analysis)
    async def jobs(*args):
        return job
    monkeypatch.setattr(module.repo, "cnc_links", links)
    monkeypatch.setattr(module.cnc_repo, "part", part)
    monkeypatch.setattr(module.cnc_repo, "jobs", jobs)
    def progress():
        return run(service.cnc_progress(quote["id"], user))["lines"][0]["cnc_records"][0]
    assert progress()["is_quick"] and progress()["quick_data"] is None
    job.status_code = "completed"
    assert progress()["quick_data"] == {"area_mm2": 1200}
    stale = True
    assert progress()["quick_data"] is None
    stale = False
    job.id = uuid4()
    assert progress()["quick_data"] is None


def test_cnc_progress_reads_live_status_only_without_files_history_or_mutations(store, monkeypatch):
    quote = submit(store)
    user = cnc_reader(store)
    part_id = uuid4()
    async def links(session, line_id):
        line = session.session.get(MesQuotationLine, line_id)
        bindings = await module.repo.files(session, line_id)
        return [NS(id=uuid4(), part_id=part_id, source_hash=module.source_hash(line, bindings), created_at=line.created_at)]
    async def part(session, identifier, actor, permission):
        assert identifier == part_id and actor is user and permission == "mes:quote:list"
    state = NS(status_code="queued", stage="等待解析")
    async def jobs(session, identifier):
        return state
    async def forbidden(*args):
        raise AssertionError("进度查询不读取文件内容/下载地址或操作历史")
    monkeypatch.setattr(module.repo, "cnc_links", links)
    monkeypatch.setattr(module.cnc_repo, "part", part)
    monkeypatch.setattr(module.cnc_repo, "jobs", jobs)
    monkeypatch.setattr(module.files, "download_url", forbidden)
    monkeypatch.setattr(module.repo, "history", forbidden)
    for status in ("queued", "running", "completed", "failed"):
        state.status_code, state.stage = status, f"任务 {status}"
        result = run(service.cnc_progress(quote["id"], user))
        assert set(result) == {"lines"}
        line = result["lines"][0]
        assert set(line) == {"id", "cnc_records"} and line["id"] == quote["lines"][0]["id"]
        assert line["cnc_records"][0]["status_code"] == status
        assert line["cnc_records"][0]["stage"] == f"任务 {status}"
        assert line["cnc_records"][0]["is_stale"] is False
    with Session(store.engine) as session:
        assert session.get(MesQuotation, UUID(quote["id"])).version_no == quote["version_no"]
        assert len(session.execute(select(MesQuotationEvent)).scalars().all()) == len(quote["events"])


@pytest.mark.parametrize("missing", ["mes:quotation:list", "mes:quotation:price", "mes:quote:list"])
def test_cnc_progress_requires_all_permissions(store, missing):
    quote = create(store)
    user = cnc_reader(store)
    user.permissions = [key for key in user.permissions if key != missing]
    with pytest.raises(AppException) as error:
        run(service.cnc_progress(quote["id"], user))
    assert error.value.status_code == 403


@pytest.mark.parametrize("permission", ["mes:quotation:list", "mes:quotation:price"])
def test_cnc_progress_intersects_quotation_read_and_engineering_scopes(store, permission):
    quote = create(store)
    user = cnc_reader(store)
    user.user_id = store.reviewer.user_id
    user.permission_scopes[permission] = "self"
    with pytest.raises(AppException) as error:
        run(service.cnc_progress(quote["id"], user))
    assert error.value.status_code == 404


def test_cnc_progress_hides_inaccessible_cnc_parts_and_deleted_quotation_lines(store, monkeypatch):
    quote = create(store)
    async def links(*args):
        return [NS(part_id=uuid4())]
    async def forbidden_part(*args):
        raise AppException("无权查看", 404)
    monkeypatch.setattr(module.repo, "cnc_links", links)
    monkeypatch.setattr(module.cnc_repo, "part", forbidden_part)
    assert run(service.cnc_progress(quote["id"], cnc_reader(store)))["lines"][0]["cnc_records"] == []
    with Session(store.engine) as session:
        line = session.get(MesQuotationLine, UUID(quote["lines"][0]["id"]))
        line.deleted_at = module.utc_now()
        session.commit()
    assert run(service.cnc_progress(quote["id"], cnc_reader(store))) == {"lines": []}


def test_cnc_progress_http_contract(store, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.modules.mes.quotation_api import router
    calls = []
    async def progress(identifier, user):
        calls.append((identifier, user))
        return {"lines": []}
    monkeypatch.setattr(service, "cnc_progress", progress)
    app = FastAPI()
    app.include_router(router, prefix="/api/mes")
    for route in router.routes:
        for dependency in route.dependant.dependencies:
            app.dependency_overrides[dependency.call] = lambda: store.user
    identifier = uuid4()
    with TestClient(app) as client:
        response = client.get(f"/api/mes/quotations/{identifier}/cnc-records")
    assert response.status_code == 200
    assert response.json() == {"code": 0, "message": "success", "data": {"lines": []}}
    assert calls == [(identifier, store.user)]


def test_engineering_and_independent_approval(store):
    quote = price(store, submit(store))
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.user))
    assert quote["status_code"] == "review"
    assert quote["lines"][0]["lead_days"] == 3
    with pytest.raises(AppException, match="本人审核"):
        run(service.approve(quote["id"], approval(quote), store.user))
    with pytest.raises(AppException, match="当前询价状态"):
        final_approval(quote, store.final)
    approved = run(service.approve(quote["id"], approval(quote), store.reviewer))
    assert approved["status_code"] == "sales_adjustment"
    assert approved["lines"][0]["unit_price"] == "12.80"
    assert approved["lines"][0]["lead_days"] == 14
    assert [row["action_key"] for row in approved["events"]][-1] == "approve"
    with pytest.raises(AppException, match="其他人员修改"):
        final_approval(quote, store.final)
    with pytest.raises(AppException, match="当前询价状态"):
        final_approval(approved, store.final)
    with pytest.raises(AppException, match="权限"):
        final_approval(approved, store.reviewer)
    approved = submit_final_review(approved, store.user)
    for identity in (store.user, store.reviewer):
        reviewer = NS(**{**vars(store.final), "user_id": identity.user_id})
        assert not run(service.detail(approved["id"], reviewer))["can_final_approve"]
        with pytest.raises(AppException, match="不能复审"):
            final_approval(approved, reviewer)
    assert run(service.detail(approved["id"], store.final))["can_final_approve"]
    persisted = run(service.detail(quote["id"], store.final))
    assert "engineering_note" not in persisted["lines"][0]
    completed = final_approval(approved, store.final)
    assert completed["status_code"] == "quoted"
    assert completed["lines"][0]["unit_price"] == persisted["lines"][0]["unit_price"]
    assert completed["lines"][0]["lead_days"] == persisted["lines"][0]["lead_days"]
    assert completed["lines"][0]["status_code"] == "quoted"
    assert completed["events"][-1]["action_key"] == "final_approve"
    assert completed["events"][-1]["created_by"] == str(store.final.user_id)
    with pytest.raises(AppException, match="当前询价状态"):
        final_approval(completed, store.final)


def test_final_review_can_return_to_first_review_and_requires_new_approval(store):
    quote = price(store, submit(store))
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.user))
    quote = run(service.approve(quote["id"], approval(quote), store.reviewer))
    quote = submit_final_review(quote, store.user)
    with pytest.raises(AppException, match="退回初审的原因"):
        run(service.command(quote["id"], "final_reject", QuotationCommand(version_no=quote["version_no"]), store.final))
    body = QuotationCommand(version_no=quote["version_no"], note="请重新核对交期")
    returned = run(service.command(quote["id"], "final_reject", body, store.final))
    assert returned["status_code"] == "review" and returned["return_reason"] == body.note
    assert returned["events"][-1]["action_key"] == "final_reject"
    with pytest.raises(AppException, match="当前询价状态"):
        final_approval(returned, store.final)
    resubmitted = run(service.approve(quote["id"], approval(returned, days=20), store.reviewer))
    assert resubmitted["status_code"] == "sales_adjustment" and resubmitted["return_reason"] == ""
    resubmitted = submit_final_review(resubmitted, store.user)
    completed = final_approval(resubmitted, store.final)
    assert completed["lines"][0]["lead_days"] == 20


def test_only_sales_submitter_can_save_adjustments_before_final_review(store):
    quote = price(store, submit(store))
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.user))
    line_id = quote["lines"][0]["id"]
    with Session(store.engine) as session:
        first = session.get(MesQuotationLine, UUID(line_id))
        second = MesQuotationLine(**{
            **first.model_dump(exclude={"id"}),
            "drawing_no": "P2", "sequence_no": 2,
        })
        session.add(second)
        session.commit()
        second_id = str(second.id)
    quote = run(service.detail(quote["id"], store.reviewer))
    values = dict(additional_items=[
        dict(line_id=line_id, item_code="freight", amount="15.50"),
        dict(line_id=second_id, item_code="freight", amount="21.00"),
    ],
                  discount=dict(quantity="1.50", unit_price="2.33"))
    assert "adjustments" not in quote
    with pytest.raises(AppException, match="当前询价状态"):
        submit_final_review(quote, store.user, **values)
    quote = run(service.approve(quote["id"], approval(quote), store.reviewer))
    detail = run(service.detail(quote["id"], store.user))
    assert detail["can_submit_final_review"]
    assert "运费" in {o["item_name"] for o in detail["additional_item_options"]}
    assert not quote["can_submit_final_review"] and "additional_item_options" not in quote
    with pytest.raises(AppException, match="原业务发起人"):
        submit_final_review(quote, store.reviewer, **values)
    with pytest.raises(AppException, match="权限"):
        submit_final_review(quote, store.final, **values)
    with pytest.raises(AppException, match="不能重复"):
        submit_final_review(quote, store.user, additional_items=values["additional_items"] * 2)
    with pytest.raises(AppException, match="不存在或已停用"):
        submit_final_review(quote, store.user, additional_items=[dict(line_id=line_id, item_code="unknown", amount="5")])
    other_quote = create(store)
    with pytest.raises(AppException, match="本版询价的有效货品"):
        submit_final_review(quote, store.user, additional_items=[
            dict(line_id=other_quote["lines"][0]["id"], item_code="freight", amount="5"),
        ])
    assert run(service.detail(quote["id"], store.user)) == detail

    submitted = submit_final_review(quote, store.user, **values)
    assert submitted["status_code"] == "final_review" and submitted["version_no"] == quote["version_no"] + 1
    assert submitted["events"][-1]["action_key"] == "submit_final_review"
    assert submitted["adjustments"]["discount"] == dict(quantity="1.500", unit_price="2.33", amount="3.50")
    assert submitted["adjustments"]["additional_items"] == [
        dict(line_id=line_id, item_code="freight", item_name_snapshot="运费", amount="15.50"),
        dict(line_id=second_id, item_code="freight", item_name_snapshot="运费", amount="21.00"),
    ]
    assert "additional_item_options" not in submitted
    with pytest.raises(AppException, match="当前询价状态"):
        submit_final_review(submitted, store.user, **values)
    with pytest.raises(AppException, match="其他人员修改"):
        submit_final_review(quote, store.user, **values)

    completed = final_approval(submitted, store.final)
    assert completed["adjustments"] == submitted["adjustments"]
    book = load_workbook(BytesIO(workbook(completed)))
    assert book.sheetnames == ["Quotation"]
    sheet = book.active
    assert [cell.value for cell in sheet[12]][1:9] == [
        "Part Number", "Description", "Requested Material ", "Quoted Material", "Freight", "Qty 1", "Unit Price", "Amount (Qty 1)",
    ]
    assert (sheet["B15"].value, sheet["G15"].value, sheet["H15"].value, sheet["I15"].value) == (
        "Discount for first order", -1.5, 2.33, "=ROUND(-G15*H15,2)",
    )
    assert sheet["F13"].value + sheet["F14"].value == 36.5
    assert sheet["A16"].value == "Total Amount (EUROPEAN DOLLAR)"
    assert sheet["I16"].value.endswith('ROUND(SUMIF(A13:A14,">0",I13:I14)-I15,2))')
    assert sheet.print_area == "'Quotation'!$A$1:$J$57"


def test_adjustments_are_hidden_on_return_to_initial_review_and_can_be_cleared(store):
    quote = price(store, submit(store))
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.user))
    quote = run(service.approve(quote["id"], approval(quote), store.reviewer))
    quote = submit_final_review(quote, store.user, additional_items=[
        dict(line_id=quote["lines"][0]["id"], item_code="freight", amount="20")],
                                discount=dict(quantity="2", unit_price="5"))
    returned = run(service.command(quote["id"], "final_reject",
        QuotationCommand(version_no=quote["version_no"], note="请核对"), store.final))
    assert "adjustments" not in returned
    approved = run(service.approve(returned["id"], approval(returned), store.reviewer))
    assert approved["adjustments"] == quote["adjustments"]
    submitted = submit_final_review(approved, store.user)
    assert submitted["adjustments"] == dict(additional_items=[], discount=None)
    assert final_approval(submitted, store.final)["status_code"] == "quoted"


@pytest.mark.parametrize("legacy", [False, True])
def test_final_review_can_return_directly_to_sales_for_adjustment(store, monkeypatch, legacy):
    from app.modules.mes import todos
    monkeypatch.setattr(todos, "get_session_context", store.sessions)
    quote = price(store, submit(store))
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.user))
    quote = run(service.approve(quote["id"], approval(quote), store.reviewer))
    if legacy:
        with Session(store.engine) as session:
            row = session.get(MesQuotation, UUID(quote["id"]))
            row.status_code = "final_review"
            session.get(MesQuotationLine, UUID(quote["lines"][0]["id"])).status_code = "final_review"
            row.submitted_by = row.initial_approved_by = None
            session.add(MesQuotationAdditionalItem(quotation_id=row.id, org_id=row.org_id,
                item_code="freight", item_name_snapshot="历史运费", amount=Decimal("5.00")))
            session.commit()
    else:
        quote = submit_final_review(quote, store.user, additional_items=[
            dict(line_id=quote["lines"][0]["id"], item_code="freight", amount="20")],
                                    discount=dict(quantity="2", unit_price="5"))
    before = run(service.detail(quote["id"], store.final))
    note = "请按客户要求重算运费和折扣"
    command = QuotationCommand(version_no=before["version_no"], note=note)
    action = "final_return_to_sales"
    with pytest.raises(AppException, match="退回业务补充的原因"):
        run(service.command(quote["id"], action, QuotationCommand(version_no=command.version_no), store.final))
    with pytest.raises(AppException, match="权限"):
        run(service.command(quote["id"], action, command, store.user))
    initial_reviewer = NS(**{**vars(store.final), "user_id": store.reviewer.user_id})
    with pytest.raises(AppException, match="不能复审"):
        run(service.command(quote["id"], action, command, initial_reviewer))

    returned = run(service.command(quote["id"], action, command, store.final))
    assert returned["status_code"] == "sales_adjustment"
    assert returned["version_no"] == command.version_no + 1
    assert all(line["status_code"] == "sales_adjustment" for line in returned["lines"])
    assert [{k: v for k, v in line.items() if k not in {"status_code", "updated_at", "updated_by"}}
            for line in returned["lines"]] == [
        {k: v for k, v in line.items() if k not in {"status_code", "updated_at", "updated_by"}}
        for line in before["lines"]]
    assert returned["adjustments"] == before["adjustments"]
    assert returned["return_reason"] == returned["events"][-1]["note"] == note
    assert returned["events"][-1]["action_key"] == action
    assert returned["events"][-1]["created_by"] == str(store.final.user_id)
    assert not returned["can_submit_final_review"] and not returned["can_approve"]
    tasks = run(todos.load(store.user, 20))
    assert tasks.total == 1
    assert tasks.items[0].description == "复审退回业务补充"
    assert "mode=sales_adjustment" in tasks.items[0].path
    assert run(todos.load(store.final, 20)).total == 0
    with pytest.raises(AppException, match="当前询价状态"):
        final_approval(returned, store.final)

    line_id = quote["lines"][0]["id"]
    resubmitted = submit_final_review(returned, store.user, additional_items=[
        dict(line_id=line_id, item_code="freight", amount="30")],
                                      discount=dict(quantity="2", unit_price="8"))
    assert resubmitted["status_code"] == "final_review" and resubmitted["return_reason"] == ""
    by_line = {item.get("line_id"): item["amount"] for item in resubmitted["adjustments"]["additional_items"]}
    assert by_line == ({None: "5.00", line_id: "30.00"} if legacy else {line_id: "30.00"})
    assert resubmitted["adjustments"]["discount"]["amount"] == "16.00"
    refreshed = run(service.detail(quote["id"], store.final))
    assert refreshed["can_final_approve"] and refreshed["status_code"] == "final_review"
    assert refreshed["adjustments"]["discount"] == resubmitted["adjustments"]["discount"]
    assert refreshed["version_no"] == resubmitted["version_no"]
    assert not run(service.detail(quote["id"], initial_reviewer))["can_approve"]
    completed = final_approval(resubmitted, store.final)
    assert all(line["status_code"] == "quoted" for line in completed["lines"])
    assert [{k: v for k, v in line.items() if k not in {"status_code", "updated_at", "updated_by"}}
            for line in completed["lines"]] == [
        {k: v for k, v in line.items() if k not in {"status_code", "updated_at", "updated_by"}}
        for line in before["lines"]]
    assert completed["status_code"] == "quoted"


@pytest.mark.parametrize("legacy", [False, True])
def test_sales_adjustment_returns_to_engineering_request_submitter(store, legacy):
    submitter = NS(**{**vars(store.user), "user_id": store.final.user_id})
    quote = create(store)
    attach(store, quote)
    quote = run(service.command(quote["id"], "submit", QuotationCommand(version_no=quote["version_no"]), submitter))
    quote = price(store, quote)
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.user))
    if legacy:
        with Session(store.engine) as session:
            session.get(MesQuotation, UUID(quote["id"])).submitted_by = None
            session.commit()
    quote = run(service.approve(quote["id"], approval(quote), store.reviewer))
    assert run(service.detail(quote["id"], submitter))["can_submit_final_review"]
    assert not run(service.detail(quote["id"], store.user))["can_submit_final_review"]
    submitted = submit_final_review(quote, submitter)
    assert not run(service.detail(quote["id"], store.final))["can_approve"]
    with pytest.raises(AppException, match="业务补充提交人不能复审"):
        final_approval(submitted, store.final)


def test_explicit_self_review_permission_allows_own_quotation_and_records_actor(store):
    quote = price(store, submit(store))
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.user))
    actor = NS(**{**vars(store.user), "permissions": [*store.user.permissions, "mes:quotation:approve_self"],
        "permission_scopes": {**store.user.permission_scopes, "mes:quotation:approve_self": "organization"}})
    approved = run(service.approve(quote["id"], approval(quote), actor))
    assert approved["status_code"] == "sales_adjustment" and approved["lines"][0]["lead_days"] == 14
    assert approved["events"][-1]["note"] == "经授权审核本人提交的报价"
    with pytest.raises(AppException, match="权限"):
        final_approval(approved, actor)
    completed = final_approval(submit_final_review(approved, store.user), store.final)
    assert completed["status_code"] == "quoted"
    with Session(store.engine) as session:
        event = session.execute(select(MesQuotationEvent).where(
            MesQuotationEvent.quotation_id == UUID(quote["id"]), MesQuotationEvent.action_key == "approve")).scalar_one()
        assert event.created_by == actor.user_id


def test_admin_role_name_without_self_review_permission_does_not_bypass_restriction(store):
    quote = price(store, submit(store))
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.user))
    actor = NS(**{**vars(store.user), "role_nos": ["admin"], "is_admin": True})
    with pytest.raises(AppException, match="本人审核"):
        run(service.approve(quote["id"], approval(quote), actor))
    assert run(service.detail(quote["id"], store.user))["status_code"] == "review"


@pytest.mark.parametrize("limited", ["approve", "approve_self", "list"])
def test_self_review_respects_all_three_permission_scopes(store, limited):
    quote = submit(store)
    quote = price(NS(**{**vars(store), "user": store.reviewer}), quote)
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.reviewer))
    actor = NS(**{**vars(store.reviewer), "permissions": [*store.reviewer.permissions, "mes:quotation:approve_self"],
        "permission_scopes": {**store.reviewer.permission_scopes, "mes:quotation:approve_self": "organization",
            f"mes:quotation:{limited}": "self"}})
    with pytest.raises(AppException) as error:
        run(service.approve(quote["id"], approval(quote), actor))
    assert error.value.status_code == 404
    loaded = run(service.detail(quote["id"], store.user))
    assert loaded["version_no"] == quote["version_no"] and loaded["status_code"] == "review"
    assert loaded["lines"][0]["lead_days"] == 3


def test_self_review_permission_still_requires_ordinary_approval_and_final_delivery(store):
    quote = price(store, submit(store))
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.user))
    actor = NS(**{**vars(store.user), "permissions": ["mes:quotation:list", "mes:quotation:approve_self"],
        "permission_scopes": {**store.user.permission_scopes, "mes:quotation:approve_self": "organization"}})
    with pytest.raises(AppException) as error:
        run(service.approve(quote["id"], approval(quote), actor))
    assert error.value.status_code == 403
    actor.permissions.append("mes:quotation:approve")
    with pytest.raises(AppException, match="最终交期"):
        run(service.command(quote["id"], "approve", QuotationCommand(version_no=quote["version_no"]), actor))
    assert run(service.detail(quote["id"], store.user))["status_code"] == "review"


def test_self_review_permission_is_declared_once_in_mes_catalog():
    from app.modules.mes.catalog import PERMISSIONS
    definitions = [item for item in PERMISSIONS if item.key == "mes:quotation:approve_self"]
    assert len(definitions) == 1 and definitions[0].module_code == "mes"


def test_engineering_and_adoption_payloads_cannot_assign_final_delivery():
    with pytest.raises(ValidationError):
        EngineeringBody(version_no=1, lines=[dict(id=uuid4(), lead_days=5)])
    with pytest.raises(ValidationError):
        QuotationAdoptBody(version_no=1, cnc_quote_id=uuid4(), final_unit_price=10, lead_days=5)
    for days in (None, 0, -1, 3651):
        with pytest.raises(ValidationError):
            QuotationApprovalBody(version_no=1, lines=[dict(id=uuid4(), lead_days=days)])


def test_final_delivery_requires_approval_permission_and_cannot_bypass_review(store):
    quote = price(store, submit(store))
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.user))
    limited = NS(**{**vars(store.reviewer), "permissions": ["mes:quotation:list", "mes:quotation:price"]})
    with pytest.raises(AppException, match="权限"):
        run(service.approve(quote["id"], approval(quote), limited))
    with pytest.raises(AppException, match="最终交期"):
        run(service.command(quote["id"], "approve", QuotationCommand(version_no=quote["version_no"]), store.reviewer))
    loaded = run(service.detail(quote["id"], store.reviewer))
    assert loaded["status_code"] == "review" and loaded["lines"][0]["lead_days"] == 3


@pytest.mark.parametrize("invalid", ["foreign", "duplicate", "stale"])
def test_invalid_delivery_approval_does_not_update_quote(store, invalid):
    quote = price(store, submit(store))
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.user))
    body = approval(quote)
    if invalid == "foreign":
        body.lines[0].id = uuid4()
    elif invalid == "duplicate":
        body.lines.append(body.lines[0])
    else:
        body.version_no -= 1
    with pytest.raises(AppException):
        run(service.approve(quote["id"], body, store.reviewer))
    loaded = run(service.detail(quote["id"], store.reviewer))
    assert loaded["status_code"] == "review" and loaded["version_no"] == quote["version_no"]
    assert loaded["lines"][0]["lead_days"] == 3


def test_business_cannot_mutate_engineering_fields(store):
    with pytest.raises(ValidationError):
        QuotationBody(**{**store.body.model_dump(), "lines": [{**store.body.lines[0].model_dump(), "unit_price": 1}]})
    user = NS(**{**vars(store.user), "permissions": ["mes:quotation:list", "mes:quotation:manage"]})
    quote = submit(store)
    with pytest.raises(AppException, match="权限"):
        run(service.engineering(quote["id"], EngineeringBody(version_no=quote["version_no"], lines=[dict(id=quote["lines"][0]["id"])]), user))


def test_engineering_owns_net_weight_and_business_save_preserves_existing_weight(store):
    from decimal import Decimal
    with pytest.raises(ValidationError, match="weight_kg"):
        QuotationBody(**{**store.body.model_dump(), "lines": [{**store.body.lines[0].model_dump(), "weight_kg": "0.125"}]})
    quote = create(store)
    assert quote["lines"][0]["weight_kg"] is None
    line_id = UUID(quote["lines"][0]["id"])
    with Session(store.engine) as session:
        session.get(MesQuotationLine, line_id).weight_kg = Decimal("0.125")
        session.commit()
    body = store.body.model_copy(update={"version_no": quote["version_no"], "lines": [store.body.lines[0].model_copy(update={"id": line_id})]})
    quote = run(service.save(quote["id"], body, store.user))
    assert Decimal(quote["lines"][0]["weight_kg"]) == Decimal("0.125")
    attach(store, quote)
    quote = run(service.command(quote["id"], "submit", QuotationCommand(version_no=quote["version_no"]), store.user))
    quote = price(store, quote)
    assert Decimal(quote["lines"][0]["weight_kg"]) == Decimal("0.5")


def test_stale_version_does_not_overwrite(store):
    quote = create(store)
    body = store.body.model_copy(update={"version_no": quote["version_no"]})
    run(service.save(quote["id"], body, store.user))
    with pytest.raises(AppException, match="其他人员修改"):
        run(service.save(quote["id"], body.model_copy(update={"title": "不应覆盖"}), store.user))
    assert run(service.detail(quote["id"], store.user))["title"] == store.body.title


def test_cross_organization_and_unknown_line_rejected(store):
    with pytest.raises(AppException, match="客户"):
        run(service.save(None, store.body.model_copy(update={"customer_id": store.outside_id}), store.user))
    quote = create(store)
    stranger = NS(**{**vars(store.user), "org_id": store.foreign_org})
    with pytest.raises(AppException, match="无权"):
        run(service.detail(quote["id"], stranger))
    body = store.body.model_copy(update={"version_no": quote["version_no"], "lines": [store.body.lines[0].model_copy(update={"id": uuid4()})]})
    with pytest.raises(AppException, match="不属于"):
        run(service.save(quote["id"], body, store.user))
    assert len(run(service.detail(quote["id"], store.user))["lines"]) == 1


def test_return_requires_reason_and_blocks_business_edit_until_return(store):
    quote = submit(store)
    with pytest.raises(AppException, match="状态"):
        run(service.save(quote["id"], store.body.model_copy(update={"version_no": quote["version_no"]}), store.user))
    with pytest.raises(AppException, match="原因"):
        run(service.command(quote["id"], "return", QuotationCommand(version_no=quote["version_no"]), store.user))
    quote = run(service.command(quote["id"], "return", QuotationCommand(version_no=quote["version_no"], note="补充图纸"), store.user))
    assert quote["status_code"] == "draft" and quote["return_reason"] == "补充图纸"


def test_business_does_not_receive_internal_engineering_note(store):
    quote = submit(store)
    with Session(store.engine) as session:
        line = session.get(MesQuotationLine, UUID(quote["lines"][0]["id"]))
        line.engineering_note = "内部成本依据"
        session.commit()
    user = NS(**{**vars(store.user), "permissions": ["mes:quotation:list"]})
    assert "engineering_note" not in run(service.detail(quote["id"], user))["lines"][0]


def test_self_scope_cannot_use_global_list_to_gain_action_access(store):
    quote = create(store)
    user = NS(**{**vars(store.reviewer), "permission_scopes": {**store.reviewer.permission_scopes, "mes:quotation:manage": "self"}})
    with pytest.raises(AppException, match="无权"):
        run(service.save(quote["id"], store.body.model_copy(update={"version_no": quote["version_no"]}), user))


def test_import_aliases_defaults_override_conflict_and_clear(store):
    from app.modules.dictionary_item.repository import normalize_dictionary_item_payload
    from app.modules.dictionary.repository import repository as dictionary_repo

    async def check():
        async with store.sessions() as session:
            dictionary = (await session.execute(select(SysDict))).scalar_one()
            assert dictionary_repo._parse_entity(dictionary).supports_import_aliases
            item = (await session.execute(select(SysDictItem).where(SysDictItem.item_code == "tooling"))).scalar_one()
            item.flex_form = {"other": "kept"}
            async def options():
                return next(o for o in await service.fee_options(session) if o["item_code"] == "tooling")
            assert "模具价格" in (await options())["import_aliases"]
            with pytest.raises(AppException, match="检测费"):
                await normalize_dictionary_item_payload(session, {"import_aliases": ["检测费"]}, store.user, item)
            for values, expected in [(["开模费用", "Tool Fee", "tool fee"], ["开模费用", "Tool Fee"]), ([], [])]:
                payload = await normalize_dictionary_item_payload(session, {"import_aliases": values}, store.user, item)
                item.flex_form = payload["flex_form"]
                await session.flush()
                assert item.flex_form["other"] == "kept"
                assert (await options())["import_aliases"] == expected
    run(check())


def test_manual_material_library(store, monkeypatch):
    from app.modules.mes.quotation_schemas import ManualMaterial
    async def reference(base, currency):
        assert (base, currency) == ("EUR", "CNY")
        return dict(rate="8", rate_date="2026-12-23")
    monkeypatch.setattr(module.exchange_rates, "get", reference)
    async def catalogue(*args, **kwargs):
        return []
    monkeypatch.setattr("app.modules.mes.process_matching.matching_catalog", catalogue)
    identifier = submit(store)["id"]
    assert run(service.manual_materials(identifier, store.user)) == []
    item = ManualMaterial(name="AL6061", density="2.7", price_per_kg="20.50")
    created = run(service.manual_materials(identifier, store.user, item))
    assert created["price_per_kg"] == Decimal("20.50")
    assert created["converted_price"] == Decimal("2.56")
    assert run(service.exchange_rate(identifier, "CNY", store.user))["rate"] == "8"
    raw = run(service.manual_materials(identifier, store.user, convert=False))
    assert raw[0]["price_per_kg"] == Decimal("20.50")
    assert raw[0].get("converted_price") is None
    assert run(service.manual_materials(identifier, store.reviewer)) == [created]
    for material in (ManualMaterial(name="CLS-M4-2"), ManualMaterial(name="CLS-M3-2", price_per_kg=3),
                     ManualMaterial(name="AL5052", density="2.68")):
        added = run(service.manual_materials(identifier, store.user, material))
        assert added["density"] == material.density
        assert added["price_per_kg"] == material.price_per_kg
    options = run(service.manual_materials(identifier, store.user))
    nut = next(m for m in options if m["name"] == "CLS-M4-2")
    assert nut["density"] is None and nut["price_per_kg"] is None and nut.get("converted_price") is None
    for invalid in (dict(name=""), dict(name="A", density=0), dict(name="B", price_per_kg=-1)):
        with pytest.raises(ValueError):
            ManualMaterial(**invalid)
    with pytest.raises(AppException):
        run(service.manual_materials(identifier, store.user, item.model_copy(update={"name": "al6061"})))
    with pytest.raises(AppException):
        run(service.manual_materials(identifier, store.final, item))


def test_process_costs_recalculate_by_quantity_and_preserve_tooling(store):
    item = store.body.lines[0]
    item.quantity = Decimal(100)
    item.quantity_tiers = [Decimal(250), Decimal(1000)]
    item.requested_item_codes = ["tooling"]
    quote = submit(store)
    line = quote["lines"][0]
    rows = [dict(quantity=q, costs=dict(casting=price, cnc3="10.10", surface="2.20"))
            for q, price in [(100, 200), (1000, 100), (250, 150)]]
    payload = dict(id=line["id"], quoted_material="铸铝", weight_kg="0.5", unit_price="1",
        manual_cost=dict(mode="process", rows=rows), fees=[dict(item_code="tooling", amount="10000")],
        quantity_tiers=[dict(id=t["id"], unit_price="1") for t in reversed(line["quantity_tiers"])])
    def save():
        return run(service.engineering(quote["id"], EngineeringBody(version_no=quote["version_no"],
            lines=[payload]), store.user, submit=True))
    rows[1]["quantity"] = 999
    with pytest.raises(AppException, match="数量档与询价不符"):
        save()
    rows[1]["quantity"] = 1000
    reviewed = save()
    assert reviewed["lines"][0]["status_code"] == "review"
    saved = run(service.detail(quote["id"], store.user))["lines"][0]
    assert Decimal(saved["engineering_unit_price"]) == Decimal("312.30")
    assert {Decimal(t["quantity"]): Decimal(t["engineering_unit_price"]) for t in saved["quantity_tiers"]} == {
        250: Decimal("202.30"), 1000: Decimal("122.30")}
    assert Decimal(saved["manual_cost"]["rows"][0]["costs"]["casting"]) == 200
    fee, = saved["requested_items"]
    assert Decimal(fee["engineering_amount"]) == 10000
    assert fee["amount"] is None and saved["tooling_in_unit_price"]
    approved = run(service.approve(quote["id"], approval(reviewed), store.reviewer))
    assert approved["adjustments"]["additional_items"] == []
    with pytest.raises(AppException, match="开模费已分摊"):
        submit_final_review(approved, store.user, additional_items=[
            dict(line_id=line["id"], item_code="tooling", amount=10000)])
    final = final_approval(submit_final_review(approved, store.user), store.final)
    assert final["adjustments"]["additional_items"] == []
    assert final["lines"][0]["requested_items"][0]["amount"] is None
    target = create(store)
    history = run(service.manual_history(target["id"], UUID(target["lines"][0]["id"]), store.user))
    assert history["manual_cost"] == saved["manual_cost"]
    assert "manual_cost" not in run(service.historical_prices(store.user, item.drawing_no))["items"][0]
    assert run(service.manual_history(target["id"], UUID(line["id"]), store.user)) is None
    item.surface_treatment = "不同的表面处理"
    different = create(store)
    assert run(service.manual_history(different["id"], UUID(different["lines"][0]["id"]), store.user)) is None
    sheet = load_workbook(BytesIO(workbook(final))).active
    assert "模具费" not in [c.value for c in sheet[12]]
    assert [c.value for c in sheet[13]][5:11] == [100, 312.30, 250, 202.30, 1000, 122.30]
    revised = run(service.revise(quote["id"], QuotationCommand(version_no=final["version_no"]), store.user))
    line = revised["lines"][0]
    assert line["tooling_in_unit_price"] and line["requested_items"][0]["amount"] is None
    assert Decimal(line["manual_cost"]["tooling_amount"]) == 10000


def test_process_cost_input_validation():
    from app.modules.mes.quotation_schemas import ProcessCost
    for costs in ({}, {"casting": -1}, {"cnc3": "0.001"}, {"tooling": 10}):
        with pytest.raises(ValueError):
            ProcessCost(mode="process", rows=[dict(quantity=1, costs=costs)])
    sample = ProcessCost(mode="process", tooling_amount="1.01", rows=[
        dict(quantity=2, costs={"casting": 100}), dict(quantity=3, costs={"casting": 80})])
    assert [r["unit_price"] for r in module.calculate_manual_cost(sample)["rows"]] == ["100.51", "80.34"]
    row = dict(quantity=1, costs={"material": 0})
    with pytest.raises(ValueError, match="数量档不能重复"):
        ProcessCost(mode="process", rows=[row, row])
    with pytest.raises(AppException, match="单件成本超出范围"):
        module.calculate_manual_cost(ProcessCost(mode="process", rows=[
            dict(quantity=1, costs=dict(surface=100000000, cnc3=1))]))


def test_manual_cost_reopen_and_tier_prices(store):
    store.body.lines[0].quantity_tiers = [Decimal(20), Decimal(50)]
    quote = submit(store)
    line = quote["lines"][0]
    tiers = [dict(id=t["id"], unit_price=None if i == 0 else "9.99")
             for i, t in enumerate(line["quantity_tiers"])]
    inputs = dict(shape="block", length_mm=100, width_mm=50, height_mm=10,
                  density="2.8", price_per_kg=20, minutes=6, hourly_rate=100)
    inputs["cny_price_per_kg"] = "143"
    payload = dict(id=line["id"], quoted_material="AL6082", manual_cost=inputs, quantity_tiers=tiers)
    run(service.engineering(quote["id"], EngineeringBody(
        version_no=quote["version_no"], manual_exchange_rate="7.15", lines=[payload]), store.user))
    reopened = run(service.detail(quote["id"], store.user))
    assert Decimal(reopened["manual_exchange_rate"]) == Decimal("7.15")
    assert Decimal(reopened["lines"][0]["manual_cost"]["cny_price_per_kg"]) == 143
    saved = reopened["lines"][0]
    assert saved["manual_cost"]["minutes"] == "6"
    assert saved["lead_days"] == 4
    assert [Decimal(t["unit_price"]) for t in saved["quantity_tiers"]] == [Decimal("12.80"), Decimal("9.99")]
    payload.update(manual_cost=None, unit_price="15.00")
    direct = run(service.engineering(quote["id"], EngineeringBody(
        version_no=reopened["version_no"], lines=[payload]), store.user))["lines"][0]
    assert not direct["manual_cost"] and Decimal(direct["unit_price"]) == 15
    assert Decimal(run(service.detail(quote["id"], store.user))["manual_exchange_rate"]) == Decimal("7.15")


def test_manual_cost_round_stock_and_validation():
    from app.modules.mes.quotation_schemas import ManualCost
    inputs = dict(shape="round", diameter_mm=20, length_mm=100, density=7.85,
                  price_per_kg=10, minutes="1.5", hourly_rate="20.20")
    assert module.calculate_manual_cost(ManualCost(**inputs)) == {
        "blank_kg": "0.246615", "material": "2.47", "processing": "0.51", "unit_price": "2.98",
    }
    for invalid in (dict(diameter_mm=0), dict(shape="block"), dict(minutes=-1),
                    dict(density=0), dict(width_mm=10), dict(price_per_kg="1.001")):
        with pytest.raises(ValidationError):
            ManualCost(**{**inputs, **invalid})


def test_missing_files_and_incomplete_prices_cannot_advance(store):
    quote = create(store)
    with pytest.raises(AppException, match="图纸"):
        run(service.command(quote["id"], "submit", QuotationCommand(version_no=quote["version_no"]), store.user))
    attach(store, quote)
    quote = run(service.command(quote["id"], "submit", QuotationCommand(version_no=quote["version_no"]), store.user))
    with pytest.raises(AppException, match="材料"):
        run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.user))


@pytest.mark.parametrize("field,label", [("description", "描述"), ("customer_material", "客户材料")])
def test_missing_basic_requirement_cannot_be_saved_or_submitted(store, field, label):
    line = store.body.lines[0].model_copy(update={field: ""})
    body = store.body.model_copy(update={"lines": [line]})
    for submitting in (False, True):
        with pytest.raises(AppException, match=label):
            run(service.save(None, body, store.user, submit=submitting))
    assert run(service.page(store.user))["total"] == 0


def test_submit_missing_file_does_not_create_saved_quote(store):
    with pytest.raises(AppException, match="P1.*图纸"):
        run(service.save(None, store.body, store.user, submit=True))
    assert run(service.page(store.user))["total"] == 0


def pending_uploads(store, monkeypatch, invalid=None):
    async def pending(session, identifier, **kwargs):
        if identifier == invalid:
            raise AppException("附件已失效，请重新上传", 422)
        return NS(original_file_name="P1.pdf", content_type="application/pdf"), b"%PDF-"
    async def bind(*args, **kwargs):
        return None
    monkeypatch.setattr(module.files, "read_pending_for_ingest", pending)
    monkeypatch.setattr(module.files, "bind", bind)


def test_new_quote_is_saved_and_submitted_as_one_action(store, monkeypatch):
    pending_uploads(store, monkeypatch)
    line = store.body.lines[0].model_copy(update={"files": [module_file(store.attachment_id)]})
    result = run(service.save(None, store.body.model_copy(update={"lines": [line]}), store.user, submit=True))
    assert result["status_code"] == "pending"
    assert run(service.recognition_progress(result["id"], store.user))["lines"][0]["recognition"]["status_code"] == "queued"
    assert result["lines"][0]["files"][0]["attachment_id"] == str(store.attachment_id)
    assert [row["action_key"] for row in result["events"]] == ["submit"]


def test_notification_error_rolls_back_submission(store, monkeypatch):
    async def fail(*args):
        raise RuntimeError("通知写入失败")

    monkeypatch.setattr(module, "publish_quote_alert", fail)
    quote = create(store)
    attach(store, quote)
    with pytest.raises(RuntimeError, match="通知写入失败"):
        run(service.command(quote["id"], "submit", QuotationCommand(version_no=quote["version_no"]), store.user))
    with Session(store.engine) as session:
        assert not session.execute(select(MesQuotationRecognition)).first()
        saved = session.get(MesQuotation, UUID(quote["id"]))
        assert saved.version_no == quote["version_no"]
        assert saved.status_code == quote["status_code"]


@pytest.mark.parametrize("scenario", ["local", "local_pdf", "cloud", "qwen", "supplement", "disabled", "missing_permission", "timeout", "revoked"])
def test_recognition_worker_isolated(store, monkeypatch, tmp_path, scenario):
    from unittest.mock import AsyncMock
    from pydantic import SecretStr
    from app.framework.db.tenant import use_tenant_schema
    from app.modules.mes import quotation_recognition as jobs
    config = NS(quotation_auto_recognition="local" if scenario.startswith("local") else "cloud", storage=tmp_path,
                analysis_timeout_seconds=30, paddleocr_poll_timeout=60, ai_total_timeout=30,
                quick_provider="paddle", ai_api_key=SecretStr("offline"), paddleocr_access_token=SecretStr("offline"))
    if scenario == "qwen":
        config.quick_provider, config.quick_paddle_fallback = "qwen", True
        config.qwen_model, config.qwen_base_url = "qwen4-max", "https://qwen.invalid/v1"
        config.qwen_api_key, config.paddleocr_access_token = SecretStr("offline"), SecretStr("")
    monkeypatch.setattr(module, "cnc_settings", lambda: config)
    monkeypatch.setattr(jobs, "settings", lambda: config)
    quote = submit(store)
    if scenario == "revoked":
        config.quotation_auto_recognition = "local"
    if scenario == "disabled":
        config.quotation_auto_recognition = "off"
    job_id = UUID(run(service.recognition_progress(quote["id"], store.user))["lines"][0]["recognition"]["id"])
    if scenario == "supplement":
        config.quick_provider, config.quick_paddle_fallback = "qwen", False
        config.qwen_model, config.qwen_base_url = "qwen4-max", "https://qwen.invalid/v1"
        config.qwen_api_key = SecretStr("offline")
        with Session(store.engine) as session:
            original = session.get(MesQuotationRecognition, job_id)
            original.status_code, original.quick_data = "completed", {"material":"AL6061"}
            session.commit()
        actor = cnc_reader(store)
        for key in (module.MANAGE, module.ANALYZE):
            actor.permissions.append(key)
            actor.permission_scopes[key] = "organization"
        request = QuotationRecognitionBody(version_no=quote["version_no"], line_ids=[quote["lines"][0]["id"]],
                                           cloud_allowed=True, paddle_recognition_id=job_id)
        job_id = UUID(run(service.recognition_progress(quote["id"], actor, request))["lines"][0]["recognition"]["id"])
    async def claim(session):
        job = await session.get(MesQuotationRecognition, job_id)
        return job if job.status_code == "queued" else None
    monkeypatch.setattr(jobs.repo, "claim_recognition", claim)
    monkeypatch.setattr(jobs, "get_session_context", store.sessions)
    monkeypatch.setattr(jobs.worker, "get_session_context", store.sessions)
    monkeypatch.setattr(jobs, "is_plugin_enabled_for_schema", AsyncMock(return_value=True))
    if scenario != "supplement":
        actor = NS(**vars(store.user))
    if scenario == "missing_permission":
        actor.permissions = ["mes:quotation:list"]
    monkeypatch.setattr(jobs.worker, "load_actor", AsyncMock(return_value=actor))
    content = b"pdf"
    if scenario == "local_pdf":
        canvas = pytest.importorskip("reportlab.pdfgen.canvas")
        buffer = BytesIO()
        pdf = canvas.Canvas(buffer, pagesize=(300,200))
        for i, text in enumerate(["Material: AL6061", "Net weight: 0.25 kg",
                                  "Overall dimensions: 50x60x12 mm", "Surface area: 5000 mm2"]):
            pdf.drawString(20, 170 - 30*i, text)
        pdf.save()
        content = buffer.getvalue()
    else:
        monkeypatch.setattr(jobs, "validate_content", lambda *a: None)
    monkeypatch.setattr(jobs.files, "read_content", AsyncMock(return_value=(NS(original_file_name="P1.pdf"), content)))
    parsed = {"geometry":{"units":"mm","area_mm2":5000}, "warnings":[],
              "documents":[{"pages":[{"text":"材料：AL6061\n净重：0.25 kg\n表面处理：氧化\n外形尺寸：50x60x12 mm"}]}]}
    if scenario != "local_pdf":
        monkeypatch.setattr(jobs.worker, "parse_inputs", AsyncMock(return_value=parsed,
            side_effect=TimeoutError() if scenario == "timeout" else None))
    def ocr(*args, **kwargs):
        assert scenario in {"cloud", "supplement"}
        return {"warnings":[]}
    def ai(payload, *args, **kwargs):
        assert scenario in {"cloud", "qwen", "supplement"} and kwargs["quick"] and "geometry" not in payload
        if scenario == "supplement":
            assert payload["ocr"]["status"] == "completed"
        assert kwargs["qwen"] == (scenario == "qwen")
        return {"status":"completed", "warnings":[], "facts":[{"key":"material","value":"铜"}]}
    monkeypatch.setattr(jobs.worker, "cloud_ocr", ocr)
    monkeypatch.setattr(jobs.worker, "extract_requirements", ai)
    with use_tenant_schema("t_test"):
        run(jobs.run_recognition())
    current = run(service.detail(quote["id"], store.user))
    assert current["version_no"] == quote["version_no"]
    task = current["lines"][0]["recognition"]
    if scenario in {"disabled", "missing_permission", "timeout"}:
        assert task["status_code"] in {"cancelled","failed"} and not task["quick_data"]
    else:
        assert task["status_code"] == "completed"
        assert task["quick_data"]["area_mm2"] == 5000
        if scenario == "supplement":
            assert task["quick_data"]["material"] == "AL6061"
            assert "_paddle_base" not in task["quick_data"]
            assert any("差异" in warning for warning in task["quick_data"]["warnings"])
        elif scenario in {"cloud", "qwen"}:
            assert task["quick_data"]["material"] == "铜"
        else:
            assert task["quick_data"]["material"] == "AL6061"
            assert task["quick_data"]["bounds"] == [50,60,12] and task["quick_data"]["weight_kg"] == 0.25
    assert price(store, quote)["lines"][0]["quoted_material"] == "AL6082"


def test_quotation_submit_publishes_browser_alert(store, monkeypatch):
    calls = []
    async def capture(_session, actor, alert):
        calls.append((actor.user_id, alert["scene"], str(alert["quote_id"]), alert["quote_no"], alert["revision"], alert["version_no"]))
    monkeypatch.setattr(module, "publish_quote_alert", capture)
    quote = create(store)
    assert calls == []
    attach(store, quote)
    quote = run(service.command(quote["id"], "submit", QuotationCommand(version_no=quote["version_no"]), store.user))
    assert calls == [(store.user.user_id, "engineering", quote["id"], quote["quote_no"], quote["revision"], quote["version_no"])]
    pending_uploads(store, monkeypatch)
    line = store.body.lines[0].model_copy(update={"files": [module_file(store.attachment_id)]})
    created = run(service.save(None, store.body.model_copy(update={"title": "再次提交", "lines": [line]}), store.user, submit=True))
    assert created["status_code"] == "pending" and len(calls) == 2
    assert calls[1][1] == "engineering"


def test_quotation_flow_publishes_stage_and_return_alerts(store, monkeypatch):
    calls = []
    async def capture(_session, _actor, alert):
        calls.append(alert["scene"])
    monkeypatch.setattr(module, "publish_quote_alert", capture)
    quote = price(store, submit(store))
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.user))
    quote = run(service.approve(quote["id"], approval(quote), store.reviewer))
    quote = submit_final_review(quote, store.user)
    quote = run(service.command(quote["id"], "final_reject", QuotationCommand(version_no=quote["version_no"], note="请复核交期"), store.final))
    quote = run(service.command(quote["id"], "reject", QuotationCommand(version_no=quote["version_no"], note="补核材料"), store.reviewer))
    quote = run(service.command(quote["id"], "return", QuotationCommand(version_no=quote["version_no"], note="补图纸"), store.user))
    assert calls == ["engineering", "review", "sales_adjustment", "final_review", "review_return", "engineering_return", "sales_return"]


def module_file(identifier):
    from app.modules.mes.quotation_schemas import QuotationFileBody
    return QuotationFileBody(attachment_id=identifier, kind="pdf")


@pytest.mark.parametrize("existing", [False, True])
def test_attachment_failure_rolls_back_entire_submission(store, monkeypatch, existing):
    original = create(store) if existing else None
    bad_id = uuid4()
    pending_uploads(store, monkeypatch, invalid=bad_id)
    first = store.body.lines[0].model_copy(update={"files": [module_file(store.attachment_id)],
        **({"id": UUID(original["lines"][0]["id"])} if original else {})})
    second = first.model_copy(update={"id": None, "drawing_no": "P2", "files": [module_file(bad_id)]})
    body = store.body.model_copy(update={"title": "不应保存的改动", "version_no": original["version_no"] if original else 1,
        "lines": [first, second]})
    with pytest.raises(AppException, match="附件已失效"):
        run(service.save(original["id"] if original else None, body, store.user, submit=True))
    assert run(service.page(store.user))["total"] == (1 if existing else 0)
    if original:
        loaded = run(service.detail(original["id"], store.user))
        assert loaded["title"] == original["title"]
        assert loaded["status_code"] == "draft" and loaded["version_no"] == original["version_no"]
        assert len(loaded["lines"]) == 1 and not loaded["lines"][0]["files"]
        assert [row["action_key"] for row in loaded["events"]] == ["save"]
    else:
        with Session(store.engine) as session:
            assert session.execute(select(MesQuotationLine)).scalars().all() == []
            assert session.execute(select(MesQuotationFile)).scalars().all() == []
            assert session.execute(select(MesQuotationEvent)).scalars().all() == []


def test_engineering_submission_validates_before_commit(store):
    original = submit(store)
    body = EngineeringBody(version_no=original["version_no"], lines=[dict(
        id=original["lines"][0]["id"], unit_price=99, weight_kg="0.25")])
    with pytest.raises(AppException, match="P1.*采用材料"):
        run(service.engineering(original["id"], body, store.user, submit=True))
    loaded = run(service.detail(original["id"], store.user))
    assert loaded["status_code"] == "pending" and loaded["version_no"] == original["version_no"]
    assert loaded["lines"][0]["unit_price"] is None
    body.lines[0].quoted_material = "AL6082"
    submitted = run(service.engineering(original["id"], body, store.user, submit=True))
    assert submitted["status_code"] == "review"
    from decimal import Decimal
    assert Decimal(submitted["lines"][0]["unit_price"]) == Decimal("99")
    assert submitted["events"][-1]["action_key"] == "finish"
    assert not any(row["action_key"] == "engineering" for row in submitted["events"])
    assert submitted["lines"][0]["status_code"] == "review"


def test_engineering_rejects_zero_weight_before_review(store):
    weight = "0"
    quote = submit(store)
    with Session(store.engine) as session:
        file = session.scalar(select(MesQuotationFile))
        file.kind, file.role_key = "model", "model"
        session.commit()
    body = EngineeringBody(version_no=quote["version_no"], lines=[dict(
        id=quote["lines"][0]["id"], quoted_material="AL6082", unit_price="12.80", weight_kg=weight)])
    with pytest.raises(AppException, match="单件净重"):
        run(service.engineering(quote["id"], body, store.user, submit=True))
    saved = run(service.engineering(quote["id"], body, store.user))
    with pytest.raises(AppException, match="单件净重"):
        run(service.command(saved["id"], "finish", QuotationCommand(version_no=saved["version_no"]), store.user))


def test_partial_engineering_submit_lets_review_start_while_remaining_lines_continue(store, monkeypatch):
    body = store.body.model_copy(update={"lines": [
        store.body.lines[0],
        store.body.lines[0].model_copy(update={"drawing_no": "P2", "description": "垫片", "requested_item_codes": ["tooling"]}),
    ]})
    quote = run(service.save(None, body, store.user))
    with Session(store.engine) as session:
        for line in quote["lines"]:
            session.add(MesQuotationFile(org_id=store.user.org_id, line_id=UUID(line["id"]),
                attachment_id=store.attachment_id, kind="pdf", created_by=store.user.user_id))
        session.commit()
    quote = run(service.command(quote["id"], "submit", QuotationCommand(version_no=quote["version_no"]), store.user))
    first, second = quote["lines"]
    quote = run(service.engineering(quote["id"], EngineeringBody(version_no=quote["version_no"], lines=[
        dict(id=first["id"], quoted_material="AL6082", weight_kg="0.5", unit_price="12.80"),
        dict(id=second["id"], quoted_material="AL6082", unit_price=None, weight_kg=None),
    ]), store.user, submit=True))
    assert quote["status_code"] == "pricing"
    assert quote["lines"][0]["status_code"] == "review" and quote["lines"][1]["status_code"] == "pending"
    assert [line["lead_days"] for line in quote["lines"]] == [3, None]
    assert quote["line_progress"]["review"] == 1 and quote["line_progress"]["pending"] == 1
    approved = run(service.approve(quote["id"], QuotationApprovalBody(version_no=quote["version_no"], lines=[
        dict(id=first["id"], lead_days=14)]), store.reviewer))
    assert approved["status_code"] == "sales_adjustment"
    assert approved["lines"][0]["status_code"] == "sales_adjustment"
    assert approved["line_progress"]["pending"] == 1
    approved = submit_final_review(approved, store.user)
    assert approved["status_code"] == "pricing"
    assert approved["lines"][0]["status_code"] == "final_review"
    continued = run(service.engineering(approved["id"], EngineeringBody(version_no=approved["version_no"], lines=[
        dict(id=first["id"], quoted_material="AL6082", weight_kg="0.5", unit_price="12.80"),
        dict(id=second["id"], quoted_material="AL6082", weight_kg="0.2", unit_price="8.50", fees=[dict(item_code="tooling", amount="100")]),
    ]), store.user, submit=True))
    assert continued["lines"][1]["status_code"] == "review"
    assert [line["lead_days"] for line in continued["lines"]] == [14, 3]
    assert continued["line_progress"]["review"] == 1 and continued["line_progress"]["final_review"] == 1
    assert continued["status_code"] != "quoted"
    calls = []

    async def capture(_session, _actor, alert):
        calls.append(alert)

    monkeypatch.setattr(module, "publish_quote_alert", capture)
    partial = final_approval(continued, store.final)
    assert partial["status_code"] != "quoted" and not calls
    adjusted = run(service.approve(partial["id"], QuotationApprovalBody(version_no=partial["version_no"], lines=[
        dict(id=second["id"], lead_days=10, first_review_rate="1.2")], price_adjustment_reason="按系数报价"), store.reviewer))
    assert Decimal(adjusted["lines"][1]["requested_items"][0]["amount"]) == 120
    completed = final_approval(submit_final_review(adjusted, store.user, additional_items=[
        dict(line_id=second["id"], item_code="tooling", amount="110", is_fixed_price=True)]), store.final)
    assert Decimal(completed["lines"][1]["requested_items"][0]["amount"]) == 110
    assert completed["status_code"] == "quoted"
    assert [item["scene"] for item in calls] == ["sales_adjustment", "final_review", "quoted"]
    assert calls[-1]["owner_user_id"] == store.user.user_id


@pytest.mark.parametrize("scope", ["new", "existing", "engineering", "approval"])
def test_atomic_submit_routes_accept_current_form_body(store, monkeypatch, scope):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.modules.mes.quotation_api import router
    calls = []
    async def save(identifier, body, user, **options):
        calls.append((identifier, body, user, options))
        return {"status_code": "review" if scope == "engineering" else "pending"}
    monkeypatch.setattr(service, "save", save)
    monkeypatch.setattr(service, "engineering", save)
    monkeypatch.setattr(service, "approve", save)
    app = FastAPI()
    app.include_router(router, prefix="/api/mes")
    for route in router.routes:
        for dependency in route.dependant.dependencies:
            app.dependency_overrides[dependency.call] = lambda: store.user
    identifier = uuid4()
    path = "/api/mes/quotations/submit" if scope == "new" else f"/api/mes/quotations/{identifier}/submit"
    body = store.body.model_dump(mode="json")
    if scope == "engineering":
        path = f"/api/mes/quotations/{identifier}/engineering/submit"
        body = EngineeringBody(version_no=3, lines=[dict(id=uuid4(), quoted_material="6082", unit_price=12)]).model_dump(mode="json")
    if scope == "approval":
        path = f"/api/mes/quotations/{identifier}/approve"
        body = QuotationApprovalBody(version_no=3, lines=[dict(id=uuid4(), lead_days=14)]).model_dump(mode="json")
    with TestClient(app) as client:
        result = client.post(path, json=body)
    assert result.status_code == 200 and result.json()["code"] == 0
    assert len(calls) == 1 and calls[0][3] == ({} if scope == "approval" else {"submit": True})
    assert calls[0][0] == (None if scope == "new" else identifier)
    assert calls[0][1].version_no == body["version_no"]


def test_export_without_adjustments_keeps_notes_and_writes_contact_as_text(store):
    quote = create(store)
    quote["lines"][0]["description"] = '=HYPERLINK("https://example.invalid")'
    quote["lines"][0]["engineering_note"] = "不能导出"
    sheet = load_workbook(BytesIO(workbook(quote, contact_name="=Sales", contact_phone="+86 123"))).active
    assert sheet["C13"].data_type == "s"
    assert sheet["A10"].value.startswith("INTERNAL PREVIEW")
    assert "不能导出" not in str(list(sheet.values))
    assert sheet["A11"].value.endswith("FROM:  =Sales / Dongguan ZhaoTai Precision Industry Co.,Ltd")
    assert sheet["A4"].value == sheet["A9"].value == "Phone:  +86 123"
    assert sheet["E33"].value == "=Sales" and sheet["E33"].data_type == "s"
    assert sheet["A14"].value == "Total Amount (EUROPEAN DOLLAR)"
    assert sheet["H14"].value.endswith('ROUND(SUMIF(A13:A13,">0",H13:H13),2))')
    assert sheet["A18"].value == "NOTES:"
    assert [sheet[f"A{row}"].value for row in range(19, 24)] == [
        "1.  Prices: DAP Terms and Euro Funds. The shipping cost is based on the estimated gross weight of the parts.",
        "2.  Lead Time: 4 weeks after received order, but Transit Period  NOT Included. \n   ",
        "3.  Packing: Pack in Cartons/Crates, wrap each part inside with stretch film and foam ",
        "4. Terms of Payment:  100% 60 days after goods shipment",
        "5. Quotation Validity:  30 Days.",
    ]
    assert sheet.column_dimensions["A"].width == 23.0703125
    assert sheet.column_dimensions["I"].width == 47.125


def test_export_quantity_tiers_and_legacy_freight(store):
    quote = create(store)
    quote["currency"] = "USD"
    line = quote["lines"][0]
    line.update(drawing_no="001-01", description="Shaft", customer_material="C40",
                quoted_material="45#", quantity="1.500", unit_price="2.33",
                quantity_tiers=[dict(quantity=str(qty), unit_price="2.00") for qty in range(10, 70, 10)])
    quote["adjustments"] = dict(additional_items=[
        dict(item_code="freight", item_name_snapshot="运费", amount="12.00"),
        dict(item_code="freight", item_name_snapshot="运费", line_id=line["id"], amount="8.00"),
        dict(item_code="packing", item_name_snapshot="Packing", amount="3.00"),
    ], discount=None)
    sheet = load_workbook(BytesIO(workbook(quote))).active
    assert [cell.value for cell in sheet[13]][:10] == [
        1, "001-01", "Shaft", "C40", "45#", 8, 1.5, 2.33, 10, 2,
    ]
    assert sheet["F12"].value == "Freight" and sheet["I12"].value == "Qty 2"
    assert sheet["S13"].value == 60 and "+SUM(F13:F13)" in sheet["U13"].value
    assert (sheet["B14"].value, sheet["U14"].value) == ("DAP Freight by DHL", 12)
    assert (sheet["B15"].value, sheet["U15"].value) == ("Packing", 3)
    assert sheet["A16"].value == "Total Amount (USD)"
    assert sheet["U16"].value.endswith('ROUND(SUMIF(A13:A13,">0",U13:U13)+SUM(U14:U15),2))')
    assert sheet.print_area == "'Quotation'!$A$1:$V$57"


def test_export_contact_prefill_and_downloads(store, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from zipfile import ZipFile
    from app.modules.mes import quotation_api as api

    data = create(store)
    quote = NS(owner_user_id=store.user.user_id, quote_no=data["quote_no"], revision=1)
    caller = store.user

    @asynccontextmanager
    async def session():
        yield None

    async def scoped_quote(session, identifier, user, permission):
        assert identifier == UUID(data["id"]) and permission == "mes:quotation:export"
        return quote

    async def contact(session, user):
        assert user is store.user
        return {"contact_name": "Sales Owner", "contact_phone": "+86 123"}

    async def export_data(*args):
        return data

    async def lines(*args):
        return []

    monkeypatch.setattr(api, "get_session_context", session)
    monkeypatch.setattr(api.repository, "get", scoped_quote)
    monkeypatch.setattr(api.repository, "lines", lines)
    monkeypatch.setattr(service, "data", export_data)
    monkeypatch.setattr(module, "current_contact", contact)
    app = FastAPI()
    app.include_router(api.router, prefix="/api/mes")
    for route in api.router.routes:
        for dependency in route.dependant.dependencies:
            app.dependency_overrides[dependency.call] = lambda: caller

    path = f'/api/mes/quotations/{data["id"]}/export'
    with TestClient(app) as client:
        assert client.get(f"{path}-contact").json()["data"] == {
            "contact_name": "Sales Owner", "contact_phone": "+86 123",
        }
        sheet = load_workbook(BytesIO(client.get(path).content)).active
        assert (sheet["E33"].value, sheet["A4"].value) == ("Sales Owner", "Phone:  +86 123")
        caller = store.reviewer
        assert client.get(f"{path}-contact").json()["data"] == {"contact_name": "", "contact_phone": ""}
        result = client.post(f"{path}?with_drawings=true", json={
            "contact_name": "Confirmed Sales", "contact_phone": "+86 456",
        })
        assert result.status_code == 200
        with ZipFile(BytesIO(result.content)) as archive:
            sheet = load_workbook(BytesIO(archive.read(f'{data["quote_no"]}_R1.xlsx'))).active
        assert (sheet["E33"].value, sheet["A4"].value) == ("Confirmed Sales", "Phone:  +86 456")


def test_negative_nonfinite_and_excess_precision_rejected(store):
    with pytest.raises(ValidationError):
        EngineeringBody(version_no=1, lines=[dict(id=uuid4(), unit_price="NaN")])
    with pytest.raises(ValidationError):
        EngineeringBody(version_no=1, lines=[dict(id=uuid4(), unit_price="1.001")])
    with pytest.raises(ValidationError):
        QuotationBody(**{**store.body.model_dump(), "lines": [{**store.body.lines[0].model_dump(), "quantity": -1}]})


def test_adopt_requires_explicit_human_confirmation(store):
    quote = price(store, submit(store))
    user = NS(**{**vars(store.user), "permissions": [*store.user.permissions, "mes:quote:list"]})
    with pytest.raises(AppException, match="复核"):
        run(service.adopt(quote["id"], quote["lines"][0]["id"], QuotationAdoptBody(
            version_no=quote["version_no"], cnc_quote_id=uuid4()), user))


def test_revision_preserves_approved_source_and_prevents_two_open_revisions(store):
    quote = price(store, submit(store))
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.user))
    quote = run(service.approve(quote["id"], approval(quote), store.reviewer))
    quote = final_approval(submit_final_review(quote, store.user), store.final)
    revised = run(service.revise(quote["id"], QuotationCommand(version_no=quote["version_no"]), store.user))
    assert revised["revision"] == 2 and revised["status_code"] == "draft"
    assert revised["lines"][0]["files"][0]["attachment_id"] == str(store.attachment_id)
    assert revised["lines"][0]["adopted_cnc_quote_id"] is None
    assert revised["lines"][0]["lead_days"] is None
    assert run(service.detail(quote["id"], store.user))["status_code"] == "quoted"
    with pytest.raises(AppException, match="未完成修订"):
        run(service.revise(quote["id"], QuotationCommand(version_no=quote["version_no"]), store.user))
    run(service.delete_draft(revised["id"], revised["version_no"], store.user))
    following = run(service.revise(quote["id"], QuotationCommand(version_no=quote["version_no"]), store.user))
    assert following["revision"] == 3


def test_delete_draft_checks_version_and_scope_and_preserves_audit(store):
    quote = create(store)
    identifier = UUID(quote["id"])
    outside = NS(**{**vars(store.user), "org_id": store.foreign_org})
    with pytest.raises(AppException) as error:
        run(service.delete_draft(identifier, quote["version_no"], outside))
    assert error.value.status_code == 404
    with pytest.raises(AppException, match="其他人员修改"):
        run(service.delete_draft(identifier, quote["version_no"] + 1, store.user))
    assert run(service.delete_draft(identifier, quote["version_no"], store.user)) == {"id": str(identifier)}
    assert run(service.page(store.user))["total"] == 0
    with pytest.raises(AppException) as error:
        run(service.detail(identifier, store.user))
    assert error.value.status_code == 404
    with Session(store.engine) as session:
        stored = session.get(module.MesQuotation, identifier)
        assert stored.deleted_at and stored.deleted_by == store.user.user_id
        assert stored.version_no == quote["version_no"] + 1
        assert session.get(MesQuotationLine, UUID(quote["lines"][0]["id"])) is not None
        event = session.execute(select(MesQuotationEvent).where(
            MesQuotationEvent.quotation_id == identifier, MesQuotationEvent.action_key == "delete")).scalar_one()
        assert event.created_by == store.user.user_id and event.version_no_snapshot == stored.version_no


def test_cannot_delete_a_submitted_quotation(store):
    quote = submit(store)
    with pytest.raises(AppException, match="仅业务录入"):
        run(service.delete_draft(quote["id"], quote["version_no"], store.user))
    assert run(service.detail(quote["id"], store.user))["status_code"] == "pending"


def test_removed_line_and_reordered_lines_can_be_saved_repeatedly(store):
    quote = create(store)
    second = store.body.lines[0].model_copy(update={"drawing_no": "P2"})
    body = store.body.model_copy(update={"version_no": quote["version_no"], "lines": [second]})
    quote = run(service.save(quote["id"], body, store.user))
    body = store.body.model_copy(update={"version_no": quote["version_no"], "lines": [store.body.lines[0]]})
    quote = run(service.save(quote["id"], body, store.user))
    assert quote["lines"][0]["drawing_no"] == "P1"


def test_adopt_binds_real_snapshot_and_uses_confirmed_currency_conversion(store, monkeypatch):
    quote = price(store, submit(store))
    part_id, cnc_quote_id = uuid4(), uuid4()
    with store.engine.begin() as connection:
        connection.exec_driver_sql("INSERT INTO mes_cnc_part (id) VALUES (?)", (part_id.hex,))
        connection.exec_driver_sql("INSERT INTO mes_cnc_quote (id) VALUES (?)", (cnc_quote_id.hex,))
    with Session(store.engine) as session:
        line = session.get(MesQuotationLine, UUID(quote["lines"][0]["id"]))
        bindings = session.execute(select(MesQuotationFile).where(MesQuotationFile.line_id == line.id)).scalars().all()
        session.add(MesQuotationCnc(org_id=store.user.org_id, line_id=line.id, part_id=part_id,
            source_hash=module.source_hash(line, bindings), created_by=store.user.user_id))
        session.commit()
    async def part(*args, **kwargs):
        return NS(id=part_id, org_id=store.user.org_id, version_no=1, material="核价采用材料", quantity=10, treatment="")
    async def snapshots(*args, **kwargs):
        return [NS(id=cnc_quote_id, approved_by=None, version_no=1, unit_price="80.00", result_snapshot={"currency": "CNY"}, inputs_snapshot={})]
    async def active(*args, **kwargs): return None
    async def no_jobs(*args, **kwargs): return None
    monkeypatch.setattr(module.cnc_repo, "part", part)
    monkeypatch.setattr(module.cnc_repo, "quotes", snapshots)
    monkeypatch.setattr(module.cnc_repo, "active", active)
    monkeypatch.setattr(module.cnc_repo, "jobs", no_jobs)
    user = NS(**{**vars(store.user), "permissions": [*store.user.permissions, "mes:quote:list"]})
    body = QuotationAdoptBody(version_no=quote["version_no"], cnc_quote_id=cnc_quote_id,
        exchange_rate="8", is_confirmed=True)
    adopted = run(service.adopt(quote["id"], UUID(quote["lines"][0]["id"]), body, user))
    assert adopted["currency"] == "EUR"
    assert adopted["lines"][0]["unit_price"] == "10.00"
    assert adopted["lines"][0]["adopted_cnc_quote_id"] == str(cnc_quote_id)
    assert adopted["lines"][0]["lead_days"] == 3
    assert adopted["status_code"] == "pricing"
    assert run(module.cnc_repo.quotes(None, part_id))[0].approved_by is None
    with Session(store.engine) as session:
        line = session.get(MesQuotationLine, UUID(quote["lines"][0]["id"]))
        line.quantity = 11
        session.commit()
    with pytest.raises(AppException, match="来源已变化"):
        run(service.adopt(quote["id"], UUID(quote["lines"][0]["id"]), body.model_copy(update={"version_no": adopted["version_no"]}), user))


def test_cnc_configuration_failure_is_actionable_without_uploading_or_calling_model(store, monkeypatch):
    quote = submit(store)
    keys = ("mes:quote:list", "mes:quote:manage", "mes:quote:analyze")
    user = NS(**{**vars(store.user), "permissions": [*store.user.permissions, *keys],
        "permission_scopes": {**store.user.permission_scopes, **{key: "organization" for key in keys}}})
    def invalid(*args, **kwargs): raise ValueError("请先配置模型服务")
    monkeypatch.setattr(module, "analysis_plan", invalid)
    monkeypatch.setattr(module, "cnc_settings", lambda: None)
    with pytest.raises(AppException, match="配置模型") as error:
        run(service.prepare_cnc(quote["id"], UUID(quote["lines"][0]["id"]), QuotationCncBody(
            version_no=quote["version_no"], cloud_allowed=True), user))
    assert error.value.status_code == 422
    with Session(store.engine) as session:
        assert session.execute(select(MesQuotationCnc)).scalars().all() == []


def test_upload_rejects_mismatched_file_content_before_file_service(store):
    class Upload:
        filename = "不是PDF.pdf"
        async def read(self, size): return b"not a PDF"
    with pytest.raises(AppException, match="内容与扩展名"):
        run(service.upload(Upload(), store.user))


def test_file_content_reader_denies_before_storage_access(monkeypatch):
    from app.modules.file import service as file_module
    async def missing(*args, **kwargs): return None
    monkeypatch.setattr(file_module.repository, "file_for_read", missing)
    with pytest.raises(AppException, match="无权访问"):
        run(file_module.service.read_content(None, uuid4(), user=NS(user_id=uuid4())))


def test_customer_or_currency_change_requires_price_reconfirmation(store):
    quote = price(store, submit(store))
    quote = run(service.command(quote["id"], "return", QuotationCommand(version_no=quote["version_no"], note="调整币种"), store.user))
    line = store.body.lines[0].model_copy(update={"id": UUID(quote["lines"][0]["id"]),
        "files": []})
    body = store.body.model_copy(update={"version_no": quote["version_no"], "currency": "USD", "lines": [line]})
    saved = run(service.save(quote["id"], body, store.user))
    assert saved["currency"] == "USD" and saved["lines"][0]["unit_price"] is None


# 批量采用使用实际询价持久化和权限范围，仅替换外部 CNC 核价读取。
def batch_case(store, monkeypatch):
    store.body = store.body.model_copy(update={"lines": [store.body.lines[0].model_copy(
        update={"drawing_no": f"P{index + 1}"}) for index in range(3)]})
    quote = create(store)
    parts, snapshots, lines_by_part = {}, {}, {}
    with store.engine.begin() as connection:
        identifiers = [(uuid4(), uuid4()) for _ in quote["lines"]]
        for part_id, snapshot_id in identifiers:
            connection.exec_driver_sql("INSERT INTO mes_cnc_part (id) VALUES (?)", (part_id.hex,))
            connection.exec_driver_sql("INSERT INTO mes_cnc_quote (id) VALUES (?)", (snapshot_id.hex,))
    with Session(store.engine) as session:
        for value, (part_id, snapshot_id) in zip(quote["lines"], identifiers):
            line = session.get(MesQuotationLine, UUID(value["id"]))
            session.add(MesQuotationFile(org_id=store.user.org_id, line_id=line.id,
                attachment_id=store.attachment_id, kind="pdf", created_by=store.user.user_id))
            session.flush()
            bindings = session.execute(select(MesQuotationFile).where(MesQuotationFile.line_id == line.id)).scalars().all()
            session.add(MesQuotationCnc(org_id=store.user.org_id, line_id=line.id, part_id=part_id,
                source_hash=module.source_hash(line, bindings), created_by=store.user.user_id))
            parts[part_id] = NS(id=part_id, org_id=store.user.org_id, quantity=10,
                treatment="", material="核价材料", version_no=1)
            snapshots[part_id] = NS(id=snapshot_id, approved_by=None, version_no=1,
                unit_price="80.00", result_snapshot={"currency": "CNY"}, inputs_snapshot={})
            lines_by_part[part_id] = line.id
        session.commit()
    async def part(session, identifier, user, permission, **kwargs):
        assert permission == "mes:quote:list"
        return parts[identifier]
    async def history(session, identifier): return [snapshots[identifier]]
    async def empty(*args): return None
    async def finished(*args): return NS(status_code="completed", stage="解析完成")
    monkeypatch.setattr(module.cnc_repo, "part", part)
    monkeypatch.setattr(module.cnc_repo, "quotes", history)
    monkeypatch.setattr(module.cnc_repo, "jobs", finished)
    monkeypatch.setattr(module.cnc_repo, "active", empty)
    user = cnc_reader(store)
    quote = run(service.command(quote["id"], "submit", QuotationCommand(version_no=quote["version_no"]), user))
    return NS(quote=quote, user=user, parts=parts, snapshots=snapshots, line_ids=lines_by_part)


def batch_body(case):
    return QuotationBatchAdopt(version_no=case.quote["version_no"], is_confirmed=True, exchange_rate="8", lines=[
        dict(line_id=line_id, cnc_quote_id=case.snapshots[part_id].id)
        for part_id, line_id in case.line_ids.items()])


def test_batch_preview_reports_blocked_rows_and_does_not_write(store, monkeypatch):
    case = batch_case(store, monkeypatch)
    list(case.parts.values())[1].version_no = 2
    result = run(service.adoption_preview(case.quote["id"], QuotationAdoptionPreview(
        version_no=case.quote["version_no"], line_ids=list(case.line_ids.values())), case.user))
    assert [row["can_adopt"] for row in result["items"]] == [True, False, True]
    assert "依据已更新" in result["items"][1]["message"]
    assert "cnc_quote_id" not in result["items"][1]
    loaded = run(service.detail(case.quote["id"], case.user))
    assert loaded["version_no"] == case.quote["version_no"]
    assert all(row["unit_price"] is None and row["adopted_cnc_quote_id"] is None for row in loaded["lines"])
    assert loaded["events"] == case.quote["events"]


def test_batch_adoption_commits_valid_rows_once_and_reports_individual_failures(store, monkeypatch):
    case = batch_case(store, monkeypatch)
    list(case.parts.values())[1].version_no = 2
    list(case.snapshots.values())[2].result_snapshot["weight_estimate"] = {
        "method_key": "cad_volume", "net_weight_kg": "0.162000"
    }
    result = run(service.adopt_batch(case.quote["id"], batch_body(case), case.user))
    assert [row["is_success"] for row in result["items"]] == [True, False, True]
    assert result["items"][1]["code"] == 409
    quote = result["quotation"]
    assert quote["version_no"] == case.quote["version_no"] + 1
    assert quote["currency"] == "EUR" and quote["status_code"] == "pricing"
    assert [row["unit_price"] for row in quote["lines"]] == ["10.00", None, "10.00"]
    assert [row["weight_kg"] for row in quote["lines"]] == [None, None, "0.162000"]
    assert [row["lead_days"] for row in quote["lines"]] == [3, None, 3]
    assert quote["events"][-1]["note"].startswith("批量采用 2 项核价")
    assert len(quote["events"]) == len(case.quote["events"]) + 1
    loaded = run(service.detail(case.quote["id"], case.user))
    fields = ("id", "unit_price", "quoted_material", "adopted_cnc_quote_id", "lead_days", "updated_by")
    assert [{key: row[key] for key in fields} for row in loaded["lines"]] == [
        {key: row[key] for key in fields} for row in quote["lines"]]


def test_batch_rechecks_snapshot_after_preview_and_does_not_increment_version_if_all_fail(store, monkeypatch):
    case = batch_case(store, monkeypatch)
    body = batch_body(case)
    for snapshot in case.snapshots.values():
        snapshot.id = uuid4()
    result = run(service.adopt_batch(case.quote["id"], body, case.user))
    assert all(not item["is_success"] and "快照已变化" in item["message"] for item in result["items"])
    assert result["quotation"]["version_no"] == case.quote["version_no"]
    assert result["quotation"]["events"] == case.quote["events"]


def test_batch_unexpected_failure_rolls_back_all_writes(store, monkeypatch):
    case = batch_case(store, monkeypatch)
    async def unavailable(*args): raise RuntimeError("文件服务不可用")
    with monkeypatch.context() as temporary:
        temporary.setattr(module.files, "download_url", unavailable)
        with pytest.raises(RuntimeError, match="文件服务不可用"):
            run(service.adopt_batch(case.quote["id"], batch_body(case), case.user))
    loaded = run(service.detail(case.quote["id"], case.user))
    assert loaded["version_no"] == case.quote["version_no"]
    assert loaded["events"] == case.quote["events"]
    assert all(row["adopted_cnc_quote_id"] is None for row in loaded["lines"])


@pytest.mark.parametrize("permission", ["mes:quotation:list", "mes:quotation:price", "mes:quote:list"])
def test_batch_permissions_and_read_preview_require_same_authorization(store, monkeypatch, permission):
    case = batch_case(store, monkeypatch)
    case.user.permissions.remove(permission)
    for operation, body in ((service.adopt_batch, batch_body(case)), (service.adoption_preview,
            QuotationAdoptionPreview(version_no=case.quote["version_no"], line_ids=list(case.line_ids.values())))):
        with pytest.raises(AppException) as error:
            run(operation(case.quote["id"], body, case.user))
        assert error.value.status_code == 403


@pytest.mark.parametrize("action", ["preview", "adopt"])
def test_batch_respects_quotation_scope_and_stale_versions(store, monkeypatch, action):
    case = batch_case(store, monkeypatch)
    body = batch_body(case) if action == "adopt" else QuotationAdoptionPreview(
        version_no=case.quote["version_no"], line_ids=list(case.line_ids.values()))
    operation = service.adopt_batch if action == "adopt" else service.adoption_preview
    with pytest.raises(AppException) as error:
        run(operation(case.quote["id"], body.model_copy(update={"version_no": 999}), case.user))
    assert error.value.status_code == 409
    case.user.user_id = store.reviewer.user_id
    case.user.permission_scopes["mes:quotation:price"] = "self"
    with pytest.raises(AppException) as error:
        run(operation(case.quote["id"], body, case.user))
    assert error.value.status_code == 404


def test_batch_confirmation_and_duplicate_or_invalid_items_are_rejected(store, monkeypatch):
    case = batch_case(store, monkeypatch)
    body = batch_body(case)
    with pytest.raises(AppException, match="确认"):
        run(service.adopt_batch(case.quote["id"], body.model_copy(update={"is_confirmed": False}), case.user))
    with pytest.raises(ValidationError, match="不重复"):
        QuotationBatchAdopt(version_no=1, lines=[body.lines[0], body.lines[0]])
    with pytest.raises(ValidationError):
        QuotationBatchAdopt(version_no=1, lines=[dict(line_id=uuid4(), cnc_quote_id=uuid4(), final_unit_price="NaN")])
    with pytest.raises(ValidationError):
        QuotationAdoptionPreview(version_no=1, line_ids=[uuid4()] * 501)


@pytest.mark.parametrize("action", ["adoption-preview", "adopt-batch"])
def test_batch_http_routes(store, monkeypatch, action):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.modules.mes.quotation_api import router
    calls = []
    async def execute(identifier, body, user):
        calls.append((identifier, body, user))
        return {"items": []}
    monkeypatch.setattr(service, "adoption_preview", execute)
    monkeypatch.setattr(service, "adopt_batch", execute)
    app = FastAPI()
    app.include_router(router, prefix="/api/mes")
    for route in router.routes:
        for dependency in route.dependant.dependencies:
            app.dependency_overrides[dependency.call] = lambda: store.user
    identifier = uuid4()
    body = dict(version_no=2, line_ids=[str(uuid4())]) if action == "adoption-preview" else dict(
        version_no=2, is_confirmed=True, lines=[dict(line_id=str(uuid4()), cnc_quote_id=str(uuid4()))])
    with TestClient(app) as client:
        response = client.post(f"/api/mes/quotations/{identifier}/{action}", json=body)
    assert response.status_code == 200 and response.json()["data"] == {"items": []}
    assert len(calls) == 1 and calls[0][0] == identifier


def test_engineer_adopts_unreviewed_ai_results_then_boss_approves_final_quotation(store, monkeypatch):
    case = batch_case(store, monkeypatch)
    assert "mes:quote:approve" not in case.user.permissions
    for snapshot in case.snapshots.values():
        snapshot.result_snapshot["weight_estimate"] = {"method_key": "cad_volume", "net_weight_kg": "0.162000"}
    assert all(snapshot.approved_by is None for snapshot in case.snapshots.values())
    preview = run(service.adoption_preview(case.quote["id"], QuotationAdoptionPreview(
        version_no=case.quote["version_no"], line_ids=list(case.line_ids.values())), case.user))
    assert all(row["can_adopt"] for row in preview["items"])
    adopted = run(service.adopt_batch(case.quote["id"], batch_body(case), case.user))["quotation"]
    assert adopted["status_code"] == "pricing"
    assert all(snapshot.approved_by is None for snapshot in case.snapshots.values())
    submitted = run(service.command(adopted["id"], "finish", QuotationCommand(
        version_no=adopted["version_no"]), case.user))
    assert submitted["status_code"] == "review"
    with pytest.raises(AppException) as error:
        run(service.approve(submitted["id"], approval(submitted), case.user))
    assert error.value.status_code == 403
    approved = run(service.approve(submitted["id"], approval(submitted), store.reviewer))
    assert approved["status_code"] == "sales_adjustment"
    assert all(row["lead_days"] == 14 for row in approved["lines"])
    assert all(snapshot.approved_by is None for snapshot in case.snapshots.values())
    assert [row["action_key"] for row in approved["events"]][-3:] == ["adopt", "finish", "approve"]
    assert final_approval(submit_final_review(approved, store.user), store.final)["status_code"] == "quoted"


@pytest.mark.parametrize("status", ["queued", "running", "failed"])
def test_adoption_still_rejects_unfinished_or_failed_analysis(store, monkeypatch, status):
    case = batch_case(store, monkeypatch)
    blocked_part = list(case.parts)[1]
    async def latest_job(session, identifier):
        return NS(status_code=status, stage=f"任务 {status}") if identifier == blocked_part else None
    monkeypatch.setattr(module.cnc_repo, "jobs", latest_job)
    preview = run(service.adoption_preview(case.quote["id"], QuotationAdoptionPreview(
        version_no=case.quote["version_no"], line_ids=list(case.line_ids.values())), case.user))
    assert [row["can_adopt"] for row in preview["items"]] == [True, False, True]
    assert "尚未成功完成" in preview["items"][1]["message"]
    result = run(service.adopt_batch(case.quote["id"], batch_body(case), case.user))
    assert [row["is_success"] for row in result["items"]] == [True, False, True]


@pytest.mark.parametrize("currency,rate,expected", [("CNY", None, "80.00"), ("EUR", "8", "10.00"), ("USD", "7", "11.43")])
def test_blank_prices_are_filled_from_ai_snapshot_in_quotation_currency(store, monkeypatch, currency, rate, expected):
    case = batch_case(store, monkeypatch)
    with Session(store.engine) as session:
        quote = session.get(MesQuotation, UUID(case.quote["id"]))
        quote.currency = currency
        session.commit()
    body = QuotationBatchAdopt(version_no=case.quote["version_no"], is_confirmed=True,
        exchange_rate=rate, lines=[dict(line_id=line_id, cnc_quote_id=case.snapshots[part_id].id)
            for part_id, line_id in case.line_ids.items()])
    preview = run(service.adoption_preview(case.quote["id"], QuotationAdoptionPreview(
        version_no=case.quote["version_no"], line_ids=list(case.line_ids.values()), exchange_rate=rate), case.user))
    assert all(item["suggested_unit_price"] == expected and item["cnc_currency"] == "CNY" for item in preview["items"])
    result = run(service.adopt_batch(case.quote["id"], body, case.user))
    assert all(item["is_success"] for item in result["items"])
    assert all(item["unit_price"] == expected for item in result["quotation"]["lines"])
    assert result["quotation"]["status_code"] == "pricing"
    assert all(item["lead_days"] == 3 for item in result["quotation"]["lines"])
    assert "AI 核价自动回填 3 项" in result["quotation"]["events"][-1]["note"]
    if rate:
        assert f"1 {currency} = {rate} CNY" in result["quotation"]["events"][-1]["note"]


def test_single_adoption_can_omit_price_and_rounds_half_up(store, monkeypatch):
    case = batch_case(store, monkeypatch)
    part_id, line_id = next(iter(case.line_ids.items()))
    case.snapshots[part_id].unit_price = "1.00"
    result = run(service.adopt(case.quote["id"], line_id, QuotationAdoptBody(
        version_no=case.quote["version_no"], cnc_quote_id=case.snapshots[part_id].id,
        exchange_rate="8", is_confirmed=True), case.user))
    assert result["lines"][0]["unit_price"] == "0.13"
    assert result["lines"][0]["adopted_cnc_quote_id"] == str(case.snapshots[part_id].id)


def test_missing_exchange_rate_does_not_copy_cny_cost_into_eur_price(store, monkeypatch):
    case = batch_case(store, monkeypatch)
    preview = run(service.adoption_preview(case.quote["id"], QuotationAdoptionPreview(
        version_no=case.quote["version_no"], line_ids=list(case.line_ids.values())), case.user))
    assert all(item["can_adopt"] and item["suggested_unit_price"] is None for item in preview["items"])
    assert all("汇率" in item["price_message"] for item in preview["items"])
    body = QuotationBatchAdopt(version_no=case.quote["version_no"], is_confirmed=True,
        lines=[dict(line_id=line_id, cnc_quote_id=case.snapshots[part_id].id)
            for part_id, line_id in case.line_ids.items()])
    result = run(service.adopt_batch(case.quote["id"], body, case.user))
    assert all(not item["is_success"] and "汇率" in item["message"] for item in result["items"])
    assert result["quotation"]["version_no"] == case.quote["version_no"]
    assert all(line["unit_price"] is None for line in result["quotation"]["lines"])


@pytest.mark.parametrize("value", ["0.00", "19.99"])
def test_engineer_can_manually_adjust_price_after_adopting_ai_quote(store, monkeypatch, value):
    case = batch_case(store, monkeypatch)
    adopted = run(service.adopt_batch(case.quote["id"], batch_body(case), case.user))["quotation"]
    body = EngineeringBody(version_no=adopted["version_no"], lines=[dict(id=line["id"],
        quoted_material=line["quoted_material"], unit_price=value if index == 0 else line["unit_price"])
        for index, line in enumerate(adopted["lines"])])
    result = run(service.engineering(case.quote["id"], body, case.user))
    assert result["lines"][0]["unit_price"] == value
    assert result["lines"][1]["unit_price"] == "10.00"
    assert result["status_code"] == "pricing"


def test_adoption_without_rate_does_not_claim_success_by_retaining_old_price(store, monkeypatch):
    case = batch_case(store, monkeypatch)
    with Session(store.engine) as session:
        session.get(MesQuotationLine, next(iter(case.line_ids.values()))).unit_price = 0
        session.commit()
    body = QuotationBatchAdopt(version_no=case.quote["version_no"], is_confirmed=True,
        lines=[dict(line_id=line_id, cnc_quote_id=case.snapshots[part_id].id)
            for part_id, line_id in case.line_ids.items()])
    result = run(service.adopt_batch(case.quote["id"], body, case.user))
    assert [item["is_success"] for item in result["items"]] == [False, False, False]
    assert result["quotation"]["lines"][0]["unit_price"] == "0.00"


@pytest.mark.parametrize("rate", [0, -1, "NaN", "Infinity", "1000001"])
def test_invalid_exchange_rates_rejected(rate):
    with pytest.raises(ValidationError):
        QuotationAdoptBody(version_no=1, cnc_quote_id=uuid4(), exchange_rate=rate, is_confirmed=True)


@pytest.mark.parametrize("single", [False, True])
def test_explicit_ai_price_replaces_existing_price_even_after_engineering_save(store, monkeypatch, single):
    case = batch_case(store, monkeypatch)
    with Session(store.engine) as session:
        for identifier in case.line_ids.values():
            line = session.get(MesQuotationLine, identifier)
            line.unit_price = 12
            line.weight_kg = Decimal("0.5")
            link = session.execute(select(MesQuotationCnc).where(MesQuotationCnc.line_id == identifier)).scalar_one()
            bindings = session.execute(select(MesQuotationFile).where(MesQuotationFile.line_id == identifier)).scalars().all()
            link.source_hash = module.source_hash(line, bindings, legacy=True)
        session.commit()
    snapshots = list(case.snapshots.values())
    snapshots[0].result_snapshot["weight_estimate"] = {"method_key": "cad_volume", "net_weight_kg": "0.162000", "stock_weight_kg": "0.534600"}
    snapshots[1].result_snapshot["weight_estimate"] = {"method_key": "model_bounds", "net_weight_kg": None, "estimated_weight_kg": "0.27"}
    preview = run(service.adoption_preview(case.quote["id"], QuotationAdoptionPreview(
        version_no=case.quote["version_no"], line_ids=list(case.line_ids.values())), case.user))
    assert [item["net_weight_kg"] for item in preview["items"]] == ["0.162000", None, None]
    if single:
        part_id, line_id = next(iter(case.line_ids.items()))
        quote = run(service.adopt(case.quote["id"], line_id, QuotationAdoptBody(
            version_no=case.quote["version_no"], cnc_quote_id=case.snapshots[part_id].id,
            is_confirmed=True, exchange_rate="8"), case.user))
        assert quote["lines"][0]["unit_price"] == "10.00"
        assert quote["lines"][1]["unit_price"] == "12.00"
    else:
        body = QuotationBatchAdopt(version_no=case.quote["version_no"], is_confirmed=True, exchange_rate="8",
            lines=[dict(line_id=line_id, cnc_quote_id=case.snapshots[part_id].id)
                for part_id, line_id in case.line_ids.items()])
        result = run(service.adopt_batch(case.quote["id"], body, case.user))
        assert all(item["is_success"] for item in result["items"])
        quote = result["quotation"]
        assert [item["unit_price"] for item in quote["lines"]] == ["10.00"] * 3
    assert quote["status_code"] == "pricing"
    assert [Decimal(row["weight_kg"]) for row in quote["lines"]] == [Decimal("0.162"), Decimal("0.5"), Decimal("0.5")]
    assert all(not row["cnc_records"][0]["is_stale"] for row in quote["lines"])
    assert all(snapshot.approved_by is None for snapshot in case.snapshots.values())
    assert "1 EUR = 8 CNY" in quote["events"][-1]["note"]


def test_explicit_ai_price_without_rate_does_not_silently_keep_existing_price(store, monkeypatch):
    case = batch_case(store, monkeypatch)
    with Session(store.engine) as session:
        for identifier in case.line_ids.values(): session.get(MesQuotationLine, identifier).unit_price = 12
        session.commit()
    body = QuotationBatchAdopt(version_no=case.quote["version_no"], is_confirmed=True,
        lines=[dict(line_id=line_id, cnc_quote_id=case.snapshots[part_id].id)
            for part_id, line_id in case.line_ids.items()])
    result = run(service.adopt_batch(case.quote["id"], body, case.user))
    assert all(not item["is_success"] and "汇率" in item["message"] for item in result["items"])
    assert [item["unit_price"] for item in result["quotation"]["lines"]] == ["12.00"] * 3
    assert result["quotation"]["version_no"] == case.quote["version_no"]
    assert all(line["adopted_cnc_quote_id"] is None for line in result["quotation"]["lines"])


def test_adoption_cannot_accept_manual_price_override_or_a_preserve_flag():
    with pytest.raises(ValidationError):
        QuotationAdoptBody(version_no=1, cnc_quote_id=uuid4(), final_unit_price=12)
    with pytest.raises(ValidationError):
        QuotationBatchAdopt(version_no=1, lines=[dict(line_id=uuid4(), cnc_quote_id=uuid4(),
            is_use_ai_price=True, final_unit_price=12)])


def test_exchange_rate_scopes_quotation_before_requesting_public_data(store, monkeypatch):
    quote = create(store)
    user = cnc_reader(store)
    calls = []
    async def fetch(base, target):
        calls.append((base, target))
        return dict(base=base, quote=target, rate="8")
    monkeypatch.setattr(module.exchange_rates, "get", fetch)
    assert run(service.exchange_rate(quote["id"], "CNY", user))["rate"] == "8"
    assert calls == [(quote["currency"], "CNY")]
    for permission in ("mes:quotation:list", "mes:quotation:price"):
        restricted = NS(**{**vars(user), "user_id": store.reviewer.user_id,
            "permission_scopes": {**user.permission_scopes, permission: "self"}})
        with pytest.raises(AppException) as error:
            run(service.exchange_rate(quote["id"], "CNY", restricted))
        assert error.value.status_code == 404
    user.permissions = [key for key in user.permissions if key != "mes:quote:list"]
    assert run(service.exchange_rate(quote["id"], "CNY", user))["rate"] == "8"
    assert calls == [(quote["currency"], "CNY")] * 2
    with pytest.raises(AppException) as error:
        run(service.exchange_rate(quote["id"], "USD", user))
    assert error.value.status_code == 403 and len(calls) == 2


def test_exchange_rate_route_has_typed_currency_and_actual_permission_dependency(store, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from app.modules.mes.quotation_api import router
    calls = []
    async def fetch(identifier, quote_currency, user):
        calls.append((identifier, quote_currency, user))
        return dict(rate="8.00000000")
    monkeypatch.setattr(service, "exchange_rate", fetch)
    app = FastAPI()
    app.include_router(router, prefix="/api/mes")
    for route in router.routes:
        for dependency in route.dependant.dependencies:
            app.dependency_overrides[dependency.call] = lambda: store.user
    identifier = uuid4()
    with TestClient(app) as client:
        path = f"/api/mes/quotations/{identifier}/exchange-rate"
        assert client.get(path, params={"quote_currency": "CNY"}).json()["data"]["rate"] == "8.00000000"
        assert client.get(path, params={"quote_currency": "BTC"}).status_code == 422
    assert calls == [(identifier, "CNY", store.user)]


@pytest.mark.parametrize("used_rate,expected,adjusted", [("8", "10.00", False), ("10", "8.00", True)])
def test_adoption_freezes_confirmed_fx_rate_source_and_date(store, monkeypatch, used_rate, expected, adjusted):
    from app.modules.mes import quotation_exchange_rates as fx
    monkeypatch.setattr(fx, "signing_key", lambda: b"test-only-key")
    reference = fx.seal_reference(dict(base="EUR", quote="CNY", rate="8.00000000",
        provider=fx.PROVIDER, rate_date="2026-11-05", fetched_at="2026-11-06T01:00:00+00:00"))
    case = batch_case(store, monkeypatch)
    body = batch_body(case).model_copy(update={"exchange_rate": Decimal(used_rate), "exchange_rate_reference": reference})
    adopted = run(service.adopt_batch(case.quote["id"], body, case.user))["quotation"]
    assert all(line["unit_price"] == expected for line in adopted["lines"])
    note = adopted["events"][-1]["note"]
    assert fx.PROVIDER in note and "参考日期 2026-11-05" in note
    assert f"1 EUR = {used_rate} CNY" in note
    assert ("已人工调整" in note) == adjusted
    # 后续读取不查询公开来源、不重算原单价，也不重写采用记录。
    async def forbidden(*args): raise AssertionError("不应重新获取已采用的汇率")
    monkeypatch.setattr(module.exchange_rates, "get", forbidden)
    reloaded = run(service.detail(adopted["id"], case.user))
    assert reloaded["events"][-1]["note"] == note
    assert all(line["unit_price"] == expected for line in reloaded["lines"])


def test_invalid_fx_reference_rolls_back_batch_prices_and_version(store, monkeypatch):
    case = batch_case(store, monkeypatch)
    body = batch_body(case).model_copy(update={"exchange_rate_reference": "tampered"})
    with pytest.raises(AppException, match="汇率参考信息无效"):
        run(service.adopt_batch(case.quote["id"], body, case.user))
    current = run(service.detail(case.quote["id"], case.user))
    assert current["version_no"] == case.quote["version_no"]
    assert all(line["adopted_cnc_quote_id"] is None for line in current["lines"])


def test_final_permission_does_not_grant_initial_review_or_expand_data_scope(store):
    quote = price(store, submit(store))
    quote = run(service.command(quote["id"], "finish", QuotationCommand(version_no=quote["version_no"]), store.user))
    assert not run(service.detail(quote["id"], store.final))["can_approve"]
    with pytest.raises(AppException, match="权限"):
        run(service.approve(quote["id"], approval(quote), store.final))
    outsider = NS(**{**vars(store.reviewer), "user_id": store.final.user_id})
    with pytest.raises(AppException, match="部门"):
        run(service.approve(quote["id"], approval(quote), outsider))
    approved = submit_final_review(run(service.approve(quote["id"], approval(quote), store.reviewer)), store.user)
    restricted = NS(**{**vars(store.final), "permission_scopes": {
        **store.final.permission_scopes, "mes:quotation:final_approve": "self"}})
    assert not run(service.detail(approved["id"], restricted))["can_final_approve"]
    with pytest.raises(AppException, match="无权"):
        final_approval(approved, restricted)
    for actor in (store.user, store.reviewer):
        both = NS(**{**vars(store.final), "user_id": actor.user_id})
        with pytest.raises(AppException, match="不能复审"):
            run(service.command(quote["id"], "final_reject",
                QuotationCommand(version_no=approved["version_no"], note="调整价格"), both))


def test_notice_detail_actions_respect_each_permission_scope(store):
    quote = submit(store)
    owner = run(service.detail(quote["id"], store.user))
    assert owner["can_export"] and owner["can_manage"] and owner["can_price"]
    restricted = NS(**{**vars(store.reviewer), "permission_scopes": {
        **store.reviewer.permission_scopes, "mes:quotation:export": "self",
        "mes:quotation:manage": "self", "mes:quotation:price": "self"}})
    detail = run(service.detail(quote["id"], restricted))
    assert not detail["can_export"] and not detail["can_manage"] and not detail["can_price"]
    assert not run(service.detail(quote["id"], store.final))["can_export"]


def test_merge_saved_lines_preserves_drawing_and_requested_items(store, monkeypatch):
    store.body.lines.append(store.body.lines[0].model_copy(update={
        "drawing_no": "同上1", "quantity": Decimal(250), "requested_item_codes": ["tooling"]}))
    quote = create(store)
    first, second = quote["lines"]
    with Session(store.engine) as session:
        session.add(MesQuotationFile(org_id=store.user.org_id, line_id=UUID(second["id"]),
            attachment_id=store.attachment_id, kind="pdf", created_by=store.user.user_id))
        session.commit()
    transfers = []
    async def transfer(session, file_id, **kwargs):
        transfers.append((file_id, kwargs["source_id"], kwargs["target_id"]))
    monkeypatch.setattr(module.files, "transfer_bound_reference", transfer)
    store.body.lines = [store.body.lines[0].model_copy(update={
        "id": UUID(first["id"]), "quantity_tiers": [Decimal(250)],
        "files": [module_file(store.attachment_id)], "requested_item_codes": ["tooling"]})]
    store.body.version_no = quote["version_no"]
    saved = run(service.save(quote["id"], store.body, store.user))
    assert transfers == [(store.attachment_id, UUID(second["id"]), UUID(first["id"]))]
    assert len(saved["lines"]) == 1
    assert len(saved["lines"][0]["requested_items"]) == 1
    assert Decimal(saved["lines"][0]["quantity_tiers"][0]["quantity"]) == 250
    assert saved["lines"][0]["files"][0]["attachment_id"] == str(store.attachment_id)


def test_multiple_files_saved_and_scoped_archive(store, monkeypatch):
    from zipfile import ZipFile
    from app.modules.mes import quotation_api as api
    from app.modules.mes.quotation_schemas import QuotationFileBody
    from app.modules.mes.drawing_formats import content_type, quotation_kind
    originals = {
        store.attachment_id: ("P.pdf", b"%PDF-one", "drawing"),
        uuid4(): ("P.pdf", b"%PDF-two", "extra"),
        uuid4(): ("P.png", b"reference", "extra"),
        uuid4(): ("P.stp", b"ISO-10303-21;", "model"),
    }
    with Session(store.engine) as session:
        stub = Table("file_attachment", MetaData(), Column("id", Uuid, primary_key=True))
        for identifier in list(originals)[1:]:
            session.execute(stub.insert().values(id=identifier))
        session.commit()

    async def read(session, identifier, **kwargs):
        name, raw, _ = originals[identifier]
        return NS(original_file_name=name, content_type=content_type(name)), raw

    async def info(identifier, user):
        name, raw, _ = originals[identifier]
        return dict(name=name, file_size=len(raw))

    pending_uploads(store, monkeypatch)
    monkeypatch.setattr(module.files, "read_pending_for_ingest", read)
    monkeypatch.setattr(module.files, "read_content", read)
    monkeypatch.setattr(module.files, "download_url", info)
    monkeypatch.setattr(api, "get_session_context", store.sessions)
    line = store.body.lines[0]
    line.files = [QuotationFileBody(attachment_id=k, kind=quotation_kind(name), role_key=role)
                  for k, (name, _, role) in originals.items()]
    result = create(store)
    saved = run(service.detail(result["id"], store.user))["lines"][0]
    assert {f["attachment_id"]: f["role_key"] for f in saved["files"]} == {
        str(k): role for k, (_, _, role) in originals.items()}
    response = run(api.line_archive(UUID(result["id"]), UUID(saved["id"]), store.user))
    with ZipFile(BytesIO(response.body)) as archive:
        assert len(set(archive.namelist())) == 4
        assert {archive.read(n) for n in archive.namelist()} == {raw for _, raw, _ in originals.values()}
    with pytest.raises(AppException):
        run(api.line_archive(UUID(result["id"]), uuid4(), store.user))
    line.id = UUID(saved["id"])
    store.body.version_no = result["version_no"]
    line.files[0].role_key, line.files[1].role_key = "extra", "drawing"
    changed = run(service.save(result["id"], store.body, store.user))["lines"][0]
    assert next(f["attachment_id"] for f in changed["files"] if f["role_key"] == "drawing") == str(line.files[1].attachment_id)


def test_casting_tier_prices_no_model_and_tooling_overrides(store):
    item = store.body.lines[0]
    item.quantity = Decimal(100)
    item.quantity_tiers = [Decimal(250), Decimal(1000)]
    item.requested_item_codes = ["tooling"]
    quote = submit(store)
    line = quote["lines"][0]
    rows = [
        dict(quantity=100, costs=dict(casting=200, finishing=8, surface=2)),
        dict(quantity=250, tooling_amount=5000, costs=dict(casting=150, finishing=8, surface=2)),
        dict(quantity=1000, tooling_amount=0, costs=dict(casting=100)),
    ]
    payload = dict(id=line["id"], quoted_material="铸铝", manual_cost=dict(mode="casting", rows=rows),
        fees=[dict(item_code="tooling", amount=10000)], quantity_tiers=[dict(id=t["id"]) for t in line["quantity_tiers"]])
    request = EngineeringBody(version_no=quote["version_no"], is_workstation_save=True, lines=[payload])
    saved = run(service.engineering(quote["id"], request, store.user))
    current = saved["lines"][0]
    assert current["weight_kg"] is None and current["manual_cost"]["mode"] == "casting"
    assert Decimal(current["unit_price"]) == 310
    assert {Decimal(t["quantity"]): Decimal(t["unit_price"]) for t in current["quantity_tiers"]} == {250: 180, 1000: 100}
    assert current["requested_items"][0]["amount"] is None
    reviewed = run(service.command(quote["id"], "finish", QuotationCommand(version_no=saved["version_no"]), store.user))
    approved = run(service.approve(quote["id"], approval(reviewed), store.reviewer))
    final = final_approval(submit_final_review(approved, store.user), store.final)
    assert final["status_code"] == "quoted" and final["adjustments"]["additional_items"] == []
    del rows[0]["costs"]["casting"]
    with pytest.raises(ValidationError, match="供应商铸造单价"):
        EngineeringBody(version_no=1, lines=[payload])


@pytest.mark.parametrize("name,role", [
    ("A.png", "drawing"), ("A.dxf", None), ("A.step", "extra"), ("A.stp", None), ("A.stp", "model")])
def test_manual_weight_is_optional_for_all_files(store, monkeypatch, name, role):
    quote = submit(store)
    with Session(store.engine) as session:
        file = session.scalar(select(MesQuotationFile))
        file.kind, file.role_key = "model", role
        session.commit()
    async def download(identifier, actor):
        return {"name": name, "file_size": 42}
    monkeypatch.setattr(module.files, "download_url", download)
    request = EngineeringBody(version_no=quote["version_no"], lines=[dict(
        id=quote["lines"][0]["id"], quoted_material="6061", manual_cost=dict(
            shape="block", width_mm=30, length_mm=60, height_mm=10, density="2.7",
            price_per_kg=20, minutes=15, hourly_rate=100))])
    result = run(service.engineering(quote["id"], request, store.user, submit=True))
    assert result["lines"][0]["weight_kg"] is None and result["lines"][0]["status_code"] == "review"


def test_workstation_partial_save_is_scoped_and_versioned(store):
    store.body.lines.append(store.body.lines[0].model_copy(update={"drawing_no": "P2"}))
    draft = create(store)
    with Session(store.engine) as session:
        for line in draft["lines"]:
            session.add(MesQuotationFile(org_id=store.user.org_id, line_id=UUID(line["id"]),
                attachment_id=store.attachment_id, kind="pdf", created_by=store.user.user_id))
        session.commit()
    quote = run(service.command(draft["id"], "submit", QuotationCommand(version_no=draft["version_no"]), store.user))
    command = EngineeringBody(version_no=quote["version_no"], is_workstation_save=True, lines=[
        dict(id=quote["lines"][1]["id"], quoted_material="AL", unit_price=15)])
    with pytest.raises(AppException):
        run(service.engineering(quote["id"], command, store.user, submit=True))
    with pytest.raises(AppException):
        run(service.engineering(quote["id"], command.model_copy(update={"is_workstation_save":False}), store.user))
    with pytest.raises(AppException):
        run(service.engineering(quote["id"], command.model_copy(update={
            "lines":[command.lines[0].model_copy(update={"id":uuid4()})]}), store.user))
    saved = run(service.engineering(quote["id"], command, store.user))
    assert [line["id"] for line in saved["lines"]] == [quote["lines"][1]["id"]]
    with pytest.raises(AppException, match="修改"):
        run(service.engineering(quote["id"], command, store.user))
    lines = run(service.detail(quote["id"], store.user))["lines"]
    assert lines[0]["unit_price"] is None and Decimal(lines[1]["unit_price"]) == 15

def test_updated_manual_sheet_columns_and_legacy_config():
    from app.modules.mes.manual_fields import NEW_IDS, default_fields, upgrade_sheet_fields
    from app.modules.mes.quotation_schemas import ProcessCost

    fields = default_fields()
    assert [f.name for f in fields] == (
        "表面处理 热处理 铣床 CNC三轴 CNC四轴 CNC五轴 卧加 龙门 普车 数车 车铣复合 平磨 圆磨 大水磨 珩磨 坐标磨 "
        "W/C 钳工 EDM 深孔钻 外发加工 开模费 工装 刻字 第三方检测 检测"
    ).split()
    old = [f for f in fields if f.id not in NEW_IDS]
    assert upgrade_sheet_fields(old) == fields
    assert len(old) == 19
    cost = ProcessCost(mode="process", tooling_amount=10000,
                       rows=[dict(quantity=100, costs={k: 1 for k in NEW_IDS})])
    assert module.calculate_manual_cost(cost)["unit_price"] == "107.00"


def test_unified_cost_ignores_legacy_labor_and_sums_tier_charges():
    from app.modules.mes.quotation_schemas import ProcessCost

    params = dict(shape="block", length_mm=100, width_mm=50, height_mm=10,
                  density="2.7", price_per_kg=20, minutes=6, hourly_rate=100)
    rows = [dict(quantity=100, costs={"casting": 200, "surface": 2, "cnc3": 3}),
            dict(quantity=250, costs={"casting": 150}),
            dict(quantity=1000, costs={}, tooling_amount=0)]
    cost = ProcessCost(mode="process", parameters=params, tooling_amount=10000, rows=rows)
    result = module.calculate_manual_cost(ProcessCost.model_validate_json(cost.model_dump_json(exclude_none=True)))
    assert [r["unit_price"] for r in result["rows"]] == ["307.70", "192.70", "2.70"]
    single = [dict(quantity=1, costs={})]
    for values, expected in ((params, "2.70"),
                             (dict(shape="round", length_mm=100, diameter_mm=20, density=8, price_per_kg=10), "2.51")):
        price = ProcessCost(mode="process", parameters=values, rows=single)
        assert module.calculate_manual_cost(price)["unit_price"] == expected
    for incomplete in (dict(minutes=2), dict(hourly_rate=3), dict(length_mm=20)):
        with pytest.raises(ValueError):
            ProcessCost(mode="process", parameters=incomplete, rows=rows)

def test_shared_component_and_optional_tooling(store):
    item = store.body.lines[0]
    item.quantity, item.quantity_tiers = Decimal(100), [Decimal(250)]
    item.requested_item_codes = ["tooling"]
    quote = submit(store)
    line = quote["lines"][0]
    cost = dict(mode="process", rows=[dict(quantity=q, costs={}) for q in [100, 250]],
                components=[dict(name="支架", usage=8, rows=[dict(quantity=100, costs={"cnc3": 5})]),
                            dict(name="底座", usage=2, rows=[dict(quantity=100, costs={"cnc3": 10}, tooling_amount=1000)])])
    body = EngineeringBody(version_no=quote["version_no"], lines=[
        dict(id=line["id"], quoted_material="AL5052", fees=[dict(item_code="tooling", amount=None)],
             manual_cost=cost, quantity_tiers=[dict(id=line["quantity_tiers"][0]["id"], unit_price=1)])])
    result = run(service.engineering(quote["id"], body, store.user, submit=True))
    saved = result["lines"][0]
    assert Decimal(saved["unit_price"]) == 70
    assert Decimal(saved["quantity_tiers"][0]["unit_price"]) == 64
    assert len(saved["manual_cost"]["components"][0]["rows"]) == 1
    approved = run(service.approve(quote["id"], approval(result), store.reviewer))
    final = final_approval(submit_final_review(approved, store.user), store.final)
    assert final["adjustments"]["additional_items"] == []


def test_component_assembly_cost():
    from app.modules.mes.quotation_schemas import ProcessCost
    parts = [dict(name=f"组件{i}", usage=usage, rows=[dict(quantity=2500, costs={"cnc3": value})])
             for i, (usage, value) in enumerate([(8, 17), (1, 40), (1, 55)])]
    def cost(items):
        return ProcessCost(mode="process", rows=[dict(quantity=2500, costs={})], components=items)
    assert module.calculate_manual_cost(cost(parts))["unit_price"] == "231.00"
    for bad in (dict(usage=0), dict(rows=[dict(quantity=50, costs={"cnc3": 2})]),
                dict(rows=[dict(quantity=2500, costs={"material": 3})])):
        with pytest.raises(ValueError):
            cost([{**parts[0], **bad}])


@pytest.mark.parametrize("assembly", [False, True])
def test_internal_materials_reprice_by_tier_and_do_not_export(store, assembly):
    from app.modules.mes.quotation_schemas import ProcessCost
    item = store.body.lines[0]
    item.quantity = Decimal(100)
    item.quantity_tiers = [Decimal(250), Decimal(1000)]
    quote = submit(store)
    line = quote["lines"][0]
    parts = [
        dict(name="CLS-M4-2", unit_name="个", usage=9, unit_price="0.50",
             tier_prices=[dict(quantity=250, unit_price="0.40"), dict(quantity=1000, unit_price=0)]),
        dict(name="CLS-M3-2", unit_name="个", usage=2, unit_price="0.30"),
    ]
    components = [dict(name="PRIVATE-COMP", material="PRIVATE-MAT", usage=2,
                       rows=[dict(quantity=n, costs={"cnc3": 5}, tooling_amount=1000 if n == 100 else None)
                             for n in (100, 250, 1000)])] if assembly else []
    cost = dict(mode="process", additional_materials=parts, components=components, tooling_amount=10000,
                rows=[dict(quantity=n, costs={"cnc3": 10}) for n in (100, 250, 1000)])
    body = EngineeringBody(version_no=quote["version_no"], is_workstation_save=True, lines=[
        dict(id=line["id"], quoted_material="AL5052-H32", unit_price=1, manual_cost=cost,
             quantity_tiers=[dict(id=t["id"], unit_price=1) for t in line["quantity_tiers"]])
    ])
    saved = run(service.engineering(quote["id"], body, store.user))
    current = saved["lines"][0]
    assert current["manual_cost"]["additional_materials"][0]["name"] == "CLS-M4-2"
    if assembly:
        assert current["manual_cost"]["components"][0]["name"] == "PRIVATE-COMP"
    assert Decimal(current["unit_price"]) == Decimal("135.10" if assembly else "115.10")
    assert {Decimal(t["quantity"]): Decimal(t["unit_price"]) for t in current["quantity_tiers"]} == {
        250: Decimal("68.20" if assembly else "54.20"), 1000: Decimal("31.60" if assembly else "20.60")}
    reviewed = run(service.command(quote["id"], "finish", QuotationCommand(version_no=saved["version_no"]), store.user))
    approved = run(service.approve(quote["id"], approval(reviewed), store.reviewer))
    final = final_approval(submit_final_review(approved, store.user), store.final)
    book = load_workbook(BytesIO(workbook(final)))
    assert book.active["E13"].value == "AL5052-H32"
    assert all("PRIVATE-" not in str(cell.value) and "CLS-M" not in str(cell.value) for sheet in book for row in sheet for cell in row)
    for quantities in ([250,250], [999], [100]):
        bad = dict(parts[0], tier_prices=[dict(quantity=n, unit_price=1) for n in quantities])
        with pytest.raises(ValueError, match="分档单价"):
            ProcessCost.model_validate(dict(cost, additional_materials=[bad]))
    only = ProcessCost(mode="process", rows=[dict(quantity=1, costs={})],
                       additional_materials=[dict(parts[1], usage="0.5", unit_price="1.01")])
    assert module.calculate_manual_cost(only)["unit_price"] == "0.51"


def test_unified_workstation_reprices_and_reviews_without_duplicate_tooling(store):
    item = store.body.lines[0]
    item.quantity = Decimal(100)
    item.quantity_tiers = [Decimal(250), Decimal(1000)]
    item.requested_item_codes = ["tooling"]
    quote = submit(store)
    line = quote["lines"][0]
    params = dict(shape="block", length_mm=100, width_mm=50, height_mm=10,
                  density="2.7", price_per_kg=20)
    rows = [
        dict(quantity=100, costs=dict(casting=200)),
        dict(quantity=250, costs=dict(casting=150)),
        dict(quantity=1000, costs=dict(surface=3, cnc3=4), tooling_amount=0),
    ]
    request = EngineeringBody(version_no=quote["version_no"], is_workstation_save=True, lines=[
        dict(id=line["id"], quoted_material="铝", unit_price=1,
             manual_cost=dict(mode="process", parameters=params, rows=rows),
             fees=[dict(item_code="tooling", amount=10000)],
             quantity_tiers=[dict(id=t["id"], unit_price=1) for t in line["quantity_tiers"]])
    ])
    saved = run(service.engineering(quote["id"], request, store.user))
    current = saved["lines"][0]
    assert Decimal(current["manual_cost"]["parameters"]["density"]) == Decimal("2.7")
    assert Decimal(current["unit_price"]) == Decimal("302.70")
    assert {Decimal(t["quantity"]): Decimal(t["unit_price"]) for t in current["quantity_tiers"]} == {250: Decimal("192.70"), 1000: Decimal("9.70")}
    assert current["tooling_in_unit_price"] and current["requested_items"][0]["amount"] is None
    reviewed = run(service.command(quote["id"], "finish", QuotationCommand(version_no=saved["version_no"]), store.user))
    approved = run(service.approve(quote["id"], approval(reviewed), store.reviewer))
    final = final_approval(submit_final_review(approved, store.user), store.final)
    assert final["status_code"] == "quoted" and final["adjustments"]["additional_items"] == []

@pytest.mark.parametrize("manual_material", [False, True])
def test_legacy_labor_snapshot_only_survives_unchanged_costs(store, manual_material):
    store.body.lines[0].quantity = Decimal(100)
    store.body.lines[0].quantity_tiers = [Decimal(250)]
    quote = submit(store)
    line = quote["lines"][0]
    tier_id = line["quantity_tiers"][0]["id"]
    old = dict(mode="process", parameters=dict(shape="block", minutes="60", hourly_rate="80"),
               rows=[dict(quantity=q, costs=dict(cnc3="80", surface="10")) for q in ("100", "250")])
    if manual_material:
        del old["parameters"]
        for row in old["rows"]:
            row["costs"]["material"] = "80"
        from app.modules.mes.quotation_schemas import ProcessCost
        with pytest.raises(AppException, match="材料费用由系统自动计算"):
            module.calculate_manual_cost(ProcessCost.model_validate(old))
    payload = dict(id=line["id"], quoted_material="AL6061", manual_cost=old, unit_price=1,
                   quantity_tiers=[dict(id=tier_id, unit_price=1)], engineering_note="只改备注")

    def save(version):
        return run(service.engineering(quote["id"], EngineeringBody(version_no=version, lines=[payload]), store.user))

    with pytest.raises(AppException, match="材料费用由系统自动计算" if manual_material else "工时计价已停用"):
        save(quote["version_no"])
    with Session(store.engine) as session:
        saved = session.get(MesQuotationLine, UUID(line["id"]))
        saved.quoted_material, saved.manual_cost = "AL6061", old
        saved.unit_price = saved.engineering_unit_price = Decimal("170")
        tier = session.get(MesQuotationPriceTier, UUID(tier_id))
        tier.unit_price = tier.engineering_unit_price = Decimal("170")
        session.commit()
    kept = save(quote["version_no"])
    prior = kept["lines"][0]
    assert prior["manual_cost"] == old
    assert Decimal(prior["unit_price"]) == Decimal(prior["quantity_tiers"][0]["unit_price"]) == 170
    payload["manual_cost"] = dict(mode="process", rows=[
        dict(quantity=r["quantity"], costs=dict(cnc3="80", surface="10")) for r in old["rows"]
    ])
    updated = save(kept["version_no"])["lines"][0]
    assert Decimal(updated["unit_price"]) == Decimal(updated["quantity_tiers"][0]["unit_price"]) == 90
    assert "parameters" not in updated["manual_cost"]


def test_manual_field_configuration_and_frozen_pricing(store, monkeypatch):
    from unittest.mock import AsyncMock
    from app.modules.mes import process_matching
    from app.modules.mes.cnc import service as cnc
    from app.modules.mes.cnc.rules import ManualFieldsEdit, RulesEdit

    monkeypatch.setattr(cnc, "get_session_context", store.sessions)
    monkeypatch.setattr(cnc, "matching_catalog", AsyncMock(return_value=[]))
    monkeypatch.setattr(process_matching, "matching_catalog", AsyncMock(return_value=[]))
    actor = store.user
    for permission in ("mes:quote:list", "mes:quote:rules"):
        actor.permissions.append(permission)
        actor.permission_scopes[permission] = "organization"

    def rules():
        return run(cnc.service.rules(actor))

    def update(data, *, manual_only=False):
        edit = (ManualFieldsEdit(version_no=data["version_no"], manual_fields=data["config"]["manual_fields"],
                                 fixed_lead_days=data["config"]["fixed_lead_days"])
                if manual_only else RulesEdit(version_no=data["version_no"], config=data["config"]))
        return run(cnc.service.rules(actor, edit))

    def settings(quote):
        return run(service.manual_materials(quote["id"], actor, convert=False, include_fields=True))

    def price(quote, fields, costs):
        request = EngineeringBody(version_no=quote["version_no"], manual_exchange_rate="7", is_workstation_save=True, lines=[
            dict(id=quote["lines"][0]["id"], quoted_material="铝", unit_price=1,
                 manual_cost=dict(mode="process", fields_snapshot=fields, rows=[dict(quantity=10, costs=costs)]))
        ])
        return run(service.engineering(quote["id"], request, actor))

    data = rules()
    assert data["config"]["fixed_lead_days"] == dict(purchase=3, surface=3, heat=3)
    data["config"]["fixed_lead_days"] = dict(purchase=4, surface=5, heat=0)
    assert len(data["config"]["manual_fields"]) == 26
    old = price(submit(store), None, dict(cnc3=11))
    quote = submit(store)
    columns = data["config"]["manual_fields"]
    columns[-1]["is_active"] = False
    columns[:0] = [
        dict(id="fee_laser", name="激光", color="#123456", hourly_rate=80),
        dict(id="fee_setup", name="调机", color="#654321", pricing="spread", category="separate", hourly_rate=100),
        dict(id="fee_ref", name="对比", color="#ffffff", pricing="reference", default_visible=False),
    ]
    update(data, manual_only=True)
    with pytest.raises(AppException):
        update(data, manual_only=True)
    info = settings(quote)
    fields = info["fields_snapshot"]
    assert rules()["config"]["fixed_lead_days"] == dict(purchase=4, surface=5, heat=0)
    assert fields[0].hourly_rate is None
    assert not info["is_frozen"] and [f.id for f in fields[:3]] == ["fee_laser", "fee_setup", "fee_ref"]
    assert fields[0].color == "#123456" and not fields[2].default_visible
    assert settings(old)["is_frozen"] and settings(old)["fields_snapshot"] is None
    assert Decimal(price(old, None, dict(cnc3=11))["lines"][0]["unit_price"]) == 11
    with pytest.raises(AppException, match="字段配置"):
        price(quote, None, dict(cnc3=11))
    with pytest.raises(AppException, match="字段配置"):
        price(quote, [fields[0].model_copy(update={"pricing": "reference"}), *fields[1:]], dict(cnc3=11))
    with pytest.raises(AppException, match="未启用"):
        price(quote, fields, dict(inspection=20))
    with pytest.raises(AppException, match="参考项"):
        price(quote, fields, dict(fee_ref=700))
    costs = dict(fee_laser=20, fee_setup="100.05", fee_ref=700)
    saved = price(quote, fields, costs)
    estimate = saved["lines"][0]["lead_estimates"][0]
    assert saved["lines"][0]["lead_days"] == estimate["days"] == 7
    assert estimate["hours"] == 24.5 and estimate["machining_days"] == 3
    assert Decimal(saved["lines"][0]["unit_price"]) == Decimal("30.01")
    data = rules()
    column = data["config"]["manual_fields"].pop(0)
    with pytest.raises(AppException, match="不能删除"):
        update(data)
    column.update(name="激光切割", is_active=False)
    data["config"]["manual_fields"].append(column)
    update(data)
    frozen = settings(saved)
    assert frozen["is_frozen"] and frozen["fields_snapshot"] == fields
    assert Decimal(price(saved, fields, costs)["lines"][0]["unit_price"]) == Decimal("30.01")
    data = rules()
    data["config"].pop("fixed_lead_days")
    data["config"].pop("manual_fields")
    update(data)
    assert rules()["config"]["fixed_lead_days"] == dict(purchase=4, surface=5, heat=0)
    assert rules()["config"]["manual_fields"][-1]["name"] == "激光切割"
    assert "fee_laser" not in {field.id for field in settings(submit(store))["fields_snapshot"]}


def test_manual_field_constraints():
    from app.modules.mes.cnc.rules import RuleConfig
    for name in ("单件价格", " CNC 三轴 ", " "):
        with pytest.raises(ValidationError):
            RuleConfig(manual_fields=[*RuleConfig().manual_fields, dict(id="fee_more", name=name, color="#aaaaaa")])
    for changes in (dict(is_active=False), dict(pricing="unit"), dict(category="process")):
        data = RuleConfig().model_dump()
        next(f for f in data["manual_fields"] if f["id"] == "tooling").update(changes)
        with pytest.raises(ValidationError):
            RuleConfig(**data)


def test_serial_lead_time_by_tier():
    from types import SimpleNamespace
    from app.modules.mes.quotation_lead import estimate_lead

    costs = dict(cnc3="40", cnc4="30", finishing="20", tooling="999", casting="300", third_inspection="50")
    line = SimpleNamespace(quoted_material="铝", surface_treatment="氧化", heat_treatment="T6",
                           manual_cost=dict(mode="process", additional_materials=[{}, {}],
                                            rows=[dict(quantity=str(q), costs=costs) for q in (100, 101)]))
    rates = dict(cnc3="80", cnc4="120", finishing="80")
    a, b = estimate_lead(line, "CNY", None, rates)
    assert a["fixed_days"] == 9 and a["hours"] == 100 and a["days"] == 19
    from app.modules.mes.cnc.rules import FixedLeadDays
    custom = estimate_lead(line, "CNY", None, rates, FixedLeadDays(surface=5, heat=0))[0]
    assert custom["fixed_days"] == 8 and custom["days"] == 18
    assert b["hours"] == 101 and b["days"] == 20
    assert estimate_lead(line, "EUR", "7", rates)[0]["days"] == 79
    partial = estimate_lead(line, "EUR", None, {})[0]
    assert partial["suggested_days"] == 9
    assert partial["days"] is None and "汇率" in partial["missing"] and "CNC三轴" in partial["missing"]
    line.quoted_material, line.surface_treatment, line.heat_treatment = "", "无", "-"
    assert estimate_lead(line, "CNY", None, rates)[0]["fixed_days"] == 3
    line.manual_cost["components"] = [dict(usage="2", material="钢", rows=[
        dict(quantity=str(q), costs=dict(cnc3="40", surface="5", heat="2")) for q in (100, 101)])]
    combined = estimate_lead(line, "CNY", None, rates)[0]
    assert combined["hours"] == 200 and combined["fixed_days"] == 9 and combined["days"] == 29
