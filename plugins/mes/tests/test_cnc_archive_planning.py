"""真实规划函数的工艺目录契约；替换HTTP，不连接外部模型或业务库。"""
import json
import time
import httpx
from types import SimpleNamespace as NS
from uuid import uuid4
import pytest
from pydantic import SecretStr
from app.modules.mes.cnc import ai
from app.modules.mes.cnc.drafts import apply_draft
from app.modules.mes.cnc.schemas import Specs


def fixture(monkeypatch,selected="GY006",mode="hourly",used=True,config=None,segments=None):
    records=[dict(id=uuid4(),process_no=no,process_name=name,processing_type_code=kind,is_quality_required=False,description="PRIVATE-ARCHIVE-TEXT")
        for no,name,kind in (("GY005","CNC2","in_house"),("GY006","CNC4","in_house"),("OUT01","委外CNC","outsourced"))]
    decision=dict(rule_no="PRICE-CNC",used=used,process_no=selected,unit_hours="0.1" if used and mode=="hourly" else None,
        reason="按型腔和装夹要求估算",work_content="加工型腔",evidence_refs=["geometry:bounds"] if used else [])
    if segments is not None:
        decision.update(time_breakdown=segments, unit_hours=None)
    response=NS(raise_for_status=lambda:None,json=lambda:{"choices":[{"finish_reason":"stop","message":{"content":json.dumps({"assessments":[decision],"warnings":[]},ensure_ascii=False)}}]})
    requests=[]
    def request(*args,**kwargs):requests.append(kwargs["json"]);return response
    monkeypatch.setattr(ai,"cloud_request",request)
    config=config or NS(ai_base_url="https://model.invalid/v1",ai_model="offline-test",ai_api_key=SecretStr("offline-fake-key"),ai_request_timeout=10)
    result=dict(facts=[],operations=[],warnings=[],total_pages=0)
    analysis=dict(documents=[],geometry={"bounds":[10,20,30],"units":"mm","volume_mm3":5000})
    rules=[dict(id="PRICE-CNC",name="加工中心加工",process_id=str(records[1]["id"]),process_type_code="cnc",pricing_mode_code=mode,hourly_rate=999,is_active=True)]
    def run():return ai.plan_operations(None,result,analysis,config,time.monotonic()+420,10,rules,{},records)
    return records,requests,run


def test_minutes_to_hourly_quote_once(monkeypatch):
    from app.modules.mes.cnc.pricing import calculate_quote
    from app.modules.mes.cnc.schemas import Operation
    steps = [dict(task="粗加工", minutes="10"), dict(task="钻孔", minutes="5")]
    _, requests, run = fixture(monkeypatch, segments=[*steps, dict(task="合计", minutes="15")])
    plan = run()
    context = json.loads(requests[0]["messages"][0]["content"].split("。整件上下文：", 1)[1])
    assert context["material_removal"]["removed_liters"] == "0.008125"
    _, rows, _ = apply_draft(Specs().model_dump(mode="json"), [], {"ai":plan}, str(uuid4()), 10)
    op = Operation.model_validate({**rows[0], "hourly_rate":"120"})
    specs = Specs(material="铝", density=2.7, stock_length=15, stock_width=25, stock_height=35, material_price=20)
    result = calculate_quote(specs, [op], 10)
    assert result["operations"][0]["time_breakdown"] == steps
    assert result["machining_unit"] == "30.00"
    assert not calculate_quote(specs, [op], 20)["operations"][0]["time_breakdown"]
    _, _, invalid = fixture(monkeypatch, selected=None, used=False, segments=steps)
    with pytest.raises(ValueError, match="不应返回"):
        invalid()


@pytest.mark.parametrize("failure", ["timeout", "invalid", "wrong_archive", "rate_limit", "no_key", "both_failed"])
def test_qwen_plan_fallback(monkeypatch, failure):
    from app.modules.mes.cnc.config import Settings
    cfg = Settings.model_construct(ai_api_key=SecretStr("ds-test"),
        qwen_api_key=SecretStr("" if failure == "no_key" else "qw-test"),
        ai_base_url="https://ds.invalid", qwen_base_url="https://qw.invalid/v1")
    _, _, run = fixture(monkeypatch, config=cfg)
    respond = ai.cloud_request
    calls = []

    def request(client, method, url, **kwargs):
        calls.append(kwargs["json"]["model"])
        if url.startswith(cfg.qwen_base_url):
            assert kwargs["headers"]["Authorization"] == "Bearer qw-test"
            assert kwargs["timeout"].read == 300
            assert kwargs["json"]["enable_thinking"] is False
            if failure == "rate_limit":
                return httpx.Response(429, request=httpx.Request(method, url))
            if failure == "invalid":
                return httpx.Response(200, json={"choices":[]}, request=httpx.Request(method, url))
            if failure == "wrong_archive":
                bad = respond(client, method, url, **kwargs).json()
                bad["choices"][0]["message"]["content"] = bad["choices"][0]["message"]["content"].replace("GY006","GY005")
                return httpx.Response(200, json=bad, request=httpx.Request(method, url))
            raise httpx.ReadTimeout("offline")
        assert url.startswith(cfg.ai_base_url)
        assert kwargs["timeout"].read == 120
        assert kwargs["json"]["thinking"] == {"type": "disabled"}
        assert kwargs["headers"]["Authorization"] == "Bearer ds-test"
        if failure == "both_failed":
            raise httpx.ReadTimeout("offline")
        return respond(client, method, url, **kwargs)

    monkeypatch.setattr(ai, "cloud_request", request)
    if failure == "both_failed":
        with pytest.raises(httpx.ReadTimeout):
            run()
    else:
        result = run()
        assert result["plan_fallback_used"] and result["plan_provider"] == "deepseek"
        assert result["plan_model"] == "deepseek-flash"
        assert len(result["operations"]) == 1 and result["operations"][0]["process_no_snapshot"] == "GY006"
    assert calls == (["deepseek-flash"] if failure == "no_key" else ["qwen4-max", "deepseek-flash"])


