--[[
   OAD-H6 closed-loop spray-rate controller (ArduPilot Lua applet)

   Replaces AC_Sprayer's open-loop "pump PWM proportional to ground speed" with
   a feedforward + PI loop closed on a measured flow rate, so the applied rate
   in litres per hectare stays on target when the battery sags, the tank
   empties, a nozzle partially blocks or the vehicle slows down for a turn.

   Control law (identical to oad/control.py SprayRateController, which is what
   the offline simulation and the unit tests exercise):

       Q_target [L/min] = RATE [L/ha] * SWATH [m] * v [m/s] * 60 / 10000
       PWM_ff            = inverse pump curve (PWM0, A, B from the bench test)
       PWM                = PWM_ff + Kp*(Q_target - Q_meas) + Ki*integral

   Inputs
     * ground speed  : ahrs:groundspeed_vector()
     * measured flow : RPM instance OAD_FLOW_RPMI, scaled by OAD_FLOW_KF
                       (set RPM*_SCALING so RPM:get_rpm() reads pulses/second,
                        then L/min = pulses/s * 60 / K_factor[pulses/L])
     * enable        : the normal sprayer run flag, i.e. the mission's
                       DO_SPRAYER command or the RCx_OPTION=15 switch. There is
                       no Lua binding for AC_Sprayer's state, so we read the
                       SPINNER output (SERVOn_FUNCTION = 23), which AC_Sprayer
                       drives to SPRAY_SPINNER while spraying and to the channel
                       minimum when it stops. We never write that channel, so it
                       is a clean read-only indication - unlike the pump channel,
                       which this script overrides (reading that back would latch
                       the loop on).  Configure a spinner channel even if no
                       rotary atomiser is fitted; leave it unconnected.

   Outputs
     * pump PWM on the SERVOn_FUNCTION = 22 (sprayer pump) channel via
       SRV_Channels:set_output_pwm_chan_timeout(), which overrides AC_Sprayer
       for the timeout period and falls back to it if this script dies.
     * named-float telemetry + an OADS log message for post-flight analysis.

   Safety
     * Output is clamped to [OAD_PWM_MIN, OAD_PWM_MAX].
     * If the flow sensor goes quiet for OAD_FLOW_TO seconds while the pump is
       commanded above the dead band, the loop freezes the integrator, warns
       the GCS and reverts to pure feedforward (open loop) rather than winding
       the pump up to maximum.
     * If the vehicle is not armed, or ground speed is below OAD_SPD_MIN, the
       pump is commanded off.
     * The tank-empty estimate stops the pump after OAD_TANK_L litres have been
       delivered (integrated from measured flow), which protects a diaphragm
       pump from running dry.

   Install: copy to the SD card as APM/scripts/oad_rate_control.lua,
            set SCR_ENABLE=1, SCR_HEAP_SIZE>=100000, reboot.
--]]

-- ----------------------------------------------------------------- parameters
local PARAM_TABLE_KEY = 73           -- must be unique across installed scripts
local PARAM_TABLE_PREFIX = "OAD_"

assert(param:add_table(PARAM_TABLE_KEY, PARAM_TABLE_PREFIX, 14), "OAD: param table")

local function bind_param(name, idx, default)
   assert(param:add_param(PARAM_TABLE_KEY, idx, name, default),
          string.format("OAD: could not add %s%s", PARAM_TABLE_PREFIX, name))
   return Parameter(PARAM_TABLE_PREFIX .. name)
end

