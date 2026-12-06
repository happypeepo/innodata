"""One example per task family (F1-F10) in a 2x5 grid, for pitch section 3 ("Ten ways to be wrong").

Each tile is a real task from tasks.jsonl: the family name, the question, and the scene with the reference
drawn on it the way the gallery draws it (aqua mask or box; for non-geometric answers, the objects the
question is about). F10 shows its before and after images side by side.

    python -m report.family_grid --data data/ --tasks data/tasks.jsonl --out report/out/family_grid.png
    python -m report.family_grid --data fixtures/ --tasks fixtures/tasks.jsonl --out /tmp/grid.png

The example per family is picked deterministically from --seed, preferring scenes with few objects, short
questions and a target that shows up well (large, and not green, which the aqua highlight hides), so the
tile reads at slide size. Pin a specific task with --pick F3=t_000012_F3_01.
"""
from __future__ import annotations

import argparse
import sys
import textwrap
from pathlib import Path
from random import Random

from PIL import Image, ImageDraw, ImageFont

from report import gallery
from report.analyze import read_jsonl
from validate.checkers import load_scene

FAMILIES = {
    "F1": "Referring pointing", "F2": "Referring detection", "F3": "Counting under occlusion",
    "F4": "3D relations", "F5": "Support", "F6": "Free to pick", "F7": "Clearing order",
    "F8": "Counterfactual", "F9": "Placement success", "F10": "Before / after change",
}
TILE_W, IMG_H, PAD = 480, 360, 16
TEXT_H = 112
MIN_TARGET_PX = 5000   # targets smaller than this are hard to see on a slide
BG, INK, MUTED = (255, 255, 255), (28, 28, 30), (96, 96, 102)


def readable(task: dict, scene: dict) -> bool:
    """The highlighted target is big enough to see and isn't green (aqua on green disappears)."""
    seg_ids = task["reference"].get("seg_ids") or []
    targets = [o for o in scene["objects"] if o["seg_id"] in seg_ids]
    return all(o.get("pixel_area", 0) >= MIN_TARGET_PX and o.get("color") != "green" for o in targets)


def pick(tasks: list[dict], data: Path, seed: int = 0, pinned: dict[str, str] | None = None) -> dict[str, dict]:
    """family -> one task. Pinned task ids win; otherwise a seeded choice among the easiest-to-read tasks."""
    pinned, by_id, out, scenes = pinned or {}, {t["task_id"]: t for t in tasks}, {}, {}

    def ok(t: dict) -> bool:
        if t["scene_id"] not in scenes:
            scenes[t["scene_id"]] = load_scene(data, t["scene_id"])
        return readable(t, scenes[t["scene_id"]])

    for fam in FAMILIES:
        if fam in pinned:
            if pinned[fam] not in by_id:
                raise SystemExit(f"--pick {fam}={pinned[fam]}: no such task")
            out[fam] = by_id[pinned[fam]]
            continue
        mine = [t for t in tasks if t["family"] == fam]
        if not mine:
            continue
        mine.sort(key=lambda t: ((t.get("difficulty") or {}).get("n_objects", 99), len(t["question"]), t["task_id"]))
        short = mine[:max(3, len(mine) // 5)]
        out[fam] = Random(f"{seed}:{fam}").choice([t for t in short if ok(t)] or short)
    return out


def _font(size: int, bold: bool = False):
    for name in (("Arial Bold.ttf", "DejaVuSans-Bold.ttf") if bold else ("Arial.ttf", "DejaVuSans.ttf")):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def _fit(img: Image.Image, w: int, h: int) -> Image.Image:
    img = img.copy()
    img.thumbnail((w, h))
    canvas = Image.new("RGB", (w, h), BG)
    canvas.paste(img, ((w - img.width) // 2, (h - img.height) // 2))
    return canvas


def tile(fam: str, task: dict | None, data: Path) -> Image.Image:
    t = Image.new("RGB", (TILE_W, IMG_H + TEXT_H), BG)
    d = ImageDraw.Draw(t)
    d.text((0, 4), f"{fam}  {FAMILIES[fam]}", fill=INK, font=_font(22, bold=True))
    if task is None:
        d.text((0, 44), "(no task of this family in this data folder)", fill=MUTED, font=_font(16))
        return t
    question = task["question"].split(" Options:")[0]   # option lists are long; the picture names the objects
    lines = textwrap.wrap(question, 46)[:4]
    d.multiline_text((0, 40), "\n".join(lines), fill=MUTED, font=_font(17), spacing=5)
    scene = load_scene(data, task["scene_id"])
    drawn = gallery.draw(task, {"parsed": {}, "parse_ok": True}, scene, data)
    if fam == "F10" and len(task["images"]) == 2:   # before above after, each half the image height
        before = gallery.draw({**task, "images": task["images"][:1]}, {"parsed": {}, "parse_ok": True}, scene, data)
        half_h = (IMG_H - PAD // 2) // 2
        small = _font(15, bold=True)
        for img, y, label in ((before, TEXT_H, "before"), (drawn, TEXT_H + IMG_H - half_h, "after")):
            img = img.copy()
            img.thumbnail((TILE_W, half_h))
            x = (TILE_W - img.width) // 2
            t.paste(img, (x, y))
            d.text((x + 6, y + 4), label, fill=BG, font=small, stroke_width=2, stroke_fill=INK)
    else:
        t.paste(_fit(drawn, TILE_W, IMG_H), (0, TEXT_H))
    return t


def build(tasks: list[dict], data: Path, seed: int = 0, pinned: dict[str, str] | None = None,
          cols: int = 5) -> tuple[Image.Image, dict[str, dict]]:
    chosen = pick(tasks, data, seed, pinned)
    rows = -(-len(FAMILIES) // cols)
    th = IMG_H + TEXT_H
    grid = Image.new("RGB", (cols * TILE_W + (cols + 1) * PAD * 2, rows * th + (rows + 1) * PAD * 2), BG)
    for i, fam in enumerate(FAMILIES):
        r, c = divmod(i, cols)
        grid.paste(tile(fam, chosen.get(fam), data), (PAD * 2 + c * (TILE_W + PAD * 2), PAD * 2 + r * (th + PAD * 2)))
    return grid, chosen


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="2x5 grid: one example task per family, for the pitch")
    ap.add_argument("--data", type=Path, required=True)
    ap.add_argument("--tasks", type=Path, help="default: <data>/tasks.jsonl")
    ap.add_argument("--out", type=Path, default=Path("report/out/family_grid.png"))
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--pick", action="append", default=[], metavar="F3=t_…", help="pin a family's example")
    a = ap.parse_args(argv)
    pinned = dict(p.split("=", 1) for p in a.pick)
    tasks = read_jsonl(a.tasks or a.data / "tasks.jsonl")
    grid, chosen = build(tasks, a.data, a.seed, pinned)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    grid.save(a.out)
    for fam, t in chosen.items():
        print(f"{fam:>3}  {t['task_id']}  {t['question'][:90]}")
    print(f"wrote {a.out} ({grid.width}x{grid.height})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