@pytest.mark.parametrize("fallback", ["off", "qwen"])
def test_no_retry_when_disabled_or_same_provider(monkeypatch, fallback):
    from app.modules.mes.cnc.config import Settings
    cfg = Settings.model_construct(plan_fallback_provider=fallback,
        ai_api_key=SecretStr("ds-test"), qwen_api_key=SecretStr("qw-test"))
    _, requests, run = fixture(monkeypatch, config=cfg, selected="GY005")
    with pytest.raises(ai.ProcessArchiveSelectionError):
        run()
    assert len(requests) == 1


@pytest.mark.parametrize("provider", ["deepseek", "gpt", "qwen"])
def test_plan_provider_isolation(monkeypatch, provider):
    from app.modules.mes.cnc.config import Settings
    cfg = Settings.model_construct(plan_provider=provider, ai_api_key=SecretStr("ds-test"),
        openai_api_key=SecretStr("oa-test"), qwen_api_key=SecretStr("qw-test"),
        ai_base_url="https://ds.invalid", qwen_base_url="https://qw.invalid/v1",
        plan_deepseek_model="ds-plan", plan_qwen_model="qw-plan")
    _, requests, run = fixture(monkeypatch, config=cfg)
    respond = ai.cloud_request
    base, key, model = {
        "deepseek": (cfg.ai_base_url, "ds-test", "ds-plan"),
        "gpt": ("https://api.openai.com/v1", "oa-test", "gpt-6.3-astra"),
        "qwen": (cfg.qwen_base_url, "qw-test", "qw-plan"),
    }[provider]

    def check(client, method, url, **kwargs):
        assert url == base + "/chat/completions"
        assert kwargs["headers"]["Authorization"] == "Bearer " + key
        assert kwargs["fields"]["provider"] == provider
        return respond(client, method, url, **kwargs)

    monkeypatch.setattr(ai, "cloud_request", check)
    assert run()["operations"][0]["process_no_snapshot"] == "GY006"
    payload, = requests
    assert payload["model"] == model
    assert ("thinking" in payload) == (provider == "deepseek")
    assert ("enable_thinking" in payload) == (provider == "qwen")
    if provider == "gpt":
        assert not payload["store"] and payload["max_completion_tokens"] > 0
        assert "temperature" not in payload and "max_tokens" not in payload
    assert cfg.ai_model == "deepseek-flash" and cfg.qwen_model == "qwen4-max"


@pytest.mark.parametrize("cut_name,category,used", [
    ("下料", "cutting", True), ("委外锯切", None, True), ("下料", "cutting", False),
])
def test_cutting_first_without_reordering_other_steps_or_manual_edits(monkeypatch, cut_name, category, used):
    records, rules, decisions = [], [], []
    for no, name, kind in [("mill", "CNC", "cnc"), ("wire", "快走丝", "wire_fast"),
                           ("check", "QC", "inspection"), ("stock", cut_name, category)]:
        external = kind is None
        selected = no != "stock" or used
        record = dict(id=uuid4(), process_no=no, process_name=name,
                      processing_type_code="outsourced" if external else "in_house")
        records.append(record)
        rules.append(dict(id=no, process_id=str(record["id"]), name=name, process_type_code=kind,
                          pricing_mode_code="external" if external else "hourly"))
        decisions.append(dict(rule_no=no, used=selected, process_no=None,
                              unit_hours="0.1" if selected and not external else None,
                              reason="依据几何估算", work_content=name, evidence_refs=["geometry:bounds"] if selected else []))

    def request(*args, **kwargs):
        context = json.loads(kwargs["json"]["messages"][0]["content"].split("。整件上下文：", 1)[1])
        assert context["factory_processes"][0]["id"] == "stock"
        payload = json.dumps(dict(assessments=decisions, warnings=[]))
        return NS(raise_for_status=lambda: None, json=lambda: {"choices": [
            {"finish_reason": "stop", "message": {"content": payload}}]})

    monkeypatch.setattr(ai, "cloud_request", request)
    cfg = NS(ai_base_url="https://invalid.example/v1", ai_model="offline", ai_api_key=SecretStr("offline"), ai_request_timeout=10)
    result = ai.plan_operations(None, dict(facts=[], operations=[], warnings=[], total_pages=0),
        dict(documents=[], geometry={"bounds": [1, 2, 3]}), cfg, time.monotonic()+30, 2, rules, {}, records)
    expected = (["stock"] if used else []) + ["mill", "wire", "check"]
    assert [row["quote_rule_no"] for row in result["operations"]] == expected
    assert [row["process_no"] for row in result["process_assessments"] if row["used"]] == expected
    legacy = sorted(result["operations"], key=lambda row: row["quote_rule_no"] == "stock")
    analysis = {"ai": {"operations": legacy, "planning_status": "partial"}}
    _, draft, _ = apply_draft({}, [], analysis, str(uuid4()), 2)
    assert [row["process_no_snapshot"] for row in draft] == expected
    manual = list(reversed(draft))
    _, retained, _ = apply_draft({}, manual.copy(), analysis, str(uuid4()), 2)
    assert retained == manual


