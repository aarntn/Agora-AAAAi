-- buckl_probe.lua : Kopilot's routes on the ESP-Mosaico running Mosaico Claw (tested on the board).
-- GET  /api/lua/buckl/shot   -> {"url": "/lua/buckl/shot.jpg"} (the JPEG is served as a static file)
-- GET  /api/lua/buckl/imu    -> one raw IMU sample
-- GET  /api/lua/buckl/button -> presses since boot (screen taps; GPIO 7 if Claw ever frees it)
-- POST /api/lua/buckl/screen -> Kopilot's screen JSON; forwarded to the screen job (buckl_screen.lua)
-- GET  /api/lua/buckl/buzz?ms=N -> test the vibration motor
-- Started on boot by a Claw router rule (run_script, async) on startup/boot_completed.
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

-- The screen job owns the display and runs a loop (NO LINK, alarm flash, touch). It gives
-- semaphore "buckl_tap" for each new touch-down; a tap counts as an AI Button press, since Claw
-- owns GPIO 7 (verified on the board). Screen JSON goes to it on queue "buckl_scr".
local thread = require("thread")
local sync = thread.sync
pcall(sync.queue_create, "buckl_scr", { depth = 4, item_size = 2048 })
pcall(sync.sem_create, "buckl_tap", { max = 255, initial = 0 })
local SCREEN_JOB = storage.join_path(storage.get_root_dir(), "scripts", "buckl_screen.lua")
local screen_ok, screen_err = thread.start(SCREEN_JOB, nil, { name = "buckl_screen", replace = true })
print("screen job", screen_ok, screen_err)

app:get("/button", function(req)
  if ai_button then button.dispatch() end
  while sync.sem_take("buckl_tap", 0) do presses = presses + 1 end
  return { json = { ok = true, presses = presses, source = ai_button and "gpio7+touch" or "touch",
                    screen_job = screen_ok and true or false } }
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
-- POST /api/lua/buckl/screen : the laptop pushes Kopilot's screen state (same JSON as
-- /buckl/device/screen; reference rendering at http://localhost:8000/buckl/board).
-- Forwarded to the screen job (buckl_screen.lua), which draws it. Alarm: the motor buzzes on
-- each push here (the countdown pushes once a second); the screen job flashes on its own timer.
-- The reply says whether the update reached the screen job, so the laptop's preflight shows it.
-- ---------------------------------------------------------------------------------------------
local json_ok, json = pcall(require, "json")
-- Vibration motor (GPIO 8) belongs to Claw; drive it through its system_control capability,
-- which runs the motor for duration_ms (10..5000) and switches it off on a timer (non-blocking).
local cap_ok, capability = pcall(require, "capability")

local function buzz(ms)     -- -> true, or false + reason
  if not cap_ok then return false, "no capability module" end
  local ok, called, out, err = pcall(capability.call, "system_control",
                                     { operation = "vibrate", duration_ms = ms })
  if not ok then return false, tostring(called) end
  if not called then return false, tostring(err or out) end
  return true
end

app:post("/screen", function(req)
  local raw = req.body or ""
  if not json_ok then return { json = { ok = false, drawn = false, reason = "no json module" }, status = 500 } end
  local ok, s = pcall(json.decode, raw)
  if not ok or type(s) ~= "table" then
    return { json = { ok = false, drawn = false, reason = "bad json" }, status = 400 }
  end
  local buzzed, buzz_err = false, ""
  if s.alarm then buzzed, buzz_err = buzz(600) end   -- 0.6 s per push (once a second): pulses
  if #raw > 2048 then
    return { json = { ok = true, drawn = false, reason = "screen JSON over 2048 bytes" } }
  end
  local sent, err = sync.queue_send("buckl_scr", raw, 200)
  return { json = { ok = true, drawn = sent and true or false,
                    reason = sent and "" or ("screen job not taking updates: " .. tostring(err or screen_err)),
                    buzzed = buzzed, buzz_error = buzz_err or "" } }
end)

-- ---------------------------------------------------------------------------------------------
-- GET /api/lua/buckl/listen?ms=4000 : Car Walkaround "listen to the engine". For `ms` the board
-- reads the microphone spectrum (32 bands, FFT 1024) and the IMU together (sound + vibration),
-- shows live bars on its screen, and returns the raw numbers. The laptop classifies them into a
-- fixed label list with fixed advice (experimental; never a diagnosis).
-- ---------------------------------------------------------------------------------------------
local audio_ok, audio = pcall(require, "audio")
local system = require("system")

local function listen(ms, tyre_mode)
  if not audio_ok then error("no audio module") end
  local input, err = audio.open_input({ sample_rate = 16000, channels = 1, bits = 16 })
  if not input then error("microphone: " .. tostring(err)) end
  local analyzer, aerr = audio.analyzer({ input = input })
  if not analyzer then input:close(); error("analyzer: " .. tostring(aerr)) end
  local frames, vib, rate = {}, {}, 16000
  local ok, perr = pcall(function()
    local t0 = system.millis()
    while system.millis() - t0 < ms do
      local sp, serr = analyzer:read_spectrum({ fft_size = 1024, bands = 32 })
      if not sp then error("spectrum: " .. tostring(serr)) end
      rate = sp.sample_rate or rate
      -- Only loudness and peak pitch go to the laptop (all it uses). The 32 bands stay on the board for
      -- the live bars: with them a 6 s reply is ~16 KB, and Claw's server cut such replies short over
      -- the phone hotspot (seen at 2.8 and 5.6 KB).
      frames[#frames + 1] = { r = sp.rms, f = math.floor(sp.peak_freq_hz or 0) }
      local s = sensor:read()
      vib[#vib + 1] = { s.accel.x, s.accel.y, s.accel.z }
      if #frames % 3 == 1 then        -- live bars on the board's screen (screen job draws them)
        pcall(sync.queue_send, "buckl_scr", json.encode({
          title = tyre_mode and "TAP TYRE" or "LISTENING", color = "#0369A1",
          line = tyre_mode and "Tap the tread 3 times" or "Hold me near the engine",
          hint = string.format("%d s", (ms - (system.millis() - t0)) // 1000 + 1), bars = sp.bands }), 0)
      end
    end
  end)
  pcall(analyzer.close, analyzer)
  pcall(input.close, input)
  if not ok then error(perr) end
  return { ok = true, sample_rate = rate, fft_size = 1024, frames = frames, imu = vib, ms = ms }
end

app:get("/listen", function(req)
  local ms = math.tointeger(tonumber((req.query or {}).ms or "") or 4000) or 4000
  if ms < 1000 then ms = 1000 elseif ms > 8000 then ms = 8000 end
  local tyre_mode = (req.query or {}).mode == "tyre"
  local ok, result = pcall(listen, ms, tyre_mode)
  if not ok then return { json = { ok = false, error = tostring(result) }, status = 500 } end
  return { json = result }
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
