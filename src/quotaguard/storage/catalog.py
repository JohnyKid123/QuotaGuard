"""Policy and API-key repositories for memory and Redis backends."""

from __future__ import annotations

import asyncio
import uuid

from redis.asyncio import Redis

from quotaguard.config import Settings
from quotaguard.domain.models import (
    ApiKeyRecord,
    IssuedApiKey,
    Policy,
    PolicyCreate,
    PolicyUpdate,
    RateLimitAlgorithm,
    utcnow,
)
from quotaguard.storage.hashing import generate_api_key, hash_api_key, key_prefix


class MemoryCatalog:
    """In-process policy and API-key catalog."""

    def __init__(self) -> None:
        self._policies: dict[str, Policy] = {}
        self._keys: dict[str, ApiKeyRecord] = {}
        self._hash_index: dict[str, str] = {}
        self._lock = asyncio.Lock()

    async def create_policy(self, payload: PolicyCreate) -> Policy:
        async with self._lock:
            now = utcnow()
            policy = Policy(
                id=str(uuid.uuid4()),
                name=payload.name,
                algorithm=payload.algorithm,
                limit=payload.limit,
                window_seconds=payload.window_seconds,
                burst_capacity=payload.burst_capacity,
                cost_per_request=payload.cost_per_request,
                created_at=now,
                updated_at=now,
            )
            self._policies[policy.id] = policy
            return policy.model_copy(deep=True)

    async def list_policies(self) -> list[Policy]:
        async with self._lock:
            return [policy.model_copy(deep=True) for policy in self._policies.values()]

    async def get_policy(self, policy_id: str) -> Policy | None:
        async with self._lock:
            policy = self._policies.get(policy_id)
            return None if policy is None else policy.model_copy(deep=True)

    async def update_policy(self, policy_id: str, payload: PolicyUpdate) -> Policy | None:
        async with self._lock:
            existing = self._policies.get(policy_id)
            if existing is None:
                return None
            data = existing.model_dump()
            updates = payload.model_dump(exclude_unset=True)
            data.update(updates)
            data["updated_at"] = utcnow()
            if (
                data["algorithm"] == RateLimitAlgorithm.TOKEN_BUCKET
                and data.get("burst_capacity") is None
            ):
                data["burst_capacity"] = data["limit"]
            policy = Policy.model_validate(data)
            self._policies[policy_id] = policy
            return policy.model_copy(deep=True)

    async def delete_policy(self, policy_id: str) -> bool:
        async with self._lock:
            return self._policies.pop(policy_id, None) is not None

    async def count_keys_for_policy(self, policy_id: str, *, active_only: bool = True) -> int:
        async with self._lock:
            count = 0
            for record in self._keys.values():
                if record.policy_id != policy_id:
                    continue
                if active_only and not record.is_active:
                    continue
                count += 1
            return count

    async def issue_key(self, *, name: str, policy_id: str, prefix: str) -> IssuedApiKey:
        async with self._lock:
            plaintext = generate_api_key(prefix)
            record = ApiKeyRecord(
                id=str(uuid.uuid4()),
                name=name,
                policy_id=policy_id,
                key_hash=hash_api_key(plaintext),
                key_prefix=key_prefix(plaintext),
                created_at=utcnow(),
            )
            self._keys[record.id] = record
            self._hash_index[record.key_hash] = record.id
            return IssuedApiKey(record=record.model_copy(deep=True), plaintext=plaintext)

    async def list_keys(self) -> list[ApiKeyRecord]:
        async with self._lock:
            return [record.model_copy(deep=True) for record in self._keys.values()]

    async def get_key(self, key_id: str) -> ApiKeyRecord | None:
        async with self._lock:
            record = self._keys.get(key_id)
            return None if record is None else record.model_copy(deep=True)

    async def get_key_by_hash(self, key_hash: str) -> ApiKeyRecord | None:
        async with self._lock:
            key_id = self._hash_index.get(key_hash)
            if key_id is None:
                return None
            record = self._keys.get(key_id)
            return None if record is None else record.model_copy(deep=True)

    async def revoke_key(self, key_id: str) -> ApiKeyRecord | None:
        async with self._lock:
            record = self._keys.get(key_id)
            if record is None:
                return None
            if record.revoked_at is None:
                record = record.model_copy(update={"revoked_at": utcnow()})
                self._keys[key_id] = record
            return record.model_copy(deep=True)

    async def touch_key(self, key_id: str) -> None:
        async with self._lock:
            record = self._keys.get(key_id)
            if record is None:
                return
            self._keys[key_id] = record.model_copy(update={"last_used_at": utcnow()})

    async def health(self) -> dict[str, object]:
        return {
            "backend": "memory",
            "ok": True,
            "policies": len(self._policies),
            "keys": len(self._keys),
        }

    async def close(self) -> None:
        self._policies.clear()
        self._keys.clear()
        self._hash_index.clear()


