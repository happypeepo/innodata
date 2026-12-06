"""The 10-families grid for the pitch, on fixtures."""
from pathlib import Path

from report import family_grid
from report.analyze import read_jsonl

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def test_grid_has_one_tile_per_family_and_is_deterministic(tmp_path):
    tasks = read_jsonl(FIXTURES / "tasks.jsonl")
    grid, chosen = family_grid.build(tasks, FIXTURES, seed=0)
    assert set(chosen) == {t["family"] for t in tasks}
    assert all(chosen[f]["family"] == f for f in chosen)
    assert grid.size[0] > grid.size[1]   # 5 wide, 2 high
    again, chosen2 = family_grid.build(tasks, FIXTURES, seed=0)
    assert {f: t["task_id"] for f, t in chosen.items()} == {f: t["task_id"] for f, t in chosen2.items()}
    assert again.tobytes() == grid.tobytes()


def test_pick_pins_a_task():
    tasks = read_jsonl(FIXTURES / "tasks.jsonl")
    f1 = [t for t in tasks if t["family"] == "F1"][-1]
    assert family_grid.pick(tasks, FIXTURES, pinned={"F1": f1["task_id"]})["F1"] is f1


def test_cli_writes_png(tmp_path, capsys):
    out = tmp_path / "grid.png"
    assert family_grid.main(["--data", str(FIXTURES), "--out", str(out)]) == 0
    assert out.read_bytes()[:4] == b"\x89PNG"