def test_ai_sees_safe_authorized_archive_definitions_and_persists_exact_selected_process(monkeypatch):
    records,requests,run=fixture(monkeypatch)
    result=run();row=result["operations"][0]
    assert row["name"]=="CNC4" and row["process_id"]==str(records[1]["id"])
    assert row["process_no_snapshot"]=="GY006" and row["quote_rule_no"]=="PRICE-CNC"
    assert row["unit_hours"]=="0.1"
    prompt=requests[0]["messages"][0]["content"]
    context=json.loads(prompt.split("。整件上下文：",1)[1])
    assert context["manufacturing_processes"][1]==dict(process_no="GY006",process_name="CNC4",processing_type_code="in_house")
    assert "PRIVATE-ARCHIVE-TEXT" not in prompt and str(records[1]["id"]) not in prompt
    assert "hourly_rate" not in str(context["factory_processes"])
    schema = json.loads(prompt.split("严格符合 Schema：", 1)[1].split("。整件上下文：", 1)[0])
    choices = schema["$defs"]["AIProcessDecision"]["properties"]["process_no"]["anyOf"]
    assert next(item["enum"] for item in choices if item.get("type") == "string") == ["GY005", "GY006", "OUT01"]
    _,draft,_=apply_draft(Specs().model_dump(mode="json"),[],{"ai":result},str(uuid4()),10)
    assert draft[0]["process_id"]==row["process_id"] and draft[0]["process_no_snapshot"]=="GY006"


@pytest.mark.parametrize("selected",["INVENTED","OUT01"])
def test_unknown_or_outsource_in_hourly_archive_choice_is_rejected(monkeypatch,selected):
    _,_,run=fixture(monkeypatch,selected=selected)
    with pytest.raises(ValueError,match="专属规则绑定不一致"):run()


def test_dedicated_rule_uses_its_exact_archive_when_model_omits_number(monkeypatch):
    records,_,run=fixture(monkeypatch,selected=None)
    assert run()["operations"][0]["process_id"] == str(records[1]["id"])


def test_canonical_archive_name_does_not_break_existing_pricing_rule_rate(monkeypatch):
    from app.modules.mes.cnc.rules import RuleConfig,ProcessRule,apply_rules
    records,_,run=fixture(monkeypatch)
    operation=run()["operations"][0]
    config=RuleConfig(processes=[ProcessRule(id="PRICE-CNC",name="加工中心加工",process_id=records[1]["id"],process_type_code="cnc",hourly_rate=125)])
    _,rows,_=apply_rules(Specs().model_dump(mode="json"),[operation],{},config,1)
    assert rows[0]["name"]=="CNC4" and rows[0]["hourly_rate"]=="125"
    assert rows[0]["quote_rule_no"]=="PRICE-CNC" and rows[0]["unit_hours"]=="0.1"


