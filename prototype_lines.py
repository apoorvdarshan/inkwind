"""Prototype: find text lines in a flattened ink-prediction image.

Text lines on one papyrus sheet are continuous horizontal bands of ink with a
regular pitch. A line that stays continuous across a stretch of the flattened
surface is evidence that the stretch lies on one winding.

Usage: uv run python prototype_lines.py INK_IMAGE OUT_PREFIX [--ds 4]
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field

import cv2
import numpy as np
from PIL import Image
from scipy import ndimage, signal

Image.MAX_IMAGE_PIXELS = None


@dataclass
class Track:
    us: list[int] = field(default_factory=list)
    vs: list[float] = field(default_factory=list)
    proms: list[float] = field(default_factory=list)
    misses: int = 0

    @property
    def length(self) -> int:
        return self.us[-1] - self.us[0] + 1 if self.us else 0


def load_gray(path: str, ds: int) -> np.ndarray:
    img = np.asarray(Image.open(path).convert("L"), dtype=np.float32) / 255.0
    if ds > 1:
        h, w = img.shape
        img = cv2.resize(img, (w // ds, h // ds), interpolation=cv2.INTER_AREA)
    return img


def estimate_pitch(img: np.ndarray, lo: int, hi: int) -> float:
    """Dominant vertical period of ink, from the autocorrelation of row sums
    in windows that contain the most ink."""
    h, w = img.shape
    win = max(64, w // 40)
    best = []
    for u0 in range(0, w - win, win):
        prof = img[:, u0 : u0 + win].mean(axis=1)
        prof = prof - ndimage.uniform_filter1d(prof, size=hi * 2)
        if prof.std() < 1e-3:
            continue
        ac = np.correlate(prof, prof, mode="full")[h - 1 :]
        ac /= ac[0]
        seg = ac[lo:hi]
        # The autocorrelation falls from lag 0; the line pitch is the most
        # prominent local maximum after that fall, not the largest value.
        pk, pr = signal.find_peaks(seg, prominence=0.05)
        if len(pk) == 0:
            continue
        k = int(pk[np.argmax(pr["prominences"])])
        best.append((seg[k], lo + k))
    best.sort(reverse=True)
    top = [p for s, p in best[: max(3, len(best) // 5)] if s > 0.2]
    return float(np.median(top)) if top else float((lo + hi) / 2)


def detect_tracks(img: np.ndarray, pitch: float) -> tuple[list[Track], np.ndarray]:
    sv = max(1.0, 0.12 * pitch)
    su = max(2.0, 0.45 * pitch)
    sm = ndimage.gaussian_filter(img, sigma=(sv, su))
    bg = ndimage.gaussian_filter(img, sigma=(1.5 * pitch, 1.5 * pitch))
    resp = sm - bg
    noise = np.median(np.abs(resp - np.median(resp))) * 1.4826 + 1e-6
    resp = resp / noise

    h, w = resp.shape
    max_jump = 0.22 * pitch
    max_miss = int(0.6 * pitch)
    active: list[Track] = []
    done: list[Track] = []
    for u in range(w):
        col = resp[:, u]
        peaks, props = signal.find_peaks(col, distance=max(2, int(0.55 * pitch)), prominence=2.5)
        cand = list(zip(peaks.tolist(), props["prominences"].tolist()))
        used = set()
        # match active tracks to nearest unused peak
        order = sorted(range(len(active)), key=lambda i: -len(active[i].us))
        for i in order:
            t = active[i]
            vlast = t.vs[-1]
            bestj, bestd = -1, max_jump + 1
            for j, (v, _) in enumerate(cand):
                if j in used:
                    continue
                d = abs(v - vlast)
                if d < bestd:
                    bestd, bestj = d, j
            if bestj >= 0 and bestd <= max_jump:
                v, p = cand[bestj]
                used.add(bestj)
                t.us.append(u)
                t.vs.append(float(v))
                t.proms.append(float(p))
                t.misses = 0
            else:
                t.misses += 1
        still = []
        for t in active:
            if t.misses > max_miss:
                done.append(t)
            else:
                still.append(t)
        active = still
        for j, (v, p) in enumerate(cand):
            if j not in used:
                active.append(Track([u], [float(v)], [float(p)]))
    done.extend(active)
    return done, resp


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ink")
    ap.add_argument("out_prefix")
    ap.add_argument("--ds", type=int, default=4, help="extra downsampling of the input image")
    ap.add_argument("--min-len-pitches", type=float, default=2.5)
    args = ap.parse_args()

    img = load_gray(args.ink, args.ds)
    h, w = img.shape
    pitch = estimate_pitch(img, lo=max(8, h // 200), hi=max(40, h // 8))
    tracks, resp = detect_tracks(img, pitch)
    min_len = int(args.min_len_pitches * pitch)
    keep = [t for t in tracks if t.length >= min_len and np.mean(t.proms) > 3.0]
    print(f"image {w}x{h} (ds{args.ds} of input), pitch ~{pitch:.1f}px, "
          f"tracks {len(tracks)}, kept {len(keep)} (len >= {min_len}px)")

    # overlay
    vis = cv2.cvtColor((np.clip(img, 0, 1) * 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)
    rng = np.random.default_rng(0)
    for t in keep:
        color = tuple(int(c) for c in rng.integers(80, 255, 3))
        pts = np.stack([np.array(t.us), np.array(t.vs)], axis=1).astype(np.int32)
        cv2.polylines(vis, [pts.reshape(-1, 1, 2)], False, color, thickness=max(1, int(pitch * 0.06)))
    scale = min(1.0, 2400 / w)
    small = cv2.resize(vis, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    cv2.imwrite(f"{args.out_prefix}-overlay.jpg", small, [cv2.IMWRITE_JPEG_QUALITY, 88])
    cv2.imwrite(f"{args.out_prefix}-overlay-full.jpg", vis, [cv2.IMWRITE_JPEG_QUALITY, 88])
    out = {
        "image": args.ink,
        "ds": args.ds,
        "shape_hw": [h, w],
        "pitch_px": pitch,
        "tracks": [
            {"u": t.us, "v": [round(v, 2) for v in t.vs], "mean_prom": float(np.mean(t.proms))}
            for t in keep
        ],
    }
    with open(f"{args.out_prefix}-tracks.json", "w") as f:
        json.dump(out, f)


if __name__ == "__main__":
    main()
