--[[
spray_permit.lua - tells the spray board when the pump may run.
SPDX-License-Identifier: GPL-3.0-or-later

While spraying is allowed this script switches relay 2 on and off ten times a
second. Relay 2 feeds the 12VSW contact of the belly port. The spray board
keeps the pump powered only while that contact keeps alternating. If this
script stops, the flight controller hangs, the cable breaks or the relay sticks
in either position, the pump loses power within about 1.5 seconds.

Spraying is allowed only when all of these hold:
  * armed, in AUTO mode, position estimate healthy
  * radio link good and the spray switch on (RCx_OPTION = 300)
  * no battery failsafe. The tank is battery 3, so an empty tank counts.
  * rangefinder height between HEIGHT_MIN and HEIGHT_MAX

After any stop except a brief height error, the pilot must turn the spray
switch off and on again. The script also turns ArduPilot's own sprayer off,
because by itself it stays on during a return-to-home.

Needs, on the flight controller: quiver-spray.param. DRAFT: simulation only.
--]]

local RELAY = 1                 -- relay 2, counted from zero
local AUTO = 3
local SWITCH = 300              -- auxiliary function "Scripting1"
local SPRAYER = 15              -- auxiliary function "Sprayer enable"
local DOWN = 25                 -- rangefinder orientation
local HEIGHT_MIN, HEIGHT_MAX = 1.0, 5.0
local PERIOD_MS = 50

local need_reset = true         -- wait for the switch to be seen off
local allowed, level = false, false

local function blocked_by()
    if not arming:is_armed() then return "disarmed" end
    if vehicle:get_mode() ~= AUTO then return "not in AUTO" end
    if not rc:has_valid_input() then return "no radio" end
    if rc:get_aux_cached(SWITCH) ~= 2 then return "switch off" end
    if battery:has_failsafed() then return "battery or tank low" end
    if not ahrs:healthy() then return "position estimate" end
    return nil
end

local function height_ok()
    if not rangefinder:has_data_orient(DOWN) then return false end
    local h = rangefinder:distance_orient(DOWN)
    return h >= HEIGHT_MIN and h <= HEIGHT_MAX
end

local function update()
    local reason = blocked_by()
    if rc:has_valid_input() and rc:get_aux_cached(SWITCH) == 0 then
        need_reset = false
    end
    if reason == nil and need_reset then
        reason = "turn the switch off and on"
    elseif reason ~= nil and reason ~= "switch off" and allowed then
        need_reset = true
    end

    local now_allowed = reason == nil and height_ok()
    if now_allowed then
        level = not level
        if level then relay:on(RELAY) else relay:off(RELAY) end
    else
        level = false
        relay:off(RELAY)
        if reason ~= nil then
            rc:run_aux_function(SPRAYER, 0)
        end
    end
    if now_allowed ~= allowed then
        allowed = now_allowed
        gcs:send_text(allowed and 6 or 4, allowed and "Spray: allowed" or "Spray: stopped, " .. (reason or "height"))
    end
    return update, PERIOD_MS
end

relay:off(RELAY)
gcs:send_text(6, "Spray: permit script ready")
return update, 1000
