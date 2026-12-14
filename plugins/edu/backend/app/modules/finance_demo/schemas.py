"""演示台账的动态字段契约；仅接收各实体声明的列，金额使用Decimal。"""
from datetime import date, time
from decimal import Decimal
from functools import lru_cache
from uuid import UUID
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, condecimal, create_model

from .specs import SPECS


class ListQuery(BaseModel):
    model_config = ConfigDict(extra='forbid')
    entity: str
    page: int = Field(default=1, ge=1)
    page_size: int = Field(default=10, ge=1, le=200)
    keyword: str = Field(default='', max_length=100)
    filters: dict = Field(default_factory=dict)
    dashboard_metric_key: Literal['expense', 'budget', 'asset'] | None = None
    dashboard_year: int | None = Field(default=None, ge=1900, le=2200)


class SaveRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    entity: str
    values: dict


class DeleteRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    entity: str
    id: UUID
    expected_updated_at: str | None = None


@lru_cache
def values_model(entity: str, child: str | None = None):
    spec = SPECS[entity]
    group = next(c for c in spec['children'] if c['prop'] == child) if child else spec
    fields = {}
    for f in group['fields']:
        if f.get('virtual'):
            continue
        typ = {'str': str, 'int': int, 'bool': bool, 'uuid': UUID, 'date': date, 'time': time,
               'decimal': condecimal(max_digits=18, decimal_places=2, allow_inf_nan=False)}[f['type']]
        default = f['default']
        required = f['required'] and default is None
        if f['name'] == 'document_no':
            required = False
        if not required and default is None:
            typ = typ | None
        fields[f['name']] = (typ, Field(default=... if required else default,
            **({'max_length': 256} if f['type'] == 'str' else {})))
    return create_model(group['model'] + 'Values', __config__=ConfigDict(extra='forbid', validate_default=True), **fields)
