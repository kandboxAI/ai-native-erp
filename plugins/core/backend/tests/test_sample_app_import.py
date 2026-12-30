"""经营组织选择权限。"""
import asyncio
from uuid import uuid4

import pytest
from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.modules.mini.api import business_user


async def _selecting_another_org_requires_access_and_does_not_mutate_user():
    own, other = uuid4(), uuid4()
    user = AuthenticatedUser(auth_user_id=uuid4(), tenant_id=uuid4(), tenant_no="test", tenant_schema="t_test", user_id=uuid4(), org_id=own,
                             permission_scopes={"mini:access": "organization"})
    with pytest.raises(AppException):
        await business_user(user=user, org_id=other)
    user.org_ids = [own, other]
    selected = await business_user(user=user, org_id=other)
    assert selected.selected_org_id == other
    assert selected.user is user
    assert user.org_id == own


def test_selecting_another_org_requires_access_and_does_not_mutate_user():
    asyncio.run(_selecting_another_org_requires_access_and_does_not_mutate_user())
