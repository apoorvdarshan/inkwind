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


def line_response(img: np.ndarray, pitch: float) -> np.ndarray:
    """Smoothed, background-subtracted ink, in noise units (single-line view)."""
    sv = max(1.0, 0.12 * pitch)
    su = max(2.0, 0.45 * pitch)
    sm = ndimage.gaussian_filter(img, sigma=(sv, su))
    bg = ndimage.gaussian_filter(img, sigma=(1.5 * pitch, 1.5 * pitch))
    resp = sm - bg
    noise = np.median(np.abs(resp - np.median(resp))) * 1.4826 + 1e-6
    return resp / noise


def phase_field(img: np.ndarray, pitch: float, su_pitch: float = 0.6, sv_pitch: float = 1.2):
    """Local line rhythm of a text block.

    Demodulates the vertical ink profile at the line frequency 1/pitch with a
    Gaussian window of a few lines, after smoothing along the lines. Returns
    (coherence, phase): coherence is the share of local ink energy that is
    periodic at the line pitch (about 0.7 for clean text, near 0 for noise);
    line centres lie where v = pitch * (phase / 2pi + k).
    """
    hp = img - ndimage.gaussian_filter(img, sigma=1.5 * pitch)
    s = ndimage.gaussian_filter1d(hp, sigma=su_pitch * pitch, axis=1)
    h = s.shape[0]
    om = 2 * np.pi / pitch
    vv = np.arange(h, dtype=np.float64)[:, None]
    sv = sv_pitch * pitch
    re = ndimage.gaussian_filter1d(s * np.cos(om * vv), sigma=sv, axis=0)
    im = ndimage.gaussian_filter1d(s * np.sin(om * vv), sigma=sv, axis=0)
    energy = np.sqrt(ndimage.gaussian_filter1d(s * s, sigma=sv, axis=0)) + 1e-9
    coh = np.hypot(re, im) / energy
    phase = np.arctan2(im, re)
    return coh, phase


def phase_line_response(img: np.ndarray, pitch: float, coh_min: float) -> tuple[np.ndarray, np.ndarray]:
    """Line indicator from the phase field: peaks at line centres inside
    periodic text, zero elsewhere. Scaled so a clean text block peaks near 10."""
    coh, phase = phase_field(img, pitch)
    h = img.shape[0]
    vv = np.arange(h, dtype=np.float64)[:, None]
    gate = np.clip((coh - coh_min) / max(1e-6, 0.7 - coh_min), 0, 1)
    resp = 10.0 * gate * np.cos(2 * np.pi * vv / pitch - phase)
    return resp, coh


def detect_tracks(resp: np.ndarray, pitch: float, min_prom: float = 2.5) -> list[Track]:
    h, w = resp.shape
    max_jump = 0.22 * pitch
    max_miss = int(0.6 * pitch)
    active: list[Track] = []
    done: list[Track] = []
    dist = max(2, int(0.55 * pitch))
    for u in range(w):
        peaks, props = signal.find_peaks(resp[:, u], distance=dist, prominence=min_prom)
        proms = props["prominences"]
        matched = np.zeros(len(peaks), dtype=bool)
        if active and len(peaks):
            # Greedy one-to-one matching on the |dv| matrix, longest tracks
            # first on ties: sort all pairs by distance and take the closest.
            last = np.fromiter((t.vs[-1] for t in active), dtype=np.float64, count=len(active))
            dmat = np.abs(last[:, None] - peaks[None, :].astype(np.float64))
            ai, pj = np.nonzero(dmat <= max_jump)
            if len(ai):
                lens = np.fromiter((len(t.us) for t in active), dtype=np.int64, count=len(active))
                order = np.lexsort((-lens[ai], dmat[ai, pj]))
                taken_a = np.zeros(len(active), dtype=bool)
                for k in order:
                    a, p = ai[k], pj[k]
                    if taken_a[a] or matched[p]:
                        continue
                    taken_a[a] = True
                    matched[p] = True
                    t = active[a]
                    t.us.append(u)
                    t.vs.append(float(peaks[p]))
                    t.proms.append(float(proms[p]))
                    t.misses = 0
                for a in np.nonzero(~taken_a)[0]:
                    active[a].misses += 1
            else:
                for t in active:
                    t.misses += 1
        else:
            for t in active:
                t.misses += 1
        still = []
        for t in active:
            if t.misses > max_miss:
                done.append(t)
            else:
                still.append(t)
        active = still
        for p in np.nonzero(~matched)[0]:
            active.append(Track([u], [float(peaks[p])], [float(proms[p])]))
    done.extend(active)
    return done


