"""Turn a video (or a folder of photos) into frames ready for labeling.

  python tools/extract_frames.py --video street.mp4
  python tools/extract_frames.py --video street.mp4 --every 0.25 --weights models/floor.pt
  python tools/extract_frames.py --images data/own/raw/leaves --name webcam_leaves
  python tools/extract_frames.py --video "Screen Recording.mov" --crop 294,250,1766,992 --name sidewalk
         (--crop x,y,w,h in source pixels keeps only the camera area of a screen recording)

Output: data/own/frames/<name>/images/*.jpg  and  labels/*.txt (YOLO format).
With --weights, the current model's boxes are written as starting labels, so in
tools/label_boxes.py you mostly just fix the class instead of drawing every box.
Next step: python tools/label_boxes.py data/own/frames/<name>
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import cv2

from street_cleaner.config import ROOT

MAX_SIDE = 1280


def safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")[:40] or "frames"


def shrink(frame):
    h, w = frame.shape[:2]
    scale = MAX_SIDE / max(h, w)
    if scale < 1:
        frame = cv2.resize(frame, (round(w * scale), round(h * scale)), interpolation=cv2.INTER_AREA)
    return frame


def video_frames(path: Path, every: float):
    cap = cv2.VideoCapture(str(path))
    if not cap.isOpened():
        sys.exit(f"Cannot open video: {path}")
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    step = max(1, round(every * fps))
    i = 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if i % step == 0:
            yield i, frame
        i += 1
    cap.release()


def folder_frames(path: Path):
    files = sorted(p for p in path.iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png", ".bmp"})
    for i, p in enumerate(files):
        frame = cv2.imread(str(p))
        if frame is not None:
            yield i, frame


def main():
    ap = argparse.ArgumentParser()
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--video", help="video file to sample frames from")
    src.add_argument("--images", help="folder of photos instead of a video")
    ap.add_argument("--every", type=float, default=0.5, help="seconds between saved video frames")
    ap.add_argument("--crop", help="x,y,w,h in source pixels, e.g. the camera panel of a screen recording")
    ap.add_argument("--name", help="output folder name (default: from the file name)")
    ap.add_argument("--weights", default=str(ROOT / "models" / "floor.pt"),
                    help="model for starting boxes; pass '' to start with no boxes")
    ap.add_argument("--conf", type=float, default=0.15, help="low on purpose: deleting a box is quicker than drawing one")
    ap.add_argument("--device", default="auto")
    ap.add_argument("--out", default=str(ROOT / "data" / "own" / "frames"))
    args = ap.parse_args()

    source = Path(args.video or args.images)
    name = safe_name(args.name or source.stem)
    out = Path(args.out) / name
    (out / "images").mkdir(parents=True, exist_ok=True)
    (out / "labels").mkdir(parents=True, exist_ok=True)

    model, device = None, None
    if args.weights:
        import torch
        from ultralytics import YOLO
        model = YOLO(args.weights)
        device = args.device
        if device == "auto":
            device = 0 if torch.cuda.is_available() else ("mps" if torch.backends.mps.is_available() else "cpu")

    crop = [int(v) for v in args.crop.split(",")] if args.crop else None
    if crop and len(crop) != 4:
        sys.exit("--crop needs four numbers: x,y,w,h")

    frames = video_frames(source, args.every) if args.video else folder_frames(source)
    saved = boxes = 0
    for i, frame in frames:
        if crop:
            x, y, w, h = crop
            frame = frame[y:y + h, x:x + w]
        frame = shrink(frame)
        stem = f"{name}_{i:06d}"
        img_path = out / "images" / f"{stem}.jpg"
        lbl_path = out / "labels" / f"{stem}.txt"
        if img_path.exists():
            continue  # never overwrite frames you may already have labeled
        cv2.imwrite(str(img_path), frame)
        lines = []
        if model is not None:
            res = model.predict(frame, conf=args.conf, device=device, verbose=False)[0]
            for b in res.boxes:
                cx, cy, bw, bh = [float(v) for v in b.xywhn[0]]
                lines.append(f"{int(b.cls)} {cx:.6f} {cy:.6f} {bw:.6f} {bh:.6f}")
        lbl_path.write_text("\n".join(lines), encoding="utf-8")
        saved += 1
        boxes += len(lines)

    print(f"Saved {saved} new frames with {boxes} starting boxes to {out}")
    print(f"Next: python tools/label_boxes.py \"{out}\"")


if __name__ == "__main__":
    main()