local OAD_ENABLE   = bind_param("ENABLE",   1, 0)      -- 0 = off, 1 = closed loop
local OAD_RATE     = bind_param("RATE",     2, 20.0)   -- target application rate [L/ha]
local OAD_SWATH    = bind_param("SWATH",    3, 3.0)    -- effective swath [m]
local OAD_PWM0     = bind_param("PWM0",     4, 1120)   -- pump start PWM (dead band)
local OAD_CURVE_A  = bind_param("CURVE_A",  5, 0.0015) -- L/min per PWM count
local OAD_CURVE_B  = bind_param("CURVE_B",  6, 0.0)    -- L/min per PWM count^2
local OAD_KP       = bind_param("KP",       7, 120.0)  -- PWM per (L/min)
local OAD_KI       = bind_param("KI",       8, 120.0)  -- PWM per (L/min . s)
local OAD_PWM_MIN  = bind_param("PWM_MIN",  9, 1120)
local OAD_PWM_MAX  = bind_param("PWM_MAX", 10, 2000)
local OAD_SPD_MIN  = bind_param("SPD_MIN", 11, 1.0)    -- minimum ground speed [m/s]
local OAD_FLOW_KF  = bind_param("FLOW_KF", 12, 5880)   -- flow meter K [pulses/L]
local OAD_FLOW_RPMI = bind_param("FLOW_RPMI", 13, 0)   -- RPM instance (0 based)
local OAD_TANK_L   = bind_param("TANK_L",  14, 5.0)    -- usable tank volume [L]

-- --------------------------------------------------------------------- state
local K_SPRAYER_PUMP = 22            -- SRV_Channel::k_sprayer_pump
local K_SPRAYER_SPINNER = 23         -- SRV_Channel::k_sprayer_spinner
local LOOP_MS = 100                  -- 10 Hz: fast next to a 2 Hz flow sensor
local OVERRIDE_MS = 300              -- servo override timeout (> 2 loop periods)
local FLOW_TIMEOUT_S = 1.5

local integrator = 0.0
local q_ref = 0.0                    -- reference-model flow (pump+hose lag)
local REF_TAU = 0.35                 -- s, from the bench step test (docs/11 S-2)
local applied_l = 0.0
local sprayed_ha = 0.0
local last_flow_time = 0
local last_ms = 0
local warned_flow = false
local pump_chan = nil
local spin_chan = nil

local function clamp(v, lo, hi)
   if v < lo then return lo end
   if v > hi then return hi end
   return v
end

-- target flow [L/min] for a ground speed [m/s]
local function flow_target(speed)
   return OAD_RATE:get() * OAD_SWATH:get() * speed * 60.0 / 10000.0
end

-- inverse of the fitted pump curve  Q = A*d + B*d^2 ,  d = pwm - PWM0
local function feedforward_pwm(q)
   if q <= 0 then return OAD_PWM0:get() end
   local a, b = OAD_CURVE_A:get(), OAD_CURVE_B:get()
   local d
   if math.abs(b) < 1e-12 then
      d = q / a
   else
      d = (-a + math.sqrt(a * a + 4.0 * b * q)) / (2.0 * b)
   end
   return OAD_PWM0:get() + d
end

-- measured flow [L/min] from the pulse-counting RPM backend
local function measured_flow()
   local rpm_val = RPM:get_rpm(math.floor(OAD_FLOW_RPMI:get()))
   if rpm_val == nil then
      return nil
   end
   -- AP_RPM computes rpm = SCALING * (1e6 / dt_us) * 60, so with
   -- RPM*_SCALING = 1.0 get_rpm() returns PULSES PER MINUTE:
   return rpm_val / OAD_FLOW_KF:get()
end

-- Is AC_Sprayer asking for spray? It writes the spinner channel to
-- SPRAY_SPINNER while spraying and to SERVOn_MIN when stopped.
local spin_min_pwm = nil
local function sprayer_requested()
   if spin_chan == nil then return false end
   local pwm = SRV_Channels:get_output_pwm_chan(spin_chan)
   if pwm == nil or pwm == 0 then return false end
   if spin_min_pwm == nil then
      local p = Parameter(string.format("SERVO%d_MIN", spin_chan + 1))
      spin_min_pwm = (p ~= nil) and p:get() or 1000
   end
   return pwm > spin_min_pwm + 20
end

