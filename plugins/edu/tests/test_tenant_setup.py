"""覆盖应用管理开通 EDU 时使用的参数初始化与默认审批模板。"""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock
from uuid import uuid4

import pytest

from app.modules.canteen import tenant_setup
from app.modules.canteen.ingredient_analysis import SETTING_KEY
from app.modules.canteen.schemas import IngredientAnalysisSettings
from app.modules.education.workflow_defaults import BUILTIN_DEFINITIONS, DEFAULT_DESIGNS
from app.modules.workflow.definition.service import compile_and_validate


def test_canteen_setup_only_inserts_a_missing_parameter():
    actor_id = uuid4()
    rows = Mock()
    rows.all.side_effect = [[], [SETTING_KEY]]
    session = SimpleNamespace(exec=AsyncMock(return_value=rows), add=Mock(), flush=AsyncMock())
    ctx = SimpleNamespace(admin_user_id=actor_id)

    asyncio.run(tenant_setup.setup_tenant(session, ctx))
    asyncio.run(tenant_setup.setup_tenant(session, ctx))

    assert session.add.call_count == 1
    setting = session.add.call_args.args[0]
    assert setting.setting_key == SETTING_KEY
    assert setting.value_type_code == "json"
    assert setting.created_by == setting.updated_by == actor_id
    assert IngredientAnalysisSettings.model_validate_json(setting.setting_value) == IngredientAnalysisSettings()


@pytest.mark.parametrize("business_type", [item["business_type_code"] for item in BUILTIN_DEFINITIONS])
def test_builtin_workflow_can_compile_for_new_tenant(business_type):
    compile_and_validate(DEFAULT_DESIGNS[business_type](), business_type)
