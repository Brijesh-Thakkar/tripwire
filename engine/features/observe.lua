-- The one script of the live feature store (FEAT-2). Valkey runs it alone from start to end, so
-- two payments at the same moment cannot both see zero.
--
-- observe: read everything about a payment, then record the payment.
-- decline: record that a known payment was refused.
--
-- KEYS  1 answer, 2-4 card, device, address, 5 merchant, 6-8 their refusals, 9-10 risk tables
-- ARGV  1 observe or decline, 2 plan (JSON), 3 the time of a pipeline or "", 4 content hash,
--       5 amount in paise, 6-11 card, device, merchant, address, category
--
-- Histories are lists in order of arrival. A sorted set would order equal times by payment ID.
-- If the server's clock steps back, windows may be wrong by the size of that step, and no more.
-- Lua numbers are exact up to 2^53, far above any sum here. Large ones are written with %.0f,
-- because Lua would round them to 14 digits.

local plan = cjson.decode(ARGV[2])

local now
if ARGV[3] == '' then
  local clock = redis.call('TIME')
  now = clock[1] * 1000 + math.floor(clock[2] / 1000)
else
  now = tonumber(ARGV[3])
end

-- Expiry follows the server's clock and only frees memory. What counts is decided by `now`.
local known = redis.call('HMGET', KEYS[1], 'at', 'content', 'raw', 'declined')
if known[1] and tonumber(known[1]) <= now - plan.answer_keep then
  redis.call('DEL', KEYS[1])
  known = {}
end
if known[1] and known[2] ~= ARGV[4] then
  return {'conflict'}
end

if ARGV[1] == 'decline' then
  if not known[1] then
    return {'unknown'}
  end
  if not known[4] then
    redis.call('HSET', KEYS[1], 'declined', '1')
    for place = 6, 8 do
      redis.call('RPUSH', KEYS[place], string.format('%.0f', now))
      redis.call('LTRIM', KEYS[place], -plan.cap, -1)
      redis.call('PEXPIRE', KEYS[place], plan.expire)
    end
  end
  return {'ok'}
end

if known[1] then
  return {'repeated', known[3]}
end

