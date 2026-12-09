"""Tests for the pure parts of inkwind: gap bridging, the winding counter,
helpers, and an end-to-end export on a synthetic spiral."""

from __future__ import annotations

import json
import subprocess
import sys
import uuid
from pathlib import Path

import numpy as np
import pytest
import tifffile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from ctlib import Umbilicus, human_pairs  # noqa: E402
from export_pcl import bridge_row_gaps  # noqa: E402
from lasagna_check import est_crossings, est_hilbert, vote  # noqa: E402


# ---------------------------------------------------------------- bridging

def test_bridge_fills_continuous_stripe_and_leaves_jumps():
    h, w = 4, 40
    c = np.arange(w, dtype=float)
    xyz = np.stack(np.broadcast_arrays(c[None, :] * 20.0, np.zeros((h, w)), np.arange(h)[:, None] * 20.0), -1).copy()
    valid = np.ones((h, w), bool)
    valid[:, 10:18] = False
    xyz[:, 10:18] = -1
    valid[2, 25:30] = False
    xyz[2, 25:30] = -1
    xyz[2, 30:] += 300.0                      # a real jump in row 2: must stay a hole
    filled = bridge_row_gaps(xyz, valid)
    assert filled == 4 * 8
    assert np.allclose(xyz[:, 10:18, 0], c[10:18] * 20.0)
    assert valid[:, 10:18].all()
    assert not valid[2, 25:30].any()


def test_bridge_ignores_edges_and_long_gaps():
    xyz = np.stack(np.broadcast_arrays(np.arange(30.0)[None, :] * 20.0, np.zeros((1, 30)), np.zeros((1, 30))), -1).copy()
    valid = np.ones((1, 30), bool)
    valid[0, :3] = False                       # touches the edge
    valid[0, 10:25] = False                    # longer than max_gap
    assert bridge_row_gaps(xyz, valid, max_gap=10) == 0


# ---------------------------------------------------------------- counter

def profile(k: int, phase0: float = 0.0, warp: float = 0.0, amp=(1.0, 1.0), noise: float = 0.0, seed: int = 0):
    """cos-style profile (0..1, one period per winding) from P (t=0) to Q (t=L), k periods apart,
    extended 0.75 L past both ends like lasagna_check does."""
    L = 100.0 * k
    t = np.arange(-0.75 * L - 40, L + 0.75 * L + 40, 2.0)
    # phase grows by 2 pi per 100 units on average; warp makes the spacing uneven
    ph = 2 * np.pi * (t / 100.0 + warp * np.sin(2 * np.pi * t / 330.0) / (2 * np.pi)) + phase0
    ph -= (2 * np.pi * (0 + warp * np.sin(0) / (2 * np.pi)))
    # make the phase at Q exactly k periods beyond P
    phq = np.interp(L, t, ph) - np.interp(0.0, t, ph)
    ph = (ph - np.interp(0.0, t, ph)) * (2 * np.pi * k / phq) + phase0
    a = np.linspace(amp[0], amp[1], len(t))
    rng = np.random.default_rng(seed)
    c = 0.5 + 0.5 * a * np.cos(ph) + noise * rng.normal(size=len(t))
    return t, np.clip(c, 0, 1), L


@pytest.mark.parametrize("k", [1, 2, 3])
@pytest.mark.parametrize("phase0", [0.0, np.pi / 2, 2.5])
def test_counter_exact_on_clean_profiles(k, phase0):
    t, c, L = profile(k, phase0)
    assert round(est_hilbert(t, c, L)) == k
    assert round(est_crossings(t, c, L)) == k


@pytest.mark.parametrize("k", [1, 2])
def test_counter_handles_uneven_spacing_and_fading(k):
    t, c, L = profile(k, phase0=1.0, warp=0.5, amp=(1.0, 0.35))
    assert round(est_hilbert(t, c, L)) == k
    assert round(est_crossings(t, c, L)) == k


@pytest.mark.parametrize("k", [1, 2])
def test_vote_survives_noise(k):
    est = []
    for seed in range(5):
        t, c, L = profile(k, phase0=0.7, noise=0.08, seed=seed)
        est.append(est_hilbert(t, c, L))
    assert round(vote(est)) == k


def test_vote_needs_three_measurements():
    assert vote([1.0, None, None, 1.1, None]) is None
    assert vote([1.0, 0.9, None, 1.1, None]) == pytest.approx(1.0)


# ---------------------------------------------------------------- helpers

def write_umbilicus(path: Path, cx: float, cy: float, z0: float, z1: float):
    cps = [{"x": cx, "y": cy, "z": z} for z in np.linspace(z0, z1, 5)]
    path.write_text(json.dumps({"control_points": cps}))


def test_umbilicus_angle_and_radius(tmp_path):
    write_umbilicus(tmp_path / "u.json", 100.0, 200.0, 0.0, 1000.0)
    u = Umbilicus(tmp_path / "u.json")
    p = np.array([[110.0, 200.0, 500.0], [100.0, 230.0, 10.0]])
    assert np.allclose(u.theta(p), [0.0, np.pi / 2])
    assert np.allclose(u.radius_um(p), [10 * 9.6, 30 * 9.6])


