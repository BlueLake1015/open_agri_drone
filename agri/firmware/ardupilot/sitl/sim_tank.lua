--[[
sim_tank.lua - stands in for the spray board, in the simulator only.
SPDX-License-Identifier: GPL-3.0-or-later

NEVER load this on an aircraft. On the aircraft the real board measures the
real flow and sends the tank level over CAN; this script invents it.

This build of SITL has no CAN bus, so the board cannot be on the simulated
bus. The chain we need to test is still the whole chain:

    pump demand -> flow -> tank empties -> battery 3 goes low
        -> ArduPilot's failsafe -> return to launch -> permit stops the pump

so this script reproduces the board's own behaviour:

  * it only lets liquid flow while relay 2 keeps alternating, which is the
    permit the board insists on (spray_permit.lua drives it at 10 Hz, and the
    board's hardware cuts pump power about 1.5 s after it stops);
  * it turns the pump demand on output 9 into a flow, using the same full
    scale the board uses (SCR_USER2, 3.0 L/min at 100 %);
  * it reports the tank as battery 3 the way dronecan_lite.cpp does: amps are
    litres per hour, milliamp-hours are millilitres, a healthy board reads
    12 V and a faulty one 2 V.

Parameters: SCR_USER1 tank litres, SCR_USER2 litres per minute at full demand.
Set BATT3_MONITOR to 29 (Scripting). The thresholds (BATT3_CAPACITY,
BATT3_LOW_MAH, BATT3_FS_LOW_ACT) stay exactly as they are on the aircraft.
--]]

local SPRAYER_PUMP = 22         -- SERVO_FUNCTION k_sprayer_pump
local RELAY = 1                 -- relay 2, counted from zero
local BATTERY = 2               -- battery 3, counted from zero
-- The permit alternates every 50 ms, so watching it at 50 ms or slower can
-- alias into seeing a steady level and calling the pump dead. The real board
-- watches the line with a charge pump, not a sampler. 20 ms is fast enough.
local PERIOD_MS = 20
local PUBLISH_EVERY = 5         -- report the tank at 10 Hz, like the board
local PERMIT_TIMEOUT_MS = 1500  -- the board's own hardware timeout

local tank_l = param:get('SCR_USER1') or 5.0
local full_scale_lpm = param:get('SCR_USER2') or 3.0
local pwm_off = param:get('SERVO9_MIN') or 1000
local pwm_max = param:get('SERVO9_MAX') or 2000

local applied_l = 0.0
local last_ms = millis():toint()
local last_relay = relay:get(RELAY)
local last_edge_ms = 0
local announced_empty = false

local state = BattMonitorScript_State()
local ticks = 0

local function permit_alive(now)
    local level = relay:get(RELAY)
    if level ~= last_relay then
        last_relay = level
        last_edge_ms = now
    end
    return last_edge_ms > 0 and (now - last_edge_ms) < PERMIT_TIMEOUT_MS
end

local function demanded_lpm()
    local pwm = SRV_Channels:get_output_pwm(SPRAYER_PUMP)
    if pwm == nil or pwm <= pwm_off then
        return 0.0
    end
    local fraction = (pwm - pwm_off) / (pwm_max - pwm_off)
    if fraction > 1.0 then fraction = 1.0 end
    return fraction * full_scale_lpm
end

local function update()
    local now = millis():toint()
    local dt = (now - last_ms) / 1000.0
    last_ms = now

    local flow_lpm = 0.0
    if permit_alive(now) and applied_l < tank_l then
        flow_lpm = demanded_lpm()
        applied_l = applied_l + flow_lpm * dt / 60.0
        if applied_l > tank_l then applied_l = tank_l end
    end

    local remaining_l = tank_l - applied_l
    if remaining_l <= 0 and not announced_empty then
        announced_empty = true
        gcs:send_text(4, string.format('Tank: empty after %.2f L', applied_l))
    end

    ticks = ticks + 1
    if ticks % PUBLISH_EVERY ~= 0 then
        return update, PERIOD_MS
    end

    state:healthy(true)
    state:voltage(12.0)                         -- 2.0 V would mean a board fault
    state:current_amps(flow_lpm * 60.0)         -- litres per hour
    state:consumed_mah(applied_l * 1000.0)      -- millilitres
    state:capacity_remaining_pct(math.floor(remaining_l / tank_l * 100 + 0.5))
    state:cell_count(1)
    state:cell_voltages(0, 12000)
    state:temperature(20.0)
    battery:handle_scripting(BATTERY, state)

    return update, PERIOD_MS
end

gcs:send_text(6, string.format('Tank: simulated board ready, %.1f L', tank_l))
return update, 1000
