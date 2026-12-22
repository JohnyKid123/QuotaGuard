# QuotaGuard

[![CI](https://github.com/JohnyKid123/QuotaGuard/actions/workflows/ci.yml/badge.svg)](https://github.com/JohnyKid123/QuotaGuard/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Async API rate limiter and multi-tenant quota management engine in Python 3.12 / FastAPI. QuotaGuard implements token bucket, sliding window log, and fixed window counters from scratch, with an in-memory asyncio backend for local use and atomic Redis Lua scripts for horizontally scaled deployments.

## Architecture

```mermaid
flowchart LR
    Client[Client / API Gateway] --> API[FastAPI Check API]
    API --> Engine[Algorithm Engine]
    Engine --> Memory[Memory Store]
    Engine --> Redis[Redis Lua Store]
    API --> Metrics[Metrics JSON / Prometheus]
    API --> Catalog[Policy and API Key Catalog]
```

Request flow:

1. A client calls `POST /api/v1/check` with `X-API-Key` or `subject` + `policy_id`.
2. The catalog resolves the SHA-256 hashed key and bound policy.
3. The algorithm engine evaluates the policy against the selected store.
4. The response includes the decision JSON and `X-RateLimit-*` headers.
5. Allow / deny counts, latency, and throttled subjects are recorded for `/metrics`.

The default backend is in-memory, so `uvicorn` and `pytest` run with zero external services. Set `STORAGE_BACKEND=redis` for the distributed Lua store.

## Algorithms

| Algorithm | Burst handling | Memory | Accuracy | Best use case |
| --- | --- | --- | --- | --- |
| Token bucket | Allows a configured burst up to `burst_capacity`, then refills at `limit / window_seconds` | O(1) per subject | High; fractional tokens and exact `retry_after` | Public APIs that should absorb short spikes |
| Sliding window log | Hard cap inside any rolling window; no boundary burst | O(n) timestamps per subject | Exact | Strict quotas, billing, abuse prevention |
| Fixed window counter | Allows up to `limit` per aligned window; bursts can cluster at the boundary | O(1) per subject | Approximate at window edges | Cheap coarse limits and high-throughput counters |

All three algorithms accept an injectable `Clock`, so unit and integration tests advance time without sleeping.

## Quickstart

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
uvicorn quotaguard.main:app --reload --port 8000
```

Create a policy, issue a key, and evaluate quota:

```bash
POLICY_ID=$(curl -s -X POST http://127.0.0.1:8000/api/v1/policies \
  -H 'content-type: application/json' \
  -d '{"name":"public","algorithm":"token_bucket","limit":5,"window_seconds":60,"burst_capacity":5}' \
  | python -c 'import json,sys; print(json.load(sys.stdin)["id"])')

API_KEY=$(curl -s -X POST http://127.0.0.1:8000/api/v1/keys \
  -H 'content-type: application/json' \
  -d "{\"name\":\"demo\",\"policy_id\":\"$POLICY_ID\"}" \
  | python -c 'import json,sys; print(json.load(sys.stdin)["api_key"])')

curl -i -X POST http://127.0.0.1:8000/api/v1/check \
  -H "X-API-Key: $API_KEY" \
  -H 'content-type: application/json' \
  -d '{}'
```

Service-to-service checks can skip API keys and pass a subject directly:

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/check \
  -H 'content-type: application/json' \
  -d "{\"subject\":\"user-42\",\"policy_id\":\"$POLICY_ID\",\"cost\":1}"
```

### Decision mode vs enforce mode

`POST /api/v1/check` defaults to **decision mode**: HTTP 200 with `"allowed": true|false`. Gateways and sidecars can inspect the payload without treating a deny as a transport error.

Pass `?enforce=true` for **enforce mode**: denied checks return HTTP 429. Both modes set:

- `X-RateLimit-Limit`
- `X-RateLimit-Remaining`
- `X-RateLimit-Reset` (Unix timestamp)
- `Retry-After` when the request is denied

`dry_run: true` evaluates the request without consuming quota. `GET /api/v1/quotas/{subject}?policy_id=...` inspects remaining quota without consuming tokens.

### Docker Compose

```bash
docker compose up --build
```

This starts Redis 7 and the API with `STORAGE_BACKEND=redis`.

## Drop-in FastAPI middleware

```python
from fastapi import FastAPI, Request
from quotaguard.domain.models import CheckDecision, CheckRequest
from quotaguard.middleware import QuotaGuardMiddleware

app = FastAPI()

async def checker(request: Request) -> CheckDecision | None:
    if request.url.path == "/health":
        return None
    return await quota_service.check(
        CheckRequest(subject=request.headers.get("X-Client-Id", "anonymous"), policy_id=POLICY_ID)
    )

app.add_middleware(QuotaGuardMiddleware, checker=checker)
```

Denied requests never reach the route handler. The middleware returns RFC 7807 `429 Too Many Requests` with the standard rate-limit headers.

## API reference

| Method | Path | Description |
| --- | --- | --- |
| `POST` | `/api/v1/policies` | Create a policy (`name`, `algorithm`, `limit`, `window_seconds`, optional `burst_capacity`, `cost_per_request`) |
| `GET` | `/api/v1/policies` | List policies |
| `GET` | `/api/v1/policies/{id}` | Fetch a policy |
| `PATCH` | `/api/v1/policies/{id}` | Update a policy |
| `DELETE` | `/api/v1/policies/{id}` | Delete a policy with no active keys |
| `POST` | `/api/v1/keys` | Issue an API key; plaintext `qg_live_...` is returned once |
| `GET` | `/api/v1/keys` | List key metadata (prefix only, never the secret or hash) |
| `DELETE` | `/api/v1/keys/{id}` | Revoke a key |
| `POST` | `/api/v1/check` | Evaluate one request (`X-API-Key` or `subject` + `policy_id`) |
| `POST` | `/api/v1/check/batch` | Evaluate multiple checks in one request |
| `GET` | `/api/v1/quotas/{subject}` | Inspect remaining quota without consuming |
| `GET` | `/health` | Liveness plus storage backend status |
| `GET` | `/metrics` | JSON metrics, or Prometheus text with `Accept: text/plain` / `?format=prometheus` |

Management endpoints honor optional `ADMIN_TOKEN`. When set, send `Authorization: Bearer <token>` or `X-Admin-Token`.

Errors use RFC 7807 `application/problem+json`.

## Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `STORAGE_BACKEND` | `memory` | `memory` or `redis` |
| `REDIS_URL` | `redis://localhost:6379/0` | Redis connection string |
| `ADMIN_TOKEN` | unset | Optional admin secret for policy / key routes |
| `DEFAULT_LIMIT` | `60` | Documented default allowance |
| `DEFAULT_WINDOW_SECONDS` | `60` | Documented default window |

API keys are stored as SHA-256 hashes plus a short prefix. Plaintext secrets are never persisted.

## Tests and quality gates

```bash
ruff check .
mypy src
pytest -v
```

Unit tests cover each algorithm with a fake clock, SHA-256 key hashing, memory-store locking, and Redis Lua scripts via `fakeredis`. Integration tests exercise the FastAPI surface with `httpx.AsyncClient` and `ASGITransport`.

## License

MIT. See [LICENSE](LICENSE).