def test_human_pairs_same_slice_and_k(tmp_path):
    doc = {"vc_pointcollections_json_version": "1", "collections": {"1": {"name": "col1", "points": {
        "1": {"p": [0, 0, 5.0], "wind_a": 3.0},
        "2": {"p": [10, 0, 5.0], "wind_a": 4.0},
        "3": {"p": [20, 0, 5.0], "wind_a": 6.0},
        "4": {"p": [30, 0, 9.0], "wind_a": 7.0},      # other slice
        "5": {"p": [40, 0, 5.0], "wind_a": None},
    }}}}
    (tmp_path / "rel.json").write_text(json.dumps(doc))
    got = sorted((p["k"], tuple(p["p"]), tuple(p["q"])) for p in human_pairs(tmp_path / "rel.json"))
    assert got == [(1, (0.0, 0.0, 5.0), (10.0, 0.0, 5.0)), (2, (10.0, 0.0, 5.0), (20.0, 0.0, 5.0)),
                   (3, (0.0, 0.0, 5.0), (20.0, 0.0, 5.0))]


# ---------------------------------------------------------------- export end to end

def spiral_mesh(tmp_path: Path, turns: float = 2.3, r0: float = 1000.0, pitch: float = 80.0):
    """tifxyz-style grid of an Archimedean spiral around (x0, y0), 20 voxel cells, rows along z."""
    x0, y0, z0 = 5000.0, 6000.0, 1000.0
    cols, th, s = [], 0.0, 0.0
    while th < turns * 2 * np.pi:
        cols.append(th)
        r = r0 + pitch * th / (2 * np.pi)
        th += 20.0 / np.hypot(r, pitch / (2 * np.pi))      # equal 20-voxel arc steps
    th = np.array(cols)
    r = r0 + pitch * th / (2 * np.pi)
    rows = 60
    X = np.broadcast_to(x0 + r * np.cos(th), (rows, len(th))).astype(np.float32)
    Y = np.broadcast_to(y0 + r * np.sin(th), (rows, len(th))).astype(np.float32)
    Z = np.broadcast_to(z0 + 20.0 * np.arange(rows)[:, None], (rows, len(th))).astype(np.float32)
    mesh = tmp_path / "mesh"
    mesh.mkdir()
    for name, arr in (("x", X), ("y", Y), ("z", Z)):
        tifffile.imwrite(mesh / f"{name}.tif", np.ascontiguousarray(arr))
    write_umbilicus(tmp_path / "umbilicus.json", x0 / 4, y0 / 4, 0.0, 5000.0)
    return mesh, len(th), rows, (x0, y0, r0, pitch)


def test_export_writes_ingestible_point_collections(tmp_path):
    mesh, ncols, nrows, (x0, y0, r0, pitch) = spiral_mesh(tmp_path)
    ds = 4
    fpw = 8 * ds                                       # full-res px per work px
    row = 30
    v = (row * 20 - fpw / 2) / fpw
    u_end = int(((ncols - 2) * 20 - fpw / 2) / fpw)
    tracks = {"image": "synthetic", "ds": ds, "shape_hw": [nrows, ncols], "pitch_px": 8.0,
              "tracks": [{"u": list(range(0, u_end)), "v": [v] * u_end, "mean_prom": 5.0}]}
    (tmp_path / "t-tracks.json").write_text(json.dumps(tracks))
    out = tmp_path / "seg-inkwind"
    res = subprocess.run([sys.executable, str(ROOT / "export_pcl.py"), str(tmp_path / "t-tracks.json"), str(mesh), str(out),
                          "--umbilicus", str(tmp_path / "umbilicus.json")], capture_output=True, text=True, cwd=ROOT)
    assert res.returncode == 0, res.stderr
    doc = json.loads(Path(f"{out}-same_windings.json").read_text())
    assert doc["vc_pointcollections_json_version"] == "1"
    assert doc["coordinates"] == {"volume_uuid": "20260411134726", "scale_factor": 0.25}
    ids = [pid for c in doc["collections"].values() for pid in c["points"]]
    assert len(ids) == len(set(ids)), "point ids must be unique across the document"
    for c in doc["collections"].values():
        assert uuid.UUID(c["uuid"]).version == 5
        assert c["metadata"]["winding_is_absolute"] is False
        assert all(p["wind_a"] is None for p in c["points"].values())
        P = np.array([p["p"] for p in c["points"].values()]) * 4.0
        r = np.hypot(P[:, 0] - x0, P[:, 1] - y0)
        assert r.min() >= r0 - 1 and r.max() <= r0 + pitch * 2.31 + 1
        assert np.allclose(P[:, 2], 1000.0 + 20.0 * row, atol=1.0)
    stats = json.loads(Path(f"{out}-stats.json").read_text())
    assert stats["strips_wrapping_one_turn"] == 1
    rc = json.loads(Path(f"{out}-mesh_rc.json").read_text())["collections"]
    assert sum(len(v) for v in rc.values()) == len(ids)
