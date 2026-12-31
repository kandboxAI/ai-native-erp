"""询价快识别的离线协议与切换测试，不读取真实图纸或调用外部服务。"""

import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest
from pydantic import SecretStr

from app.modules.mes.cnc import ai, worker, observability
from app.modules.mes.cnc.config import Settings, quick_providers
from app.modules.mes.cnc.drafts import analysis_plan
from app.modules.mes.cnc.schemas import AnalysisRequest


@pytest.fixture
def config(monkeypatch):
    config = Settings.model_construct(
        qwen_api_key=SecretStr("test-qwen-key"), qwen_base_url="https://qwen.invalid/v1",
        ai_api_key=SecretStr("test-ai-key"), paddleocr_access_token=SecretStr("test-ocr-token"),
    )
    for module in (ai, worker, observability):
        monkeypatch.setattr(module, "settings", lambda: config)
    return config


@pytest.mark.parametrize("recover", [True, False])
def test_quick_rate_limit_retries_same_batch(config, monkeypatch, tmp_path, recover):
    (tmp_path / "p.png").write_bytes(b"offline")
    calls, delays = [], []
    def respond(client, method, url, **kwargs):
        calls.append(kwargs["fields"]["pages"])
        request = httpx.Request(method, url)
        if len(calls) == 1 or not recover:
            return httpx.Response(429, request=request, headers={"Retry-After":"3"})
        return httpx.Response(200, request=request, json={"choices":[
            {"finish_reason":"stop", "message":{"content":'{"facts":[]}'}}]})
    monkeypatch.setattr(ai, "cloud_request", respond)
    monkeypatch.setattr(ai.time, "sleep", delays.append)
    pages = [dict(image="p.png", text="") for _ in range(3)]
    result = ai.extract_requirements({"documents":[dict(pages=pages)]}, tmp_path, quick=True, qwen=True)
    assert calls == [[1,2,3]] * (2 if recover else 3)
    assert 3 <= delays[0] < 4
    if not recover:
        assert 4 <= delays[1] < 5 and result["fallback_reasons"] == ["api_error"]
    else:
        assert result["status"] == "completed" and not result.get("fallback_reasons")


def test_quick_routes_and_authorization(config):
    auto = AnalysisRequest(cloud_allowed=True)
    assert quick_providers(config) == ("qwen", "paddle")
    assert config.qwen_model == "qwen4-max"
    assert observability.safe_text("test-qwen-key") == "[REDACTED]"
    assert not analysis_plan({"pdf"}, auto, config)["use_ocr"]
    assert not analysis_plan({"pdf"}, auto, config, quick=True)["use_ocr"]
    with pytest.raises(ValueError, match="确认"):
        analysis_plan({"pdf"}, AnalysisRequest(), config, quick=True)
    assert not analysis_plan({"step"}, AnalysisRequest(mode="local"), config, quick=True)["use_ai"]
    config.quick_provider = "paddle"
    assert quick_providers(config) == ("paddle",)
    config.quick_provider = "qwen"
    config.qwen_api_key = SecretStr("")
    assert not quick_providers(config)
    config.quick_paddle_fallback = False
    assert not quick_providers(config)
    with pytest.raises(ValueError, match="百炼"):
        analysis_plan({"pdf"}, auto, config, quick=True)


def test_gpt_requires_own_key_only_for_full_plan(config):
    config.plan_provider = "gpt"
    config.plan_fallback_provider = "off"
    auto = AnalysisRequest(cloud_allowed=True)
    with pytest.raises(ValueError, match="gpt"):
        analysis_plan({"pdf"}, auto, config)
    assert analysis_plan({"pdf"}, auto, config, quick=True)["use_ai"]
    config.openai_api_key = SecretStr("test-gpt-key")
    config.ai_api_key = SecretStr("")
    assert observability.safe_text("test-gpt-key") == "[REDACTED]"
    assert analysis_plan({"pdf"}, auto, config) == dict(use_ai=True, use_ocr=False)


