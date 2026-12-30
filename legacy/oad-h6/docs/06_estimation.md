# 6 · Estimate motion when a sensor goes quiet

How far can a cart move between position fixes? An accelerometer gives
frequent updates, but a small persistent error gets integrated twice. An
absolute position fix offers a second opinion. Here we can calculate the true
motion independently and compare both estimates to it.

![Synthetic position, observations and error during an eight-second outage](cart.png)

## 1. Run the controlled experiment

```sh
python -m scripts.estimation_lab
python -m scripts.estimation_lab --no-outage --out build/continuous
python -m scripts.estimation_lab --bias 0.06 --out build/bias
```

Each run writes a CSV and a plot. [The generator](../scripts/estimation_lab.py)
moves a cart from rest along a straight track for 30 s. Its exact position is
`4 × (1 − cos(2πt / 12))` metres. The cart reaches 8 m at 6 s and returns to
0 m at 12 s. Acceleration measurements average each 0.05 s interval and add
independent noise with standard deviation 0.25 m/s². Position fixes arrive
every 0.5 s with standard deviation 0.5 m. The first state is known exactly.

```text
                               known trajectory ────────────────┐
                                      │                        │
                   ┌──────────────────┴──────────────┐         │
             noisy acceleration               noisy position   │
                   │                                 │         │
      last state → predict ──────┬─ fix present → correct      │
                   ↑             │                   │         │
                   │             └─ fix absent ──────┤         │
                   └────────────────── next state ←──┘         │
                                           └────── compare to truth
```

The position outage removes scheduled fixes from 10 s up to, but excluding,
18 s. There are 16 missing fixes. A blank cell in `fix_m` means **no
observation**. Zero would mean that a sensor actually reported the origin.
The first acceleration cell is empty because no sample interval has elapsed.

## 2. Work through one Kalman update

Open [AxisFilter](../oad/estimation.py). The state contains position and
velocity. Its 2 × 2 covariance P stores position variance, velocity variance
and their shared uncertainty. The off-diagonal entries let a position fix
change the estimated velocity.

For interval h and measured acceleration a, use the constant-acceleration
approximation over one step.

```text
F = [ 1  h ]       G = [ h²/2 ]      H = [ 1  0 ]
    [ 0  1 ]           [  h   ]

x_pred = F x + G a
P_pred = F P Fᵀ + σa² G Gᵀ
```

The noise term comes from multiplying the same acceleration error by both
entries of G. Here σa is per sample. A continuous noise density would
require a different discretisation.

1. For a hand calculation start with zero state and covariance. Set h = 1 s,
   a = 2 m/s², σa = 2 m/s² and position standard deviation σp = 1 m.
2. Predict 1 m and 2 m/s. Multiplying out the outer product gives
   `P_pred = [[1, 2], [2, 4]]`.
3. Observe 3 m. The innovation, or observed minus predicted position, is 2 m.
   Its variance is `S = P_pred[0,0] + σp² = 2` square metres.
4. Divide the first covariance column by S. The gain is `[0.5, 1]`.
   Add gain times innovation to obtain **2 m and 4 m/s**.
5. The corrected covariance is `[[0.5, 1], [1, 2]]`. The code uses the
   Joseph form `(I − KH) P_pred (I − KH)ᵀ + K σp² Kᵀ` to limit numerical
   cancellation. Confirm the arithmetic with
   `python -m pytest -q tests/test_estimation.py::test_hand_calculation`.

## 3. Read the results

Root mean square error is the square root of the mean of squared differences
between each estimate and truth over **all 601 timestamps**. Results for
seed 42 are reproducible for the tested setup.

| Experiment | Fixes | Dead reckoning RMSE | Fused RMSE |
| --- | ---: | ---: | ---: |
| Eight-second outage | 44 | 1.122 m | 0.202 m |
| All scheduled fixes | 60 | 1.122 m | 0.154 m |
| Outage plus +0.06 m/s² offset | 44 | 10.991 m | 1.159 m |

**Read the lower plot carefully.** Just before fixes resume, the predicted
position standard deviation is 1.300 m. At 18 s it drops to 0.467 m, yet the
absolute error increases from 0.211 m to 0.679 m. An individual noisy fix can
move the answer farther from truth even when it reduces model uncertainty.
The shaded band is a model prediction, never a guaranteed bound.

## 4. Investigate a failure

- **Bias.** Predict how much constant acceleration bias alone adds to dead
  reckoning at 30 s. The answer is ½ × 0.06 × 30² = 27 m. Compare the last
  `dead_m` values between the two runs with an outage. The error band is
  unchanged because the filter assumes zero-mean noise.
- **Repeatability.** Run each variant again with `--seed 17` in separate
  directories. Explain why the two zero-bias runs still share the same dead
  reckoning trajectory. The generator draws all measurements before removing
  fixes. Different seeds need not give the same ranking of individual errors.
- **A jump to the origin.** Check whether a spreadsheet filled blank
  observations with zero. Inspect the raw CSV before changing the filter.
- **Intervals out of order.** The filter rejects zero, negative and nonfinite
  time steps. Check clock units and repeated timestamps in the input.

This lab assumes one level axis, known initial conditions and synchronous
measurements. It has no attitude, gravity vector, time delay or bias state.
[ArduPilot's EKF overview](https://ardupilot.org/copter/docs/common-apm-navigation-extended-kalman-filter-overview.html)
describes the wider problem. In the [upstream source](https://github.com/ArduPilot/ardupilot/blob/d9c5097c3d8333435712ffed86bca8ce00c4bb46/libraries/AP_NavEKF3/AP_NavEKF3_PosVelFusion.cpp#L806)
look for the opposite innovation sign and the subtraction in the state
update. Both signs change together. For a ground robot or a linear stage,
the same reasoning applies to asynchronous sensor readings and to separating
reference measurements from estimates.
