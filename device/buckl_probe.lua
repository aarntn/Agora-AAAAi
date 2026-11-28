-- buckl_probe.lua : UNTESTED on hardware. For ESP-Mosaico running Mosaico Claw.
-- GET /api/lua/buckl/shot -> one JPEG frame (camera stays open)
-- GET /api/lua/buckl/imu  -> one raw IMU sample
-- GET /api/lua/buckl/button -> AI Button presses since boot (poll ~5/s)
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

print(app:url())
app:serve_forever()