def split_at_blanks(tracks: list[Track], img: np.ndarray, pitch: float,
                    frac: float = 0.35, min_gap_pitch: float = 0.5) -> list[Track]:
    """Cut tracks where the raw ink along them stops for a while.

    Phase-mode smoothing can carry a line across the blank gap between two
    columns. Text continuity says nothing about such a gap, so a line must not
    span it: cut wherever local ink density along the track stays below
    `frac` of the track's median for at least `min_gap_pitch` pitches.
    """
    hp = np.clip(img - ndimage.gaussian_filter(img, sigma=1.5 * pitch), 0, None)
    dens = ndimage.gaussian_filter(hp, sigma=0.15 * pitch)
    h, w = dens.shape
    out: list[Track] = []
    min_gap = max(2, int(min_gap_pitch * pitch))
    for t in tracks:
        us = np.asarray(t.us)
        vs = np.clip(np.round(np.asarray(t.vs)).astype(int), 0, h - 1)
        d = dens[vs, us]
        low = d < frac * max(np.median(d), 1e-9)
        cut = np.zeros(len(us), dtype=bool)
        i = 0
        while i < len(low):
            if low[i]:
                j = i
                while j < len(low) and low[j]:
                    j += 1
                if us[min(j, len(us) - 1)] - us[i] >= min_gap:
                    cut[i:j] = True
                i = j
            else:
                i += 1
        start = None
        for i in range(len(us) + 1):
            keep = i < len(us) and not cut[i]
            if keep and start is None:
                start = i
            elif not keep and start is not None:
                out.append(Track(t.us[start:i], t.vs[start:i], t.proms[start:i]))
                start = None
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ink")
    ap.add_argument("out_prefix")
    ap.add_argument("--ds", type=int, default=4, help="extra downsampling of the input image")
    ap.add_argument("--min-len-pitches", type=float, default=2.5)
    ap.add_argument("--mode", choices=["single", "phase"], default="phase",
                    help="single: each line on its own; phase: use the rhythm of the text block")
    ap.add_argument("--coh-min", type=float, default=0.25,
                    help="phase mode: minimum periodic share of ink energy to count as text")
    args = ap.parse_args()

    img = load_gray(args.ink, args.ds)
    h, w = img.shape
    pitch = estimate_pitch(img, lo=max(8, h // 200), hi=max(40, h // 8))
    coh = None
    if args.mode == "phase":
        resp, coh = phase_line_response(img, pitch, args.coh_min)
        tracks = split_at_blanks(detect_tracks(resp, pitch, min_prom=3.0), img, pitch)
        prom_min = 4.0
    else:
        resp = line_response(img, pitch)
        tracks = detect_tracks(resp, pitch)
        prom_min = 3.0
    min_len = int(args.min_len_pitches * pitch)
    keep = [t for t in tracks if t.length >= min_len and np.mean(t.proms) > prom_min]
    total = sum(t.length for t in keep)
    print(f"image {w}x{h} (ds{args.ds} of input), pitch ~{pitch:.1f}px, mode {args.mode}, "
          f"tracks {len(tracks)}, kept {len(keep)} (len >= {min_len}px), "
          f"total line length {total / pitch:.0f} pitches")
    if coh is not None:
        cv2.imwrite(f"{args.out_prefix}-coherence.jpg",
                    cv2.resize((np.clip(coh / 0.7, 0, 1) * 255).astype(np.uint8),
                               (min(w, 2400), int(h * min(w, 2400) / w))))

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
