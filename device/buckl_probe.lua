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

local function grab()
  camera.flush()
  local frame <close> = camera.get_frame(3000)
  if frame:info().pixel_format == "JPEG" then
    return frame:data()
  end
  local jpeg <close> = image.convert(frame, image.JPEG)
  return jpeg:data()
end

-- AI Button: GPIO 7, active low (esp-mosaico-claw board_peripherals.yaml).
local presses = 0
local ai_button = button.new(7, 0)
if ai_button then
  button.on(ai_button, "single_click", function() presses = presses + 1 end)
end

local app = http.app("buckl")

app:get("/button", function(req)
  if ai_button then button.dispatch() end
  return { json = { ok = ai_button ~= nil, presses = presses } }
end)

app:get("/shot", function(req)
  local ok, result = pcall(grab)
  if not ok then
    return { json = { ok = false, error = tostring(result) }, status = 500 }
  end
  return { body = result, content_type = "image/jpeg" }
end)

app:get("/imu", function(req)
  local s = sensor:read()
  return { json = { accel = s.accel, gyro = s.gyro } }
end)

-- ---------------------------------------------------------------------------------------------
-- POST /api/lua/buckl/screen : the laptop pushes BUCKL's screen state (same JSON as
-- /buckl/device/screen; reference rendering at http://localhost:8000/buckl/board).
-- UNTESTED: the Claw display / vibration modules are not documented in this repo. Everything is
-- wrapped in pcall, and the reply says whether it was drawn, so the laptop's preflight shows it.
-- TODO for the board's coding agent: implement draw() with Claw's real display API (480x480):
--   full-screen background = s.color, big centred s.title, smaller s.line below, s.hint at the
--   bottom, s.countdown (if not nil) as a big number; flash the background while s.alarm is true.
-- ---------------------------------------------------------------------------------------------
local json_ok, json = pcall(require, "json")
if not json_ok then json_ok, json = pcall(require, "cjson") end
local display_ok, display = pcall(require, "display")
local lvgl_ok, lvgl = pcall(require, "lvgl")
local vib_ok, vibration = pcall(require, "vibration")

local latest = nil          -- last screen JSON (decoded), kept so draw() can redraw/flash
local last_alarm = false

local function hex(c)       -- "#RRGGBB" -> 0xRRGGBB
  return tonumber((c or "#000000"):sub(2), 16) or 0
end

local function draw(s)
  if display_ok and display.fill and display.text then          -- guessed API: adapt to Claw
    display.fill(hex(s.color))
    display.text(s.title or "", 240, 190, { size = 48, color = 0xFFFFFF, align = "center" })
    display.text(s.line or "", 240, 260, { size = 24, color = 0xFFFFFF, align = "center" })
    if s.countdown then display.text(tostring(s.countdown), 240, 340, { size = 72, color = 0xFFFFFF, align = "center" }) end
    display.text(s.hint or "", 240, 450, { size = 18, color = 0xFFFFFF, align = "center" })
    if display.flush then display.flush() end
    return true
  end
  if lvgl_ok then
    error("lvgl module present: implement draw() with it")
  end
  error("no display module (display/lvgl) available in this Lua runtime")
end

local function buzz(on)
  if not vib_ok then return end
  pcall(function()
    if on and vibration.start then vibration.start() elseif (not on) and vibration.stop then vibration.stop() end
  end)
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
  if s.alarm ~= last_alarm then buzz(s.alarm); last_alarm = s.alarm end
  local drawn, err = pcall(draw, s)
  return { json = { ok = true, drawn = drawn, reason = drawn and "" or tostring(err) } }
end)

print(app:url())
app:serve_forever()
