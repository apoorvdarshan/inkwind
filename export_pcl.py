"""Map detected text lines onto the segment mesh, export them as VC3D
same-winding point collections, and check them against human winding
annotations.

A text line is written along one continuous papyrus sheet. In inner windings
a line can be longer than one turn, so it wraps around the umbilicus; two
points on the same line that sit at the same angle are then an exact number
of windings apart. The check below uses that: for human relative/absolute
winding points that land on a line, the turns the line makes between them
(angle around the umbilicus, unwrapped along the line) must equal the human
winding difference.

Coordinate chain (checked on PHercParis4 w010-027):
  ink full-res pixel = 8 * ds8 pixel = 8*ds * working pixel
  mesh grid index    = full-res pixel / 20   (meta.json scale 0.05)
  mesh x/y/z         = level-0 voxels of the rendered volume (2.4 um)
  spiral-input files = level-2 voxels (9.6 um) = level-0 / 4
"""

from __future__ import annotations

import argparse
from pathlib import Path
import json
import time

import numpy as np
import tifffile
from scipy.spatial import cKDTree
import uuid

# Collections get stable UUIDs, uuid5(INKWIND_NS, "<segment>:<collection name>"),
# so the files ingest into a VC object store without --derive-uuids and a
# re-export maps to the same identities.
INKWIND_NS = uuid.UUID("5f0c6a52-3b7e-5d1a-9c39-6b1f2a7e4d10")
SCAN_VOLUME = "20260411134726"   # PHerc. Paris. 4, 2.4 um, 78 keV: the volume the meshes are in


def bilinear(grid: np.ndarray, valid: np.ndarray, r: np.ndarray, c: np.ndarray):
    h, w = grid.shape[:2]
    r0 = np.floor(r).astype(np.int64)
    c0 = np.floor(c).astype(np.int64)
    ok = (r0 >= 0) & (c0 >= 0) & (r0 + 1 < h) & (c0 + 1 < w)
    r0c = np.clip(r0, 0, h - 2)
    c0c = np.clip(c0, 0, w - 2)
    v4 = valid[r0c, c0c] & valid[r0c + 1, c0c] & valid[r0c, c0c + 1] & valid[r0c + 1, c0c + 1]
    fr = (r - r0c)[:, None]
    fc = (c - c0c)[:, None]
    out = (grid[r0c, c0c] * (1 - fr) * (1 - fc) + grid[r0c + 1, c0c] * fr * (1 - fc)
           + grid[r0c, c0c + 1] * (1 - fr) * fc + grid[r0c + 1, c0c + 1] * fr * fc)
    return out, ok & v4


def bridge_row_gaps(xyz: np.ndarray, valid: np.ndarray, max_gap: int = 10, tol: float = 0.1) -> int:
    """Fill short runs of invalid cells inside mesh rows, in place, by linear
    interpolation, but only where the cells on both sides sit as far apart as
    the missing cells would have put them (within tol). Some published tifxyz
    meshes have whole columns written as invalid on an otherwise continuous
    surface (20260623143441-w038-045: 71 stripes, each exactly 8 cells wide,
    across which the 3D spacing matches 9 cell steps to +-3%); the ink render
    is blank in those columns too, but the lines of writing on either side
    line up. Returns the number of cells filled."""
    h, w = valid.shape
    sample = valid[::25, 1:] & valid[::25, :-1]
    steps = np.linalg.norm(np.diff(xyz[::25], axis=1), axis=-1)[sample]
    if not len(steps):
        return 0
    step = float(np.median(steps))
    filled = 0
    for r in range(h):
        inv = ~valid[r]
        if not inv.any():
            continue
        d = np.diff(np.r_[0, inv.astype(np.int8), 0])
        starts, ends = np.flatnonzero(d == 1), np.flatnonzero(d == -1)
        for s0, e0 in zip(starts, ends):
            g = e0 - s0
            if s0 == 0 or e0 >= w or g > max_gap:
                continue
            a, b = xyz[r, s0 - 1], xyz[r, e0]
            if abs(np.linalg.norm(b - a) / ((g + 1) * step) - 1) > tol:
                continue
            t = (np.arange(1, g + 1) / (g + 1))[:, None]
            xyz[r, s0:e0] = a + t * (b - a)
            valid[r, s0:e0] = True
            filled += g
    return filled