class RedisCatalog:
    """Redis-backed catalog shared by horizontally scaled API instances."""

    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    @staticmethod
    def _policy_key(policy_id: str) -> str:
        return f"qg:policy:{policy_id}"

    @staticmethod
    def _key_record_key(key_id: str) -> str:
        return f"qg:key:{key_id}"

    @staticmethod
    def _hash_key(key_hash: str) -> str:
        return f"qg:keyhash:{key_hash}"

    async def create_policy(self, payload: PolicyCreate) -> Policy:
        now = utcnow()
        policy = Policy(
            id=str(uuid.uuid4()),
            name=payload.name,
            algorithm=payload.algorithm,
            limit=payload.limit,
            window_seconds=payload.window_seconds,
            burst_capacity=payload.burst_capacity,
            cost_per_request=payload.cost_per_request,
            created_at=now,
            updated_at=now,
        )
        pipe = self._redis.pipeline()
        pipe.set(self._policy_key(policy.id), policy.model_dump_json())
        pipe.sadd("qg:policies", policy.id)
        await pipe.execute()
        return policy

    async def list_policies(self) -> list[Policy]:
        ids = await self._redis.smembers("qg:policies")
        policies: list[Policy] = []
        for policy_id in ids:
            policy = await self.get_policy(str(policy_id))
            if policy is not None:
                policies.append(policy)
        policies.sort(key=lambda item: item.created_at)
        return policies

    async def get_policy(self, policy_id: str) -> Policy | None:
        raw = await self._redis.get(self._policy_key(policy_id))
        if raw is None:
            return None
        return Policy.model_validate_json(raw)

    async def update_policy(self, policy_id: str, payload: PolicyUpdate) -> Policy | None:
        existing = await self.get_policy(policy_id)
        if existing is None:
            return None
        data = existing.model_dump()
        data.update(payload.model_dump(exclude_unset=True))
        data["updated_at"] = utcnow()
        if (
            data["algorithm"] == RateLimitAlgorithm.TOKEN_BUCKET
            and data.get("burst_capacity") is None
        ):
            data["burst_capacity"] = data["limit"]
        policy = Policy.model_validate(data)
        await self._redis.set(self._policy_key(policy_id), policy.model_dump_json())
        return policy

    async def delete_policy(self, policy_id: str) -> bool:
        pipe = self._redis.pipeline()
        pipe.delete(self._policy_key(policy_id))
        pipe.srem("qg:policies", policy_id)
        deleted, _ = await pipe.execute()
        return int(deleted) > 0

    async def count_keys_for_policy(self, policy_id: str, *, active_only: bool = True) -> int:
        records = await self.list_keys()
        count = 0
        for record in records:
            if record.policy_id != policy_id:
                continue
            if active_only and not record.is_active:
                continue
            count += 1
        return count

    async def issue_key(self, *, name: str, policy_id: str, prefix: str) -> IssuedApiKey:
        plaintext = generate_api_key(prefix)
        record = ApiKeyRecord(
            id=str(uuid.uuid4()),
            name=name,
            policy_id=policy_id,
            key_hash=hash_api_key(plaintext),
            key_prefix=key_prefix(plaintext),
            created_at=utcnow(),
        )
        pipe = self._redis.pipeline()
        pipe.set(self._key_record_key(record.id), record.model_dump_json())
        pipe.set(self._hash_key(record.key_hash), record.id)
        pipe.sadd("qg:keys", record.id)
        await pipe.execute()
        return IssuedApiKey(record=record, plaintext=plaintext)

    async def list_keys(self) -> list[ApiKeyRecord]:
        ids = await self._redis.smembers("qg:keys")
        records: list[ApiKeyRecord] = []
        for key_id in ids:
            record = await self.get_key(str(key_id))
            if record is not None:
                records.append(record)
        records.sort(key=lambda item: item.created_at)
        return records

    async def get_key(self, key_id: str) -> ApiKeyRecord | None:
        raw = await self._redis.get(self._key_record_key(key_id))
        if raw is None:
            return None
        return ApiKeyRecord.model_validate_json(raw)

    async def get_key_by_hash(self, key_hash: str) -> ApiKeyRecord | None:
        key_id = await self._redis.get(self._hash_key(key_hash))
        if key_id is None:
            return None
        return await self.get_key(str(key_id))

    async def revoke_key(self, key_id: str) -> ApiKeyRecord | None:
        record = await self.get_key(key_id)
        if record is None:
            return None
        if record.revoked_at is None:
            record = record.model_copy(update={"revoked_at": utcnow()})
            await self._redis.set(self._key_record_key(key_id), record.model_dump_json())
        return record

    async def touch_key(self, key_id: str) -> None:
        record = await self.get_key(key_id)
        if record is None:
            return
        updated = record.model_copy(update={"last_used_at": utcnow()})
        await self._redis.set(self._key_record_key(key_id), updated.model_dump_json())

    async def health(self) -> dict[str, object]:
        pong = await self._redis.ping()
        policies = await self._redis.scard("qg:policies")
        keys = await self._redis.scard("qg:keys")
        return {
            "backend": "redis",
            "ok": bool(pong),
            "policies": int(policies),
            "keys": int(keys),
        }

    async def close(self) -> None:
        await self._redis.aclose()


def build_catalog(
    settings: Settings, redis: Redis | None = None
) -> MemoryCatalog | RedisCatalog:
    """Construct the configured catalog backend."""
    if settings.storage_backend == "redis":
        client = redis or Redis.from_url(settings.redis_url, decode_responses=True)
        return RedisCatalog(client)
    return MemoryCatalog()


