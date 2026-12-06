"""The contact sheet and its border check, run on the hand-made fixtures (no rendering needed)."""
import json
from pathlib import Path

from gen import contact_sheet

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def test_contact_sheet_on_fixtures(tmp_path):
    out = tmp_path / "sheet.png"
    assert contact_sheet.main(["--data", str(FIXTURES), "--out", str(out)]) == 0
    report = json.loads(out.with_suffix(".json").read_text())
    assert out.exists()
    assert report["scenes_checked"] == len(list((FIXTURES / "scenes").glob("s_*.json")))
    assert report["border_touches"] == {}


def test_border_touches_uses_inclusive_bbox():
    scene = {"width": 100, "height": 80, "objects": [
        {"id": "o1", "bbox_2d": [0, 10, 30, 40]},    # left edge
        {"id": "o2", "bbox_2d": [10, 10, 99, 40]},   # right edge (x_max = width - 1)
        {"id": "o3", "bbox_2d": [10, 10, 98, 78]},   # inside
        {"id": "o4", "bbox_2d": None},               # fully hidden
    ]}
    assert contact_sheet.border_touches(scene) == ["o1", "o2"]
