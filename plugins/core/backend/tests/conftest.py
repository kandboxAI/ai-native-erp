"""Knowledge tests compile their HTTP contracts into isolated temporary artifacts."""
import json
import pytest


@pytest.fixture(scope="module", autouse=True)
def isolated_knowledge_http_catalog(request, tmp_path_factory):
    if not request.module.__name__.startswith("test_knowledge"):
        yield
        return
    from app.integrations import harness_http_catalog, harness_http_cli
    from app.integrations.harness_artifacts import artifact_path
    directory = tmp_path_factory.mktemp("knowledge-http")
    for owner, document in harness_http_cli.partition_snapshot(harness_http_cli.snapshot(), ["knowledge"]).items():
        path = artifact_path(directory, owner)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(harness_http_catalog, "CATALOG_DIR", directory)
        yield
