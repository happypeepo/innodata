"""Logic behind the Streamlit demo (report/demo.py), kept free of Streamlit so it can be tested.

Two ways in:
- browse: a scene and task from an existing data folder, with every model's stored answer from results/.
- live: render a new scene from a seed with gen/, make its tasks with tasks/, and ask models now via eval/.
  Live mode needs the gen, tasks and eval packages (each on its own branch until merged) and, for real
  models, API keys in .env. The mock model needs no key.
"""
from __future__ import annotations

import datetime as dt
import hmac
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

from report.analyze import read_jsonl
from validate.checkers import load_scene, score

LIVE_MODELS = ("mock", "er2", "gemini-flash", "gemini-pro", "claude", "gpt")
KEY_FOR = {"er2": "GEMINI_API_KEY", "gemini-flash": "GEMINI_API_KEY", "gemini-pro": "GEMINI_API_KEY",
           "claude": "ANTHROPIC_API_KEY", "gpt": "OPENAI_API_KEY"}


# ---------------------------------------------------------------- browse

def scene_ids(tasks: list[dict]) -> list[str]:
    return sorted({t["scene_id"] for t in tasks})


def tasks_for(tasks: list[dict], scene_id: str) -> list[dict]:
    return [t for t in tasks if t["scene_id"] == scene_id]


def load_results(results_dir: Path) -> dict[str, list[dict]]:
    """task_id -> result rows (all models, conditions, runs)."""
    out: dict[str, list[dict]] = {}
    if results_dir and Path(results_dir).is_dir():
        for path in sorted(Path(results_dir).glob("*.jsonl")):
            for r in read_jsonl(path):
                out.setdefault(r["task_id"], []).append(r)
    return out


def answers(rows: list[dict], condition: str = "image") -> list[dict]:
    """One row per model for this condition: its first run."""
    best: dict[str, dict] = {}
    for r in sorted(rows, key=lambda r: r["run"]):
        if r["condition"] == condition:
            best.setdefault(r["model"], r)
    return [best[m] for m in sorted(best)]


def verdict(row: dict) -> str:
    s = row.get("score") or 0.0
    return "✓" if s >= 1.0 - 1e-9 else ("◐" if s > 0 else "✗")


# ---------------------------------------------------------------- live

def missing_packages() -> list[str]:
    """Packages live mode needs that this checkout doesn't have yet."""
    root = Path(__file__).resolve().parents[1]
    return [p for p in ("gen", "tasks", "eval") if not (root / p / "__main__.py").exists()]


def _run(*args: str) -> None:
    done = subprocess.run([sys.executable, "-m", *args], capture_output=True, text=True)
    if done.returncode != 0:
        raise RuntimeError(f"python -m {' '.join(args)} failed:\n{done.stderr[-2000:]}")


def _rendered(seed: int, live_dir: Path) -> str | None:
    """The id gen gave scene `seed`: s_XXXXXX, or s_XXXXXXa when the seed became an F10 pair."""
    for scene_id in (f"s_{seed:06d}", f"s_{seed:06d}a"):
        if (live_dir / "scenes" / f"{scene_id}.json").exists():
            return scene_id
    return None


def render(seed: int, live_dir: Path) -> str:
    """Generate scene `seed` into live_dir (once). gen fills the F8 counterfactuals and, for some seeds,
    an F9 goal or an F10 pair itself. Returns the scene id."""
    scene_id = _rendered(seed, live_dir)
    if scene_id is None:
        _run("gen", "--seed", str(seed), "--n", "1", "--out", str(live_dir), "--workers", "1")
        scene_id = _rendered(seed, live_dir)
    if scene_id is None:
        raise RuntimeError(f"gen wrote no scene for seed {seed} in {live_dir}")
    return scene_id


def live_tasks(live_dir: Path, scene_id: str, seed: int = 0) -> list[dict]:
    """The scene's tasks, made by B's generators and kept only if they pass B's validity rules.

    Only this scene (and its F10 after-scene) is read, not every scene ever rendered into live_dir. The
    output matches `tasks.generate` for this scene: same per-scene RNG, family order and task ids."""
    from collections import Counter
    from random import Random

    from tasks.templates import FAMILIES
    from validate.rules import check

    scene = load_scene(live_dir, scene_id)
    scenes = {scene_id: scene}
    after = (scene.get("pair") or {}).get("after")
    if after:   # F10 reads the after-scene, for the question and for its rule check
        scenes[after] = load_scene(live_dir, after)
    rng, num, tasks = Random(f"{seed}:{scene_id}"), scene_id[2:8], []
    for fam in FAMILIES:
        for i, t in enumerate(FAMILIES[fam](scene, rng, Counter(), {"scenes": scenes}), 1):
            t["task_id"] = f"t_{num}_{fam}_{i:02d}"
            tasks.append(t)
    return [t for t in tasks if not check(t, scenes)]


def has_key(alias: str) -> bool:
    """True if .env has a key for this model. Gemini also counts GEMINI_API_KEY_1..N (its adapter rotates them)."""
    _load_env()
    if alias == "mock":
        return True
    name = KEY_FOR.get(alias, "")
    if name == "GEMINI_API_KEY":   # only the Gemini adapter rotates numbered keys
        return any(v for k, v in os.environ.items()
                   if k == name or (k.startswith(name + "_") and k[len(name) + 1:].isdigit()))
    return bool(name) and bool(os.environ.get(name))


def _load_env() -> None:
    try:
        from dotenv import load_dotenv
        load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    except ImportError:
        pass


