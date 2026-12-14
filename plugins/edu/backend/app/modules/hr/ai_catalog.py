"""本模块审核过的 AI 查询字段与语义定义；新增字段默认不开放。"""

from pathlib import Path

from app.framework.ai_catalog import AiProvider, AiQueryResourceDef

READ_FIELDS = {'hr_employee': ('id',
                 'org_id',
                 'employee_type_code',
                 'employment_status_code',
                 'highest_education_code',
                 'title_series_code',
                 'title_level_code'),
 'hr_position_assignment': ('id',
                            'org_id',
                            'employee_id',
                            'department_id',
                            'position_id',
                            'is_primary',
                            'valid_from',
                            'valid_to',
                            'change_reason_code')}

PERMISSIONS = {'hr_employee': 'hr_employee:list', 'hr_position_assignment': 'hr_employee:list'}

PROVIDER = AiProvider(
    domain='hr',
    metadata_key="shared_hr",
    resources=tuple(AiQueryResourceDef(name, PERMISSIONS[name], fields) for name, fields in READ_FIELDS.items()),
    semantics_path=Path(__file__).with_name("ai_semantics.json"),
)
