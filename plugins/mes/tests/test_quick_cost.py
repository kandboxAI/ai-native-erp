"""快速识别和按面积计价的离线回归，不访问业务库或外部模型。"""
import asyncio
from contextlib import asynccontextmanager
import json
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest
from pydantic import SecretStr, ValidationError

from app.framework.db.tenant import use_tenant_schema
from app.modules.mes.cnc import ai, worker
from app.modules.mes.cnc.models import CncPart, CncAnalysisJob
from app.modules.mes.cnc.quick import quick_summary
from app.modules.mes.quotation_schemas import ProcessCost
from app.modules.mes.quotation_service import calculate_manual_cost


def test_quick_only_calls_extraction(monkeypatch, tmp_path):
    (tmp_path / "page.png").write_bytes(b"test")
    monkeypatch.setattr(ai, "settings", lambda: NS(ai_base_url="https://invalid.example", ai_model="offline",
        ai_api_key=SecretStr("offline"), ai_request_timeout=10, ai_total_timeout=30,
        ai_image_max_mb=32, ai_request_max_mb=47))
    monkeypatch.setattr(ai, "plan_operations", lambda *a: pytest.fail("不应规划工艺"))
    def request(*a, **kwargs):
        assert kwargs["stage"] == "ai.extract"
        prompt = kwargs["json"]["messages"][0]["content"][0]["text"]
        assert "area_mm2" in prompt and "AIOperation" not in prompt
        data = json.dumps({"operations": [{"name": "ignore"}], "facts": [
            dict(key=k, value=v, bbox=[0, 0, 1, 1], page=1) for k, v in [
                ("area_mm2", "25000"), ("weight_kg", "0.8"), ("material", "AlSi12"),
                ("length_mm", "122.5"), ("width_mm", "80"), ("height_mm", "45"), ("treatment", "氧化")]]})
        return NS(raise_for_status=lambda: None, json=lambda: {"choices": [
            {"finish_reason": "stop", "message": {"content": data}}]})
    monkeypatch.setattr(ai, "cloud_request", request)
    result = ai.extract_requirements({"documents": [{"pages": [{"text": "", "image": "page.png"}]}]},
                                     tmp_path, quick=True)
    assert not result["operations"] and result["planning_status"] == "skipped"
    data = quick_summary({"ai": result})
    assert data["area_mm2"] == 25000 and data["stock_mm"] == [130, 85, 50]
    assert data["weight_kg"] == 0.8 and data["material"] == "AlSi12" and data["treatment"] == "氧化"


def test_quick_geometry_and_conflict():
    result = {"geometry": dict(units="mm", bounds=[144.5,149,149], area_mm2=144684.734304,
                               volume_mm3=344026.883689),
              "cad_material": dict(name="AL", density_kg_m3=2700),
              "ai": {"facts": [dict(key="weight_kg", value=v) for v in ["3", "4"]] +
                              [dict(key="area_mm2", value="3000"), dict(key="length_mm", value="100")]}}
    data = quick_summary(result)
    assert data["stock_mm"] == [150,155,155] and data["density"] == 2.7
    assert data["drawing_bounds"] == [100, None, None] and data["bounds"] == [144.5, 149, 149]
    assert any("包围盒" in warning for warning in data["warnings"])
    assert "weight_kg" not in data and data["warnings"]
    assert data["area_mm2"] == 144684.734304 and data["volume_mm3"] == 344026.883689
    result["geometry"]["preview_only"] = True
    data = quick_summary(result)
    assert "density" not in data and "volume_mm3" not in data and "stock_mm" not in data
    assert data["area_mm2"] == 3000


