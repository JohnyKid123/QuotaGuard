-- Atomic sliding-window log using a ZSET of timestamped cost entries.
-- KEYS[1] = zset key
-- ARGV[1] = now
-- ARGV[2] = limit
-- ARGV[3] = window_seconds
-- ARGV[4] = cost
-- ARGV[5] = mode: "consume" | "dry_run" | "peek"
-- ARGV[6] = ttl milliseconds
-- ARGV[7] = unique member suffix (request id)
--
-- Members are stored as "<cost>:<unique>" with score = timestamp.
-- Returns: {allowed, remaining, used, reset_at, retry_after}

local key = KEYS[1]
local now = tonumber(ARGV[1])
local limit = tonumber(ARGV[2])
local window = tonumber(ARGV[3])
local cost = tonumber(ARGV[4])
local mode = ARGV[5]
local ttl_ms = tonumber(ARGV[6])
local unique = ARGV[7]

local cutoff = now - window
redis.call("ZREMRANGEBYSCORE", key, "-inf", cutoff)

local members = redis.call("ZRANGE", key, 0, -1, "WITHSCORES")
local entries = {}
local used = 0
local oldest = nil

for i = 1, #members, 2 do
  local member = members[i]
  local score = tonumber(members[i + 1])
  local sep = string.find(member, ":", 1, true)
  local entry_cost = 1
  if sep ~= nil then
    entry_cost = tonumber(string.sub(member, 1, sep - 1)) or 1
  end
  used = used + entry_cost
  table.insert(entries, {ts = score, cost = entry_cost})
  if oldest == nil or score < oldest then
    oldest = score
  end
end

local persist = (mode == "consume")
local peek = (mode == "peek")
local allowed = 0
local retry_after = ""
local remaining = 0
local reset_at = now

local function retry_after_for(need_cost)
  local need = used + need_cost - limit
  if need <= 0 then
    return 0
  end
  table.sort(entries, function(a, b)
    return a.ts < b.ts
  end)
  local units = {}
  for _, entry in ipairs(entries) do
    for _ = 1, entry.cost do
      table.insert(units, entry.ts)
    end
  end
  if need > #units then
    return window
  end
  local expiry_ts = units[need]
  local wait = (expiry_ts + window) - now
  if wait < 0 then
    wait = 0
  end
  return wait
end

if peek then
  remaining = limit - used
  if remaining < 0 then
    remaining = 0
  end
  allowed = 1
  if remaining <= 0 then
    allowed = 0
    if #entries > 0 then
      retry_after = tostring(retry_after_for(1))
    end
  end
elseif used + cost <= limit then
  allowed = 1
  if persist then
    redis.call("ZADD", key, now, tostring(cost) .. ":" .. unique)
    used = used + cost
    if oldest == nil or now < oldest then
      oldest = now
    end
  end
  remaining = limit - used
  if remaining < 0 then
    remaining = 0
  end
else
  allowed = 0
  remaining = limit - used
  if remaining < 0 then
    remaining = 0
  end
  retry_after = tostring(retry_after_for(cost))
end

if oldest ~= nil then
  reset_at = oldest + window
end

if persist or redis.call("EXISTS", key) == 1 then
  redis.call("PEXPIRE", key, ttl_ms)
end

return {allowed, remaining, used, tostring(reset_at), retry_after}
