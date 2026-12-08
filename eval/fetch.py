"""Download the frozen dataset bundle from the GitHub Release and unpack it into data/.

    python -m eval.fetch                      # release asset -> data/ (skips if data/ already matches)
    python -m eval.fetch --url file:///tmp/x.tar.gz --sha256 <hex> --data /tmp/d
    python -m eval.fetch --results            # also: latest results + cache from the eval-results branch

Stdlib only, so the Streamlit app and the Actions runner can call it before anything else is installed.
Every file is checked against BUNDLE_MANIFEST.json; a bad archive leaves data/ untouched.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path, PurePosixPath

from eval.bundle import FROZEN_PREFIX, MANIFEST, sha256

TAG = "data-v1"
ASSET = "robospatial-synth-data-v1.tar.gz"
URL = f"https://github.com/happypeepo/innodata/releases/download/{TAG}/{ASSET}"
SHA256 = "e98f03998664be082db4d73289f32bd01b9c95f93c700a9a16e1cca86c744fa0"  # `python -m eval.bundle` on the frozen data/
RESULTS_URL = "https://codeload.github.com/happypeepo/innodata/tar.gz/refs/heads/eval-results"


def ready(data: Path) -> bool:
    t = data / "tasks.jsonl"
    return t.is_file() and sha256(t).startswith(FROZEN_PREFIX) and (data / "images").is_dir()


def download(url: str, dest: Path) -> str:
    h = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=60) as r, dest.open("wb") as f:  # noqa: S310 - fixed https URL or a test file:// path
        for chunk in iter(lambda: r.read(1 << 20), b""):
            h.update(chunk)
            f.write(chunk)
    return h.hexdigest()


def _safe(name: str) -> bool:
    p = PurePosixPath(name)
    return not p.is_absolute() and ".." not in p.parts and name != ""


def unpack(archive: Path, data: Path, expect_prefix: str | None = FROZEN_PREFIX) -> dict:
    """Extract into a temp dir next to data/, verify every file, then move the files into data/."""
    data.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=data.parent, prefix=".fetch-") as tmp:
        tmp = Path(tmp)
        with tarfile.open(archive, "r:gz") as tar:
            for m in tar.getmembers():
                if not (m.isfile() and _safe(m.name)):
                    raise SystemExit(f"fetch: refusing archive member {m.name!r}")
                target = tmp / m.name
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(m) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
        man = json.loads((tmp / MANIFEST).read_text())
        bad = [n for n, h in man["files"].items() if not (tmp / n).is_file() or sha256(tmp / n) != h]
        extra = {p.relative_to(tmp).as_posix() for p in tmp.rglob("*") if p.is_file()} - set(man["files"]) - {MANIFEST}
        if bad or extra:
            raise SystemExit(f"fetch: archive does not match its manifest (bad {bad[:3]}, extra {sorted(extra)[:3]})")
        if expect_prefix and not man["tasks_sha256"].startswith(expect_prefix):
            raise SystemExit(f"fetch: bundle is not the frozen task set (sha {man['tasks_sha256'][:16]})")
        for n in [*man["files"], MANIFEST]:
            (data / n).parent.mkdir(parents=True, exist_ok=True)
            shutil.move(tmp / n, data / n)
    return man


def fetch(data: Path, url: str = URL, expect_sha: str | None = SHA256, force: bool = False,
          expect_prefix: str | None = FROZEN_PREFIX) -> str:
    if not force and expect_prefix and ready(data):
        return "already present"
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / ASSET
        got = download(url, archive)
        if expect_sha and got != expect_sha:
            raise SystemExit(f"fetch: archive sha256 {got[:16]}… does not match {expect_sha[:16]}…")
        man = unpack(archive, data, expect_prefix)
    return f"unpacked {len(man['files'])} files ({man['n_tasks']} tasks, {man['n_scenes']} scenes)"


def fetch_results(results: Path, url: str = RESULTS_URL) -> int:
    """Copy results/ (results, meta, .cache) from the eval-results branch over <results>. -> files written.
    Overwrites same-named files and keeps the rest; the branch is the newer copy (the daily run appends)."""
    n = 0
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "eval-results.tar.gz"
        download(url, archive)
        with tarfile.open(archive, "r:gz") as tar:
            for m in tar.getmembers():
                parts = PurePosixPath(m.name).parts  # "<repo>-eval-results/results/<file>"
                if not (m.isfile() and _safe(m.name) and len(parts) >= 3 and parts[1] == "results"):
                    continue
                target = results.joinpath(*parts[2:])
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(m) as src, target.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
                n += 1
    return n


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--data", type=Path, default=Path("data"))
    ap.add_argument("--url", default=URL)
    ap.add_argument("--sha256", default=SHA256, help="expected sha256 of the archive")
    ap.add_argument("--force", action="store_true", help="download even if data/ already holds the frozen set")
    ap.add_argument("--results", action="store_true", help="also pull results/ from the eval-results branch")
    args = ap.parse_args(argv)
    print(f"fetch: {fetch(args.data, args.url, args.sha256, args.force)} -> {args.data}")
    if args.results:
        print(f"fetch: {fetch_results(args.data / 'results')} result files from eval-results -> {args.data / 'results'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