@pytest.mark.parametrize("archive_selection_failed", [False, True])
def test_failed_full_plan_does_not_fall_back_to_free_text_candidates(monkeypatch, tmp_path, archive_selection_failed):
    extraction = dict(facts=[], operations=[dict(name="钻攻M5螺纹孔", evidence_refs=["geometry:bounds"])], warnings=[])
    response = NS(raise_for_status=lambda: None, json=lambda: {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(extraction)}}]})
    monkeypatch.setattr(ai, "cloud_request", lambda *a, **k: response)
    def fail(*a, **k):
        if archive_selection_failed:
            raise ai.ProcessArchiveSelectionError("CNC4", "与报价规则绑定的工艺不一致", "钻攻M5螺纹孔")
        raise ValueError("工序没有可用证据")
    monkeypatch.setattr(ai, "plan_operations", fail)
    cfg = NS(ai_base_url="https://model.invalid/v1", ai_model="offline", ai_api_key=SecretStr("offline"), ai_request_timeout=10, ai_total_timeout=30, ai_image_max_mb=32, ai_request_max_mb=47)
    monkeypatch.setattr(ai, "settings", lambda: cfg)
    result = ai.extract_requirements(dict(documents=[], geometry={"bounds": [10, 20, 30]}), tmp_path, quantity=1, process_rules=[])
    assert result["planning_status"] == "failed"
    assert result["operations"] == [] and result["suggested_operations"] == []
    assert result["operation_candidates"][0]["name"] == "钻攻M5螺纹孔"
    if archive_selection_failed:
        assert result["process_archive_issues"] == [
            dict(operation_name="CNC4", reason="与报价规则绑定的工艺不一致", work_content="钻攻M5螺纹孔")
        ]
    else:
        assert "process_archive_issues" not in result
    _, operations, _ = apply_draft({}, [], {"ai": result}, str(uuid4()), 1)
    assert operations == []


def test_legacy_unbound_ai_draft_cannot_be_applied():
    with pytest.raises(ValueError, match="未绑定正式工艺"):
        apply_draft({}, [], {"ai": {"planning_status": "completed", "operations": [dict(name="钻孔")] }}, str(uuid4()), 1)


def test_formal_route_validation_never_guesses_from_name_or_unique_category():
    from app.core.exceptions import AppException
    from app.modules.mes.process_matching import canonical_operations
    candidate = dict(id=uuid4(), process_no="GY005", process_name="CNC2", processing_type_code="in_house")
    with pytest.raises(AppException, match="必须从现有正式工艺"):
        canonical_operations([dict(name="CNC2")], [candidate], require_selected=True)
    row = canonical_operations([dict(name="钻攻M5螺纹孔", process_id=candidate["id"], note="钻攻M5螺纹孔")], [candidate], require_selected=True)[0]
    assert row["name"] == "CNC2" and row["note"] == "钻攻M5螺纹孔"


@pytest.mark.parametrize("bound", [False, True])
def test_quote_rejects_unselected_or_no_longer_visible_process_before_pricing(monkeypatch, bound):
    import asyncio
    from unittest.mock import AsyncMock
    from app.modules.mes.cnc import service as module
    from app.modules.mes.cnc.models import CncPart, CncOperation
    from app.modules.mes.cnc.pricing import IncompleteQuote
    from app.core.exceptions import AppException
    part = CncPart(name="测试", quantity=1, org_id=uuid4())
    operation = CncOperation(part_id=part.id, org_id=part.org_id, name="钻孔", process_id=uuid4() if bound else None)
    repo = NS(operations=AsyncMock(return_value=[operation]), add=lambda *a: pytest.fail("不能保存报价"))
    monkeypatch.setattr(module, "repo", repo)
    catalogue = AsyncMock(return_value=[])
    monkeypatch.setattr(module, "matching_catalog", catalogue)
    with pytest.raises(AppException if bound else IncompleteQuote):
        asyncio.run(module.service.make_quote(NS(), part, NS()))
    if not bound:
        catalogue.assert_not_awaited()


def test_uncovered_work_preserves_valid_operations_through_extraction_and_draft(monkeypatch, tmp_path):
    records, requests, run = fixture(monkeypatch)
    plan = dict(assessments=[dict(rule_no="PRICE-CNC", used=True, process_no="GY006", unit_hours="0.1",
        reason="加工型腔，按现有加工中心能力估算", work_content="铣削与钻孔", evidence_refs=["geometry:bounds"])],
        warnings=[], uncovered_requirements=["缺少可执行内孔珩磨的正式工艺"])
    def request(*args, **kwargs):
        requests.append(kwargs["json"])
        data = plan if kwargs.get("stage") == "ai.plan" else dict(facts=[], operations=[], warnings=[])
        return NS(raise_for_status=lambda: None, json=lambda: {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(data)}}]})
    monkeypatch.setattr(ai, "cloud_request", request)
    result = run()
    assert len(result["operations"]) == 1 and result["operations"][0]["process_id"] == str(records[1]["id"])
    assert result["uncovered_requirements"] == plan["uncovered_requirements"]
    assert any("内孔珩磨" in warning for warning in result["warnings"])
    prompt = requests[0]["messages"][0]["content"]
    assert "不要求档案名称与图纸加工内容逐字相同" in prompt and "不因一项缺失放弃其余路线" in prompt
    cfg = NS(ai_base_url="https://model.invalid/v1", ai_model="offline", ai_api_key=SecretStr("offline"), ai_request_timeout=10, ai_total_timeout=30, ai_image_max_mb=32, ai_request_max_mb=47)
    monkeypatch.setattr(ai, "settings", lambda: cfg)
    extracted = ai.extract_requirements(dict(documents=[], geometry={"bounds": [10,20,30]}), tmp_path,
        process_rules=[dict(id="PRICE-CNC", name="CNC4", process_id=str(records[1]["id"]), pricing_mode_code="hourly")], manufacturing_processes=records)
    assert extracted["planning_status"] == "partial" and extracted["status"] == "partial"
    assert len(extracted["operations"]) == 1 and extracted["suggested_operations"] == ["CNC4"]
    _, operations, summary = apply_draft({}, [], {"ai": extracted}, str(uuid4()), 1)
    assert len(operations) == 1 and summary["added_operations"] == 1
    assert operations[0]["process_id"] == str(records[1]["id"]) and operations[0]["unit_hours"] == "0.1"
    manual = [dict(name="人工工序", process_id=str(records[0]["id"]))]
    _, retained, _ = apply_draft({}, manual, {"ai": extracted}, str(uuid4()), 1)
    assert retained == manual


