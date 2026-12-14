"""巡查统一投影和独立隐患台账的服务端排序声明。"""
from app.framework.db.list_sorting import ListSortPolicy

LIST_SORT_POLICIES = (
    ListSortPolicy("POST", "/api/patrol/inspection-records/list", fields=frozenset({
        "inspection_date", "recorded_at", "inspection_kind", "location_name", "elevator_name",
        "inspector_name", "result_code", "status_code", "hazard_count",
    })),
    ListSortPolicy("POST", "/api/patrol/elevator-hazards/list", fields=frozenset({
        "elevator_name", "description", "risk_level_code", "discovered_on", "discoverer_name", "created_at",
    }), aliases=(("elevator_name", "elevator_name_snapshot"), ("discoverer_name", "discoverer_name_snapshot"))),
)
