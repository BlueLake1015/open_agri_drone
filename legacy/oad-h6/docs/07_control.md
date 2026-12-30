# 7 · Why feedback can leave a steady error

Use a virtual wheel with normalised speed y and drive command u. When the
command is constant, the model approaches it with a one-second time constant.
The example is dimensionless apart from time. No motor or I/O is involved.

```text
reference ──→ (+) ── error ──→ PI controller ── command ──→ wheel ──→ speed
               − ↑                                                      │
                 └────────────────── measured speed ────────────────────┘
```

## 1. Predict the result

For a target of 1, unity proportional gain gives `u = 1 − y`. At steady
speed the wheel model requires `u = y`. Solving both equations gives
**y = 0.5**. Increasing the proportional gain to K gives `y = K / (1 + K)`.
A gain of 3 therefore leaves a quarter of the target as error.

The integral term remembers past error. A nonzero stored value can maintain
a command even after the current error reaches zero.

## 2. Run two experiments

Read `PID.update` in [the controller module](../oad/control.py). From the
repository root, run this script in the activated environment.

```sh
python - <<'PY'
from oad.control import PID

for kp, ki in [(1, 0), (1, 1)]:
    wheel = PID(kp=kp, ki=ki)
    y = 0.0
    dt = 0.02
    for _ in range(500):
        u = wheel.update(1.0, y, dt)
        y += dt * (u - y)
    print(f"kp={kp} ki={ki} speed={y:.5f}")
PY
```

After ten seconds expect 0.50000 with proportional control and 0.99996 with
integral action added. The first update commands 1 in both runs. That step
moves the speed to 0.02. In the second run it also stores 0.02 for the next
command. This order matters when comparing discrete simulations.

## 3. Check boundaries and timing

```sh
python -m pytest -q tests/test_control_sim.py -k 'pid or anti_windup or derivative or first_order'
```

The [seven selected checks](../tests/test_control_sim.py) cover proportional
output, integration order, clamping, two windup responses, derivative kick
and a first-order step. They exercise the teaching model only.

- **Exercise E7-1.** Add `(3, 0)` to the list. Expect 0.75000. If both runs
  look identical check whether the controller was recreated inside the loop,
  which erases the integrator every iteration.
- **Exercise E7-2.** Set an upper command limit of 0.6 in the constructor.
  No constant command within that limit can sustain speed 1. Inspect the
  actual command before blaming the measurement.
- **Exercise E7-3.** Read the two cases in the anti-windup test. Conditional
  integration pauses accumulation when it would push farther into a limit.
  Back-calculation uses the difference between requested and available
  commands to correct the stored value. Both cases also clamp the stored
  value, so this test alone cannot establish that one strategy is superior.

A wheel speed controller on a rover and a conveyor speed controller can use
the same feedback diagram. Their dynamics, sensing delays and limits must be
measured independently. The numbers here describe only the virtual wheel.
