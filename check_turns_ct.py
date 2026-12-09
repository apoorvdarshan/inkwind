"""Independent check of multi-turn text lines against a CT surface prediction.

A text line that wraps around the umbilicus passes the same angle once per
turn. If the line stays on one continuous sheet, the point one turn later is
on the very next winding, so the straight radial segment between the two
points crosses no other papyrus surface. If the line jumped a sheet, the
segment crosses one or more extra surfaces.

The recto-surface prediction used here is a 3D U-Net output that never saw
the ink, the text or the spiral fit, so it is an independent witness.

Control: the point two turns later must be separated by exactly one interior
surface (the winding in between). That checks the crossing counter itself.

Inputs
  PCL JSON from export_pcl.py (points in 9.6 um voxels, ordered along each line)
  umbilicus.json (9.6 um voxels)
  surface prediction OME-Zarr v2 URL (level 0 = 2.4 um voxels of the same scan)
"""

from __future__ import annotations

import argparse
import json
import urllib.request
from functools import lru_cache

import numpy as np
from numcodecs import Blosc


class RemoteZarr:
    def __init__(self, url: str, level: int):
        self.base = f"{url.rstrip('/')}/{level}"
        meta = json.loads(urllib.request.urlopen(f"{self.base}/.zarray").read())
        self.chunks = tuple(meta["chunks"])
        self.shape = tuple(meta["shape"])
        self.dtype = np.dtype(meta["dtype"])
        self.fill = meta.get("fill_value") or 0
        self.codec = Blosc.from_config({k: v for k, v in meta["compressor"].items() if k != "id"})
        self.scale = 2 ** level
        self.bytes_fetched = 0

    @lru_cache(maxsize=256)
    def chunk(self, cz: int, cy: int, cx: int) -> np.ndarray:
        url = f"{self.base}/{cz}/{cy}/{cx}"
        try:
            raw = urllib.request.urlopen(url, timeout=60).read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return np.full(self.chunks, self.fill, dtype=self.dtype)
            raise
        self.bytes_fetched += len(raw)
        return np.frombuffer(self.codec.decode(raw), dtype=self.dtype).reshape(self.chunks)

    def sample(self, zyx: np.ndarray) -> np.ndarray:
        """Nearest-voxel values at level coordinates (N, 3) in z, y, x order."""
        idx = np.round(zyx).astype(np.int64)
        out = np.zeros(len(idx), dtype=self.dtype)
        c = np.array(self.chunks)
        for i, p in enumerate(idx):
            if np.any(p < 0) or np.any(p >= np.array(self.shape)):
                continue
            ck = tuple(int(v) for v in p // c)
            lo = p - np.array(ck) * c
            out[i] = self.chunk(*ck)[lo[0], lo[1], lo[2]]
        return out


def umbilicus(path: str):
    cp = sorted(json.load(open(path))["control_points"], key=lambda q: q["z"])
    z = np.array([q["z"] for q in cp], float)
    x = np.array([q["x"] for q in cp], float)
    y = np.array([q["y"] for q in cp], float)

    def theta(p: np.ndarray) -> np.ndarray:  # p: (N, 3) x, y, z in 9.6 um voxels
        return np.arctan2(p[:, 1] - np.interp(p[:, 2], z, y), p[:, 0] - np.interp(p[:, 2], z, x))

    return theta


def surface_runs(vals: np.ndarray, t: np.ndarray) -> list[float]:
    """Centres (in t units) of consecutive surface samples along a ray."""
    on = vals > 0
    runs = []
    i = 0
    while i < len(on):
        if on[i]:
            j = i
            while j < len(on) and on[j]:
                j += 1
            runs.append(0.5 * (t[i] + t[j - 1]))
            i = j
        else:
            i += 1
    return runs


def between_count(runs: list[float], L: float, snap_frac: float = 0.35):
    """Snap P (t=0) and Q (t=L) to their nearest surface run, then count the
    runs strictly between the two. The fitted mesh is not exactly on the
    predicted recto, so a point's own surface may sit a little inside or
    outside the P-Q segment; snapping keeps it from being counted.

    Returns (count, snapped) where snapped is False when either end has no
    surface within snap_frac * L, or both snap to the same run."""
    if len(runs) < 2:
        return None, False
    r = np.asarray(runs)
    a = int(np.argmin(np.abs(r - 0.0)))
    b = int(np.argmin(np.abs(r - L)))
    ok = a != b and abs(r[a]) <= snap_frac * L and abs(r[b] - L) <= snap_frac * L
    if not ok:
        return None, False
    lo, hi = sorted((a, b))
    return hi - lo - 1, True


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pcl")
    ap.add_argument("umbilicus")
    ap.add_argument("surface_zarr_url")
    ap.add_argument("--level", type=int, default=1, help="zarr level to sample (1 = 4.8 um)")
    ap.add_argument("--pairs-per-strip", type=int, default=3)
    ap.add_argument("--out", default=None)
    args = ap.parse_args()

    theta = umbilicus(args.umbilicus)
    zr = RemoteZarr(args.surface_zarr_url, args.level)
    vox_um = 2.4 * zr.scale
    pcl = json.load(open(args.pcl))

    results = {"one_turn": [], "two_turns": []}
    for cid, c in pcl["collections"].items():
        # point ids are written in order along the line
        ids = sorted(c["points"].keys(), key=int)
        pts = np.array([c["points"][k]["p"] for k in ids], float)
        th = np.unwrap(theta(pts))
        span = abs(th[-1] - th[0])
        if span < 2 * np.pi:
            continue
        sign = 1.0 if th[-1] > th[0] else -1.0
        for k_turns, key in ((1, "one_turn"), (2, "two_turns")):
            need = 2 * np.pi * k_turns
            if span < need:
                continue
            starts = np.linspace(0, len(pts) - 1, args.pairs_per_strip + 2)[1:-1]
            for s in starts:
                i = int(round(s))
                tq = th[i] + sign * need
                lo_, hi_ = (th[0], th[-1]) if sign > 0 else (th[-1], th[0])
                if not (lo_ <= tq <= hi_):
                    continue
                order = np.argsort(th) if sign > 0 else np.argsort(-th)
                q = np.array([np.interp(tq * sign, (th * sign)[order], pts[order, a]) for a in range(3)])
                p = pts[i]
                # 9.6 um voxels -> level voxels, z y x order
                P = p[[2, 1, 0]] * 4.0 / zr.scale
                Q = q[[2, 1, 0]] * 4.0 / zr.scale
                L = np.linalg.norm(Q - P)
                # sample past both ends so each end's own surface is seen
                ext = 0.5
                n = max(16, int(L * (1 + 2 * ext) * 4))
                tt = np.linspace(-ext, 1 + ext, n)
                seg = P[None, :] + tt[:, None] * (Q - P)[None, :]
                vals = zr.sample(seg)
                runs = surface_runs(vals, tt * L)
                k, snapped = between_count(runs, L)
                results[key].append({"strip": c["name"], "i": i, "radial_um": round(L * vox_um, 1),
                                     "between": k, "snapped": snapped,
                                     "p_zyx_l0": [round(float(v), 1) for v in p[[2, 1, 0]] * 4],
                                     "q_zyx_l0": [round(float(v), 1) for v in q[[2, 1, 0]] * 4]})

    def summary(rows, expect):
        if not rows:
            return "none"
        snapped = [r for r in rows if r["snapped"]]
        ks = np.array([r["between"] for r in snapped]) if snapped else np.array([])
        good = int((ks == expect).sum())
        hist = {int(v): int((ks == v).sum()) for v in np.unique(ks)} if len(ks) else {}
        rad = np.median([r["radial_um"] for r in rows])
        return (f"{good}/{len(snapped)} as expected ({expect} between), {len(rows) - len(snapped)} "
                f"inconclusive (an end not on a predicted surface); histogram {hist}; "
                f"median radial gap {rad:.0f} um")

    print(f"one turn  (expect 0 surfaces between): {summary(results['one_turn'], 0)}")
    print(f"two turns (control, expect 1 between): {summary(results['two_turns'], 1)}")
    print(f"fetched {zr.bytes_fetched / 1e6:.1f} MB from level {args.level}")
    if args.out:
        json.dump(results, open(args.out, "w"), indent=1)


if __name__ == "__main__":
    main()
