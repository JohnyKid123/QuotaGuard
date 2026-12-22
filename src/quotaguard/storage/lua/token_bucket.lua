-- Atomic token-bucket consume / dry-run / peek.
-- KEYS[1] = bucket hash key
-- ARGV[1] = now (unix seconds, float)
-- ARGV[2] = capacity
-- ARGV[3] = refill_rate (tokens per second)
-- ARGV[4] = cost
-- ARGV[5] = mode: "consume" | "dry_run" | "peek"
-- ARGV[6] = ttl milliseconds
--
-- Returns: {allowed, remaining, used, reset_at, retry_after, tokens}

local key = KEYS[1]
local now = tonumber(ARGV[1])
local capacity = tonumber(ARGV[2])
local refill_rate = tonumber(ARGV[3])
local cost = tonumber(ARGV[4])
local mode = ARGV[5]
local ttl_ms = tonumber(ARGV[6])
local epsilon = 1e-12

local data = redis.call("HMGET", key, "tokens", "ts")
local tokens = tonumber(data[1])
local ts = tonumber(data[2])

if tokens == nil or ts == nil then
  tokens = capacity
  ts = now
end

local elapsed = now - ts
if elapsed < 0 then
  elapsed = 0
end
tokens = math.min(capacity, tokens + elapsed * refill_rate)

local persist = (mode == "consume")
local peek = (mode == "peek")
local allowed = 0
local retry_after = ""
local next_tokens = tokens

if peek then
  allowed = 1
  if math.floor(tokens + epsilon) <= 0 then
    allowed = 0
    retry_after = tostring(1.0 / refill_rate)
  end
elseif tokens + epsilon >= cost then
  allowed = 1
  if persist then
    next_tokens = tokens - cost
  end
else
  allowed = 0
  retry_after = tostring((cost - tokens) / refill_rate)
end

if persist then
  redis.call("HSET", key, "tokens", tostring(next_tokens), "ts", tostring(now))
  redis.call("PEXPIRE", key, ttl_ms)
end

local remaining = math.floor(next_tokens + epsilon)
if remaining < 0 then
  remaining = 0
end
local used = math.ceil(capacity - next_tokens - epsilon)
if used < 0 then
  used = 0
end
if used > capacity then
  used = math.floor(capacity)
end

local reset_at = now
if next_tokens < capacity - epsilon then
  reset_at = now + (capacity - next_tokens) / refill_rate
end

return {allowed, remaining, used, tostring(reset_at), retry_after, tostring(next_tokens)}
