"""RemoteZarr against a small blosc-compressed Zarr v2 array served over local HTTP."""

from __future__ import annotations

import functools
import http.server
import json
import sys
import threading
from pathlib import Path

import numpy as np
import pytest
from numcodecs import Blosc

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import ctlib  # noqa: E402


@pytest.fixture()
def served(tmp_path, monkeypatch):
    shape, chunks = (40, 50, 60), (16, 16, 16)
    rng = np.random.default_rng(0)
    data = rng.integers(1, 255, shape, dtype=np.uint8)
    level = tmp_path / "store" / "arr.zarr" / "2"
    level.mkdir(parents=True)
    codec = Blosc(cname="zstd", clevel=3, shuffle=Blosc.SHUFFLE)
    (level / ".zarray").write_text(json.dumps({
        "zarr_format": 2, "shape": shape, "chunks": chunks, "dtype": "|u1", "fill_value": 0, "order": "C",
        "filters": None, "dimension_separator": "/",
        "compressor": {"id": "blosc", "cname": "zstd", "clevel": 3, "shuffle": 1, "blocksize": 0}}))
    missing = (1, 1, 1)                      # this chunk is left out: it must read as the fill value
    for cz in range(-(-shape[0] // chunks[0])):
        for cy in range(-(-shape[1] // chunks[1])):
            for cx in range(-(-shape[2] // chunks[2])):
                if (cz, cy, cx) == missing:
                    continue
                block = np.zeros(chunks, np.uint8)
                sl = data[cz * 16:(cz + 1) * 16, cy * 16:(cy + 1) * 16, cx * 16:(cx + 1) * 16]
                block[:sl.shape[0], :sl.shape[1], :sl.shape[2]] = sl
                p = level / str(cz) / str(cy)
                p.mkdir(parents=True, exist_ok=True)
                (p / str(cx)).write_bytes(codec.encode(block.tobytes()))
    expected = data.copy()
    expected[16:32, 16:32, 16:32] = 0
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

    class Server(http.server.ThreadingHTTPServer):
        request_queue_size = 128          # the reader fetches 16+ chunks at once

    handler = functools.partial(Quiet, directory=str(tmp_path / "store"))
    srv = Server(("127.0.0.1", 0), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(ctlib, "CACHE", tmp_path / "cache")
    yield f"http://127.0.0.1:{srv.server_address[1]}/arr.zarr", expected
    srv.shutdown()


def test_gather_matches_array_and_fill(served):
    url, expected = served
    zr = ctlib.RemoteZarr(url, level=2, level_scale=4)          # level 2: one voxel = 4 level-0 voxels
    rng = np.random.default_rng(1)
    idx = np.stack([rng.integers(0, s, 3000) for s in expected.shape], -1)
    got = zr.gather(idx * 4.0)
    assert np.array_equal(got, expected[idx[:, 0], idx[:, 1], idx[:, 2]])
    # outside the array reads as the fill value
    assert zr.gather(np.array([[-8.0, 0, 0], [0, 0, 4 * 60.0]])).tolist() == [0, 0]


def test_sample_nearest_and_linear(served):
    url, expected = served
    zr = ctlib.RemoteZarr(url, level=2, level_scale=4)
    pts = np.array([[3, 4, 5], [30, 10, 50], [20, 20, 20]], float)
    assert np.allclose(zr.sample(pts * 4.0, order=0), expected[tuple(pts.T.astype(int))])
    mid = zr.sample(np.array([[3.5, 4, 5]]) * 4.0, order=1)[0]
    assert mid == pytest.approx((float(expected[3, 4, 5]) + float(expected[4, 4, 5])) / 2, abs=1e-3)


def test_chunks_are_cached_on_disk(served):
    url, expected = served
    zr = ctlib.RemoteZarr(url, level=2, level_scale=4)
    zr.gather(np.array([[0.0, 0, 0]]))
    before = zr.fetched_bytes
    zr2 = ctlib.RemoteZarr(url, level=2, level_scale=4)          # new reader, same cache
    zr2.gather(np.array([[0.0, 0, 0]]))
    assert before > 0 and zr2.fetched_bytes == 0