def ask(alias: str, task: dict, data: Path, condition: str = "image") -> dict:
    """Ask one model one task now; returns a results-style row (parsed, scored with B's checker)."""
    from eval import models, prompt
    from eval.parse import parse

    _load_env()
    model = models.get(alias)
    system, parts = prompt.build(task, data, condition)
    reply = model.ask(system, parts, task=task, condition=condition, run=0)
    scene = load_scene(data, task["scene_id"])
    parsed = parse(reply.text, task["answer_type"], scene["width"], scene["height"])
    return {"task_id": task["task_id"], "model": model.model_id, "run": 0, "condition": condition,
            "raw_response": reply.text, "parsed": parsed, "parse_ok": parsed is not None,
            "score": score(task, parsed, scene) if parsed is not None else 0.0,
            "latency_ms": reply.latency_ms, "tokens_in": reply.tokens_in, "tokens_out": reply.tokens_out}


def dump(row: dict) -> str:
    return json.dumps({k: row[k] for k in ("raw_response", "parsed", "score") if k in row}, indent=1)


# ---------------------------------------------------------------- public deployment (Streamlit Community Cloud)

PRERENDER_SEEDS = (1000, 1011, 1006)   # timed 2026-12-03: ~5 s, ~5 s, ~9 s (F10 pair)
render_lock = threading.Lock()          # one pybullet render at a time; the free container has little CPU


def env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, ""))
    except ValueError:
        return default


def should_fetch(root: Path = Path(__file__).resolve().parents[1]) -> bool:
    """Download the frozen bundle on Community Cloud (repo under /mount/src) or when DEMO_FETCH=1."""
    return os.environ.get("DEMO_FETCH") == "1" or str(root).startswith("/mount/src/")


def bootstrap(data: Path) -> str:
    """Make sure data/ holds the frozen set (release asset) and the latest results (eval-results branch)."""
    from eval import fetch

    msg = fetch.fetch(data)
    try:
        msg += f"; {fetch.fetch_results(data / 'results')} result files"
    except Exception as e:   # no eval-results branch yet, or GitHub down: browse still works without answers
        msg += f"; results not fetched ({type(e).__name__})"
    return msg


def passcode_ok(entered: str) -> bool:
    """Real-model calls need DEMO_PASSCODE. Unset = locked for everyone (safe default for a public app)."""
    want = os.environ.get("DEMO_PASSCODE", "")
    return bool(want) and hmac.compare_digest(entered.encode(), want.encode())


def render_now(seed: int, live_dir: Path, wait: bool = False) -> str | None:
    """render() behind the lock. Already-rendered seeds return at once; None = another render is running."""
    scene_id = _rendered(seed, live_dir)
    if scene_id or not render_lock.acquire(blocking=wait):
        return scene_id
    try:
        return render(seed, live_dir)
    finally:
        render_lock.release()


class Limits:
    """Live-call budget shared by every visitor of this app process.

    shortcut: kept in memory, so a container restart resets the day's count; the provider's free-tier
    quota is the hard limit behind it. Move to a file/DB if the app ever runs on paid keys."""

    def __init__(self, per_session: int = 10, per_day: int = 40, today=None):
        self.per_session, self.per_day = per_session, per_day
        self.today = today or (lambda: dt.datetime.now(dt.timezone.utc).date())
        self.lock, self.day, self.used = threading.Lock(), None, 0
        self.memo: dict[tuple, dict] = {}       # (task_id, alias) -> row: asking again costs nothing
        self.quota_out: dict[str, object] = {}  # alias -> day the provider said its daily quota was gone

    def take(self, state) -> str | None:
        """Count one call against this session (state = st.session_state) and the day. -> refusal or None."""
        with self.lock:
            if self.day != self.today():
                self.day, self.used = self.today(), 0
            if state.get("live_calls", 0) >= self.per_session:
                return f"This session has used its {self.per_session} live calls."
            if self.used >= self.per_day:
                return f"The demo's {self.per_day} live calls for today are used up."
            self.used += 1
            state["live_calls"] = state.get("live_calls", 0) + 1
            return None

    def refund(self, state) -> None:
        with self.lock:
            self.used = max(0, self.used - 1)
            state["live_calls"] = max(0, state.get("live_calls", 0) - 1)


def ask_live(alias: str, task: dict, data: Path, limits: Limits, state) -> tuple[dict | None, str | None]:
    """ask() with the public-app guards: repeats come from memory, real models count against the caps,
    and a 429 becomes a message (plus no more calls to that model today if it was the daily quota)."""
    from eval.__main__ import _code, out_of_daily_quota

    key = (task["task_id"], alias)
    if alias == "mock":
        return ask(alias, task, data), None
    if key in limits.memo:
        return limits.memo[key], "asked earlier; showing that answer (no new call)"
    if limits.quota_out.get(alias) == limits.today():
        return None, f"{alias}: today's free-tier quota is used up. Try tomorrow, or see the Benchmark answers tab."
    if refusal := limits.take(state):
        return None, refusal + " The Benchmark answers tab has every stored answer."
    try:
        row = ask(alias, task, data)
    except Exception as e:   # noqa: BLE001 - provider SDKs raise their own types
        limits.refund(state)
        if out_of_daily_quota(e):
            limits.quota_out[alias] = limits.today()
            return None, f"{alias}: today's free-tier quota is used up. Try tomorrow, or see the Benchmark answers tab."
        if _code(e) == 429:
            return None, f"{alias}: rate-limited, try again in a minute."
        return None, f"{alias}: {type(e).__name__}: {str(e)[:200]}"
    limits.memo[key] = row
    return row, None
