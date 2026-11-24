"""Build the AFV hero frame sequences from 4 keyframes + optional Kling clips.
usage: python3 frames.py --t1 video:clip12.mp4|xfade --t2 ... --t3 ... [--q 62] [--mq 58] [--grain 2.0] [--dry]
Writes site/assets/img/hero/{d,m}/NNN.webp, still.webp, still-m.webp, frames.json (keyframe indices).
"""

import argparse, json, subprocess, tempfile, shutil, os
from pathlib import Path
import numpy as np
from PIL import Image

HERE = Path(__file__).resolve().parent
SITE = Path(
    "/home/user/deb-antigravity-claude-workspace/deliverables/afv_property_2026-11-24/site/assets/img/hero"
)
KF = [HERE / "kf1_b.png", HERE / "kf2_b.png", HERE / "kf3_a.png", HERE / "kf4_a.png"]
ap = argparse.ArgumentParser()
for t in ("t1", "t2", "t3"):
    ap.add_argument("--" + t, default="xfade")
ap.add_argument("--nd", type=int, default=40)
ap.add_argument("--nm", type=int, default=27)
ap.add_argument("--q", type=int, default=62)
ap.add_argument("--mq", type=int, default=58)
ap.add_argument("--grain", type=float, default=2.0)
ap.add_argument("--out", default=str(SITE))
ap.add_argument(
    "--cx", default="0.60,0.60,0.60,0.47"
)  # phone crop centre at each keyframe
a = ap.parse_args()
CX = [float(x) for x in a.cx.split(",")]
W, H = 1920, 1080


def load_kf(p):
    return (
        np.asarray(
            Image.open(p).convert("RGB").resize((W, H), Image.LANCZOS), dtype=np.float32
        )
        / 255
    )


def video_frames(path):
    tmp = Path(tempfile.mkdtemp())
    subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-i",
            str(path),
            "-vf",
            f"scale={W}:{H}:flags=lanczos",
            str(tmp / "%04d.png"),
        ],
        check=True,
    )
    fs = sorted(tmp.glob("*.png"))
    arr = [np.asarray(Image.open(f).convert("RGB"), dtype=np.float32) / 255 for f in fs]
    shutil.rmtree(tmp)
    return arr


def zoom(img, s):
    if abs(s - 1) < 1e-4:
        return img
    h, w = img.shape[:2]
    cw, ch = int(round(w / s)), int(round(h / s))
    x0, y0 = (w - cw) // 2, (h - ch) // 2
    return (
        np.asarray(
            Image.fromarray(
                (img[y0 : y0 + ch, x0 : x0 + cw] * 255).astype(np.uint8)
            ).resize((w, h), Image.LANCZOS),
            dtype=np.float32,
        )
        / 255
    )


def smooth(t):
    return t * t * (3 - 2 * t)


def transition(i, spec, ts):
    A, B = kfs[i], kfs[i + 1]
    if spec.startswith("video:"):
        vf = video_frames(HERE / spec[6:])
        n = len(vf)
        out = []
        for t in ts:
            if t <= 0:
                out.append(A)
                continue
            if t >= 1:
                out.append(B)
                continue
            out.append(vf[min(n - 1, round(t * (n - 1)))])
        return out
    out = []
    for t in ts:
        al = smooth(min(1, max(0, (t - 0.2) / 0.6)))
        fa, fb = zoom(A, 1 + 0.06 * t), zoom(B, 1.06 - 0.06 * t)
        out.append(fa * (1 - al) + fb * al)
    return out


yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
VIG = (1 - 0.14 * (((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2) / 2)[..., None]


def grade(img, seed):
    l = img @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    sh, hl = ((1 - l) ** 2)[..., None], (l**2)[..., None]
    g = (
        img
        + sh * np.array([-0.035, -0.008, 0.045], dtype=np.float32)
        + hl * np.array([0.035, 0.012, -0.035], dtype=np.float32)
    )
    g = 0.5 + (g - 0.5) * 1.04  # gentle contrast
    g = g * VIG
    rng = np.random.default_rng(seed)
    if a.grain > 0:
        g = g + (rng.normal(0, a.grain / 255, (H, W)).astype(np.float32))[..., None]
    return np.clip(g, 0, 1)


def save(img, path, size, q, crop=None):
    im = Image.fromarray((img * 255 + 0.5).astype(np.uint8))
    if crop is not None:
        im = im.crop(crop)
    im.resize(size, Image.LANCZOS).save(path, "WEBP", quality=q, method=6)


kfs = [load_kf(p) for p in KF]
specs = [a.t1, a.t2, a.t3]
out = Path(a.out)
for sub in ("d", "m"):
    (out / sub).mkdir(parents=True, exist_ok=True)
    for f in (out / sub).glob("*.webp"):
        f.unlink()
meta = {}
for key, n, size, q in (("d", a.nd, (1600, 900), a.q), ("m", a.nm, (720, 1280), a.mq)):
    frames, cxs, kidx = [], [], [0]
    for i in range(3):
        # a crossfade transition ships only its end keyframe: the canvas blends the two keyframes at runtime
        ts = (
            [j / (n - 1) for j in range(n)]
            if specs[i].startswith("video:")
            else [0.0, 1.0]
        )
        if i > 0:
            ts = ts[1:]
        fr = transition(i, specs[i], ts)
        frames += fr
        cxs += [CX[i] + (CX[i + 1] - CX[i]) * smooth(t) for t in ts]
        kidx.append(len(frames) - 1)
    for j, fr in enumerate(frames):
        g = grade(fr, j)
        if key == "d":
            save(g, out / "d" / f"{j:03d}.webp", size, q)
        else:
            cw = H * 9 / 16
            x0 = int(round(min(W - cw, max(0, cxs[j] * W - cw / 2))))
            save(g, out / "m" / f"{j:03d}.webp", size, q, crop=(x0, 0, x0 + int(cw), H))
    meta[key] = {"k": kidx, "x": [not s.startswith("video:") for s in specs]}
    tot = sum(f.stat().st_size for f in (out / key).glob("*.webp"))
    print(f"{key}: {len(frames)} frames, keyframes {kidx}, {tot / 1024 / 1024:.2f} MB")
# reduced-motion stills: finished house (keyframe 3), sharp from the 2K original
k3 = np.asarray(Image.open(KF[2]).convert("RGB"), dtype=np.float32) / 255
Hs, Ws = k3.shape[:2]
img = Image.fromarray((np.clip(k3, 0, 1) * 255).astype(np.uint8)).resize(
    (W, H), Image.LANCZOS
)
g = grade(np.asarray(img, dtype=np.float32) / 255, 999)
save(g, out / "still.webp", (1600, 900), 70)
cw = H * 9 / 16
x0 = int(CX[2] * W - cw / 2)
save(g, out / "still-m.webp", (720, 1280), 66, crop=(x0, 0, x0 + int(cw), H))
(out / "frames.json").write_text(json.dumps(meta) + "\n")
print("stills + frames.json written")
