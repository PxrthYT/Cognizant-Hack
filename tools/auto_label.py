"""First-pass labels for frames shot on a plain floor, so review in label_boxes.py is mostly a quick check.

  python tools/auto_label.py data/own/frames/floor_video data/own/frames/floor_photos

Run it after tools/extract_frames.py. For each frame it:
  - re-colours the model's starting boxes: white and unsaturated = paper_confetti,
    orange = other_litter, anything else that stands out from the floor = leaves
  - drops boxes that duplicate or sit inside a bigger one
  - adds dark compact blobs (dry leaves) and small white blobs (paper scraps) the model missed
The model's original boxes are kept in labels.orig/ the first time; re-running starts from them again.
This only works where the floor is plain and lighter than the leaves. Always review the result:
  python tools/label_boxes.py data/own/frames/<name>
"""
import glob
import os
import shutil
import sys

import cv2
import numpy as np

LEAF, PAPER, DUST, OTHER = 0, 1, 2, 3

def iou(a, b):
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    i = max(0, x2 - x1) * max(0, y2 - y1)
    return i / ((a[2]-a[0])*(a[3]-a[1]) + (b[2]-b[0])*(b[3]-b[1]) - i + 1e-9)

def contains(a, b):  # b mostly inside a
    x1, y1, x2, y2 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    return max(0, x2-x1)*max(0, y2-y1) / ((b[2]-b[0])*(b[3]-b[1]) + 1e-9)

def classify(img, hsv, bg, box):
    h, w = img.shape[:2]
    x1, y1, x2, y2 = int(box[0]*w), int(box[1]*h), int(box[2]*w)+1, int(box[3]*h)+1
    crop, hc, bc = img[y1:y2, x1:x2].astype(int), hsv[y1:y2, x1:x2], bg[y1:y2, x1:x2].astype(int)
    diff = np.abs(crop - bc).sum(2)
    m = diff > 45
    if m.sum() < 6: return None  # nothing distinct from the floor
    H, S, V = hc[..., 0][m].astype(float), hc[..., 1][m].astype(float), hc[..., 2][m].astype(float)
    bright = (crop.sum(2) > bc.sum(2) + 30)[m].mean()
    orange = ((H >= 8) & (H <= 32) & (S > 110) & (V > 140)).mean()
    sat = S > 90
    hue = np.median(H[sat]) if sat.sum() > 5 else -1
    if orange > 0.12 or (sat.mean() > 0.3 and 12 <= hue <= 30 and np.median(V[sat]) > 150): return OTHER
    if np.median(S) < 50 and np.median(V) >= np.median(bc.max(2)[m]) - 5: return PAPER
    if bright > 0.6 and np.median(S) < 60: return PAPER
    return LEAF

def scraps(img, hsv, bg, horizon):
    """White pieces brighter and less saturated than the floor around them."""
    d = img.astype(int).sum(2) - bg.astype(int).sum(2)
    m = ((d > 55) & (hsv[..., 1] < 40)).astype(np.uint8)
    m[:horizon] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    m = cv2.dilate(m, np.ones((5, 5), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    h, w = img.shape[:2]; out = []
    for i in range(1, n):
        x, y, bw, bh, a = st[i]
        if a < 60 or a > 0.01 * h * w or bw > 0.15 * w or bh > 0.12 * h: continue
        fill = a / (bw * bh)
        if fill < 0.25: continue  # thin streaks are glare or hair
        out.append([PAPER, x/w, y/h, (x+bw)/w, (y+bh)/h])
    return out

def dark_leaves(img, hsv, bg, top):
    """Dry leaves: clearly darker than the floor, compact, below the walls."""
    d = bg.astype(int).sum(2) - img.astype(int).sum(2)
    m = (d > 90).astype(np.uint8)
    m[:top] = 0
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    n, lab, st, _ = cv2.connectedComponentsWithStats(m)
    h, w = img.shape[:2]; out = []
    for i in range(1, n):
        x, y, bw, bh, a = st[i]
        if a < 250 or bw > 0.3 * w or bh > 0.25 * h: continue
        if x <= 2 or y + bh >= h - 2 or x + bw >= w - 2: continue  # dark corners and frame edges
        if a / (bw * bh) < 0.2 or max(bw, bh) / max(1, min(bw, bh)) > 5: continue  # grout lines, hair
        out.append([LEAF, x/w, y/h, (x+bw)/w, (y+bh)/h])
    return out

def run(folder):
    for f in sorted(glob.glob(folder + "/images/*.jpg")):
        lf = f.replace("images", "labels")[:-4] + ".txt"
        img = cv2.imread(f); hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
        h, w = img.shape[:2]
        k = (max(h, w) // 12) | 1
        bg = cv2.medianBlur(cv2.resize(img, (w//4, h//4)), (k//4) | 1); bg = cv2.resize(bg, (w, h))
        # floor starts below the darkest wide band (walls, box, bag); use the old boxes' top as a hint
        old = []
        for l in open(lf).read().split("\n"):
            if l.strip():
                c, cx, cy, bw, bh = int(l.split()[0]), *map(float, l.split()[1:])
                old.append([c, cx-bw/2, cy-bh/2, cx+bw/2, cy+bh/2])
        walls = any(img[:int(.2*h)].mean((1, 2)) < 150)
        horizon = int(0.27 * h) if walls else int(0.08 * h)
        boxes = []
        for b in sorted(old, key=lambda b: -(b[3]-b[1])*(b[4]-b[2])):
            c = classify(img, hsv, bg, b[1:])
            if c is None: continue
            if any(iou(b[1:], o[1:]) > 0.3 or contains(o[1:], b[1:]) > 0.7 for o in boxes): continue
            boxes.append([c] + b[1:])
        for s in dark_leaves(img, hsv, bg, int(0.3 * h) if walls else int(0.08 * h)):
            if any(iou(s[1:], o[1:]) > 0.05 or contains(o[1:], s[1:]) > 0.3 or contains(s[1:], o[1:]) > 0.5 for o in boxes): continue
            boxes.append(s)
        for s in scraps(img, hsv, bg, horizon):
            if any(iou(s[1:], o[1:]) > 0.05 or contains(o[1:], s[1:]) > 0.3 for o in boxes): continue
            boxes.append(s)
        lines = [f"{c} {(x1+x2)/2:.6f} {(y1+y2)/2:.6f} {x2-x1:.6f} {y2-y1:.6f}" for c, x1, y1, x2, y2 in boxes]
        open(lf, "w").write("\n".join(lines))

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    for d in sys.argv[1:]:
        d = d.rstrip("/\\")
        if not os.path.exists(d + "/labels.orig"):  # keep the model's starting boxes once
            shutil.copytree(d + "/labels", d + "/labels.orig")
        else:
            shutil.rmtree(d + "/labels")
            shutil.copytree(d + "/labels.orig", d + "/labels")
        run(d)
        print(f"{d}: first-pass labels written. Review: python tools/label_boxes.py {d}")