@pytest.mark.parametrize("uncovered,preview_only", [([], False), (["内孔珩磨缺少工艺"], False), ([], True)])
def test_quote_marks_uncovered_work_or_preview_geometry_as_reference(monkeypatch, uncovered, preview_only):
    import asyncio
    from decimal import Decimal
    from unittest.mock import AsyncMock
    from app.modules.mes.cnc import service as module
    from app.modules.mes.cnc.models import CncPart, CncOperation
    from app.modules.mes.cnc.exports import export_rows
    part = CncPart(name="测试", quantity=2, org_id=uuid4(), material="AL6061",
        stock_length=Decimal("10"), stock_width=Decimal("20"), stock_height=Decimal("30"),
        density=Decimal("2.7"), material_price=Decimal("30"),
        analysis={"ai": {"uncovered_requirements": uncovered},
                  "geometry": {"units": "mm", "volume_mm3": 1000, "bounds": [10, 20, 5],
                               "preview_only": preview_only}})
    process_id = uuid4()
    operation = CncOperation(part_id=part.id, org_id=part.org_id, name="CNC4", process_id=process_id,
        unit_hours=Decimal("0.1"), hourly_rate=Decimal("100"), estimate_basis="按加工内容预估")
    written = []
    repo = NS(operations=AsyncMock(return_value=[operation]), files=AsyncMock(return_value=[]), add=lambda session,row: written.append(row))
    catalogue = AsyncMock(return_value=[dict(id=process_id, process_no="GY006", process_name="CNC4", processing_type_code="in_house")])
    monkeypatch.setattr(module, "repo", repo)
    monkeypatch.setattr(module, "matching_catalog", catalogue)
    monkeypatch.setattr(module, "files", NS(list_for_business=AsyncMock(return_value=[])))
    quote = asyncio.run(module.service.make_quote(NS(), part, NS(user_id=uuid4())))
    assert written == [quote]
    assert quote.unit_price == "10.49" and quote.total_price == "20.98"
    assert quote.inputs_snapshot["uncovered_requirements"] == uncovered
    if preview_only:
        assert quote.inputs_snapshot["model_dimensions"] is None
        assert quote.result_snapshot["is_reference"] is True
        assert quote.result_snapshot["weight_estimate"]["net_weight_kg"] is None
        assert any("三维模型仅供预览" in text for text in quote.result_snapshot["warnings"])
        assert quote.result_snapshot["weight_estimate"]["stock_weight_kg"] == "0.016200"
        return
    assert quote.result_snapshot["weight_estimate"]["net_weight_kg"] == "0.002700"
    assert quote.result_snapshot["weight_estimate"]["net_total_weight_kg"] == "0.005400"
    assert quote.result_snapshot["weight_estimate"]["stock_weight_kg"] == quote.result_snapshot["stock_weight_kg"]
    if uncovered:
        assert quote.result_snapshot["is_reference"] is True
        assert quote.result_snapshot["uncovered_requirements"] == uncovered
        assert any("内孔珩磨" in text for text in quote.result_snapshot["warnings"])
    else:
        assert not quote.result_snapshot.get("is_reference")
    rows = export_rows(NS(id=str(quote.id), version_no=quote.version_no, inputs=quote.inputs_snapshot,
                          result=quote.result_snapshot, approved_by=None))
    assert any(row[0] == "报价提示" for row in rows) == bool(uncovered)
    assert ["单件预计净重 kg", "0.002700"] in rows
    assert ["整批预计净重 kg", "0.005400"] in rows
    if not uncovered:
        original_analysis = part.analysis
        part.analysis = {"geometry": None, "geometry_fallback": "三维模型未解析，仅依据 PDF"}
        reference = asyncio.run(module.service.make_quote(NS(), part, NS(user_id=uuid4())))
        assert reference.result_snapshot["is_reference"] is True
        assert reference.inputs_snapshot["model_dimensions"] is None
        assert reference.result_snapshot["weight_estimate"]["net_weight_kg"] is None
        assert part.analysis["geometry_fallback"] in reference.result_snapshot["warnings"]
        part.analysis = original_analysis
    if uncovered:
        part.analysis = {**part.analysis, "process_review_bindings": {
            "requirement:0": {"operation_id": str(operation.id), "process_id": str(process_id)}
        }}
        confirmed = asyncio.run(module.service.make_quote(NS(), part, NS(user_id=uuid4())))
        assert confirmed.inputs_snapshot["uncovered_requirements"] == []
        assert not confirmed.result_snapshot.get("is_reference")
        assert quote.inputs_snapshot["uncovered_requirements"] == uncovered
    # 报价人员可以补入未覆盖要求的费用，再直接更新价格。
    part.external_unit_cost = Decimal("2")
    revised = asyncio.run(module.service.make_quote(NS(), part, NS(user_id=uuid4())))
    assert revised.unit_price == "12.49" and revised.total_price == "24.98"
    part.density = Decimal("7.85")
    changed = asyncio.run(module.service.make_quote(NS(), part, NS(user_id=uuid4())))
    assert changed.result_snapshot["weight_estimate"]["net_weight_kg"] == "0.007850"
    assert quote.result_snapshot["weight_estimate"]["net_weight_kg"] == "0.002700"  # 历史快照不回写。


