"""Draw and fix YOLO boxes on frames made by tools/extract_frames.py.

  python tools/label_boxes.py data/own/frames/sidewalk

Mouse:  drag            draw a new box with the current class (works on top of other boxes)
        click a box     select it (white outline)
        right-click     delete the box under the cursor
Keys:   1 leaves   2 paper_confetti   3 dust_dirt   4 other_litter
            sets the class for new boxes, and changes the selected box if there is one
        a       set every box on this frame to the current class
        d       delete the selected box        c   clear all boxes (frame has nothing to collect)
        u       undo on this frame
        SPACE / n / Right arrow   save and next      p / Left arrow   save and previous
        r       reject the frame (blurry or useless): moves it to rejected/
        q       save and quit (Esc or closing the window also saves); you resume on this frame
A frame counts as reviewed once you move past it. build_dataset.py only uses reviewed frames,
so unchecked starting boxes from the old model never leak into training.
Box each clearly visible piece. Skip specks too far away to judge.
"""
import argparse
import json
import shutil
import sys
from pathlib import Path

import cv2

CLASSES = ["leaves", "paper_confetti", "dust_dirt", "other_litter"]
COLORS = [(60, 210, 60), (0, 200, 255), (200, 140, 60), (220, 60, 220)]  # BGR per class
CLASS_KEYS = {ord("1"): 0, ord("2"): 1, ord("3"): 2, ord("4"): 3}
NEXT_KEYS = {ord(" "), ord("n"), 2555904, 65363, 63235}  # space, n, Right arrow (Win / Linux / Mac)
PREV_KEYS = {ord("p"), 2424832, 65361, 63234}  # p, Left arrow
MAX_W, MAX_H = 1400, 820
MIN_BOX_PX = 4
WIN = "label_boxes  (1-4 class, drag = box, SPACE next, q quit)"


def read_labels(path: Path):
    boxes = []
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            parts = line.split()
            if len(parts) != 5:
                continue
            c, cx, cy, w, h = int(parts[0]), *map(float, parts[1:])
            boxes.append([c, cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2])
    return boxes


def write_labels(path: Path, boxes):
    lines = []
    for c, x1, y1, x2, y2 in boxes:
        x1, x2 = sorted((max(0.0, x1), min(1.0, x2)))
        y1, y2 = sorted((max(0.0, y1), min(1.0, y2)))
        lines.append(f"{c} {(x1 + x2) / 2:.6f} {(y1 + y2) / 2:.6f} {x2 - x1:.6f} {y2 - y1:.6f}")
    path.write_text("\n".join(lines), encoding="utf-8")