def test_high_resolution_request_and_fact_validation(config, monkeypatch, tmp_path):
    config.qwen_model = "qwen3.8-flash"
    config.ai_api_key = config.paddleocr_access_token = SecretStr("")
    assert quick_providers(config) == ("qwen",)
    (tmp_path / "drawing.png").write_bytes(b"offline")
    page = dict(image="drawing.png", text="AL6061-T6", detail_views=[
        dict(id="v1", label="标题栏", rotation_degrees=0, image="drawing.png", bbox=[0.5, 0.5, 1, 1])])
    calls = []

    def respond(client, method, url, **kwargs):
        calls.append(url)
        assert kwargs["headers"]["Authorization"] == "Bearer test-qwen-key"
        payload = kwargs["json"]
        assert payload["model"] == config.qwen_model and not payload["enable_thinking"]
        assert payload["vl_high_resolution_images"] and "thinking" not in payload
        content = payload["messages"][0]["content"]
        assert [c["image_url"]["detail"] for c in content if "image_url" in c] == ["high", "high"]
        assert "AL6061-T6" in str(content)
        facts = [dict(key=key, value=value, page=p, bbox=[0.5, 0.5, 1, 1])
                 for key, value, p in [("material", "AL6061-T6", 1), ("weight_kg", "0.32", 1),
                                       ("length_mm", "200", 2)]]
        return httpx.Response(200, request=httpx.Request(method, url), json={"choices": [
            {"finish_reason": "stop", "message": {"content": json.dumps(dict(facts=facts))}}]})

    monkeypatch.setattr(ai, "cloud_request", respond)
    result = ai.extract_requirements({"documents": [{"pages": [page]}]}, tmp_path, quick=True, qwen=True)
    assert calls == ["https://qwen.invalid/v1/chat/completions"]
    assert result["planning_status"] == "skipped"
    data = worker.quick_summary({"ai": result})
    assert data["material"] == "AL6061-T6" and data["weight_kg"] == 0.32
    assert "bounds" not in data and data["warnings"]


def test_conflicting_weight_and_material_are_not_filled():
    facts = [dict(key="weight_kg", value="320"), dict(key="material", value="A"),
             dict(key="material", value="B"), dict(key="heat_treatment", value="T6")]
    data = worker.quick_summary(dict(ai=dict(facts=facts), documents=[
        dict(pages=[dict(text="Net weight: 0.32 kg")])]))
    assert "weight_kg" not in data and "material" not in data
    assert data["heat_treatment"] == "T6" and len(data["warnings"]) == 2


@pytest.mark.parametrize("scenario", ["ok", "empty", "planning_error"])
def test_full_assessment_five_pages(config, monkeypatch, tmp_path, scenario):
    (tmp_path / "p.png").write_bytes(b"offline")
    pages = [dict(image="p.png", text="", number=i) for i in range(1, 6)]
    result = dict(documents=[dict(pages=pages)], geometry={"bounds": [12, 14, 18]}, warnings=[])
    calls = []

    async def invoke(key, fn, *args, **kwargs):
        kwargs.pop("progress_file", None)
        if fn is worker.cloud_ocr:
            calls.append("ocr")
            return {}
        return fn(*args, **kwargs)

    def respond(client, method, url, **kwargs):
        qwen = url.startswith(config.qwen_base_url)
        calls.append(("qwen" if qwen else "legacy", kwargs["fields"]["pages"]))
        if qwen:
            assert "CAD 几何事实" not in str(kwargs["json"])
        facts = [] if qwen and scenario == "empty" else [
            dict(key="material", value="AL6061", page=kwargs["fields"]["pages"][0], bbox=[0, 0, 1, 1])]
        return httpx.Response(200, request=httpx.Request(method, url), json={"choices": [
            {"finish_reason": "stop", "message": {"content": json.dumps(dict(facts=facts, operations=[]))}}]})

    def plan(client, data, analysis, cfg, *args):
        assert cfg.ai_api_key == config.ai_api_key and analysis["geometry"] == result["geometry"]
        calls.append("plan")
        if scenario == "planning_error":
            raise ValueError("offline")
        return dict(operations=[], process_assessments=[], warnings=[])

    monkeypatch.setattr(worker, "mark", AsyncMock())
    monkeypatch.setattr(worker, "run_cancellable", invoke)
    monkeypatch.setattr(ai, "cloud_request", respond)
    monkeypatch.setattr(ai, "plan_operations", plan)
    data = asyncio.run(worker.assess_drawing("id", result, tmp_path, [], quick_providers(config)))
    expected = [("qwen", [1, 2, 3]), ("qwen", [4, 5])]
    assert sorted(calls[:2]) == expected[:2]
    assert calls[2:] == [*expected[2:], "plan"]
    assert data["planning_status"] == ("failed" if scenario == "planning_error" else "completed")