class Umbilicus:
    def __init__(self, path: str):
        cp = json.load(open(path))["control_points"]
        cp = sorted(cp, key=lambda q: q["z"])
        self.z = np.array([q["z"] for q in cp], float)
        self.x = np.array([q["x"] for q in cp], float)
        self.y = np.array([q["y"] for q in cp], float)

    def theta(self, p: np.ndarray) -> np.ndarray:
        ux = np.interp(p[:, 2], self.z, self.x)
        uy = np.interp(p[:, 2], self.z, self.y)
        return np.arctan2(p[:, 1] - uy, p[:, 0] - ux)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("tracks")
    ap.add_argument("mesh_dir")
    ap.add_argument("out_prefix")
    ap.add_argument("--ds8-factor", type=float, default=8.0, help="full-res pixels per ds8 pixel")
    ap.add_argument("--mesh-px", type=float, default=20.0, help="full-res pixels per mesh cell")
    ap.add_argument("--step-pitch", type=float, default=0.25, help="point spacing in line pitches")
    ap.add_argument("--level-div", type=float, default=4.0, help="mesh voxels per output voxel")
    ap.add_argument("--volume", default=SCAN_VOLUME, help="open-data volume id the mesh coordinates are in")
    ap.add_argument("--max-step-factor", type=float, default=3.0,
                    help="split a strip where a 3D step exceeds this x the median step")
    ap.add_argument("--min-points", type=int, default=6)
    ap.add_argument("--bridge-gaps", type=int, default=10,
                    help="fill invalid runs up to this many cells inside a mesh row when the surface is continuous across them (0 = off)")
    ap.add_argument("--umbilicus", default=None, help="umbilicus.json in output-frame voxels")
    ap.add_argument("--human", nargs="*", default=[], help="annotation JSONs (output-frame voxels)")
    ap.add_argument("--near-vox", type=float, default=6.0,
                    help="max distance (output voxels) from a human point to a strip")
    args = ap.parse_args()

    tr = json.load(open(args.tracks))
    ds = tr["ds"]
    pitch = tr["pitch_px"]
    full_per_work = args.ds8_factor * ds
    step = max(1, int(round(args.step_pitch * pitch)))

    x = tifffile.imread(f"{args.mesh_dir}/x.tif").astype(np.float64)
    y = tifffile.imread(f"{args.mesh_dir}/y.tif").astype(np.float64)
    z = tifffile.imread(f"{args.mesh_dir}/z.tif").astype(np.float64)
    valid = (x != -1) & np.isfinite(x) & np.isfinite(y) & np.isfinite(z)
    xyz = np.stack([x, y, z], axis=-1)
    if args.bridge_gaps:
        n = bridge_row_gaps(xyz, valid, args.bridge_gaps)
        if n:
            print(f"bridged {n} invalid mesh cells on continuous surface ({100 * n / valid.size:.2f}% of the grid)")

    # strips: map each line to 3D, split at mesh holes and at implausible jumps
    strips = []
    for k, t in enumerate(tr["tracks"], start=1):
        u = np.asarray(t["u"], dtype=np.float64)[::step]
        v = np.asarray(t["v"], dtype=np.float64)[::step]
        rows = (v * full_per_work + full_per_work / 2) / args.mesh_px
        cols = (u * full_per_work + full_per_work / 2) / args.mesh_px
        p, ok = bilinear(xyz, valid, rows, cols)
        p = p / args.level_div
        # contiguous runs of valid samples
        runs, cur = [], []
        for i in range(len(p)):
            if ok[i]:
                cur.append(i)
            elif cur:
                runs.append(cur)
                cur = []
        if cur:
            runs.append(cur)
        for run in runs:
            run = np.asarray(run)
            if len(run) < 2:
                continue
            seg = np.linalg.norm(np.diff(p[run], axis=0), axis=1)
            lim = args.max_step_factor * max(np.median(seg), 1e-6)
            cuts = np.nonzero(seg > lim)[0]
            starts = np.concatenate([[0], cuts + 1])
            ends = np.concatenate([cuts + 1, [len(run)]])
            for a, b in zip(starts, ends):
                idx = run[a:b]
                if len(idx) >= args.min_points:
                    strips.append({"line": k, "p": p[idx], "u": u[idx], "v": v[idx],
                                   "rows": rows[idx], "cols": cols[idx],
                                   "prom": float(t["mean_prom"])})

    if not strips:
        print("no strips: nothing to export")
        for suffix in ("-same_windings.json", "-stats.json", "-validation.json"):
            try:
                import os
                os.remove(f"{args.out_prefix}{suffix}")
            except FileNotFoundError:
                pass
        return

    collections = {}
    now_ms = int(time.time() * 1000)
    segment = Path(args.mesh_dir).resolve().parent.name
    pid = 1
    for sid, s in enumerate(strips, start=1):
        points = {}
        for q in s["p"]:
            points[str(pid)] = {"p": [round(float(q[0]), 3), round(float(q[1]), 3), round(float(q[2]), 3)],
                                "wind_a": None, "creation_time": now_ms}
            pid += 1
        name = f"inkline_{s['line']:04d}_{sid:04d}"
        collections[str(sid)] = {
            "uuid": str(uuid.uuid5(INKWIND_NS, f"{segment}:{name}")),
            "name": name,
            "color": [1.0, 0.55, 0.0],
            "metadata": {"winding_is_absolute": False, "source": "inkwind text line",
                         "segment": segment, "mean_prominence": round(s["prom"], 2)},
            "points": points,
        }
    with open(f"{args.out_prefix}-same_windings.json", "w") as f:
        # stored XYZ = volume voxel XYZ x scale_factor (VC object store convention)
        json.dump({"vc_pointcollections_json_version": "1",
                   "coordinates": {"volume_uuid": args.volume, "scale_factor": 1.0 / args.level_div},
                   "collections": collections}, f)
    # sidecar: each point's position on the mesh grid (row, col), in the same order,
    # so checks can follow the fitted surface itself from any line point
    with open(f"{args.out_prefix}-mesh_rc.json", "w") as f:
        json.dump({"mesh_dir": str(args.mesh_dir), "collections": {
            str(sid): [[round(float(r), 3), round(float(c), 3)] for r, c in zip(s["rows"], s["cols"])]
            for sid, s in enumerate(strips, start=1)}}, f)

    steps = np.concatenate([np.linalg.norm(np.diff(s["p"], axis=0), axis=1) for s in strips])
    lens = [np.linalg.norm(np.diff(s["p"], axis=0), axis=1).sum() for s in strips]
    umb = Umbilicus(args.umbilicus) if args.umbilicus else None
    turns = []
    if umb:
        for s in strips:
            th = np.unwrap(umb.theta(s["p"]))
            s["theta_unwrapped"] = th
            turns.append(abs(th[-1] - th[0]) / (2 * np.pi))
    print(f"strips {len(strips)} from {len(tr['tracks'])} lines, points {pid - 1}, "
          f"total length {sum(lens) * 9.6e-3:.0f} mm, step median {np.median(steps):.1f} vox, "
          f"max {steps.max():.1f} vox")
    if turns:
        print(f"turns per strip: median {np.median(turns):.2f}, max {max(turns):.2f}, "
              f"strips wrapping >= 1 turn: {sum(t >= 1 for t in turns)}")
    with open(f"{args.out_prefix}-stats.json", "w") as f:
        json.dump({
            "strips": len(strips),
            "points": int(pid - 1),
            "length_mm_3d": round(float(sum(lens) * 9.6e-3), 1),
            "median_step_vox": round(float(np.median(steps)), 1),
            "max_step_vox": round(float(steps.max()), 1),
            "median_turns": round(float(np.median(turns)), 2) if turns else None,
            "strips_wrapping_one_turn": int(sum(t >= 1 for t in turns)) if turns else None,
        }, f, indent=1)

    if not args.human or umb is None:
        return

    # --- validation against human winding annotations ----------------------
    # Human points are located on the segment surface through the dense mesh,
    # then looked up on the strips in flattened image coordinates.
    stride = 2
    sub = valid[::stride, ::stride]
    rr, cc = np.nonzero(sub)
    verts = xyz[::stride, ::stride][sub] / args.level_div
    tree = cKDTree(verts)
    tol_v = 0.25 * pitch

    def strip_hit(u_img: float, v_img: float):
        """(strip index, unwrapped theta at u) for the strip passing (u, v)."""
        best = None
        for si, s in enumerate(strips):
            su = s["u"]
            if u_img < su[0] or u_img > su[-1]:
                continue
            vv = np.interp(u_img, su, s["v"])
            dv = abs(vv - v_img)
            if dv <= tol_v and (best is None or dv < best[2]):
                best = (si, float(np.interp(u_img, su, s["theta_unwrapped"])), dv)
        return best

    rep = {"human_points_on_surface": 0, "human_points_on_strips": 0, "pairs_checked": 0,
           "pairs_agree": 0, "pairs_disagree": 0, "disagreements": [], "agreements": []}
    for path in args.human:
        d = json.load(open(path))
        for c in d["collections"].values():
            pts = [(pv["p"], pv.get("wind_a")) for pv in c["points"].values()
                   if pv.get("wind_a") is not None]
            if len(pts) < 2:
                continue
            P = np.array([q[0] for q in pts], float)
            W = np.array([q[1] for q in pts], float)
            dist, idx = tree.query(P, distance_upper_bound=args.near_vox)
            near = np.nonzero(np.isfinite(dist))[0]
            rep["human_points_on_surface"] += len(near)
            by_strip: dict[int, list[tuple[float, float]]] = {}
            for i in near:
                r = rr[idx[i]] * stride
                cl = cc[idx[i]] * stride
                u_img = (cl * args.mesh_px - full_per_work / 2) / full_per_work
                v_img = (r * args.mesh_px - full_per_work / 2) / full_per_work
                hit = strip_hit(u_img, v_img)
                if hit is None:
                    continue
                rep["human_points_on_strips"] += 1
                by_strip.setdefault(hit[0], []).append((hit[1], W[i]))
            for si, hits in by_strip.items():
                if len(hits) < 2:
                    continue
                hits.sort()
                for (ta, wa), (tb, wb) in zip(hits[:-1], hits[1:]):
                    line_turns = (tb - ta) / (2 * np.pi)
                    human = wb - wa
                    rep["pairs_checked"] += 1
                    rec = {"collection": c["name"], "strip": si + 1, "line_turns": round(float(line_turns), 3),
                           "human_delta": float(human)}
                    if abs(round(abs(line_turns)) - abs(human)) < 0.5 and abs(abs(line_turns) - round(abs(line_turns))) < 0.25:
                        rep["pairs_agree"] += 1
                        rep["agreements"].append(rec)
                    else:
                        rep["pairs_disagree"] += 1
                        rep["disagreements"].append(rec)
    print(json.dumps({k: v for k, v in rep.items() if k not in ("agreements", "disagreements")}, indent=1))
    for r in rep["disagreements"][:15]:
        print("  DISAGREE", r)
    for r in rep["agreements"][:8]:
        print("  agree   ", r)
    with open(f"{args.out_prefix}-validation.json", "w") as f:
        json.dump(rep, f, indent=1)


if __name__ == "__main__":
    main()