-- ---------------------------------------------------------------------- loop
local function update()
   if OAD_ENABLE:get() < 1 then
      return update, 500
   end
   if pump_chan == nil or spin_chan == nil then
      pump_chan = SRV_Channels:find_channel(K_SPRAYER_PUMP)
      spin_chan = SRV_Channels:find_channel(K_SPRAYER_SPINNER)
      if pump_chan == nil then
         gcs:send_text(3, "OAD: no SERVOn_FUNCTION=22 (sprayer pump) channel")
         return update, 2000
      end
      if spin_chan == nil then
         gcs:send_text(3, "OAD: no SERVOn_FUNCTION=23 channel (needed as spray-on flag)")
         return update, 2000
      end
      gcs:send_text(6, string.format("OAD: rate control on servo %d, flag from servo %d",
                                     pump_chan + 1, spin_chan + 1))
   end

   local now = millis():toint()
   local dt = (last_ms == 0) and (LOOP_MS / 1000.0) or ((now - last_ms) / 1000.0)
   last_ms = now
   if dt <= 0 or dt > 1.0 then
      dt = LOOP_MS / 1000.0
   end

   local vel = ahrs:groundspeed_vector()
   local speed = (vel ~= nil) and vel:length() or 0.0
   local flow = measured_flow()
   local flow_ok = true
   if flow ~= nil and flow > 0.01 then
      last_flow_time = now
      warned_flow = false
   elseif (now - last_flow_time) > FLOW_TIMEOUT_S * 1000 then
      flow_ok = false
   end
   if flow == nil then
      flow = 0.0
      flow_ok = false
   end

   local running = arming:is_armed() and sprayer_requested() and speed >= OAD_SPD_MIN:get()
   if applied_l >= OAD_TANK_L:get() then
      running = false
      gcs:send_text(4, "OAD: tank empty estimate - pump stopped")
   end

   local pwm
   if not running then
      integrator = 0.0
      q_ref = 0.0
      pwm = OAD_PWM_MIN:get()
      -- let AC_Sprayer own the channel again when we are not controlling
      SRV_Channels:set_output_pwm_chan_timeout(pump_chan, math.floor(pwm), OVERRIDE_MS)
   else
      local q_target = flow_target(speed)
      -- reference model: ask the PI part to follow what the pump CAN do, so the
      -- integrator does not fight the transport lag after every speed change
      q_ref = q_ref + (dt / (REF_TAU + dt)) * (q_target - q_ref)
      local ff = clamp(feedforward_pwm(q_target), OAD_PWM_MIN:get(), OAD_PWM_MAX:get())
      local err = q_ref - flow
      -- back-calculation anti-windup, identical to oad/control.py and
      -- firmware/spray_node/src/spray_core.cpp (Tt = 0.2 s)
      local raw = ff + OAD_KP:get() * err + integrator
      pwm = clamp(raw, OAD_PWM_MIN:get(), OAD_PWM_MAX:get())
      if flow_ok then
         integrator = integrator + (OAD_KI:get() * err + (pwm - raw) / 0.2) * dt
         integrator = clamp(integrator, OAD_PWM_MIN:get() - ff, OAD_PWM_MAX:get() - ff)
      else
         integrator = 0.0      -- no information: fall back to pure feedforward
         if not warned_flow then
            gcs:send_text(4, "OAD: no flow pulses - open loop (check sensor/filter)")
            warned_flow = true
         end
      end
      SRV_Channels:set_output_pwm_chan_timeout(pump_chan, math.floor(pwm + 0.5), OVERRIDE_MS)

      applied_l = applied_l + flow / 60.0 * dt
      sprayed_ha = sprayed_ha + speed * OAD_SWATH:get() * dt / 10000.0
   end

   local applied_rate = (sprayed_ha > 1e-9) and (applied_l / sprayed_ha) or 0.0
   gcs:send_named_float("SPRAY_Q", flow)
   gcs:send_named_float("SPRAY_LHA", applied_rate)
   gcs:send_named_float("SPRAY_L", applied_l)
   -- OADS: one row per loop for post-flight analysis (see oad/logs.py)
   logger:write("OADS", "spd,qtgt,qmeas,pwm,lha,litres",
                "ffffff", "n-----", "------",
                speed, running and flow_target(speed) or 0.0, flow, pwm, applied_rate, applied_l)

   return update, LOOP_MS
end

gcs:send_text(6, "OAD: closed-loop spray rate controller loaded")
return update, 1000
