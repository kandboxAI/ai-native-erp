"""巡查使用共享 HTTP 策略；检查周期与隐患办理保留专用限制。"""
from app.framework.ai_catalog import AiProvider


ELEVATOR_REVIEW_DENY_ROUTES = frozenset({
        ("DELETE", "/api/patrol/elevators/{elevator_id}"),
        ("GET", "/api/patrol/elevator-cycles/{row_id}"),
        ("GET", "/api/patrol/elevator-hazards/assignee-options"),
        ("GET", "/api/patrol/elevator-hazards/elevator-options"),
        ("GET", "/api/patrol/elevator-hazards/filter-options"),
        ("GET", "/api/patrol/elevator-hazards/source-options"),
        ("GET", "/api/patrol/elevator-hazards/{row_id}"),
        ("GET", "/api/patrol/elevator-records/mine/{record_id}"),
        ("GET", "/api/patrol/elevator-records/point-options"),
        ("GET", "/api/patrol/elevator-records/{record_id}"),
        ("GET", "/api/patrol/elevator-reports/options"),
        ("GET", "/api/patrol/elevators"),
        ("GET", "/api/patrol/elevators/location-options"),
        ("GET", "/api/patrol/elevators/manager-options"),
        ("POST", "/api/patrol/elevator-cycles"),
        ("POST", "/api/patrol/elevator-cycles/list"),
        ("POST", "/api/patrol/elevator-cycles/{row_id}/action"),
        ("POST", "/api/patrol/elevator-cycles/{row_id}/submit"),
        ("POST", "/api/patrol/elevator-hazards"),
        ("POST", "/api/patrol/elevator-hazards/list"),
        ("POST", "/api/patrol/elevator-hazards/{row_id}/action"),
        ("POST", "/api/patrol/elevator-hazards/{row_id}/sources"),
        ("POST", "/api/patrol/elevator-records/check-in"),
        ("POST", "/api/patrol/elevator-records/list"),
        ("POST", "/api/patrol/elevator-records/mine"),
        ("POST", "/api/patrol/elevator-records/{record_id}/void"),
        ("POST", "/api/patrol/elevator-reports/monthly"),
        ("POST", "/api/patrol/elevator-reports/safety-monthly"),
        ("POST", "/api/patrol/elevators"),
        ("PUT", "/api/patrol/elevator-cycles/{row_id}"),
        ("PUT", "/api/patrol/elevators/{elevator_id}"),
})


PROVIDER = AiProvider(
    domain="patrol", resources=(), metadata_key="shared_patrol",
    inherit_http_policy=True, deny_routes=ELEVATOR_REVIEW_DENY_ROUTES,
)
