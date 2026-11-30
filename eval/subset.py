"""Seeded subset of task ids, spread evenly across families (for repeats / ablations, eval/PLAN.md D4).

    python -m eval.subset --tasks data/tasks.jsonl --n 100 --seed 0 --out data/subset_100.txt
"""

from __future__ import annotations

import argparse
import random
from collections import defaultdict
from pathlib import Path

from eval.__main__ import load_tasks


def pick(tasks, n: int, seed: int) -> list[str]:
    by_fam = defaultdict(list)
    for t in sorted(tasks, key=lambda t: t["task_id"]):
        by_fam[t["family"]].append(t["task_id"])
    rng = random.Random(seed)
    for ids in by_fam.values():
        rng.shuffle(ids)
    out, fams = [], sorted(by_fam)
    while len(out) < n and any(by_fam.values()):  # round-robin so small families still get their share
        for f in fams:
            if by_fam[f] and len(out) < n:
                out.append(by_fam[f].pop())
    return sorted(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tasks", type=Path, required=True)
    ap.add_argument("--n", type=int, default=100)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args(argv)
    ids = pick(load_tasks(a.tasks), a.n, a.seed)
    a.out.write_text("\n".join(ids) + "\n")
    print(f"{len(ids)} task ids -> {a.out}")


if __name__ == "__main__":
    main()
