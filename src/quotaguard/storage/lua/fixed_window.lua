-- Atomic fixed-window counter (INCRBY + PEXPIRE in one script).
-- KEYS[1] = counter key for the aligned window
-- ARGV[1] = now
-- ARGV[2] = limit
-- ARGV[3] = window_seconds
-- ARGV[4] = cost
-- ARGV[5] = mode: "consume" | "dry_run" | "peek"
-- ARGV[6] = ttl milliseconds
--
-- Returns: {allowed, remaining, used, reset_at, retry_after}

local key = KEYS[1]
local now = tonumber(ARGV[1])
local limit = tonumber(ARGV[2])
local window = tonumber(ARGV[3])
local cost = tonumber(ARGV[4])
local mode = ARGV[5]
local ttl_ms = tonumber(ARGV[6])

local window_start = math.floor(now / window) * window
local reset_at = window_start + window
local current = tonumber(redis.call("GET", key) or "0")

local persist = (mode == "consume")
local peek = (mode == "peek")
local allowed = 0
local retry_after = ""
local used = current
local remaining = 0

if peek then
  remaining = limit - current
  if remaining < 0 then
    remaining = 0
  end
  allowed = 1
  if remaining <= 0 then
    allowed = 0
    retry_after = tostring(reset_at - now)
  end
elseif current + cost <= limit then
  allowed = 1
  if persist then
    used = redis.call("INCRBY", key, cost)
    if used == cost then
      redis.call("PEXPIRE", key, ttl_ms)
    else
      redis.call("PEXPIRE", key, ttl_ms)
    end
  else
    used = current
  end
  remaining = limit - used
  if remaining < 0 then
    remaining = 0
  end
else
  allowed = 0
  remaining = limit - current
  if remaining < 0 then
    remaining = 0
  end
  retry_after = tostring(reset_at - now)
end

return {allowed, remaining, used, tostring(reset_at), retry_after}