def test_quotation_cannot_adopt_legacy_quote_with_unbound_process(monkeypatch):
    import asyncio
    from unittest.mock import AsyncMock
    from app.core.exceptions import AppException
    from app.modules.mes import quotation_service as module
    org_id = uuid4()
    line = NS(id=uuid4(), quantity=1, surface_treatment=None)
    part = NS(id=uuid4(), quantity=1, org_id=org_id, version_no=1)
    snapshot = NS(id=uuid4(), version_no=1, inputs_snapshot={"operations": [dict(name="钻攻M5")]})
    monkeypatch.setattr(module, "source_hash", lambda *a: "same")
    monkeypatch.setattr(module, "repo", NS(cnc_links=AsyncMock(return_value=[NS(part_id=part.id, source_hash="same")]), files=AsyncMock(return_value=[])))
    monkeypatch.setattr(module, "cnc_repo", NS(part=AsyncMock(return_value=part), quotes=AsyncMock(return_value=[snapshot]), active=AsyncMock(return_value=False), jobs=AsyncMock(return_value=NS(status_code="completed"))))
    with pytest.raises(AppException, match="未全部选择正式工艺"):
        asyncio.run(module.service.adoption_basis(NS(), NS(org_id=org_id), line, NS()))


@pytest.mark.parametrize("planning_status", ["failed", "partial", "preview", "preview_with_pdf"])
def test_worker_persists_preview_and_retains_partial_operations(monkeypatch, tmp_path, planning_status):
    import asyncio
    from contextlib import asynccontextmanager
    from unittest.mock import AsyncMock, Mock
    from app.modules.mes.cnc import worker
    from app.modules.mes.cnc.models import CncPart, CncAnalysisJob
    from app.modules.mes.cnc.rules import RuleConfig
    from app.framework.db.tenant import use_tenant_schema
    part = CncPart(name="测试", quantity=1, org_id=uuid4(), version_no=1)
    job = CncAnalysisJob(part_id=part.id, org_id=part.org_id, auth_user_id=uuid4(), is_use_ai=True, is_use_ocr=False)
    session = NS(commit=AsyncMock(), flush=AsyncMock())
    @asynccontextmanager
    async def context(): yield session
    repo = NS(is_ready=AsyncMock(return_value=True), claim=AsyncMock(return_value=job), part=AsyncMock(return_value=part),
        rules=AsyncMock(return_value=(NS(version_no=1), RuleConfig(processes=[], is_auto_apply=False))),
        operations=AsyncMock(return_value=[]), files=AsyncMock(return_value=[]), job=AsyncMock(return_value=job), save_inputs=AsyncMock())
    monkeypatch.setattr(worker, "repo", repo)
    monkeypatch.setattr(worker, "get_session_context", context)
    monkeypatch.setattr(worker, "is_plugin_enabled_for_schema", AsyncMock(return_value=True))
    monkeypatch.setattr(worker, "current_actor", AsyncMock(return_value=NS(user_id=uuid4())))
    candidate = dict(id=uuid4(), process_no="GY006", process_name="CNC4", processing_type_code="in_house")
    monkeypatch.setattr(worker, "matching_catalog", AsyncMock(return_value=[candidate]))
    monkeypatch.setattr(worker, "files", NS(list_for_business=AsyncMock(return_value=[])))
    monkeypatch.setattr(worker, "settings", lambda: NS(storage=tmp_path, analysis_timeout_seconds=10,
        paddleocr_poll_timeout=10, ai_total_timeout=10, quick_provider="qwen", quick_paddle_fallback=False,
        qwen_model="qwen4-max", qwen_api_key=SecretStr("offline"), qwen_base_url="https://model.invalid/v1"))
    monkeypatch.setattr(worker, "mark", AsyncMock())
    preview = planning_status in {"preview", "preview_with_pdf"}
    documents = [{"pages": [{"number": 1}]}] if planning_status == "preview_with_pdf" else []
    geometry = {"preview_only": True, "mesh": "fixture-mesh.json"} if preview else {}
    monkeypatch.setattr(worker, "parse_local", lambda *a: dict(warnings=[], documents=documents, geometry=geometry))
    valid_operation = dict(name="CNC4", process_id=str(candidate["id"]), process_no_snapshot="GY006", unit_hours="0.1")
    use_partial_plan = planning_status in {"partial", "preview_with_pdf"}

    def extract_requirements(result, *args, **kwargs):
        if preview:
            assert result["geometry"] is None
        return dict(planning_status="partial" if use_partial_plan else "failed", status="partial",
            operations=[valid_operation] if use_partial_plan else [],
            uncovered_requirements=["内孔珩磨缺少工艺"] if use_partial_plan else [], warnings=[])

    planning = Mock(side_effect=extract_requirements)
    monkeypatch.setattr(worker, "extract_requirements", planning)
    from app.modules.mes.cnc.pricing import IncompleteQuote
    quote = AsyncMock(side_effect=IncompleteQuote(["未覆盖加工要求：内孔珩磨缺少工艺"]))
    monkeypatch.setattr(worker.service, "make_quote", quote)
    with use_tenant_schema("t_test"):
        asyncio.run(worker.run_pending())
    assert part.analysis["pricing"]["status"] == "incomplete"
    if preview:
        assert part.analysis["geometry"]["mesh"] == "fixture-mesh.json"
    if planning_status == "preview":
        assert job.status_code == "completed" and "三维预览已生成" in job.stage
        assert len(part.analysis["pricing"]["missing"]) == 1
        planning.assert_not_called()
        quote.assert_not_awaited()
    elif use_partial_plan:
        planning.assert_called_once()
        assert job.status_code == "completed" and "部分加工要求待补充" in job.stage
        assert len(part.analysis["ai"]["operations"]) == 1
        saved = repo.save_inputs.await_args.args[3]
        assert len(saved) == 1 and saved[0]["process_id"] == str(candidate["id"])
        assert saved[0]["unit_hours"] == "0.1"
        assert part.analysis["pricing"]["missing"] == ["未覆盖加工要求：内孔珩磨缺少工艺"]
        quote.assert_awaited_once()
    else:
        assert job.status_code == "failed" and "工艺规划未完成" in job.stage
        assert part.analysis["ai"]["operations"] == []
        quote.assert_not_awaited()
        assert repo.save_inputs.await_args.args[3] == []


