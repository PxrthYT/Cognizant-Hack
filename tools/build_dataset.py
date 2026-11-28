"""Build a training set from your reviewed frames plus TACO, and write dataset.yaml.

  python tools/build_dataset.py
  python tools/build_dataset.py --repeat 4 --val 0.2
  python tools/build_dataset.py --no-taco

Uses every folder in data/own/frames that tools/label_boxes.py has reviewed.
The validation set is the LAST part of each video, not random frames: neighbouring
frames look almost identical, so a random split would make the scores look too good.
Your frames are repeated --repeat times in training, because TACO has thousands of
other_litter boxes that would otherwise drown out your leaves and paper.

Then train:
  python tools/train.py --data data/own/dataset/dataset.yaml --weights models/pretrain.pt --epochs 60 --name own --workers 0
"""
import argparse
import json
import math
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from street_cleaner.config import ROOT

CLASSES = ["leaves", "paper_confetti", "dust_dirt", "other_litter"]
MARKER = ".built_by_build_dataset"


def count_classes(label_files):
    counts = [0] * len(CLASSES)
    for f in label_files:
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                counts[int(line.split()[0])] += 1
    return counts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frames", default=str(ROOT / "data" / "own" / "frames"))
    ap.add_argument("--out", default=str(ROOT / "data" / "own" / "dataset"))
    ap.add_argument("--pretrain", default=str(ROOT / "data" / "pretrain"))
    ap.add_argument("--val", type=float, default=0.2, help="fraction of each video kept for validation")
    ap.add_argument("--repeat", type=int, default=3, help="copies of each of your training frames")
    ap.add_argument("--no-taco", action="store_true", help="train on your frames only")
    args = ap.parse_args()

    frames_root, out = Path(args.frames), Path(args.out)
    if out.exists():
        if not (out / MARKER).exists():
            sys.exit(f"{out} exists but was not made by this script. Pick another --out.")
        shutil.rmtree(out)
    for split in ("train", "val"):
        (out / "images" / split).mkdir(parents=True)
        (out / "labels" / split).mkdir(parents=True)
    (out / MARKER).write_text("generated; safe to delete", encoding="utf-8")

    totals = {"train": 0, "val": 0}
    for folder in sorted(p for p in frames_root.iterdir() if p.is_dir()) if frames_root.exists() else []:
        reviewed_file = folder / "reviewed.json"
        if not reviewed_file.exists():
            print(f"skip {folder.name}: nothing reviewed yet")
            continue
        reviewed = set(json.loads(reviewed_file.read_text()))
        stems = sorted(p.stem for p in (folder / "images").glob("*.jpg") if p.stem in reviewed)
        n_val = math.ceil(len(stems) * args.val) if len(stems) >= 5 else 0
        splits = {"train": stems[: len(stems) - n_val], "val": stems[len(stems) - n_val:]}
        for split, names in splits.items():
            copies = args.repeat if split == "train" else 1
            for stem in names:
                for k in range(copies):
                    new = stem if k == 0 else f"{stem}_r{k}"
                    shutil.copy(folder / "images" / f"{stem}.jpg", out / "images" / split / f"{new}.jpg")
                    shutil.copy(folder / "labels" / f"{stem}.txt", out / "labels" / split / f"{new}.txt")
            totals[split] += len(names)
        print(f"{folder.name}: {len(splits['train'])} train, {len(splits['val'])} val")

    if not totals["train"]:
        sys.exit("No reviewed frames found. Label some with tools/label_boxes.py first.")

    pre = Path(args.pretrain).as_posix()
    train = ["images/train"] + ([] if args.no_taco else [f"{pre}/images/train"])
    val = ["images/val"] if totals["val"] else ["images/train"]
    (out / "dataset.yaml").write_text(
        f"path: {out.as_posix()}\n"
        f"train: [{', '.join(train)}]\n"
        f"val: [{', '.join(val)}]\n"
        "names:\n" + "".join(f"  {i}: {n}\n" for i, n in enumerate(CLASSES)),
        encoding="utf-8",
    )

    own_train = count_classes(sorted((out / "labels" / "train").glob("*.txt")))
    own_val = count_classes(sorted((out / "labels" / "val").glob("*.txt")))
    print(f"\nYour frames: {totals['train']} train (x{args.repeat}), {totals['val']} val")
    print(f"{'class':<16}{'train boxes':>12}{'val boxes':>11}")
    for i, name in enumerate(CLASSES):
        print(f"{name:<16}{own_train[i]:>12}{own_val[i]:>11}")
    missing = [CLASSES[i] for i in range(3) if own_train[i] == 0]
    if missing:
        print(f"\nNo boxes yet for: {', '.join(missing)}. The model cannot learn a class it never sees.")
    if not totals["val"]:
        print("Too few frames for a separate validation set, so training frames are reused. Scores will look too high.")
    print(f"\nWrote {out / 'dataset.yaml'}")
    print("Next: python tools/train.py --data data/own/dataset/dataset.yaml "
          "--weights models/pretrain.pt --epochs 60 --name own --workers 0")


if __name__ == "__main__":
    main()
