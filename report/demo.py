"""RoboSpatial-Synth demo: pick a scene (or render a new seed), pick a question, see each model's answer
drawn on the image with ✓/✗.

    pip install -r report/requirements-demo.txt
    streamlit run report/demo.py -- --data data/ --results data/results/
    streamlit run report/demo.py -- --data fixtures/ --results fixtures/results/   # no generated data needed

Public deployment (docs/deploy.md): on Community Cloud the frozen data is downloaded at startup
(`eval.fetch`), results refresh hourly from the eval-results branch, and real-model calls need
DEMO_PASSCODE and stay within DEMO_MAX_CALLS_PER_SESSION / DEMO_MAX_CALLS_PER_DAY (app secrets).
"""
from __future__ import annotations

import argparse
import os
import sys
import threading
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))   # `streamlit run` doesn't add the repo root

from report import demo_core as core  # noqa: E402
from report import gallery  # noqa: E402
from report.analyze import read_jsonl  # noqa: E402
from validate.checkers import load_scene  # noqa: E402


def args():
    ap = argparse.ArgumentParser()
    default = Path("data") if Path("data/tasks.jsonl").exists() else Path("fixtures")
    ap.add_argument("--data", type=Path, default=default)
    ap.add_argument("--results", type=Path)
    ap.add_argument("--tasks", type=Path)
    ap.add_argument("--live-dir", type=Path, default=Path("data/demo"))
    a = ap.parse_args(sys.argv[1:])
    a.results = a.results or a.data / "results"
    a.tasks = a.tasks or a.data / "tasks.jsonl"
    return a


@st.cache_data
def cached_tasks(path: str) -> list[dict]:
    return read_jsonl(Path(path)) if Path(path).exists() else []


@st.cache_data(ttl=3600)   # the daily eval run updates eval-results; pick that up within the hour
def cached_results(path: str) -> dict:
    if core.should_fetch():
        try:
            from eval.fetch import fetch_results
            fetch_results(Path(path))
        except Exception:   # keep the answers we already have
            pass
    return core.load_results(Path(path))


def load_secrets() -> None:
    """Root-level app secrets -> env vars (Community Cloud does this too; harmless to repeat). Never shown."""
    try:
        for k, v in st.secrets.items():
            if isinstance(v, str):
                os.environ.setdefault(k, v)
    except Exception:   # no secrets.toml locally: .env (demo_core._load_env) is the source
        pass


@st.cache_resource(show_spinner="Downloading the benchmark data (first start only, ~230 MB)…")
def bootstrap(data: str) -> str | None:
    """-> None on success, else the error. Cached either way, so a failure doesn't re-download every rerun."""
    try:
        core.bootstrap(Path(data))
        return None
    except (Exception, SystemExit) as e:   # fetch raises SystemExit on a bad archive
        return f"{type(e).__name__}: {str(e)[:200]}"


@st.cache_resource
def limits() -> core.Limits:
    return core.Limits(core.env_int("DEMO_MAX_CALLS_PER_SESSION", 10), core.env_int("DEMO_MAX_CALLS_PER_DAY", 40))


@st.cache_resource
def prerender(live_dir: str) -> threading.Thread:
    """Render the showcase seeds once per container, in the background, so the first click is instant."""
    def work():
        for seed in core.PRERENDER_SEEDS:
            try:
                core.render_now(seed, Path(live_dir), wait=True)
            except Exception:   # live mode reports render errors when someone asks for that seed
                pass
    t = threading.Thread(target=work, daemon=True)
    t.start()
    return t


@st.cache_data
def cached_live_tasks(live_dir: str, scene_id: str, seed: int) -> list[dict]:
    return core.live_tasks(Path(live_dir), scene_id, seed)   # scene files never change once rendered


def task_label(t: dict) -> str:
    return f"{t['family']} · {t['question'][:90]}"


def show_answers(task: dict, rows: list[dict], data: Path) -> None:
    scene = load_scene(data, task["scene_id"])
    ref = gallery.describe(task, {"parsed": {}, "parse_ok": True}, scene)[1]
    st.markdown(f"**Reference** (from the simulator): {ref}")
    if not rows:
        st.info("No stored answers for this task yet.")
        return
    cols = st.columns(max(min(len(rows), 3), 2))
    for i, r in enumerate(rows):
        with cols[i % len(cols)]:
            st.image(gallery.draw(task, r, scene, data), width="stretch")
            ans = gallery.describe(task, r, scene)[0]
            st.markdown(f"### {core.verdict(r)} {r['model']}")
            st.caption(f"Answer: {ans} · score {r['score']:.2f}"
                       + ("" if r["score"] >= 1 else f" · {gallery.classify(task, r, scene)}"))
            with st.expander("Raw response"):
                st.code(core.dump(r), language="json")