def test_five_concurrent_vision_batches(config, monkeypatch, tmp_path):
    from contextlib import nullcontext
    from threading import Barrier

    assert config.vision_concurrency == 5
    monkeypatch.setattr(ai.httpx, "Client", nullcontext)
    (tmp_path / "p.png").write_bytes(b"offline")
    pages = [dict(image="p.png", text="") for _ in range(15)]
    barrier = Barrier(5, timeout=5)

    def respond(client, method, url, **kwargs):
        numbers = kwargs["fields"]["pages"]
        barrier.wait()
        facts = [dict(key="material", value="AL6061", page=n, bbox=[0, 0, 1, 1]) for n in numbers]
        return httpx.Response(200, request=httpx.Request(method, url), json={"choices": [{
            "finish_reason": "stop", "message": {"content": json.dumps(dict(facts=facts))},
        }]})

    monkeypatch.setattr(ai, "cloud_request", respond)
    monkeypatch.setattr(ai, "plan_operations", lambda *args: dict(operations=[], process_assessments=[], warnings=[]))
    result = ai.extract_requirements(dict(documents=[dict(pages=pages)]), tmp_path, qwen=True)
    assert [fact["page"] for fact in result["facts"]] == list(range(1, 16))


def test_parallel_retry_and_cache(config, monkeypatch, tmp_path):
    from threading import Barrier
    from contextlib import nullcontext

    monkeypatch.setattr(ai.httpx, "Client", nullcontext)
    monkeypatch.setattr(ai.vision, "_cache", ai.vision.OrderedDict())
    (tmp_path / "p.png").write_bytes(b"offline")
    pages = [dict(image="p.png", text="") for _ in range(6)]
    barrier = Barrier(2, timeout=5)
    calls, plans = [], []

    def respond(client, method, url, **kwargs):
        numbers = kwargs["fields"]["pages"]
        calls.append(numbers)
        assert kwargs["json"]["max_tokens"] == (12000 if len(numbers) == 3 else 6000)
        if len(numbers) == 3 and not plans:
            barrier.wait()
        facts = [dict(key="material", value="AL6061", page=n, bbox=[0, 0, 1, 1]) for n in numbers]
        return httpx.Response(200, request=httpx.Request(method, url), json={"choices": [{
            "finish_reason": "length" if numbers == [1, 2, 3] and not plans else "stop",
            "message": {"content": json.dumps(dict(facts=facts))},
        }]})

    def plan(client, data, *args):
        assert [f["page"] for f in data["facts"]] == list(range(1, 7))
        plans.append(True)
        return dict(operations=[], process_assessments=[], warnings=[])

    monkeypatch.setattr(ai, "cloud_request", respond)
    monkeypatch.setattr(ai, "plan_operations", plan)

    def run(scope):
        calls.clear()
        ai.extract_requirements(dict(documents=[dict(pages=pages)]), tmp_path,
                                qwen=True, vision_scope=scope)
        return sorted(calls)

    scope = ("tenant", "org", "user")
    assert run(scope) == [[1], [1, 2, 3], [2], [3], [4, 5, 6]]
    assert run(scope) == [[1, 2, 3]]
    assert run(scope) == []
    for other in (("new", "org", "user"), ("tenant", "new", "user"), ("tenant", "org", "new")):
        assert len(run(other)) == 2
    config.vision_cache_seconds = 0
    assert len(run(scope)) == 2
    assert len(plans) == 7


