# Vision checkpoints

- `floor.pt` is the default debris checkpoint. It is `pretrain.pt` fine-tuned for 60 epochs on TACO plus 40 frames of our own floor footage (leaves, paper confetti and other litter on tile), so it tells leaves and paper apart instead of calling everything other litter. It has not seen dust or dirt yet, and its own footage is one room and one lighting setup. Frames come from `tools/extract_frames.py`, first-pass labels from `tools/auto_label.py`, review in `tools/label_boxes.py`, and the training set from `tools/build_dataset.py`.
- `pretrain.pt` is the earlier CIVIC debris checkpoint and the base for new fine-tunes, fine-tuned from Ultralytics YOLO11n on [TACO](https://tacodataset.org/). Training utilities are in `tools/get_taco.py`, `tools/resize_dataset.py`, and `tools/train.py`.
- `../yolo11n.pt` is the Ultralytics YOLO11n general object checkpoint. Its model and implementation source are provided by [Ultralytics](https://github.com/ultralytics/ultralytics).

The YOLO checkpoints are provided under [AGPL-3.0](LICENSE). See the [upstream YOLO11 model documentation](https://docs.ultralytics.com/models/yolo11/) for attribution and model details.