local out = {}
local function put(number)
  out[#out + 1] = string.format('%.0f', number)
end

local amount = tonumber(ARGV[5])
local card, device, merchant, address, category = ARGV[6], ARGV[7], ARGV[8], ARGV[9], ARGV[10]

-- What each history links to, in the order in which it is stored.
local linked = {
  {device = device, merchant = merchant, address = address, category = category},
  {card = card},
  {card = card},
}
local fields = {{'device', 'merchant', 'address', 'category'}, {'card'}, {'card'}}

-- A row is "time amount sum tiny links...". Sum and tiny are running totals up to this payment, so
-- a window needs only its first row and the last one. Reading all rows would take milliseconds.
local totals = {}

for place, entity in ipairs(plan.entities) do
  local key = KEYS[place + 1]
  local rows = redis.call('LRANGE', key, 0, -1)
  local last = #rows
  local numbers = {}
  local function row(number)
    local found = numbers[number]
    if not found then
      local time, paid, sum, tiny = string.match(rows[number], '^(%d+) (%d+) (%d+) (%d+)')
      found = {tonumber(time), tonumber(paid), tonumber(sum), tonumber(tiny)}
      numbers[number] = found
    end
    return found
  end
  -- The first row from `low` on that is younger than this age.
  local function younger(age, low)
    local high = last + 1
    while low < high do
      local middle = math.floor((low + high) / 2)
      if row(middle)[1] <= now - age then low = middle + 1 else high = middle end
    end
    return low
  end

  -- Forget what is too old. The list is in order of arrival, so the oldest come first.
  local first = younger(plan.keep, 1)
  if first > 1 then
    redis.call('LTRIM', key, first - 1, -1)
  end
  totals[place] = last > 0 and row(last) or {0, 0, 0, 0}

  local sum, tiny = totals[place][3], totals[place][4]
  for _, window in ipairs(entity.windows) do
    local start = younger(window, first)
    put(last - start + 1)
    put(start <= last and sum - row(start)[3] + row(start)[2] or 0)
  end
  for _, window in ipairs(entity.tiny) do
    local start = younger(window, first)
    local before = 0
    if start <= last then
      before = row(start)[4] - (row(start)[2] < plan.tiny and 1 or 0)
    end
    put(start <= last and tiny - before or 0)
  end
  if entity.largest then
    local most = 0
    for number = first, last do
      most = math.max(most, row(number)[2])
    end
    put(most)
  end
  put(last >= first and row(last)[1] or -1)
  put(last - first + 1 >= plan.cap and 1 or 0)

  -- Links are the words after the four numbers.
  local patterns = {}
  for position, name in ipairs(fields[place]) do
    patterns[name] = '^%d+ %d+ %d+ %d+ ' .. string.rep('%S+ ', position - 1) .. '(%S+)'
  end
  for _, name in ipairs(entity.seen) do
    local seen = 0
    for number = last, first, -1 do
      if string.match(rows[number], patterns[name]) == linked[place][name] then
        seen = 1
        break
      end
    end
    put(seen)
  end
  for _, link in ipairs(entity.links) do
    local name, stop = link[1], link[3]
    local met, count = {}, 0
    for number = last, younger(link[2], first), -1 do
      if count == stop then break end
      local other = string.match(rows[number], patterns[name])
      if not met[other] then
        met[other], count = true, count + 1
      end
    end
    put(count)
  end
  local refusals = redis.call('LRANGE', KEYS[place + 5], 0, -1)
  for _, window in ipairs(entity.declines) do
    local count = 0
    for _, time in ipairs(refusals) do
      if tonumber(time) > now - window then count = count + 1 end
    end
    put(count)
  end
end

-- Merchants have one counter for each minute, oldest first: "minute count paise".
local minute = math.floor(now / 60000)
local longest = plan.merchant[#plan.merchant]
local buckets = {}
local gone = 0
for number, row in ipairs(redis.call('LRANGE', KEYS[5], 0, -1)) do
  local at, count, sum = string.match(row, '(%d+) (%d+) (%d+)')
  buckets[number] = {tonumber(at), tonumber(count), tonumber(sum)}
  if gone == number - 1 and buckets[number][1] <= minute - longest then
    gone = number
  end
end
for _, window in ipairs(plan.merchant) do
  local count, sum = 0, 0
  for number = #buckets, 1, -1 do
    if buckets[number][1] <= minute - window then break end
    count, sum = count + buckets[number][2], sum + buckets[number][3]
  end
  put(count)
  put(sum)
end

-- The tables of the label job. Without a table, or with an old one, there is no answer.
local names = {device, merchant}
for place, max_age in ipairs(plan.risk_max_age) do
  local found = redis.call('HMGET', KEYS[place + 8], 'at', names[place])
  if not found[1] or tonumber(found[1]) <= now - max_age then
    out[#out + 1] = '-2'
  else
    out[#out + 1] = found[2] or '-1'
  end
end

-- Everything was read. Now the payment itself counts, for the next one.
for place, names_ in ipairs(fields) do
  local parts = {}
  for position, name in ipairs(names_) do
    parts[position] = linked[place][name]
  end
  local sum = totals[place][3] + amount
  local tiny = totals[place][4] + (amount < plan.tiny and 1 or 0)
  local head = string.format('%.0f %.0f %.0f %.0f ', now, amount, sum, tiny)
  local key = KEYS[place + 1]
  redis.call('RPUSH', key, head .. table.concat(parts, ' '))
  redis.call('LTRIM', key, -plan.cap, -1)
  redis.call('PEXPIRE', key, plan.expire)
end

if gone > 0 then
  redis.call('LTRIM', KEYS[5], gone, -1)
end
local newest = buckets[#buckets]
-- If the server's clock stepped back, the payment joins the newest minute.
if newest and #buckets > gone and newest[1] >= minute then
  redis.call('LSET', KEYS[5], -1,
    string.format('%.0f %.0f %.0f', newest[1], newest[2] + 1, newest[3] + amount))
else
  redis.call('RPUSH', KEYS[5], string.format('%.0f 1 %.0f', minute, amount))
end
redis.call('PEXPIRE', KEYS[5], (longest + 1) * 60000 + plan.grace)

local raw = string.format('%.0f ', now) .. table.concat(out, ' ')
redis.call('HSET', KEYS[1], 'at', string.format('%.0f', now), 'content', ARGV[4], 'raw', raw)
redis.call('PEXPIRE', KEYS[1], plan.answer_keep + plan.grace)
return {'new', raw}
