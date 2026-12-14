"""Education-owned compatibility policies for dynamic entity HTTP routes."""
from typing import Any
from app.integrations.harness_query_repository import RESOURCES
from app.framework.model_data_protection import OutputRules, filter_result
from .repository import ENTITY_SPECS
from app.integrations.harness_schema_catalog import resource_descriptions

def _education_resource(body: Any) -> str | None:
    if not isinstance(body, dict) or not isinstance(body.get("entity"), str):
        return None
    return body["entity"] if body["entity"] in ENTITY_SPECS else None

def _education_list(body: Any, response: Any) -> dict[str, Any] | None:
    resource = _education_resource(body)
    if resource is None or not isinstance(response, dict):
        return None
    rows = response.get("list")
    if not isinstance(rows, list) or len(rows) > 200 or any(not isinstance(row, dict) for row in rows):
        return None
    if resource == "student":
        response = {**response, "list": [
            {key: value for key, value in row.items() if key not in {"ethnicity_code", "native_place"}}
            for row in rows
        ]}
    try:
        return filter_result(response, OutputRules())
    except ValueError:
        # 动态接口沿用专用投影器的失败返回，容量超限时不发布部分结果。
        return None

READ_ROUTES = {("POST", "/api/education/list"): (_education_list, "education:list")}
WRITE_ROUTES = {
 ("POST", "/api/education/save"): ("education:create", "education:update", "student:create", "student:update", "attendance:create", "attendance:update"),
 ("POST", "/api/education/delete"): ("education:delete", "student:delete", "attendance:delete"),
}
READ_VALIDATORS = {("POST", "/api/education/list"): lambda body: _education_resource(body) is not None}
def entity_metadata():
 return {"entities": {spec.api_entity: list(spec.ai_fields) for spec in RESOURCES.values() if spec.api_entity is not None},
         "entity_descriptions": {spec.api_entity: value for spec in RESOURCES.values() if spec.api_entity is not None if (value := resource_descriptions(spec))}}
READ_METADATA = {("POST", "/api/education/list"): entity_metadata}