@pytest.mark.parametrize("valid",[True,False])
def test_edit_validates_selected_process_before_saving_canonical_binding(monkeypatch,valid):
    import asyncio
    from contextlib import asynccontextmanager
    from unittest.mock import AsyncMock
    from app.core.exceptions import AppException
    from app.modules.mes.cnc import service as module
    from app.modules.mes.cnc.models import CncPart
    from app.modules.mes.cnc.schemas import Operation,PartEdit
    from app.modules.mes.cnc.repository import MANAGE
    identifier=uuid4();part=CncPart(name="测试零件",quantity=1,org_id=uuid4(),version_no=1)
    row=dict(id=identifier,process_no="GY006",process_name="CNC4",processing_type_code="in_house",is_quality_required=False)
    repo=NS(part=AsyncMock(return_value=part),operations=AsyncMock(return_value=[]),save_inputs=AsyncMock())
    @asynccontextmanager
    async def session():yield NS(commit=AsyncMock())
    monkeypatch.setattr(module,"repo",repo);monkeypatch.setattr(module,"get_session_context",session)
    monkeypatch.setattr(module,"matching_catalog",AsyncMock(return_value=[row] if valid else []))
    monkeypatch.setattr(module.service,"part_data",AsyncMock(return_value={"id":str(part.id)}))
    body=PartEdit(name="测试零件",quantity=1,version_no=1,specs=Specs(),operations=[Operation(name="加工中心加工",process_id=identifier,process_no_snapshot="伪造编号",quote_rule_no="PRICE-CNC",unit_hours="0.1",hourly_rate=100)])
    if valid:
        asyncio.run(module.service.edit(part.id,body,NS(user_id=uuid4(),permissions=[MANAGE])))
        saved=repo.save_inputs.call_args.args[3][0]
        assert saved["name"]=="CNC4" and saved["process_id"]==str(identifier) and saved["process_no_snapshot"]=="GY006"
        assert saved["quote_rule_no"]=="PRICE-CNC" and saved["hourly_rate"]=="100"
    else:
        with pytest.raises(AppException):asyncio.run(module.service.edit(part.id,body,NS(user_id=uuid4(),permissions=[MANAGE])))
        repo.save_inputs.assert_not_called()