def browse(a) -> None:
    tasks = cached_tasks(str(a.tasks))
    if not tasks:
        st.warning(f"No tasks at {a.tasks}. Run `python -m tasks --data {a.data}/`, or start with `--data fixtures/`.")
        return
    results = cached_results(str(a.results))
    left, right = st.columns([1, 2])
    with left:
        scene_id = st.selectbox("Scene", core.scene_ids(tasks))
        mine = core.tasks_for(tasks, scene_id)
        task = mine[st.selectbox("Question", range(len(mine)), format_func=lambda i: task_label(mine[i]))]
        condition = st.radio("Condition", ["image", "text_only"], horizontal=True,
                             help="text_only: the same question without the image")
        st.markdown(f"> {task['question']}")
        st.caption(f"`{task['task_id']}` · checker `{task['checker']}` · difficulty {task.get('difficulty')}")
    with right:
        show_answers(task, core.answers(results.get(task["task_id"], []), condition), a.data)


def live(a) -> None:
    missing = core.missing_packages()
    if missing:
        st.info(f"Live mode needs {', '.join(missing)} on this checkout (still on open PRs). Browse mode works now.")
        return
    prerender(str(a.live_dir))
    left, right = st.columns([1, 2])
    with left:
        seed = st.number_input("Seed", min_value=0, value=1000, step=1,
                               help=f"Seeds {', '.join(map(str, core.PRERENDER_SEEDS))} are ready instantly.")
        if st.button("Render scene", type="primary"):
            with st.spinner("Generating, settling physics and re-running it for counterfactuals…"):
                scene_id = core.render_now(int(seed), a.live_dir)
            if scene_id is None:
                st.warning("Another scene is rendering right now. Try again in a few seconds, "
                           f"or pick one of {', '.join(map(str, core.PRERENDER_SEEDS))}.")
            else:
                st.session_state.live = scene_id
                st.session_state.live_seed = int(seed)   # the seed box can change later without a re-render
        scene_id = st.session_state.get("live")
        if not scene_id:
            st.caption("Render a scene to start. It is written to " + str(a.live_dir))
            return
        if int(seed) != st.session_state.live_seed:
            st.caption(f"Showing seed {st.session_state.live_seed}. Press Render scene for seed {int(seed)}.")
        tasks = cached_live_tasks(str(a.live_dir), scene_id, st.session_state.live_seed)
        if not tasks:
            st.warning("No valid questions for this scene; try another seed.")
            return
        task = tasks[st.selectbox("Question", range(len(tasks)), format_func=lambda i: task_label(tasks[i]))]
        st.markdown(f"> {task['question']}")
        if not st.session_state.get("unlocked"):
            code = st.text_input("Passcode for real models", type="password",
                                 help="Real-model calls are limited; mock works without one.")
            if code:
                st.session_state.unlocked = core.passcode_ok(code)
                if not st.session_state.unlocked:
                    st.error("Wrong passcode.")
        models = core.LIVE_MODELS if st.session_state.get("unlocked") else ("mock",)
        picks = st.multiselect("Models", models, default=["mock"],
                               format_func=lambda m: m if core.has_key(m) else f"{m} (no key)")
        st.caption("Gemini calls use the free-tier quota (20 a day per model per key); Claude and GPT calls are billed. "
                   "mock is free and answers randomly.")
        go = st.button("Ask", disabled=not picks)
    with right:
        scene = load_scene(a.live_dir, scene_id)
        key = ("asked", task["task_id"], tuple(picks))
        if go:
            rows = []
            for m in picks:
                if not core.has_key(m):
                    st.error(f"{m}: no {core.KEY_FOR[m]} in .env")
                    continue
                with st.spinner(f"Asking {m}…"):
                    try:
                        row, note = core.ask_live(m, task, a.live_dir, limits(), st.session_state)
                    except Exception as e:   # show the error instead of crashing the page
                        row, note = None, f"{m}: {type(e).__name__}: {str(e)[:200]}"
                if row:
                    rows.append(row)
                if note:
                    (st.info if row else st.warning)(note)
            st.session_state[key] = rows
        if key in st.session_state:
            show_answers(task, st.session_state[key], a.live_dir)
        else:
            st.image(str(a.live_dir / scene["image_path"]), width="stretch")


def main() -> None:
    st.set_page_config(page_title="RoboSpatial-Synth demo", layout="wide")
    load_secrets()
    if core.should_fetch() and (err := bootstrap("data")):
        st.error(f"Could not fetch the benchmark data ({err}); showing the small fixture set.")
    a = args()
    st.title("RoboSpatial-Synth")
    st.caption("Can a model tell a robot arm which thing, where, and whether it can grab it? "
               "Reference answers come from the simulator; aqua = reference, orange = the model's point or box.")
    tab_browse, tab_live = st.tabs(["Benchmark answers", "New scene (live)"])
    with tab_browse:
        browse(a)
    with tab_live:
        live(a)


main()
