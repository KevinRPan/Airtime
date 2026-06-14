#!/usr/bin/env python3
"""
Tests for the offline jump-detection algorithm in ``analyze_jumps.py``.

These tests synthesize physically realistic CoreMotion-style signals and check
that the detector finds the right jumps with the right airtime and rotation.

The key physical fact they encode: during genuine freefall the accelerometer
measures ~0G of *specific force* (weightlessness), but CoreMotion's
``userAcceleration`` magnitude sits near ~1.0G because it equals ``-gravity``.
A detector that looks for ``userAcceleration -> 0`` therefore never fires; the
correct freefall signal is ``|userAcceleration + gravity| -> 0``.

Run directly (``python3 test_algorithm.py``) or under pytest.
"""

import numpy as np
import pandas as pd

from analyze_jumps import detect_jumps_offline

SAMPLE_RATE = 50.0
DT = 1.0 / SAMPLE_RATE
GRAVITY = np.array([0.0, 0.0, -1.0])  # constant device-frame gravity, 1G

RNG = np.random.default_rng(42)


# ── Synthetic signal generation ───────────────────────────────────────────────

def _ground_samples(duration_s):
    """Standing/gliding: near-zero user acceleration, ~1G specific force."""
    n = int(duration_s * SAMPLE_RATE)
    user = RNG.normal(0.0, 0.02, size=(n, 3))
    rot_z = RNG.normal(0.0, 0.05, size=n)
    return user, rot_z


def _compression_samples():
    """Push-off: a ~2.5G spike in user acceleration before leaving the ground."""
    n = int(0.12 * SAMPLE_RATE)
    ramp = np.sin(np.linspace(0, np.pi, n)) * 2.5
    user = np.zeros((n, 3))
    user[:, 2] = ramp  # vertical push
    rot_z = RNG.normal(0.0, 0.05, size=n)
    return user, rot_z


def _freefall_samples(duration_s, spin_degrees):
    """Airborne: specific force ~0, so userAccel ~ -gravity. Spin about z."""
    n = max(1, int(duration_s * SAMPLE_RATE))
    # userAcceleration = -gravity + small noise  ->  |userAccel| ~ 1G
    user = np.tile(-GRAVITY, (n, 1)) + RNG.normal(0.0, 0.02, size=(n, 3))
    omega = np.radians(spin_degrees) / (n * DT)  # constant rate over the flight
    rot_z = np.full(n, omega) + RNG.normal(0.0, 0.05, size=n)
    return user, rot_z


def _impact_samples():
    """Landing: a sharp specific-force spike well above the landing threshold."""
    n = int(0.06 * SAMPLE_RATE)
    ramp = np.sin(np.linspace(0, np.pi, n)) * 5.0
    user = np.zeros((n, 3))
    user[:, 2] = ramp  # |userAccel + gravity| peaks ~4G
    rot_z = RNG.normal(0.0, 0.05, size=n)
    return user, rot_z


def build_session(jumps, carves=0):
    """
    Build a synthetic session DataFrame.

    ``jumps`` is a list of (airtime_s, spin_degrees) tuples. ``carves`` adds
    that many compression spikes with NO freefall (hard turns / bumps) that the
    detector must reject.
    """
    user_chunks = []
    rot_chunks = []
    freefall_windows = []  # (start_idx, end_idx) of true airborne phases

    def add(chunk):
        user_chunks.append(chunk[0])
        rot_chunks.append(chunk[1])

    add(_ground_samples(1.5))
    for airtime, spin in jumps:
        add(_compression_samples())
        start = sum(len(c) for c in user_chunks)
        add(_freefall_samples(airtime, spin))
        end = sum(len(c) for c in user_chunks)
        freefall_windows.append((start, end))
        add(_impact_samples())
        add(_ground_samples(1.5))

    for _ in range(carves):
        add(_compression_samples())
        add(_ground_samples(1.2))  # settles back to 1G without going weightless

    user = np.vstack(user_chunks)
    rot_z = np.concatenate(rot_chunks)
    n = len(user)

    # Realistic monotonic timestamps with small jitter (still well under 0.1s).
    timestamps = np.cumsum(RNG.normal(DT, DT * 0.05, size=n))

    df = pd.DataFrame({
        "Timestamp": timestamps,
        "UserAccel_X": user[:, 0],
        "UserAccel_Y": user[:, 1],
        "UserAccel_Z": user[:, 2],
        "RotationRate_X": np.zeros(n),
        "RotationRate_Y": np.zeros(n),
        "RotationRate_Z": rot_z,
        "Gravity_X": np.full(n, GRAVITY[0]),
        "Gravity_Y": np.full(n, GRAVITY[1]),
        "Gravity_Z": np.full(n, GRAVITY[2]),
    })
    df["UserAccel_Mag"] = np.sqrt(
        df["UserAccel_X"]**2 + df["UserAccel_Y"]**2 + df["UserAccel_Z"]**2
    )
    df["SpecificForce_Mag"] = np.sqrt(
        (df["UserAccel_X"] + df["Gravity_X"])**2 +
        (df["UserAccel_Y"] + df["Gravity_Y"])**2 +
        (df["UserAccel_Z"] + df["Gravity_Z"])**2
    )
    df["Time_s"] = df["Timestamp"] - df["Timestamp"].iloc[0]
    return df, freefall_windows


# ── Tests ─────────────────────────────────────────────────────────────────────

def test_detects_all_jumps_and_rejects_carves():
    spec = [(0.40, 180.0), (0.70, 360.0), (0.30, 0.0), (0.90, -360.0)]
    df, _ = build_session(spec, carves=2)
    jumps = detect_jumps_offline(df)

    assert len(jumps) == len(spec), (
        f"expected {len(spec)} jumps, got {len(jumps)}"
    )

    for (true_airtime, true_spin), jump in zip(spec, jumps):
        assert abs(jump["duration_s"] - true_airtime) < 0.08, (
            f"airtime {jump['duration_s']:.3f}s vs expected {true_airtime}s"
        )
        assert abs(jump["yaw_degrees"] - true_spin) < 30.0, (
            f"spin {jump['yaw_degrees']:.0f}° vs expected {true_spin}°"
        )
        assert jump["landing_impact"] > 2.5
        assert jump["peak_accel"] > 2.5


def test_min_airtime_filters_short_hops():
    # A 100ms "jump" is below the 200ms minimum airtime and must be rejected.
    df, _ = build_session([(0.10, 0.0)])
    assert detect_jumps_offline(df) == []


def test_freefall_useraccel_stays_near_one_g():
    # Guards against the original bug: userAccel magnitude does NOT drop toward
    # 0 in freefall (it's ~1G), so a userAccel-only ceiling can never fire.
    df, windows = build_session([(0.60, 360.0)])
    for start, end in windows:
        seg = df["UserAccel_Mag"].values[start:end]
        assert seg.min() > 0.7, "userAccel unexpectedly near zero in freefall"
        # The corrected freefall signal (specific force) does collapse to ~0.
        force = df["SpecificForce_Mag"].values[start:end]
        assert force.max() < 0.3, "specific force should be near zero in freefall"


def _run_all():
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print(f"PASS  {name}")
            except AssertionError as exc:
                failures += 1
                print(f"FAIL  {name}: {exc}")
    print()
    if failures:
        print(f"{failures} test(s) failed.")
    else:
        print("All tests passed.")
    return failures


if __name__ == "__main__":
    import sys
    sys.exit(1 if _run_all() else 0)