class Labeler:
    def __init__(self, folder: Path):
        self.folder = folder
        self.images = sorted((folder / "images").glob("*.jpg"))
        if not self.images:
            sys.exit(f"No images in {folder / 'images'}. Run tools/extract_frames.py first.")
        self.reviewed_path = folder / "reviewed.json"
        self.reviewed = set(json.loads(self.reviewed_path.read_text())) if self.reviewed_path.exists() else set()
        self.cls = 0
        self.index = next((i for i, p in enumerate(self.images) if p.stem not in self.reviewed), 0)
        self.load()

    # ---- frame state -------------------------------------------------
    def label_path(self, img: Path) -> Path:
        return self.folder / "labels" / f"{img.stem}.txt"

    def load(self):
        img = self.images[self.index]
        self.frame = cv2.imread(str(img))
        h, w = self.frame.shape[:2]
        self.scale = min(MAX_W / w, MAX_H / h, 1.0)
        self.view = cv2.resize(self.frame, (round(w * self.scale), round(h * self.scale)))
        self.boxes = read_labels(self.label_path(img))
        self.history, self.selected, self.drag = [], None, None

    def save(self, mark_reviewed=True):
        img = self.images[self.index]
        write_labels(self.label_path(img), self.boxes)
        if mark_reviewed:
            self.reviewed.add(img.stem)
            self.reviewed_path.write_text(json.dumps(sorted(self.reviewed), indent=0))

    def snapshot(self):
        self.history.append([b[:] for b in self.boxes])

    def go(self, step: int):
        self.save()
        self.index = max(0, min(len(self.images) - 1, self.index + step))
        self.load()

    def reject(self):
        img = self.images[self.index]
        dest = self.folder / "rejected"
        dest.mkdir(exist_ok=True)
        shutil.move(str(img), str(dest / img.name))
        lbl = self.label_path(img)
        if lbl.exists():
            shutil.move(str(lbl), str(dest / lbl.name))
        self.reviewed.discard(img.stem)
        self.reviewed_path.write_text(json.dumps(sorted(self.reviewed), indent=0))
        del self.images[self.index]
        if not self.images:
            return False
        self.index = min(self.index, len(self.images) - 1)
        self.load()
        return True

    # ---- mouse -------------------------------------------------------
    def norm(self, x, y):
        vh, vw = self.view.shape[:2]
        return min(max(x / vw, 0.0), 1.0), min(max(y / vh, 0.0), 1.0)

    def hit(self, nx, ny):
        inside = [(abs((b[3] - b[1]) * (b[4] - b[2])), i) for i, b in enumerate(self.boxes)
                  if b[1] <= nx <= b[3] and b[2] <= ny <= b[4]]
        return min(inside)[1] if inside else None

    def on_mouse(self, event, x, y, _flags, _param):
        nx, ny = self.norm(x, y)
        if event == cv2.EVENT_LBUTTONDOWN:
            self.drag = [x, y, x, y]
        elif event == cv2.EVENT_MOUSEMOVE and self.drag:
            self.drag[2:] = [x, y]
        elif event == cv2.EVENT_LBUTTONUP and self.drag:
            x0, y0 = self.drag[:2]
            self.drag = None
            if abs(x - x0) >= MIN_BOX_PX and abs(y - y0) >= MIN_BOX_PX:
                ax, ay = self.norm(x0, y0)
                self.snapshot()
                self.boxes.append([self.cls, min(ax, nx), min(ay, ny), max(ax, nx), max(ay, ny)])
                self.selected = len(self.boxes) - 1
            else:
                self.selected = self.hit(nx, ny)
        elif event == cv2.EVENT_RBUTTONDOWN:
            i = self.hit(nx, ny)
            if i is not None:
                self.snapshot()
                del self.boxes[i]
                self.selected = None

    # ---- keys --------------------------------------------------------
    def on_key(self, k):
        """Returns False when the labeler should close."""
        if k in CLASS_KEYS:
            self.cls = CLASS_KEYS[k]
            if self.selected is not None:
                self.snapshot()
                self.boxes[self.selected][0] = self.cls
        elif k == ord("a") and self.boxes:
            self.snapshot()
            for b in self.boxes:
                b[0] = self.cls
        elif k == ord("d") and self.selected is not None:
            self.snapshot()
            del self.boxes[self.selected]
            self.selected = None
        elif k == ord("c") and self.boxes:
            self.snapshot()
            self.boxes, self.selected = [], None
        elif k == ord("u") and self.history:
            self.boxes, self.selected = self.history.pop(), None
        elif k in NEXT_KEYS:
            if self.index == len(self.images) - 1:
                self.save()
                print("Last frame reached and saved.")
            else:
                self.go(1)
        elif k in PREV_KEYS:
            self.go(-1)
        elif k == ord("r"):
            return self.reject()
        elif k in (ord("q"), 27):
            self.save(mark_reviewed=False)  # you come back to this frame next time
            return False
        return True

    # ---- drawing -----------------------------------------------------
    def render(self):
        img = self.view.copy()
        vh, vw = img.shape[:2]
        for i, (c, x1, y1, x2, y2) in enumerate(self.boxes):
            p1, p2 = (int(x1 * vw), int(y1 * vh)), (int(x2 * vw), int(y2 * vh))
            sel = i == self.selected
            cv2.rectangle(img, p1, p2, (255, 255, 255) if sel else COLORS[c], 3 if sel else 2)
            cv2.putText(img, CLASSES[c], (p1[0], max(12, p1[1] - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                        COLORS[c], 1, cv2.LINE_AA)
        if self.drag:
            x0, y0, x1, y1 = self.drag
            cv2.rectangle(img, (x0, y0), (x1, y1), COLORS[self.cls], 1)
        name = self.images[self.index].stem
        done = "reviewed" if name in self.reviewed else "not reviewed"
        top = (f"{self.index + 1}/{len(self.images)}  {name}  [{done}]   "
               f"class: {CLASSES[self.cls]}   boxes: {len(self.boxes)}   reviewed total: {len(self.reviewed)}")
        cv2.rectangle(img, (0, 0), (vw, 26), (0, 0, 0), -1)
        cv2.putText(img, top, (8, 18), cv2.FONT_HERSHEY_SIMPLEX, 0.5, COLORS[self.cls], 1, cv2.LINE_AA)
        help_text = "1 leaves 2 paper 3 dust 4 other | drag=box  click=select  right-click=delete | a all->class  d del  c clear  u undo  r reject | SPACE next  p prev  q quit"
        cv2.rectangle(img, (0, vh - 22), (vw, vh), (0, 0, 0), -1)
        cv2.putText(img, help_text, (8, vh - 7), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (230, 230, 230), 1, cv2.LINE_AA)
        return img


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", help="a folder made by tools/extract_frames.py, e.g. data/own/frames/sidewalk")
    args = ap.parse_args()

    lab = Labeler(Path(args.folder))
    cv2.namedWindow(WIN, cv2.WINDOW_AUTOSIZE)
    cv2.setMouseCallback(WIN, lab.on_mouse)
    while True:
        cv2.imshow(WIN, lab.render())
        k = cv2.waitKeyEx(20)
        if cv2.getWindowProperty(WIN, cv2.WND_PROP_VISIBLE) < 1:
            lab.save(mark_reviewed=False)
            break
        if k == -1:
            continue
        key = k if k in NEXT_KEYS | PREV_KEYS else k & 0xFF  # arrows keep their full code
        if not lab.on_key(key):
            break
    cv2.destroyAllWindows()
    print(f"Reviewed {len(lab.reviewed)} of {len(lab.images)} frames in {lab.folder}")
    print("Next: python tools/build_dataset.py")


if __name__ == "__main__":
    main()
