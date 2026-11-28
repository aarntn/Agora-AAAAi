-- buckl_probe.lua : UNTESTED on hardware. For ESP-Mosaico running Mosaico Claw.
-- GET /api/lua/buckl/shot -> one JPEG frame (camera stays open)
-- GET /api/lua/buckl/imu  -> one raw IMU sample
-- GET /api/lua/buckl/button -> AI Button presses since boot (poll ~5/s)
-- POST /api/lua/buckl/screen -> the laptop pushes BUCKL's screen state; drawn on the display
-- Run with: lua --run-async --path <path to this file>
local http   = require("http_server")
local imu    = require("imu")
local camera = require("camera")
local image  = require("image")
local button = require("button")

local sensor = imu.new({ device = "imu_sensor" })
local devices = camera.list_devices()
assert(#devices > 0, "no camera found")
camera.open(devices[1].path, {
  width = 320, height = 240,
  format = { "JPEG", "UYVY", "RGBP" }, nearest = true,
})
local info = camera.info()
print(info.width, info.height, info.pixel_format)

-- Claw's Lua HTTP callbacks send the body with strlen(), so a JPEG would be cut at its first
-- 0x00 byte (verified on the board: 4 bytes). Static files are streamed binary-safe, so /shot
-- saves the frame to the static root and answers with its URL; the laptop then GETs that file.
local storage = require("storage")
local WWW = storage.join_path(storage.get_root_dir(), "scripts", "buckl_www")
if not storage.exists(WWW) then storage.mkdir(WWW) end
local SHOT = storage.join_path(WWW, "shot.jpg")
local shots = 0

local function grab()
  camera.flush()
  local frame <close> = camera.get_frame(3000)
  if frame:info().pixel_format == "JPEG" then
    image.save_file(SHOT, frame)
  else
    local jpeg <close> = image.convert(frame, image.JPEG)
    image.save_file(SHOT, jpeg)
  end
  shots = shots + 1
end

-- AI Button: GPIO 7, active low (esp-mosaico-claw board_peripherals.yaml).
-- Claw may already own GPIO 7; then button.new returns nil, err and /button reports it.
local presses = 0
local ai_button, button_err = button.new(7, 0)
if ai_button then
  button.on(ai_button, "single_click", function() presses = presses + 1 end)
end

local app = http.app("buckl")
app:mount_static(WWW)

-- Fallback when Claw owns GPIO 7 (verified on the board): a tap on the touchscreen counts as an
-- AI Button press. Sampled on each /button poll (laptop polls ~5/s), counting new touch-downs.
local touch_down = false
local open_screen   -- defined below with draw()

local function poll_touch()
  local scr = open_screen()
  if not scr then return false end
  local ok, t = pcall(scr.touch, scr)
  if not ok or type(t) ~= "table" then return false end
  local down = #(t.points or {}) > 0
  if down and not touch_down then presses = presses + 1 end
  touch_down = down
  return true
end

app:get("/button", function(req)
  if ai_button then
    button.dispatch()
    return { json = { ok = true, presses = presses, source = "gpio7" } }
  end
  local ok = poll_touch()
  return { json = { ok = ok, presses = presses, source = ok and "touch" or "none",
                    error = tostring(button_err) } }
end)

app:get("/shot", function(req)
  local ok, result = pcall(grab)
  if not ok then
    return { json = { ok = false, error = tostring(result) }, status = 500 }
  end
  return { json = { ok = true, url = app:url() .. "shot.jpg", n = shots } }
end)

app:get("/imu", function(req)
  local s = sensor:read()
  return { json = { accel = s.accel, gyro = s.gyro } }
end)

-- ---------------------------------------------------------------------------------------------
-- POST /api/lua/buckl/screen : the laptop pushes BUCKL's screen state (same JSON as
-- /buckl/device/screen; reference rendering at http://localhost:8000/buckl/board).
-- Draws with Claw's display API (see draw() below). Alarm: the background flashes and the
-- motor buzzes on each push (the countdown pushes once a second). Everything is wrapped in
-- pcall, and the reply says whether it was drawn/buzzed, so the laptop's preflight shows it.
-- ---------------------------------------------------------------------------------------------
local json_ok, json = pcall(require, "json")
if not json_ok then json_ok, json = pcall(require, "cjson") end
local display_ok, display = pcall(require, "display")
-- Vibration motor (GPIO 8) belongs to Claw; drive it through its system_control capability,
-- which runs the motor for duration_ms (10..5000) and switches it off on a timer (non-blocking).
local cap_ok, capability = pcall(require, "capability")

local latest = nil          -- last screen JSON (decoded)

-- Claw `display` API (esp-claw lua_module_display): screen = display.open();
-- screen:begin({clear=c}) -> fill_rect / text / measure_text -> screen:present().
-- Built-in font: printable ASCII only, sizes 8..64, no alignment, no wrapping.
local screen = nil          -- opened once and kept open (closing it would blank the scene)
local W, H = 480, 480
local flash_on = false      -- alarm flash: toggles on each push (countdown pushes once a second)
local car_seen_at, car_since = nil, 0

local function rgb(c)       -- "#RRGGBB" -> "#rrggbb" (display accepts it; opaque)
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

open_screen = function()
  if not display_ok then return nil end
  if not screen then
    local ok, scr = pcall(display.open)
    if not ok then return nil end
    screen = scr
    local info = screen:info()
    W, H = info.width, info.height
  end
  return screen
end

local function draw(s)
  if not display_ok then error("no display module in this Lua runtime") end
  if not open_screen() then error("display.open failed") end
  local white = "#ffffff"
  local bg = rgb(s.color)
  if s.alarm then flash_on = not flash_on else flash_on = false end
  screen:begin({ clear = flash_on and darker(bg) or bg })

  -- title, shrunk to fit
  local title = ascii(s.title)
  local tsize = fit(title, 64, W - 40)
  centred(s.countdown and 110 or 150, title, tsize, white)

  -- line, wrapped (max 3 lines)
  local y = (s.countdown and 110 or 150) + tsize + 24
  for i, l in ipairs(wrap(ascii(s.line), 28, W - 48)) do
    if i > 3 then break end
    centred(y, l, 28, white); y = y + 36
  end

  -- countdown: big number
  if s.countdown ~= nil then centred(y + 16, tostring(s.countdown), 64, white) end

  -- trip verdict (summary)
  if s.verdict and s.verdict ~= "" then
    local vy = y + 12
    for i, l in ipairs(wrap(ascii(s.verdict), 20, W - 64)) do
      if i > 3 then break end
      centred(vy, l, 20, white); vy = vy + 26
    end
  end

  -- Car Check result: shown for 10 s after a new `car.at`
  local car = s.car
  if type(car) == "table" and car.at then
    local now = (os and os.time) and os.time() or 0
    if car.at ~= car_seen_at then car_seen_at, car_since = car.at, now end
    if now - car_since <= 10 then
      screen:fill_round_rect(24, H - 170, W - 48, 100, 12, display.color(0, 0, 0, 150))
      centred(H - 156, ascii(car.title), fit(ascii(car.title), 28, W - 72), white)
      centred(H - 116, ascii(car.urgency), fit(ascii(car.urgency), 24, W - 72), white)
    end
  end

  -- hint: what the AI button does now
  local hint = ascii(s.hint)
  if hint ~= "" then centred(H - 48, hint, fit(hint, 24, W - 40), white) end

  screen:present({ full = true })
  return true
end

local function buzz(ms)     -- -> true, or false + reason
  if not cap_ok then return false, "no capability module" end
  local ok, called, out, err = pcall(capability.call, "system_control",
                                     { operation = "vibrate", duration_ms = ms })
  if not ok then return false, tostring(called) end
  if not called then return false, tostring(err or out) end
  return true
end

app:post("/screen", function(req)
  local raw = req.body
  if type(raw) == "function" then raw = req:body() end
  if not json_ok then return { json = { ok = false, drawn = false, reason = "no json module" }, status = 500 } end
  local ok, s = pcall(json.decode, raw or "")
  if not ok or type(s) ~= "table" then
    return { json = { ok = false, drawn = false, reason = "bad json" }, status = 400 }
  end
  latest = s
  local buzzed, buzz_err = false, ""
  if s.alarm then buzzed, buzz_err = buzz(600) end   -- 0.6 s per push: pulses with the flash
  local drawn, err = pcall(draw, s)
  return { json = { ok = true, drawn = drawn, reason = drawn and "" or tostring(err),
                    buzzed = buzzed, buzz_error = buzz_err or "" } }
end)

-- GET /api/lua/buckl/buzz?ms=300 : test the motor from the laptop.
app:get("/buzz", function(req)
  local ms = math.tointeger(tonumber((req.query or {}).ms or "") or 300) or 300
  if ms < 10 then ms = 10 elseif ms > 5000 then ms = 5000 end
  local ok, err = buzz(ms)
  return { json = { ok = ok, ms = ms, error = err or "" } }
end)

print(app:url())
app:serve_forever()
