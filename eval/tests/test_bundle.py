import io
import tarfile

import pytest

from eval import bundle, fetch
from eval.bundle import sha256

from .test_harness import FIXTURES


def test_bundle_roundtrip_is_reproducible_and_byte_identical(tmp_path):
    a, b = tmp_path / "a.tar.gz", tmp_path / "b.tar.gz"
    info = bundle.build(FIXTURES, a, expect_prefix=None)
    assert bundle.build(FIXTURES, b, expect_prefix=None)["archive_sha256"] == info["archive_sha256"]
    assert not any(n.startswith(("depth/", "results/")) for n in info["files"])
    out = tmp_path / "data"
    msg = fetch.fetch(out, a.as_uri(), info["archive_sha256"], expect_prefix=None)
    assert "unpacked" in msg
    for n, h in info["files"].items():
        assert sha256(out / n) == h == sha256(FIXTURES / n)  # images unchanged -> prompt_hash unchanged


def test_bundle_refuses_a_non_frozen_task_set(tmp_path):
    with pytest.raises(SystemExit, match="not the frozen set"):
        bundle.build(FIXTURES, tmp_path / "x.tar.gz")


def test_fetch_rejects_wrong_sha_and_leaves_data_alone(tmp_path):
    a = tmp_path / "a.tar.gz"
    bundle.build(FIXTURES, a, expect_prefix=None)
    out = tmp_path / "data"
    with pytest.raises(SystemExit, match="does not match"):
        fetch.fetch(out, a.as_uri(), "0" * 64, expect_prefix=None)
    assert not out.exists()


def test_fetch_rejects_frozen_mismatch_and_path_traversal(tmp_path):
    a = tmp_path / "a.tar.gz"
    bundle.build(FIXTURES, a, expect_prefix=None)
    with pytest.raises(SystemExit, match="not the frozen task set"):
        fetch.unpack(a, tmp_path / "d")
    evil = tmp_path / "evil.tar.gz"
    with tarfile.open(evil, "w:gz") as tar:
        info = tarfile.TarInfo("../escape.txt")
        info.size = 2
        tar.addfile(info, io.BytesIO(b"hi"))
    with pytest.raises(SystemExit, match="refusing"):
        fetch.unpack(evil, tmp_path / "d2", expect_prefix=None)
    assert not (tmp_path / "escape.txt").exists()


def test_fetch_results_takes_only_the_results_folder(tmp_path):
    src = tmp_path / "branch.tar.gz"
    files = {"innodata-eval-results/results/m.jsonl": b"{}\n", "innodata-eval-results/results/.cache/m.jsonl": b"c\n",
             "innodata-eval-results/README.md": b"x", "innodata-eval-results/results/../../evil": b"x"}
    with tarfile.open(src, "w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    out = tmp_path / "data" / "results"
    out.mkdir(parents=True)
    (out / "local.jsonl").write_text("keep")
    assert fetch.fetch_results(out, src.as_uri()) == 2
    assert (out / "m.jsonl").read_bytes() == b"{}\n" and (out / ".cache" / "m.jsonl").is_file()
    assert (out / "local.jsonl").read_text() == "keep" and not (tmp_path / "evil").exists()
