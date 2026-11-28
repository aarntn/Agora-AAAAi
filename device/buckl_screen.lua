-- buckl_screen.lua : the ESP-Mosaico screen job (Mosaico Claw). Started by buckl_probe.lua with
-- thread.start; owns the display. Claw's HTTP job blocks in serve_forever() and only runs when
-- the laptop calls it, so anything time-based lives here, in a loop:
--   * draws the latest screen JSON that buckl_probe.lua forwards on queue "buckl_scr"
--   * NO LINK (grey) when nothing arrives for 6 s: the driver must know Kopilot is blind
--   * alarm flash on a 500 ms timer (not only when the laptop pushes)
--   * touch: each new touch-down gives semaphore "buckl_tap"; /button counts them (sampled
--     every ~50 ms here, so short taps are not missed)
-- Claw display API: screen = display.open(); begin({clear}) -> text/fill -> present().
-- Built-in font: printable ASCII only, sizes 8..64, no alignment, no wrapping.
local display = require("display")
local json    = require("json")
local system  = require("system")
local sync    = require("thread").sync

local QUEUE, TAPS = "buckl_scr", "buckl_tap"
local NO_LINK_MS, FLASH_MS, CAR_MS, LOOP_MS = 6000, 500, 10000, 50
pcall(sync.queue_create, QUEUE, { depth = 4, item_size = 2048 })
pcall(sync.sem_create, TAPS, { max = 255, initial = 0 })

local cap_ok, capability = pcall(require, "capability")
local function buzz(ms)
  if cap_ok then pcall(capability.call, "system_control", { operation = "vibrate", duration_ms = ms }) end
end

local screen <close> = display.open()
local info = screen:info()
local W, H = info.width, info.height
local WHITE = "#ffffff"

local function rgb(c)       -- "#RRGGBB" -> "#rrggbb" (opaque)
  if type(c) == "string" and c:match("^#%x%x%x%x%x%x$") then return c:lower() end
  return "#000000"
end

local function darker(c)    -- same hue at ~45% brightness, for the alarm flash
  local r, g, b = tonumber(c:sub(2, 3), 16), tonumber(c:sub(4, 5), 16), tonumber(c:sub(6, 7), 16)
  return display.color(r * 45 // 100, g * 45 // 100, b * 45 // 100)
end

local function ascii(t)     -- built-in font is ASCII only; anything else would raise
  t = tostring(t or "")
  t = t:gsub("\194\183", "-"):gsub("\226\128[\147\148]", "-"):gsub("\226\128[\152\153]", "'")
       :gsub("\226\128[\156\157]", '"')
  return (t:gsub("[^\32-\126]", ""))
end

local function centred(y, text, size, color)
  local w = screen:measure_text(text, { font_size = size })
  screen:text((W - w) // 2, y, text, { font_size = size, color = color })
end

local function fit(text, size, max_w)  -- largest size <= `size` that fits on one line
  while size > 12 and screen:measure_text(text, { font_size = size }) > max_w do size = size - 4 end
  return size
end

local function wrap(text, size, max_w) -- greedy word wrap -> list of lines
  local lines, cur = {}, ""
  for word in text:gmatch("%S+") do
    local try = cur == "" and word or (cur .. " " .. word)
    if cur ~= "" and screen:measure_text(try, { font_size = size }) > max_w then
      lines[#lines + 1] = cur; cur = word
    else
      cur = try
    end
  end
  if cur ~= "" then lines[#lines + 1] = cur end
  return lines
end

local NO_LINK = { title = "NO LINK", color = "#64748B", line = "Kopilot can't see you. Drive carefully.",
                  hint = "Waiting for the laptop..." }

-- s: screen JSON; dark: alarm flash phase; show_car: Car Check panel visible
local function draw(s, dark, show_car)
  local bg = rgb(s.color)
  screen:begin({ clear = dark and darker(bg) or bg })

  local title = ascii(s.title)
  local tsize = fit(title, 64, W - 40)
  local top = s.countdown and 110 or 150
  centred(top, title, tsize, WHITE)

  local y = top + tsize + 24
  for i, l in ipairs(wrap(ascii(s.line), 28, W - 48)) do
    if i > 3 then break end
    centred(y, l, 28, WHITE); y = y + 36
  end

  if s.countdown ~= nil then centred(y + 16, tostring(s.countdown), 64, WHITE) end

  if s.verdict and s.verdict ~= "" then
    local vy = y + 12
    for i, l in ipairs(wrap(ascii(s.verdict), 20, W - 64)) do
      if i > 3 then break end
      centred(vy, l, 20, WHITE); vy = vy + 26
    end
  end

  -- Car Walkaround "listen": live spectrum bars (32 bands, 0..255), low pitch left, high right
  if type(s.bars) == "table" and #s.bars > 0 then
    local n, x0, base, hmax = #s.bars, 24, H - 90, 150
    local bw = (W - 48) // n
    for i, v in ipairs(s.bars) do
      local h = math.max(2, (math.tointeger(v) or 0) * hmax // 255)
      screen:fill_rect(x0 + (i - 1) * bw, base - h, math.max(1, bw - 2), h, WHITE)
    end
  end

  local car = s.car
  if show_car and type(car) == "table" then
    screen:fill_round_rect(24, H - 170, W - 48, 100, 12, display.color(0, 0, 0, 150))
    centred(H - 156, ascii(car.title), fit(ascii(car.title), 28, W - 72), WHITE)
    centred(H - 116, ascii(car.urgency), fit(ascii(car.urgency), 24, W - 72), WHITE)
  end

  local hint = ascii(s.hint)
  if hint ~= "" then centred(H - 48, hint, fit(hint, 24, W - 40), WHITE) end

  screen:present({ full = true })
end

local state = nil                      -- latest screen JSON from the laptop
local last_msg = system.millis() - NO_LINK_MS   -- start on NO LINK until the laptop pushes
local no_link, shown_no_link = true, false
local dark, last_flash = false, 0
local car_seen_at, car_since, car_shown = nil, 0, false
local touch_down = false

while true do
  local msg, err = sync.queue_recv(QUEUE, LOOP_MS)
  if err == "stopped" then break end
  -- keep only the newest message if several queued up
  while msg do
    local more = sync.queue_recv(QUEUE, 0)
    if not more then break end
    msg = more
  end

  local now = system.millis()
  local dirty = false

  if msg then
    local ok, s = pcall(json.decode, msg)
    if ok and type(s) == "table" then
      state, last_msg, dirty = s, now, true
      if no_link then no_link = false end
      if not s.alarm then dark = false end
      local car = s.car
      if type(car) == "table" and car.at and car.at ~= car_seen_at then car_seen_at, car_since = car.at, now end
    end
  end

  if not no_link and now - last_msg > NO_LINK_MS then
    no_link, dirty = true, true
  end

  if no_link then
    if not shown_no_link then
      if pcall(draw, NO_LINK, false, false) then shown_no_link = true end
      if state then buzz(300) end      -- had a link and lost it: one short buzz
    end
  else
    shown_no_link = false
    if state.alarm and now - last_flash >= FLASH_MS then
      dark, last_flash, dirty = not dark, now, true
    end
    local show_car = type(state.car) == "table" and car_seen_at ~= nil and now - car_since <= CAR_MS
    if show_car ~= car_shown then car_shown, dirty = show_car, true end
    if dirty then pcall(draw, state, state.alarm and dark, show_car) end
  end

  local ok, t = pcall(screen.touch, screen)
  if ok and type(t) == "table" then
    local down = #(t.points or {}) > 0
    if down and not touch_down then pcall(sync.sem_give, TAPS) end
    touch_down = down
  end
end
