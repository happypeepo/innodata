"""Demo logic (no Streamlit needed) on the fixtures."""
from pathlib import Path

from report import demo_core as core
from report.analyze import read_jsonl

FIXTURES = Path(__file__).resolve().parents[2] / "fixtures"


def test_browse_lookups():
    tasks = read_jsonl(FIXTURES / "tasks.jsonl")
    assert core.scene_ids(tasks)[0] == "s_000001"
    assert {t["task_id"] for t in core.tasks_for(tasks, "s_000003")} == {"t_000003_F9_01", "t_000003_F2_01",
                                                                         "t_000003_F3_01"}
    results = core.load_results(FIXTURES / "results")
    image = core.answers(results["t_000001_F1_01"], "image")
    text = core.answers(results["t_000001_F1_01"], "text_only")
    assert [r["model"] for r in image] == ["mock"] and image[0]["condition"] == "image"
    assert text[0]["condition"] == "text_only"
    assert core.answers(results["t_000002_F5_01"], "text_only") == []


def test_answers_take_first_run():
    rows = [{"model": "m", "condition": "image", "run": 1, "score": 0.0},
            {"model": "m", "condition": "image", "run": 0, "score": 1.0}]
    assert core.answers(rows)[0]["run"] == 0


def test_verdict():
    assert [core.verdict({"score": s}) for s in (1.0, 0.67, 0.0, None)] == ["✓", "◐", "✗", "✗"]


def test_missing_results_folder_is_empty():
    assert core.load_results(FIXTURES / "nope") == {}


def test_mock_needs_no_key():
    assert core.has_key("mock")


def test_rotated_gemini_keys_count(monkeypatch):
    monkeypatch.setattr(core, "_load_env", lambda: None)
    for k in [k for k in __import__("os").environ if k.startswith("GEMINI_API_KEY")]:
        monkeypatch.delenv(k)
    assert not core.has_key("gemini-flash")
    monkeypatch.setenv("GEMINI_API_KEY_2", "x")   # the eval rotates GEMINI_API_KEY_1..N
    assert core.has_key("er2") and core.has_key("gemini-flash")


def test_only_gemini_counts_numbered_keys(monkeypatch):
    monkeypatch.setattr(core, "_load_env", lambda: None)
    for k in [k for k in __import__("os").environ if k.startswith(("ANTHROPIC_API_KEY", "GEMINI_API_KEY"))]:
        monkeypatch.delenv(k)
    monkeypatch.setenv("ANTHROPIC_API_KEY_1", "x")   # the Anthropic adapter reads ANTHROPIC_API_KEY only
    monkeypatch.setenv("GEMINI_API_KEY_FILE", "x")   # not a numbered key
    assert not core.has_key("claude") and not core.has_key("er2")


def test_live_tasks_match_generate_for_one_scene(tmp_path):
    """live_tasks reads one scene but must give what the full tasks pipeline gives for it."""
    import shutil

    from tasks.__main__ import generate
    from validate.checkers import load_scene
    from validate.rules import check

    for sub in ("scenes", "images", "seg", "depth"):
        shutil.copytree(FIXTURES / sub, tmp_path / sub)
    full, _ = generate(tmp_path, 3)
    scenes = {p.stem: load_scene(tmp_path, p.stem) for p in (tmp_path / "scenes").glob("*.json")}
    assert full
    for scene_id in {t["scene_id"] for t in full}:
        want = [t for t in full if t["scene_id"] == scene_id and not check(t, scenes)]
        assert core.live_tasks(tmp_path, scene_id, 3) == want


def test_rendered_finds_plain_and_pair_scenes(tmp_path):
    (tmp_path / "scenes").mkdir()
    assert core._rendered(7, tmp_path) is None
    (tmp_path / "scenes" / "s_000007a.json").write_text("{}")   # gen writes a pair seed as s_XXXXXXa/b
    assert core._rendered(7, tmp_path) == "s_000007a"
    (tmp_path / "scenes" / "s_000008.json").write_text("{}")
    assert core._rendered(8, tmp_path) == "s_000008"