@pytest.mark.parametrize("mode", ["hourly", "external"])
@pytest.mark.parametrize("save_fails", [False, True])
def test_new_process_saves_archive_rule_and_binding_together(monkeypatch, mode, save_fails):
    import asyncio
    from contextlib import asynccontextmanager
    from unittest.mock import AsyncMock, Mock

    from app.core.exceptions import AppException
    from app.modules.mes.cnc import service as module
    from app.modules.mes.cnc.models import CncPart
    from app.modules.mes.cnc.repository import MANAGE, RULES
    from app.modules.mes.cnc.rules import NewQuoteProcess, RuleConfig
    from app.modules.mes.cnc.schemas import Operation

    part = CncPart(name="测试零件", quantity=2, org_id=uuid4(), version_no=1,
        analysis={"ai": {"uncovered_requirements": ["内孔需要珩磨"]}})
    process = NS(id=uuid4(), process_no="GY100", process_name="内孔珩磨")
    external = mode == "external"
    archive = dict(id=process.id, process_no=process.process_no, process_name=process.process_name,
        processing_type_code="outsourced" if external else "in_house")
    rule_set = NS(version_no=6)
    saved_id = uuid4()

    async def save_inputs(session, row, specs, operations, user):
        if save_fails:
            raise AppException("模拟持久化错误")
        assert row is part and not specs["is_requirements_confirmed"]
        return {operations[0]["id"]: str(saved_id)}

    repo = NS(part=AsyncMock(return_value=part), active=AsyncMock(return_value=None),
        rules=AsyncMock(return_value=(rule_set, RuleConfig())), operations=AsyncMock(return_value=[]),
        append_rule=Mock(), save_inputs=AsyncMock(side_effect=save_inputs))
    session = NS(commit=AsyncMock())

    @asynccontextmanager
    async def sessions():
        yield session

    monkeypatch.setattr(module, "repo", repo)
    monkeypatch.setattr(module, "get_session_context", sessions)
    monkeypatch.setattr(module, "matching_catalog", AsyncMock(return_value=[archive]))
    save_archive = AsyncMock(return_value=process)
    monkeypatch.setattr(module.archive_service, "save_in_session", save_archive)
    monkeypatch.setattr(module.service, "part_data", AsyncMock(return_value={"id": str(part.id)}))

    pricing = dict(mode="external", rate="2.5", price_unit_code="m2", minimum_unit=3) if external else dict(
        mode="hourly", hourly_rate=125, unit_hours="0.2")
    body = NewQuoteProcess(record_no="GY100", record_name="内孔珩磨", review_key="requirement:0",
        execution_kind_code="external" if external else "machine", pricing=pricing,
        part=dict(name="已编辑的零件名称", quantity=3, version_no=1,
                  specs={"is_requirements_confirmed": True}, operations=[]))
    user = NS(user_id=uuid4(), permissions=[MANAGE, RULES, "mes:archive:process:manage"])

    if save_fails:
        with pytest.raises(AppException, match="模拟持久化错误"):
            asyncio.run(module.service.create_process_and_bind(part.id, body, user))
        session.commit.assert_not_awaited()
        assert "process_review_bindings" not in part.analysis
    else:
        result = asyncio.run(module.service.create_process_and_bind(part.id, body, user))
        session.commit.assert_awaited_once()
        assert result["operation_id"] == str(saved_id)
        assert part.name == "已编辑的零件名称" and part.quantity == 3
        assert (part.version_no, rule_set.version_no) == (2, 7)

    assert save_archive.await_args.args[:2] == (session, "processes")
    assert save_archive.await_args.args[2]["org_id"] == part.org_id
    repo.rules.assert_awaited_once_with(session, user, RULES, lock=True, org_id=part.org_id)
    _, _, category, rule, index, _ = repo.append_rule.call_args.args
    assert category == ("external_processes" if external else "processes")
    assert rule.process_id == process.id and index == 0
    operation = repo.save_inputs.await_args.args[3][0]
    assert operation["process_id"] == str(process.id)
    assert operation["note"] == "内孔需要珩磨"
    assert operation["quote_rule_no"] == rule.id
    if external:
        assert operation["external_rate"] == "2.5" and operation["external_price_unit_code"] == "m2"
    else:
        assert operation["hourly_rate"] == "125" and operation["unit_hours"] == "0.2"
    if not save_fails:
        value = Operation.model_validate({**operation, "id": str(saved_id)})
        assert module.linked_review_operation(part.analysis, "requirement:0", [value]) == value
        assert module.linked_review_operation(part.analysis, "requirement:0", []) is None


def test_create_process_binding_is_only_available_to_explicit_workbench_action():
    from app.integrations.harness_api_policy import http_registry

    registry = http_registry()
    path = "/api/mes/cnc/parts/{part_id}/create-process-and-bind"
    assert ("POST", path) in registry.denied_routes
    assert registry.resolve("POST", path.replace("{part_id}", str(uuid4()))) is None