@pytest.mark.parametrize("drawing", [True, False])
def test_quick_queue_skips_catalog_and_quote(monkeypatch, tmp_path, drawing):
    part = CncPart(name="test", quantity=1, org_id=uuid4(), version_no=1)
    job = CncAnalysisJob(part_id=part.id, org_id=part.org_id, auth_user_id=uuid4(), is_use_ai=drawing)
    part.analysis = {"mode": "quick", "quick_job": str(job.id)}
    session = NS(commit=AsyncMock(), flush=AsyncMock())

    @asynccontextmanager
    async def context():
        yield session
    repo = NS(is_ready=AsyncMock(return_value=True), claim=AsyncMock(return_value=job),
              part=AsyncMock(return_value=part), files=AsyncMock(return_value=[]), job=AsyncMock(return_value=job))
    monkeypatch.setattr(worker, "repo", repo)
    monkeypatch.setattr(worker, "get_session_context", context)
    monkeypatch.setattr(worker, "is_plugin_enabled_for_schema", AsyncMock(return_value=True))
    monkeypatch.setattr(worker, "current_actor", AsyncMock(return_value=NS(user_id=uuid4())))
    monkeypatch.setattr(worker, "files", NS(list_for_business=AsyncMock(return_value=[])))
    monkeypatch.setattr(worker, "settings", lambda: NS(storage=tmp_path, analysis_timeout_seconds=10,
        quick_provider="qwen", quick_paddle_fallback=False, qwen_api_key=SecretStr("offline"),
        qwen_model="qwen4-max", qwen_base_url="https://qwen.invalid/v1",
        paddleocr_poll_timeout=10, ai_total_timeout=10))
    monkeypatch.setattr(worker, "mark", AsyncMock())
    monkeypatch.setattr(worker, "parse_inputs", AsyncMock(return_value=dict(documents=[{}] if drawing else [],
        warnings=[], geometry=dict(units="mm", area_mm2=50000, volume_mm3=6000, bounds=[10,20,30]))))
    extract = Mock(return_value={"status": "completed", "facts": [], "warnings": []})
    monkeypatch.setattr(worker, "extract_requirements", extract)
    monkeypatch.setattr(worker, "matching_catalog", AsyncMock())
    monkeypatch.setattr(worker.service, "make_quote", AsyncMock())
    with use_tenant_schema("t_test"):
        asyncio.run(worker.run_pending())
    assert job.status_code == "completed"
    assert part.analysis["quick_data"]["area_mm2"] == 50000
    assert part.analysis["artifact_job"] == str(job.id)
    assert extract.call_count == int(drawing)
    if drawing:
        assert extract.call_args.kwargs["quick"] and extract.call_args.kwargs["qwen"]
        assert "geometry" not in extract.call_args.args[0]
    worker.matching_catalog.assert_not_called()
    worker.service.make_quote.assert_not_called()


@pytest.mark.parametrize("failed", ["drawing", "model", None])
def test_automatic_inputs_separate_drawing_and_geometry(monkeypatch, tmp_path, failed):
    from app.modules.mes.quotation_recognition import parse_sources
    async def parse(job, manifest, output, config):
        assert len(manifest["files"]) == 1
        drawing = manifest["files"][0]["name"].endswith(".png")
        if failed == ("drawing" if drawing else "model"):
            raise ValueError("invalid")
        return {"documents":[{"pages":[]}]} if drawing else {"geometry":{"area_mm2":4000}}
    monkeypatch.setattr(worker, "parse_inputs", parse)
    data, cloud_records = asyncio.run(parse_sources(NS(id=uuid4()), [
        {"name":"main.stp"}, {"name":"front.png"}], tmp_path, NS()))
    assert (data.get("geometry") is not None) == (failed != "model")
    assert bool(data["documents"]) == (failed != "drawing")
    assert bool(data.get("source_warnings")) == bool(failed)
    assert cloud_records == ([] if failed == "drawing" else [{"name":"front.png"}])


def test_surface_per_piece_and_overrides():
    cost = ProcessCost(mode="process", parameters=dict(surface_area_mm2="144684.734304", surface_rate_per_m2="100"),
        rows=[dict(quantity=100, costs={}), dict(quantity=250, costs={"surface":0,"cnc3":2}),
              dict(quantity=1000, costs={"surface":8})])
    assert [r["unit_price"] for r in calculate_manual_cost(cost)["rows"]] == ["14.47", "2.00", "8.00"]
    with pytest.raises(ValidationError):
        ProcessCost(mode="process", parameters=dict(surface_rate_per_m2="100"), rows=[dict(quantity=1, costs={})])
