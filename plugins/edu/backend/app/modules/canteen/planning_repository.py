"""租户及操作者隔离的短期计算任务、优化预览存储。"""
from __future__ import annotations

import hashlib
import json

from app.core.exceptions import AppException
from app.framework.db.ids import uuid7
from app.integrations.redis_client import get_redis

TTL_SECONDS = 900
LEASE_SECONDS = 60


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str, ensure_ascii=False).encode()).hexdigest()


class PlanningRepository:
    def key(self, user, kind, identifier):
        return f"canteen:planning:{user.tenant_id}:{user.tenant_schema}:{user.user_id}:{kind}:{identifier}"

    async def save(self, user, kind, identifier, data):
        await get_redis().setex(self.key(user, kind, identifier), TTL_SECONDS, json.dumps(data, default=str))

    async def get(self, user, kind, identifier):
        raw = await get_redis().get(self.key(user, kind, identifier))
        return json.loads(raw) if raw else None

    async def save_preview(self, user, data):
        token = str(uuid7())
        await self.save(user, "preview", token, data)
        return token

    async def preview(self, user, token):
        result = await self.get(user, "preview", token)
        if result is None:
            raise AppException("优化预览已过期或不属于当前账号，请重新预览", status_code=409)
        return result

    async def acquire(self, user, identifier):
        return await get_redis().set(self.key(user, "lease", "active"), identifier, nx=True, ex=LEASE_SECONDS)

    async def renew(self, user, identifier):
        return await get_redis().eval(
            "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('expire', KEYS[1], ARGV[2]) else return 0 end",
            1, self.key(user, "lease", "active"), identifier, LEASE_SECONDS,
        )

    async def heartbeat(self, user, identifier, data):
        """Renew ownership and publish progress atomically; late heartbeats cannot overwrite a terminal state."""
        return await get_redis().eval(
            "if redis.call('get', KEYS[1]) ~= ARGV[1] then return 0 end "
            "local previous = redis.call('get', KEYS[2]); "
            "redis.call('expire', KEYS[1], ARGV[2]); "
            "if previous then local state = cjson.decode(previous); "
            "if state.status_code == 'completed' or state.status_code == 'failed' then return 2 end end "
            "redis.call('setex', KEYS[2], ARGV[3], ARGV[4]); return 1",
            2, self.key(user, "lease", "active"), self.key(user, "task", identifier),
            identifier, LEASE_SECONDS, TTL_SECONDS, json.dumps(data, default=str),
        )

    async def release(self, user, identifier):
        await get_redis().eval(
            "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end",
            1, self.key(user, "lease", "active"), identifier,
        )


planning_repository = PlanningRepository()