def test_all_detail_views_and_tolerance_prompt(config, tmp_path):
    (tmp_path / "p.png").write_bytes(b"offline")
    views = [dict(image="p.png", label="分区放大", id=f"view-{i}", rotation_degrees=0,
                  bbox=[i / 4, 0, (i + 1) / 4, 1]) for i in range(4)]
    views.append(dict(views[0], id="rotated", rotation_degrees=90))
    page = dict(image="p.png", text="M6", detail_views=views)
    page["tokens"] = [dict(text="M6", bbox=[x, 0, x + .01, .1]) for x in [.3, .6] * 13]
    content = ai.build_content({}, tmp_path, [page], 3, config, facts_only=True)
    assert sum("image_url" in c for c in content) == 6
    assert "key=tolerance" in content[0]["text"] and "复合框" in content[0]["text"]
    index = ai.evidence_index([page], 3)
    for i, view in enumerate(views, 1):
        alias = f"p4-v{i}"
        assert alias in str(content) and index[alias][1]["id"] == view["id"]


def test_tolerance_checks_by_page_and_occurrence():
    pages = [{"text": text} for text in (
        "0.2 A B C\n0.2 A B C", "0.02 J\n0.02 K", "5±0,05", "", "0.15 M N P", "3 +0.003 -0.009",
    )]
    facts = [dict(page=i, key="tolerance", value=v) for i, v in enumerate((
        "位置度 Ø0.20 | A | B | C", "垂直度 Ø0.02 J；位置度 Ø0.02 L", "5±0.05",
        "Ra 3.2", "位置度 Ø0.15 Ⓜ | N | P", "Ø3 +0.003",
    ), 1)]
    facts[2]["key"] = "requirement"
    result = dict(facts=facts, failed_pages=[], evidence_issues=[])
    checks = {v["page"]: "".join(v["reasons"]) for v in ai.vision.drawing_checks(pages, result)}
    assert "1 处标注未匹配" in checks[1]
    assert "0.02 K" in checks[2]
    assert "仅在制造要求" in checks[3] and "疑似漏项" not in checks[3]
    assert "文字层" in checks[4] and 5 not in checks
    assert "-0.009" in checks[6]
    assert "合并" in checks[2]
    assert list(ai.vision._marks("Ø3+0.003/-0.009\n- 0")) == ["+0.003", "-0.009"]


def test_title_block_requires_general_tolerance_and_roughness():
    pages = [{"text": "TOLERANCES UNLESS OTHERWISE STATED 0.2\nROUGHNESS 3.2"}]
    result = dict(facts=[dict(page=1, key="tolerance", value="位置度 Ø0.2 A")],
                  failed_pages=[], evidence_issues=[])
    reasons = "".join(ai.vision.drawing_checks(pages, result)[0]["reasons"])
    assert "未注公差" in reasons and "粗糙度" in reasons
    result["facts"].extend(dict(page=1, key="tolerance", value=v) for v in ("未注公差 ±0.2", "Ra 3.2"))
    assert not ai.vision.drawing_checks(pages, result)


def test_missing_pages_and_invalid_evidence():
    result = dict(facts=[dict(page=3, key="material", value="AL6061")],
                  failed_pages=[1], evidence_issues=[dict(page=3, reason="unknown_id")])
    checks = ai.vision.drawing_checks([{"text": "AL6061"}] * 3, result)
    assert "失败" in checks[0]["reasons"][0]
    assert "没有提取" in checks[1]["reasons"][0]
    assert "无效" in checks[2]["reasons"][0]


