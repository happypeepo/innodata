"""Pack the frozen dataset into one reproducible .tar.gz for a GitHub Release (no depth, no results).

    python -m eval.bundle --data data --out dist/robospatial-synth-data-v1.tar.gz

Byte-identical images matter: the eval cache key hashes each image file (eval/prompt.py), so a bundle
that re-encoded them would orphan every cached answer. The tar stores the files as they are.
"""

from __future__ import annotations

import argparse
import collections
import gzip
import hashlib
import io
import json
import sys
import tarfile
from pathlib import Path

FROZEN_PREFIX = "c4586786e815c853"  # sha256 of the frozen data/tasks.jsonl (920 tasks, 390 scenes)
FILES = ("tasks.jsonl", "subset_100.txt", "validation_report.json", "manifest.json")
DIRS = ("scenes", "images", "seg")  # depth/ is only read by `python -m tasks` and gen/check.py
MANIFEST = "BUNDLE_MANIFEST.json"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def members(data: Path) -> list[str]:
    names = [n for n in FILES if (data / n).is_file()]
    for d in DIRS:
        names += sorted(p.relative_to(data).as_posix() for p in (data / d).rglob("*") if p.is_file())
    missing = [n for n in ("tasks.jsonl", *DIRS) if not (data / n).exists()]
    if missing:
        raise SystemExit(f"bundle: {data} is missing {missing}")
    return names


def manifest(data: Path, names: list[str]) -> dict:
    versions = collections.Counter(json.loads((data / n).read_text()).get("generator_version")
                                   for n in names if n.startswith("scenes/"))
    tasks = [line for line in (data / "tasks.jsonl").read_text().splitlines() if line.strip()]
    return {
        "tasks_sha256": sha256(data / "tasks.jsonl"),
        "n_tasks": len(tasks),
        "n_scenes": sum(n.startswith("scenes/") for n in names),
        "generator_versions": dict(sorted(versions.items(), key=lambda kv: str(kv[0]))),
        "files": {n: sha256(data / n) for n in names},
    }


def _add(tar: tarfile.TarFile, name: str, data: bytes) -> None:
    info = tarfile.TarInfo(name)
    info.size, info.mode, info.mtime = len(data), 0o644, 0
    tar.addfile(info, io.BytesIO(data))


def build(data: Path, out: Path, expect_prefix: str | None = FROZEN_PREFIX) -> dict:
    tasks_sha = sha256(data / "tasks.jsonl")
    if expect_prefix and not tasks_sha.startswith(expect_prefix):
        raise SystemExit(f"bundle: {data}/tasks.jsonl is not the frozen set (sha {tasks_sha[:16]}, want {expect_prefix})")
    names = members(data)
    man = manifest(data, names)
    out.parent.mkdir(parents=True, exist_ok=True)
    # Fixed mtimes/owners + gzip mtime=0 so the same data always gives the same archive sha.
    with out.open("wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz, \
            tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
        _add(tar, MANIFEST, json.dumps(man, indent=1, sort_keys=True).encode())
        for n in names:
            _add(tar, n, (data / n).read_bytes())
    digest = sha256(out)
    out.with_name(out.name + ".sha256").write_text(f"{digest}  {out.name}\n")
    return {**man, "archive_sha256": digest, "archive_bytes": out.stat().st_size}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=Path, default=Path("data"))
    ap.add_argument("--out", type=Path, default=Path("dist/robospatial-synth-data-v1.tar.gz"))
    args = ap.parse_args(argv)
    info = build(args.data, args.out)
    print(f"{args.out}: {info['archive_bytes'] / 1e6:.1f} MB, {info['n_tasks']} tasks, {info['n_scenes']} scenes, "
          f"{len(info['files'])} files, sha256 {info['archive_sha256']}")
    print(f"generator versions: {info['generator_versions']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
