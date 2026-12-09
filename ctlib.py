"""Shared helpers for the CT checks.

RemoteZarr   read-only Zarr v2 array over HTTP, chunks kept on disk once fetched
Umbilicus    the scroll's centre line, for angles and radii around it
human_pairs  same-slice point pairs from the human relative-winding annotations

Coordinates: every array here is indexed z, y, x. Spiral-input JSON files
(umbilicus, human annotations, our point collections) store x, y, z in 9.6 um
voxels, which is level-0 (2.4 um) divided by 4.

In the villa monorepo this reading would go through vc_reader's ZarrReader;
this standalone copy keeps the tool free of compiled dependencies.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.request
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from numcodecs import Blosc
from scipy.ndimage import map_coordinates

OPEN_DATA = "https://vesuvius-challenge-open-data.s3.us-east-1.amazonaws.com"
CACHE = Path(os.environ.get("INKWIND_CACHE", Path.home() / "vesuvius" / "cache"))

LASAGNA_COS = (f"{OPEN_DATA}/PHercParis4/representations/predictions/lasagna/"
               "20260411134726-lasagna-20260419180421-L2/"
               "PHercParis4-20260411134726-las-sd2-5b17ff6c_cos.ome.zarr")
RAW_CT = f"{OPEN_DATA}/PHercParis4/volumes/20260411134726-2.400um-0.2m-78keV-masked.zarr"
INK_3D = (f"{OPEN_DATA}/PHercParis4/representations/predictions/ink-3d/"
          "20260411134726-ink3d-20260428123845-v3-78k-fullsup.zarr")   # level n = 2.4 um x 2^n


def _get(url: str, timeout: float = 60.0, tries: int = 5) -> bytes | None:
    """GET with retries and exponential back-off; None for a missing object (S3 answers 403 or 404)."""
    last = None
    for attempt in range(tries):
        try:
            return urllib.request.urlopen(url, timeout=timeout).read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404):
                return None
            last = e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            last = e
        if attempt + 1 < tries:
            time.sleep(0.25 * 2 ** attempt)
    raise RuntimeError(f"could not fetch {url}: {last}")


class RemoteZarr:
    """One level of a Zarr v2 array served over HTTP.

    level_scale is the size of one voxel of this level in level-0 voxels
    (8 for lasagna level 3). Missing chunks read as the fill value."""

    def __init__(self, group_url: str, level: int, level_scale: float, mem_chunks: int = 1500):
        self.url = f"{group_url.rstrip('/')}/{level}"
        self.dir = CACHE / hashlib.sha1(self.url.encode()).hexdigest()[:16]
        self.dir.mkdir(parents=True, exist_ok=True)
        meta_path = self.dir / ".zarray"
        if not meta_path.exists():
            raw = _get(f"{self.url}/.zarray")
            if raw is None:
                raise FileNotFoundError(f"{self.url}/.zarray")
            meta_path.write_bytes(raw)
            (self.dir / "SOURCE").write_text(self.url + "\n")
        meta = json.loads(meta_path.read_text())
        self.shape = tuple(meta["shape"])
        self.chunks = tuple(meta["chunks"])
        self.dtype = np.dtype(meta["dtype"])
        self.fill = meta.get("fill_value") or 0
        self.sep = meta.get("dimension_separator", ".")
        comp = meta.get("compressor")
        self.codec = Blosc.from_config({k: v for k, v in comp.items() if k != "id"}) if comp else None
        self.scale = float(level_scale)
        self.mem: OrderedDict[tuple, np.ndarray] = OrderedDict()
        self.mem_chunks = mem_chunks
        self.lock = threading.Lock()
        self.fetched_bytes = 0

    def _key(self, ck: tuple) -> str:
        return self.sep.join(str(int(v)) for v in ck)

    def _load(self, ck: tuple) -> np.ndarray:
        path = self.dir / self._key(ck).replace("/", "_")
        missing = path.with_suffix(".missing")
        if missing.exists():
            raw = None
        elif path.exists():
            raw = path.read_bytes()
        else:
            raw = _get(f"{self.url}/{self._key(ck)}")
            if raw is None:
                missing.touch()
            else:
                tmp = path.with_suffix(".part")
                tmp.write_bytes(raw)
                tmp.replace(path)
                with self.lock:
                    self.fetched_bytes += len(raw)
        if raw is None:
            return np.full(self.chunks, self.fill, dtype=self.dtype)
        data = self.codec.decode(raw) if self.codec else raw
        return np.frombuffer(data, dtype=self.dtype).reshape(self.chunks)

    def chunk(self, ck: tuple) -> np.ndarray:
        with self.lock:
            a = self.mem.get(ck)
            if a is not None:
                self.mem.move_to_end(ck)
                return a
        a = self._load(ck)
        with self.lock:
            self.mem[ck] = a
            while len(self.mem) > self.mem_chunks:
                self.mem.popitem(last=False)
        return a

    def prefetch(self, keys, workers: int = 16) -> None:
        todo = [k for k in set(keys) if k not in self.mem]
        if todo:
            with ThreadPoolExecutor(workers) as ex:
                list(ex.map(self.chunk, todo))

    def chunk_keys(self, lo: np.ndarray, hi: np.ndarray) -> list[tuple]:
        """Chunk indices covering the voxel box [lo, hi] (inclusive, level voxels)."""
        c = np.array(self.chunks)
        a = np.maximum(np.floor(lo).astype(int), 0) // c
        b = np.minimum(np.ceil(hi).astype(int), np.array(self.shape) - 1) // c
        return [(z, y, x) for z in range(a[0], b[0] + 1) for y in range(a[1], b[1] + 1) for x in range(a[2], b[2] + 1)]

    def region(self, lo: np.ndarray, hi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """Dense copy of the voxel box [lo, hi] (inclusive); returns (array, origin)."""
        lo = np.maximum(np.floor(lo).astype(int), 0)
        hi = np.minimum(np.ceil(hi).astype(int), np.array(self.shape) - 1)
        out = np.full(tuple(hi - lo + 1), self.fill, dtype=self.dtype)
        keys = self.chunk_keys(lo, hi)
        self.prefetch(keys)
        c = np.array(self.chunks)
        for ck in keys:
            k0 = np.array(ck) * c
            a = np.maximum(lo, k0)
            b = np.minimum(hi + 1, k0 + c)
            if np.any(b <= a):
                continue
            src = self.chunk(ck)[a[0] - k0[0]:b[0] - k0[0], a[1] - k0[1]:b[1] - k0[1], a[2] - k0[2]:b[2] - k0[2]]
            out[a[0] - lo[0]:b[0] - lo[0], a[1] - lo[1]:b[1] - lo[1], a[2] - lo[2]:b[2] - lo[2]] = src
        return out, lo

    def gather(self, zyx_l0: np.ndarray, workers: int = 16) -> np.ndarray:
        """Nearest-voxel values at many level-0 points, read chunk by chunk
        (no dense region is assembled, so the points may be spread widely)."""
        p = np.rint(np.asarray(zyx_l0, float) / self.scale).astype(np.int64)
        out = np.full(len(p), self.fill, dtype=self.dtype)
        inside = np.all((p >= 0) & (p < np.array(self.shape)), axis=1)
        idx = np.flatnonzero(inside)
        if not len(idx):
            return out
        c = np.array(self.chunks)
        ck = p[idx] // c
        nb = np.array(self.shape) // c + 1
        code = (ck[:, 0] * nb[1] + ck[:, 1]) * nb[2] + ck[:, 2]
        order = np.argsort(code, kind="stable")
        code, idx = code[order], idx[order]
        starts = np.r_[0, np.flatnonzero(np.diff(code)) + 1]
        ends = np.r_[starts[1:], len(code)]
        keys = [tuple(int(v) for v in p[idx[a]] // c) for a in starts]
        self.prefetch(keys, workers=workers)
        for key, a, b in zip(keys, starts, ends):
            sel = idx[a:b]
            loc = p[sel] - np.array(key) * c
            out[sel] = self.chunk(key)[loc[:, 0], loc[:, 1], loc[:, 2]]
        return out

    def sample(self, zyx_l0: np.ndarray, order: int = 1) -> np.ndarray:
        """Values at level-0 coordinates (N, 3), trilinear by default."""
        p = np.asarray(zyx_l0, float) / self.scale
        lo = p.min(0) - 1
        hi = p.max(0) + 2
        vol, origin = self.region(lo, hi)
        return map_coordinates(vol.astype(np.float32), (p - origin).T, order=order, mode="nearest")


class Umbilicus:
    def __init__(self, path: str | os.PathLike):
        cp = sorted(json.load(open(path))["control_points"], key=lambda q: q["z"])
        self.z = np.array([q["z"] for q in cp], float)
        self.x = np.array([q["x"] for q in cp], float)
        self.y = np.array([q["y"] for q in cp], float)

    def theta(self, p_xyz: np.ndarray) -> np.ndarray:
        """Angle around the umbilicus for points (N, 3) in 9.6 um x, y, z."""
        p = np.atleast_2d(p_xyz)
        return np.arctan2(p[:, 1] - np.interp(p[:, 2], self.z, self.y), p[:, 0] - np.interp(p[:, 2], self.z, self.x))

    def radius_um(self, p_xyz: np.ndarray) -> np.ndarray:
        p = np.atleast_2d(p_xyz)
        return np.hypot(p[:, 0] - np.interp(p[:, 2], self.z, self.x), p[:, 1] - np.interp(p[:, 2], self.z, self.y)) * 9.6


def human_pairs(path: str | os.PathLike, ks=(1, 2, 3), max_dz: float = 1.0) -> list[dict]:
    """Pairs of points from one human relative-winding collection that sit in the
    same z slice and whose winding labels differ by k. Points stay in 9.6 um x, y, z."""
    out = []
    for cid, c in json.load(open(path))["collections"].items():
        pts = c["points"]
        ids = [k for k in sorted(pts, key=int) if pts[k].get("wind_a") is not None]
        for a in range(len(ids)):
            pa = pts[ids[a]]
            for b in range(a + 1, len(ids)):
                pb = pts[ids[b]]
                k = int(round(abs(pb["wind_a"] - pa["wind_a"])))
                if k not in ks or abs(pb["wind_a"] - pa["wind_a"] - round(pb["wind_a"] - pa["wind_a"])) > 1e-6:
                    continue
                if abs(pb["p"][2] - pa["p"][2]) > max_dz:
                    continue
                out.append({"source": "human", "collection": c.get("name", cid), "k": k,
                            "p": list(map(float, pa["p"])), "q": list(map(float, pb["p"]))})
    return out