@pytest.mark.parametrize("scenario", ["success", "timeout", "empty", "partial", "disabled", "cancel"])
def test_quick_fallback(config, monkeypatch, tmp_path, scenario):
    config.quick_paddle_fallback = scenario != "disabled"
    calls = []
    monkeypatch.setattr(worker, "mark", AsyncMock())

    async def invoke(key, fn, payload, *args, **kwargs):
        if fn is worker.cloud_ocr:
            calls.append("ocr")
            return {"warnings": []}
        assert "geometry" not in payload and kwargs["quick"]
        calls.append("qwen" if kwargs["qwen"] else "ai")
        if kwargs["qwen"] and scenario in {"timeout", "disabled"}:
            raise httpx.ReadTimeout("offline")
        if scenario == "cancel":
            raise worker.AnalysisCancelled()
        if kwargs["qwen"] and scenario == "empty":
            return dict(status="completed", facts=[], warnings=[])
        return dict(status="partial" if scenario == "partial" and kwargs["qwen"] else "completed",
                    facts=[dict(key="material", value="A" if kwargs["qwen"] else "B")], warnings=[])

    monkeypatch.setattr(worker, "run_cancellable", invoke)
    result = dict(documents=[{"pages": [{}]}], warnings=[], geometry=dict(units="mm", area_mm2=100))
    task = worker.extract_documents("job", result, tmp_path, [], use_ai=True, use_ocr=False, quick=True)
    if scenario == "cancel":
        with pytest.raises(worker.AnalysisCancelled):
            asyncio.run(task)
        assert calls == ["qwen"]
        return
    asyncio.run(task)
    fallback = scenario == "timeout"
    assert calls == (["qwen", "ocr", "ai"] if fallback else ["qwen"])
    assert result["quick_data"]["area_mm2"] == 100
    assert result["quick_data"].get("material") == ("B" if fallback else None if scenario in {"disabled", "empty"} else "A")


@pytest.mark.parametrize("case", ["invalid", "missing", "http", "timeout", "empty", "filtered", "local"])
def test_route_only_on_provider_failure(config, monkeypatch, tmp_path, case):
    calls, logs = [], []
    (tmp_path / "p.png").write_bytes(b"offline")
    def respond(client, method, url, **kwargs):
        request = httpx.Request(method, url)
        if case == "timeout":
            raise httpx.ReadTimeout("test")
        if case == "http":
            return httpx.Response(503, request=request)
        facts = [dict(key=k, value=v, page=1, bbox=[0,0,1,1]) for k,v in (
            ("material", "private-a"), ("material", "private-b"), ("drawing_number", "private-c"))]
        content = {"invalid": "{", "missing": "{}"}.get(case, json.dumps({"facts": facts if case == "filtered" else []}))
        return httpx.Response(200, request=request, json={"choices": [
            {"finish_reason": "stop", "message": {"content": content}}]})
    async def invoke(key, fn, *args, **kwargs):
        kwargs.pop("progress_file", None)
        if fn is worker.cloud_ocr:
            calls.append("ocr")
            return {}
        if not kwargs["qwen"]:
            return dict(status="completed", facts=[], warnings=[])
        if case == "local":
            raise OSError("local")
        return fn(*args, **kwargs)
    monkeypatch.setattr(worker, "mark", AsyncMock())
    monkeypatch.setattr(worker, "event", lambda name, **data: logs.append((name, data)))
    monkeypatch.setattr(worker, "run_cancellable", invoke)
    monkeypatch.setattr(ai, "cloud_request", respond)
    result = dict(documents=[dict(pages=[dict(image="p.png", text="")])], warnings=[])
    asyncio.run(worker.extract_documents("id", result, tmp_path, [], use_ai=True, use_ocr=False, quick=True))
    reason = {"invalid":"invalid_response", "missing":"invalid_response", "http":"api_error", "timeout":"timeout"}.get(case)
    assert calls == (["ocr"] if reason else [])
    assert [item["reasons"] for name,item in logs if name == "quick.fallback"] == ([[reason]] if reason else [])
    assert "private-" not in str(logs)
    if case == "filtered":
        assert logs[-1][1]["rejected"] == {"multiple_values":["material"], "not_cost_field":["drawing_number"]}
