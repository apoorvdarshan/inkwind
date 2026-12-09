"""Download one generation of PHerc. Paris. 4 spiral stretches from the open-data bucket.

For every segment named <timestamp>-wAAA-BBB whose timestamp starts with the
given date, fetch into DATA/<gen>/<segment>/:

  ink-2.4um-ds8.jpg     2D ink prediction, downsampled 8x (ink-detection/downsampled)
  raw-2.4um-ds8.jpg     surface render, downsampled 8x (surface-renders/downsampled)
  mesh-2.4um/           the 2.4 um tifxyz mesh (x.tif, y.tif, z.tif, meta.json)

and write DATA/<gen>/chunks.txt with the segment names in winding order.

  uv run python fetch_gen.py 20260701 --gen gen0701
"""

from __future__ import annotations

import argparse
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ctlib import OPEN_DATA, _get

DATA = Path.home() / "vesuvius" / "data" / "PHercParis4"


def list_prefix(prefix: str, delimiter: bool = True) -> tuple[list[str], list[tuple[str, int]]]:
    """(sub-prefixes, [(key, size)]) under prefix, following continuation tokens."""
    dirs, files, token = [], [], None
    while True:
        q = {"list-type": "2", "max-keys": "1000", "prefix": prefix}
        if delimiter:
            q["delimiter"] = "/"
        if token:
            q["continuation-token"] = token
        body = _get(f"{OPEN_DATA}/?{urllib.parse.urlencode(q)}").decode()
        dirs += re.findall(r"<CommonPrefixes><Prefix>(.*?)</Prefix></CommonPrefixes>", body)
        files += [(k, int(s)) for k, s in re.findall(r"<Key>(.*?)</Key>.*?<Size>(\d+)</Size>", body)]
        m = re.search(r"<NextContinuationToken>(.*?)</NextContinuationToken>", body)
        if not m:
            return dirs, files
        token = m.group(1)


def plan(date: str) -> list[tuple[str, str, str]]:
    """[(segment, url, relative output path)] for every file to fetch."""
    segs, _ = list_prefix("PHercParis4/segments/")
    names = sorted({p.rstrip("/").split("/")[-1] for p in segs if re.search(rf"/{date}\d{{6}}-w\d{{3}}-\d{{3}}/$", p)},
                   key=lambda s: int(s.split("-w")[1][:3]))
    jobs = []
    for seg in names:
        base = f"PHercParis4/segments/{seg}"
        _, ink = list_prefix(f"{base}/ink-detection/downsampled/")
        ink = [k for k, _ in ink if k.endswith("-ds8.jpg") and "2.4um" in k]
        _, raw = list_prefix(f"{base}/surface-renders/downsampled/")
        raw = [k for k, _ in raw if k.endswith("-ds8.jpg") and "2.4um" in k]
        meshes, _ = list_prefix(f"{base}/mesh/")
        mesh = [m for m in meshes if re.search(r"-on-20260411134726-2\.4um\.tifxyz/$", m)]
        if ink:
            jobs.append((seg, f"{OPEN_DATA}/{sorted(ink)[0]}", f"{seg}/ink-2.4um-ds8.jpg"))
        if raw:
            pick = [k for k in raw if "alpha-overlay-combined" in k] or raw
            jobs.append((seg, f"{OPEN_DATA}/{sorted(pick)[0]}", f"{seg}/raw-2.4um-ds8.jpg"))
        if mesh:
            for f in ("meta.json", "x.tif", "y.tif", "z.tif"):
                jobs.append((seg, f"{OPEN_DATA}/{mesh[0]}{f}", f"{seg}/mesh-2.4um/{f}"))
        print(f"{seg}: ink {'yes' if ink else 'NO'}, raw {'yes' if raw else 'NO'}, mesh {'yes' if mesh else 'NO'}", flush=True)
    return jobs


def fetch(job, root: Path) -> str:
    seg, url, rel = job
    out = root / rel
    if out.exists() and out.stat().st_size > 0:
        return f"have {rel}"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(out.suffix + ".part")
    with urllib.request.urlopen(url, timeout=600) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    tmp.replace(out)
    return f"got  {rel}"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("date", help="generation date prefix of the segment timestamps, e.g. 20260701")
    ap.add_argument("--gen", required=True, help="folder name under data/PHercParis4, e.g. gen0701")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()
    root = DATA / args.gen
    root.mkdir(parents=True, exist_ok=True)
    jobs = plan(args.date)
    segs = sorted({j[0] for j in jobs}, key=lambda s: int(s.split("-w")[1][:3]))
    (root / "chunks.txt").write_text("\n".join(segs) + "\n")
    with ThreadPoolExecutor(args.workers) as ex:
        for msg in ex.map(lambda j: fetch(j, root), jobs):
            print(msg, flush=True)
    print("ALL_DONE")


if __name__ == "__main__":
    main()
